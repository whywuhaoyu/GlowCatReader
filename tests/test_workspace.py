"""使用全新的临时书库验证阅读、写作、完整备份和只读分拣。"""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4
import zipfile

from fastapi.testclient import TestClient
import pypdfium2 as pdfium

from inkdesk.app import create_app
from scripts.demo import STORIES, populate
from scripts.split_studydesk import package, select_rows


PROJECTS = '/workbench/writing/projects'


class LocalDesk(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.network = self.enterContext(patch('socket.create_connection', side_effect=AssertionError('离线测试')))
        self.app = create_app(self.root / 'private')
        self.client = self.enterContext(TestClient(self.app))
        self.generation = self.app.state.store.generation()

    def tearDown(self):
        self.network.assert_not_called()

    def get(self, route):
        response = self.client.get('/api' + route)
        self.assertEqual(response.status_code, 200, response.text[:150])
        return response.json()

    def send(self, route, **body):
        response = self.client.post('/api' + route, json={'generation': self.generation, **body})
        self.assertEqual(response.status_code, 200, response.text[:150])
        return response.json()

    def test_backup_list_uses_the_original_timestamp(self):
        saved = self.client.post('/api/backups', json={}).json()
        items = self.client.get('/api/backups').json()
        entry = next(item for item in items if item['path'] == saved['path'])
        self.assertEqual(entry['created_at'], saved['created_at'])
        self.assertEqual(entry['label'], '手动备份')
        self.assertEqual(entry['bytes'], saved['bytes'])

    def test_restore_does_not_reuse_assistant_consent(self):
        store = self.app.state.store
        engine = self.app.state.workbench.bridge
        engine.enabled = True
        with store.transaction() as db:
            store.set_meta(db, 'reading_assistant_consent', 'historical-consent')
        backup = self.client.post('/api/backups', json={}).json()
        preview = self.client.post('/api/restore/preview', json={'path': backup['path']}).json()
        result = self.client.post('/api/restore/commit', json={'generation': store.generation(),
                                  'path': backup['path'], 'fingerprint': preview['fingerprint']})
        self.assertTrue(result.is_success, result.text[:120])
        self.assertFalse(engine.enabled)
        with store.read() as db:
            self.assertFalse(store.meta(db, 'reading_assistant_consent'))

    def test_empty_offline_and_scoped_sources(self):
        self.assertEqual([], self.get('/books')['items'])
        self.assertEqual([], self.get(PROJECTS))
        self.assertEqual([], self.get('/comics')['items'])
        sources = self.get('/comics/sources')
        self.assertTrue(sources)
        self.assertFalse(any(m['enabled'] for m in sources))
        source = sources[0]['id']
        for flag in (True, False):
            saved = self.send('/comics/sources/save', id=source, enabled=flag)
            self.assertEqual(flag, saved['enabled'])
        response = self.client.post('/api/comics/sources/search', json={'source': source})
        self.assertEqual(400, response.status_code)
        with self.app.state.store.read() as db:
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name IN ('banks','lessons','questions')").fetchone())
        cross_site = self.client.post('/api/preferences', headers={'origin': 'https://example.org'}, json={'items': {}})
        self.assertEqual(cross_site.status_code, 403)

    def test_background_updates_are_opt_in_and_separate_from_downloads(self):
        network = self.app.state.comic_network
        route = '/comics/activity'
        settings = self.get(route)
        self.assertEqual(settings, dict(generation=self.generation, scheduled=False, paused=False))
        src = self.get('/comics/sources')[0]
        self.send('/comics/sources/save', id=src['id'], enabled=True)
        with network.store.transaction() as db:
            key = network._series(db, src, dict(title='试读', mode='series', url=src['url']), 'example')
            db.execute("UPDATE comic_subscriptions SET checked='' WHERE comic_id=?", (key,))
        with patch.object(network, 'import_item', return_value={'added': 1}) as request:
            self.assertEqual(0, network.check(scheduled=True)['added'])
            request.assert_not_called()
            self.assertEqual(1, self.send('/comics/updates/check', id=key)['added'])
            self.send(route, scheduled=True)
            self.assertEqual(1, network.check(scheduled=True)['added'])
            self.assertTrue(self.send(route, paused=True)['scheduled'])
            self.assertTrue(self.send(route, scheduled=False)['paused'])
            self.assertEqual(0, network.check(scheduled=True)['added'])
            self.assertFalse(self.send(route, paused=False)['paused'])
            self.assertEqual(2, request.call_count)
        stale = self.client.post('/api' + route, json={'generation': 'old', 'scheduled': True})
        self.assertFalse(stale.is_success)
        self.assertEqual(settings, self.get(route))

    def test_comic_folder_removal_and_undo_preserve_order_and_trash(self):
        for name in ('手绘', '旅行', '短篇'):
            self.send('/comics/folders', kind='category', name=name)
        with self.app.state.store.transaction() as db:
            db.executemany("INSERT INTO comics(id,title,category,trashed) VALUES(?,?,'旅行',?)",
                           [('a', '渡船', 0), ('b', '旧城', 1)])

        def state():
            data = self.get('/comics')
            return data['folders']['category'], {c['id']: c['category'] for c in data['items']}

        original = state()
        removed = self.send('/comics/delete-organization', field='category', name='旅行')
        self.assertEqual(1, removed['affected'])
        self.assertEqual((['手绘', '短篇'], {'a': '', 'b': '旅行'}), state())
        self.send('/comics/undo-organization', field='category', target='',
                  previous=removed['previous'], removed=removed['removed'])
        self.assertEqual(original, state())
        empty = self.send('/comics/delete-organization', field='category', name='手绘')
        self.assertEqual(0, empty['affected'])
        self.assertNotIn('手绘', state()[0])
        self.send('/comics/undo-organization', field='category', target='',
                  previous={}, removed=empty['removed'])
        self.assertEqual(original, state())

    def test_comic_group_undo_is_atomic_and_rejects_conflicting_names(self):
        with self.app.state.store.transaction() as db:
            db.executemany('INSERT INTO comics(id,title,group_name) VALUES(?,?,?)',
                           [('a', '渡船', '周末'), ('b', '青山', '')])
        previous = {'a': '周末', 'b': ''}
        undo = dict(field='group_name', target='旅途', previous=previous)
        self.send('/comics/edit', ids=['a', 'b'], group_name='旅途')
        self.send('/comics/undo-organization', **undo)

        def groups():
            return {c['id']: c['group_name'] for c in self.get('/comics')['items']}

        self.assertEqual(previous, groups())
        self.send('/comics/edit', ids=['a', 'b'], group_name='旅途')
        self.send('/comics/edit', ids=['b'], group_name='睡前')
        response = self.client.post('/api/comics/undo-organization', json=undo)
        self.assertEqual(400, response.status_code)
        self.assertEqual({'a': '旅途', 'b': '睡前'}, groups())
        # 从漫画详情录入的名称也占用分组名，重命名时不能意外合并两组。
        response = self.client.post('/api/comics/folders',
                                    json=dict(kind='group_name', previous='旅途', name='睡前'))
        self.assertEqual(400, response.status_code)
        self.assertEqual({'a': '旅途', 'b': '睡前'}, groups())

    def test_source_off_pauses_queue_and_restore_does_not_reenable_network(self):
        route = '/comics/activity'
        network = self.app.state.comic_network
        src = self.get('/comics/sources')[0]
        self.send('/comics/sources/save', id=src['id'], enabled=True)
        self.send(route, paused=True)
        self.send(route, scheduled=True)
        with patch('inkdesk.comic_net_sources.episodes', return_value=[
            dict(title='第一话', url='https://example.org/first', mode='images')
        ]):
            comic = network.import_item(src['id'], dict(title='示例', mode='series', url=src['url']))
        self.send('/comics/downloads', id=comic['id'])
        self.assertEqual('waiting', self.get('/comics/downloads')[0]['status'])
        self.send('/comics/sources/save', id=src['id'], enabled=False)
        self.assertEqual('paused', self.get('/comics/downloads')[0]['status'])
        self.send('/comics/sources/save', id=src['id'], enabled=True)
        backup = self.send('/backups')
        preview = self.client.post('/api/restore/preview', json={'path': backup['path']}).json()
        self.send('/restore/commit', path=backup['path'], fingerprint=preview['fingerprint'])
        self.assertFalse(self.get(route)['scheduled'])
        self.assertFalse(any(item['enabled'] for item in self.get('/comics/sources')))
        self.assertEqual('paused', self.get('/comics/downloads')[0]['status'])

    def test_book_note_append_retry_and_stale_revision(self):
        path = self.root / '灯塔.txt'
        path.write_text('第1章 灯塔\n\n邮船绕过一座小岛。', encoding='utf-8')
        source = {'path': str(path), 'sha256': sha256(path.read_bytes()).hexdigest()}
        book = self.send('/books/import', items=[source])['items'][0]['book']
        notes = f"/workbench/books/{book['id']}/notes"
        note = self.send(notes, request_id=str(uuid4()), version=book['sha256'],
                         title='灯塔笔记', body='第一段')['material']
        reading = f"/workbench/materials/{note['id']}/reading"
        revision = self.get(reading)['note_revision']
        request = dict(request_id=str(uuid4()), version=book['sha256'], title=note['title'],
                       target_note_id=note['id'], expected_revision=revision, body='第二段')
        result = self.send(notes, **request)
        self.assertEqual(result, self.send(notes, **request))
        stale = self.client.post('/api' + notes, json={**request, 'generation': self.generation,
                                                        'request_id': str(uuid4()), 'body': '不应写入'})
        self.assertEqual(stale.status_code, 409)
        current = self.get(reading)
        self.assertEqual('第一段\n\n第二段', current['body'])
        self.assertEqual(revision + 1, current['note_revision'])
        self.assertEqual([note['id']], [item['id'] for item in self.get(notes)])

    def test_book_formats(self):
        epub = self.root / '海岛.epub'
        with zipfile.ZipFile(epub, 'x') as book:
            book.writestr('mimetype', 'application/epub+zip')
            book.writestr('META-INF/container.xml', '<container><rootfiles><rootfile full-path="book.opf"/></rootfiles></container>')
            book.writestr('book.opf', '<package><metadata><title>海岛</title></metadata><manifest>'
                         '<item id="c" href="c.xhtml" media-type="application/xhtml+xml"/></manifest>'
                         '<spine><itemref idref="c"/></spine></package>')
            book.writestr('c.xhtml', '<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>海岛</h1>'
                          '<p>邮船绕过一座小岛。</p></body></html>')
        pdf = self.root / '信笺.pdf'
        with closing(pdfium.PdfDocument.new()) as document:
            document.new_page(200, 320).close()
            document.save(pdf)
        for file in (epub, pdf):
            item = {'path': str(file), 'sha256': sha256(file.read_bytes()).hexdigest()}
            result = self.send('/books/import', items=[item])['items'][0]
            self.assertEqual(result['status'], 'imported', result)
            key = result['book']['id']
            self.send(f'/books/{key}/open')
            if file == pdf:
                self.assertEqual(self.client.get(f'/api/books/{key}/file').content, pdf.read_bytes())
            else:
                self.assertIn('邮船绕过一座小岛', str(self.get(f'/books/{key}/chapters/0')))
            self.assertNotEqual(self.send('/books/import', items=[item])['items'][0]['status'], 'imported')
        self.assertEqual(2, len(self.get('/books')['items']))

    def manuscript(self):
        project = self.send(PROJECTS, request_id=str(uuid4()), title='空页')
        uri = PROJECTS + '/' + project['id']
        updated = self.send(uri + '/chapters', expected_revision=project['revision'],
                            request_id=str(uuid4()), title='开篇', body='')
        chapter = updated['chapters'][0]
        dest = uri + '/chapters/' + chapter['id']
        for number, body in enumerate(('第一版', '第二版', '第一版')):
            self.send(dest, title='开篇', body=body, expected_revision=number)
        self.assertEqual(['第二版', '第一版', ''], [e['body'] for e in self.get(dest + '/revisions')])
        self.send(uri + '/drafts/profile', base_revision=updated['revision'], content={'title': '未定稿'})
        self.send(uri + '/drafts/' + chapter['id'], base_revision=3, content={'body': '未发表的草稿'})
        rejected = self.client.post('/api' + dest, json={'generation': self.generation, 'body': '错版',
                                                         'title': '开篇', 'expected_revision': 1})
        self.assertEqual(409, rejected.status_code)
        for fmt in ('txt', 'md'):
            content = self.get(uri + '/export?format=' + fmt)['content']
            self.assertIn('第一版', content)
            self.assertNotIn('未发表', content)
        return uri, dest

    def test_restore_and_old_generation(self):
        uri, dest = self.manuscript()
        backup = self.client.post('/api/backups', json={}).json()
        self.send(dest, title='开篇', body='备份之后', expected_revision=3)
        preview = self.client.post('/api/restore/preview', json={'path': backup['path']}).json()
        self.send('/restore/commit', path=backup['path'], fingerprint=preview['fingerprint'])
        self.assertNotEqual(self.generation, self.app.state.store.generation())
        self.assertEqual(self.get(uri)['chapters'][0]['body'], '第一版')
        stale = self.client.post('/api' + dest, json={'generation': self.generation, 'body': '覆盖',
                                                     'title': '开篇', 'expected_revision': 3})
        self.assertFalse(stale.is_success)

    def test_offline_split_round_trip(self):
        uri, dest = self.manuscript()
        data = self.root / 'example'
        data.mkdir()
        populate(self.client, data)
        original = self.get('/books')['items']
        self.assertCountEqual(STORIES, [item['title'] for item in original])
        self.assertEqual({'want', 'reading'}, {item['status'] for item in original})

        def reading_state(items):
            return {item['id']: (item['title'], item['sha256'], item['status'], item['state']) for item in items}

        book = original[0]
        notes = '/workbench/books/' + book['id'] + '/notes'
        self.send(notes, request_id=str(uuid4()), version=book['sha256'], title='阅读手记', body='灯光的位置')
        store = self.app.state.store
        with store.read() as db:
            selected = {row[0]: 'ink' for row in db.execute('SELECT id FROM books')}
            records, files = select_rows(db, selected, 'InkDesk')
        archive = self.root / 'entertainment.deskpack'
        package(store.directory, 'InkDesk', records, files, archive)
        other = create_app(self.root / 'next')
        with TestClient(other) as target:
            req = dict(generation=other.state.store.generation(), path=str(archive))
            preview = target.post('/api/migration/preview', json=req)
            self.assertEqual(200, preview.status_code, preview.text[:300])
            self.assertFalse(target.get('/api/books').json()['items'])
            req['fingerprint'] = preview.json()['fingerprint']
            for repeated in (False, True):
                result = target.post('/api/migration/commit', json=req)
                self.assertEqual(result.status_code, 200, result.text[:300])
                self.assertEqual(result.json()['existing'], repeated)
                restored = target.get('/api/books').json()['items']
                self.assertEqual(len(original), len(restored))
                self.assertEqual(reading_state(original), reading_state(restored))
            self.assertEqual(1, len(target.get('/api/comics').json()['items']))
            self.assertEqual('阅读手记', target.get('/api' + notes).json()[0]['title'])
            self.assertEqual(self.get(dest + '/revisions'), target.get('/api' + dest + '/revisions').json())
            draft = target.get('/api' + uri + '/drafts/profile').json()
            self.assertTrue(draft['conflicts'])
            self.assertEqual(draft['content']['title'], '未定稿')
            self.assertEqual(target.get('/api' + uri).json()['chapters'][0]['body'], '第一版')
            with other.state.store.read() as db:
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
                self.assertFalse(db.execute('PRAGMA foreign_key_check').fetchone())

    def test_wrong_product_and_invalid_attachment(self):
        req = {'generation': self.generation}
        for number, (product, rows) in enumerate((('LearnDesk', {}), ('InkDesk', {'unrelated': []}),
                                                ('InkDesk', {'book_marks': [{'book_id': 'unknown'}]}))):
            archive = self.root / f'selection-{number}.deskpack'
            package(self.root, product, {'tables': rows}, {}, archive)
            result = self.client.post('/api/migration/preview', json=dict(req, path=str(archive)))
            self.assertEqual(result.status_code, 400)
        self.assertFalse(self.get('/books')['items'])
