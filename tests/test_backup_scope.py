"""用独立临时库核对预览隐私、原件引用、归档范围和旧包兼容性。"""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import time
import unittest
from unittest.mock import patch
import zipfile

from inkdesk.store import dumps, now, uid
import test_online
import test_recovery


class BackupScopeTests(unittest.TestCase):
    def setUp(self):
        self.api = api = test_recovery.RecoveryTests()
        self.addCleanup(api.doCleanups)
        api.setUp()
        self.store, self.backups = api.store, api.app.state.backups

    def wait_for(self, path):
        for _ in range(250):
            row = self.api.get(path)
            if row['status'] not in ('running', 'queued'):
                self.assertEqual(row['status'], 'done', row.get('error'))
                return row['items']
            time.sleep(.02)
        self.fail('本机预览任务未完成')

    def test_preview_contents_and_old_rows_do_not_travel_with_backups(self):
        api = self.api
        book = api.book()
        source = api.root / 'preview-only-file.txt'
        source.write_text('NEVER_IMPORT_THIS_PREVIEW', encoding='utf-8')
        scan = '/books/scan/' + api.send('/books/scan/start', paths=[str(source)])['id']
        self.assertIn('NEVER_IMPORT_THIS_PREVIEW', self.wait_for(scan)[0]['preview'])
        search = book + '/search/' + api.send(book + '/search/start', query='第2章')['id']
        self.assertIn('第2章', self.wait_for(search)[0]['quote'])
        needle = 'NEVER_KEEP_THIS_QUERY'
        no_hits = book + '/search/' + api.send(book + '/search/start', query=needle)['id']
        self.assertEqual(self.wait_for(no_hits), [])
        with self.store.transaction() as db:
            db.execute('INSERT INTO jobs VALUES(?,?,?,?,?)', (uid(), 'book_scan', 'done',
                       dumps({'paths': ['LEGACY_SCAN_PATH'], 'items': ['LEGACY_SCAN_PREVIEW'] * 1000}), now()))
            db.execute('INSERT INTO jobs VALUES(?,?,?,?,?)', (uid(), 'book_search', 'failed',
                       dumps({'query': 'LEGACY_QUERY', 'items': ['LEGACY_QUOTE']}), now()))
            db.execute('INSERT INTO jobs VALUES(?,?,?,?,?)', (uid(), 'import', 'paused', '{}', now()))
        saved = self.backups.create()
        with zipfile.ZipFile(saved['path']) as archive:
            raw = b''.join(archive.read(name) for name in archive.namelist())
            for marker in (source.name, str(source), 'NEVER_IMPORT_THIS_PREVIEW', needle, 'LEGACY_SCAN_PATH',
                           'LEGACY_SCAN_PREVIEW', 'LEGACY_QUERY', 'LEGACY_QUOTE'):
                self.assertEqual(raw.find(marker.encode()), -1, marker)
            snapshot = api.root / 'copy.sqlite3'
            snapshot.write_bytes(archive.read('inkdesk.sqlite3'))
        with closing(sqlite3.connect(snapshot)) as db:
            self.assertEqual(db.execute('SELECT kind,status FROM jobs').fetchall(), [('import', 'paused')])
        self.assertIn('第2章', self.wait_for(search)[0]['quote'])
        self.assertEqual(self.wait_for(scan)[0]['path'], str(source.resolve()))
        jobs = api.app.state.jobs
        with jobs.lock:
            jobs.previews[no_hits.split('/')[-1]].preview['finished'] -= 901
        self.assertEqual(api.client.get('/api' + no_hits).status_code, 400)
        with self.store.read() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0], 3)
        self.restore(saved['path'])
        self.assertEqual(api.client.get('/api' + scan).status_code, 400)
        self.assertEqual(api.client.get('/api' + search).status_code, 400)
        self.assertIn('这一段', api.get(book + '/chapters/0')['text'])
        with self.store.read() as db:
            self.assertEqual(db.execute('SELECT status FROM jobs WHERE kind="import"').fetchone()[0], 'paused')

    def restore(self, path):
        report = self.backups.inspect(path)
        self.api.generation = self.api.send('/restore/commit', path=str(path), fingerprint=report['fingerprint'])['generation']

    def test_legacy_archive_remains_readable_and_range_requires_preview(self):
        api = self.api
        book = api.book()
        current = self.backups.create()
        legacy = Path(current['path']).with_name('old.zip')
        snapshot = api.root / 'legacy.sqlite3'
        with zipfile.ZipFile(current['path']) as source, zipfile.ZipFile(legacy, 'w') as target:
            manifest = json.loads(source.read('manifest.json'))
            manifest.pop('comic_scope', None)
            manifest['label'] = '含离线漫画的完整备份'
            snapshot.write_bytes(source.read('inkdesk.sqlite3'))
            with closing(sqlite3.connect(snapshot)) as db:
                db.execute('INSERT INTO jobs VALUES(?,?,?,?,?)', (uid(), 'book_search', 'done',
                           dumps({'query': 'LEGACY_SEARCH_QUERY'}), now()))
                db.commit()
            blob = snapshot.read_bytes()
            manifest['files']['inkdesk.sqlite3'] = dict(size=len(blob), sha256=hashlib.sha256(blob).hexdigest())
            for name in manifest['files']:
                target.writestr(name, blob if name == 'inkdesk.sqlite3' else source.read(name))
            target.writestr('manifest.json', dumps(manifest))
        old = next(row for row in api.get('/backups') if row['path'] == str(legacy))
        self.assertIn('原件范围待核对', old['label'])
        self.restore(legacy)
        self.assertIn('这一段', api.get(book + '/chapters/0')['text'])
        with zipfile.ZipFile(self.backups.create()['path']) as refreshed:
            self.assertEqual(refreshed.read('inkdesk.sqlite3').find(b'LEGACY_SEARCH_QUERY'), -1)

    def test_changed_import_and_stale_covers_are_not_published(self):
        api = self.api
        first = api.book()
        source = api.root / '过桥.txt'
        source.write_text('初次预览', encoding='utf-8')
        entry = dict(path=str(source), sha256=hashlib.sha256(source.read_bytes()).hexdigest())
        copy = api.app.state.materials.copy_document

        def changed(db, file, **kwargs):
            source.write_text('FAILED_IMPORT_PRIVATE', encoding='utf-8')
            return copy(db, file, **kwargs)
        with patch.object(api.app.state.materials, 'copy_document', changed):
            result = api.send('/books/import', items=[entry])['items'][0]
        self.assertEqual(result['status'], 'error')
        self.assertIn('变化', result['error'])
        self.assertEqual(len(list((self.store.directory / 'assets').glob('*/source.txt'))), 1)
        # 模拟旧版中途退出后留下、从未登记过的文件。只跳过打包，不移动或删除。
        orphan = self.store.directory / 'assets' / uid() / 'source.txt'
        orphan.parent.mkdir()
        orphan.write_bytes(source.read_bytes())
        source.write_text('第二本书的正文', encoding='utf-8')
        entry['sha256'] = hashlib.sha256(source.read_bytes()).hexdigest()
        second = '/books/' + api.send('/books/import', items=[entry])['items'][0]['book']['id']
        cover = api.root / '海岸.png'
        shared, replaced = [test_online.OnlineTests.png(color) for color in ('red', 'blue')]
        cover.write_bytes(shared)
        for book in (first, second):
            api.send(book + '/cover', path=str(cover))
        cover.write_bytes(replaced)
        api.send(first + '/cover', path=str(cover))
        api.send(first + '/cover/reset')
        api.send('/books/remove', book_ids=[second.split('/')[-1]])
        saved = self.backups.create()
        self.assertTrue(orphan.is_file())
        self.assertIn(orphan.relative_to(self.store.directory).as_posix(), saved['skipped_assets'])
        with zipfile.ZipFile(saved['path']) as archive:
            self.assertNotIn(orphan.relative_to(self.store.directory).as_posix(), archive.namelist())
            images = [archive.read(p) for p in archive.namelist() if p.startswith('assets/covers/')]
            self.assertEqual(images, [shared])
        self.restore(saved['path'])
        api.send('/books/restore', book_ids=[second.split('/')[-1]])
        self.assertEqual(api.client.get('/api' + second + '/cover').content, shared)
        self.assertIn('第二本书', api.get(second + '/chapters/0')['text'])

    def test_managed_cover_undo_survives_real_snapshot_restore(self):
        api = self.api
        book = api.book()
        path = api.root / '备份封面.png'
        first, second = [test_online.OnlineTests.png(color) for color in ('green', 'blue')]
        path.write_bytes(first)
        api.send(book + '/cover', path=str(path))
        path.write_bytes(second)
        latest = api.send(book + '/cover', path=str(path))
        saved = self.backups.create()
        api.send(book + '/cover/reset')
        self.restore(saved['path'])
        self.assertEqual(api.client.get('/api' + book + '/cover').content, second)
        api.send(book + '/cover/restore', expected_cover_sha256=latest['cover_sha256'])
        self.assertEqual(api.client.get('/api' + book + '/cover').content, first)

    def test_cover_backup_detects_corrupt_undo_and_replacement_recovers(self):
        api = self.api
        book = api.book()
        path = api.root / '换封.png'
        path.write_bytes(test_online.OnlineTests.png('teal'))
        original = api.send(book + '/cover', path=str(path))
        path.write_bytes(test_online.OnlineTests.png('blue'))
        second = api.send(book + '/cover', path=str(path))
        folder = self.store.directory / 'assets' / 'covers'
        (folder / (original['cover_sha256'] + '.png')).write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError, '上一次封面'):
            self.backups.create()
        (folder / (second['cover_sha256'] + '.png')).write_bytes(b'bad')
        path.write_bytes(test_online.OnlineTests.png('red'))
        api.send(book + '/cover', path=str(path))
        self.restore(self.backups.create()['path'])
        self.assertEqual(api.client.get('/api' + book + '/cover').content, path.read_bytes())

    def test_labels_match_actual_linked_and_embedded_counts(self):
        api = self.api
        empty = api.send('/comics/export', linked=False)
        self.assertEqual(empty['comic_linked_chapters'], 0)
        self.assertNotIn('需另存', empty['label'])
        folder = api.root / '风景集'
        folder.mkdir()
        (folder / '1.png').write_bytes(test_online.OnlineTests.png('green'))
        scan = api.send('/comics/import/preview', paths=[str(folder)])
        api.send('/comics/import/confirm', token=scan['token'], mode='link', items=scan['items'])
        reference = api.send('/comics/export', linked=False)
        embedded = api.send('/comics/export', linked=True)
        labels = {row['path']: row['label'] for row in api.get('/backups')}
        for entry, linked, expected in ((reference, 1, '需另存 1 话'), (embedded, 0, '已包含 1 话')):
            self.assertEqual(labels[entry['path']], entry['label'])
            self.assertIn(expected, entry['label'])
            preview = self.backups.inspect(entry['path'])
            for item in (preview, entry):
                self.assertEqual((item['comic_linked_chapters'], item['comic_copied_chapters']), (linked, 1 - linked))
        folder.rename(api.root / '已移动')
        self.assertEqual(api.post('/comics/export', linked=True).status_code, 400)
        self.assertEqual(len(api.get('/backups')), 3)

    def test_transfer_rejects_damaged_or_oversized_backup_then_reads_new_store(self):
        api = self.api
        book = api.book()
        api.send(book + '/state', base_revision=0, chapter=3, offset=1,
                 duration_seconds=3, session_id=uid(), request_id=uid())
        category = api.send('/books/categories', name='散文')
        api.send(book + '/update', title='渡口', author='林海', category_id=category['id'], status='reading')
        cover = api.root / '山色.png'
        cover.write_bytes(test_online.OnlineTests.png('teal'))
        api.send(book + '/cover', path=str(cover))
        prefs = {'inkdesk.shelf.markers': {book.split('/')[-1]: ['pin', 'later']}}
        api.send('/preferences', items=prefs)
        projects = '/workbench/writing/projects'
        work = api.send(projects, title='旅途', request_id=uid())
        project = projects + '/' + work['id']
        api.send(project + '/chapters', request_id=uid(), expected_revision=work['revision'],
                 title='回声', body='远处的汽笛声。')
        folder = api.root / '沿途'
        folder.mkdir()
        (folder / '1.png').write_bytes(test_online.OnlineTests.png('green'))
        scan = api.send('/comics/import/preview', paths=[str(folder)])
        api.send('/comics/import/confirm', token=scan['token'], mode='link', items=scan['items'])
        saved = api.send('/comics/export', linked=True)
        # 新目录只接收备份。原引用和原始封面不再可用。
        folder.rename(api.root / '原位置已变更')
        cover.rename(api.root / '已移动的封面.png')
        other = test_recovery.RecoveryTests()
        self.addCleanup(other.doCleanups)
        other.setUp()
        generation = other.generation
        path = other.root / '迁入.zip'
        path.write_bytes(Path(saved['path']).read_bytes()[:128])
        def preview():
            return other.client.post('/api/restore/preview', json={'path': str(path)})

        self.assertEqual(preview().status_code, 400)
        path.write_bytes(Path(saved['path']).read_bytes())
        with patch('inkdesk.backup.shutil.disk_usage') as usage:
            usage.return_value.free = 8
            refused = preview()
            self.assertEqual(refused.status_code, 400)
            self.assertIn('空间不足', refused.text)
        self.assertEqual(other.get('/bootstrap')['generation'], generation)
        self.assertFalse(other.get('/books')['items'])
        report = preview().json()
        self.assertEqual(report['comic_copied_chapters'], 1)
        self.assertEqual(other.get('/bootstrap')['generation'], generation)
        result = other.send('/restore/commit', path=str(path), fingerprint=report['fingerprint'])
        self.assertNotEqual(result['generation'], generation)
        self.assertEqual(other.get('/bootstrap')['generation'], result['generation'])
        self.assertEqual(other.get(book)['state']['chapter'], 3)
        self.assertEqual(other.get(book)['category'], '散文')
        self.assertIn('第4章', other.get(book + '/chapters/3')['text'])
        self.assertEqual(other.client.get('/api' + book + '/cover').content,
                         (api.root / '已移动的封面.png').read_bytes())
        self.assertEqual(other.get(project)['chapters'][0]['body'], '远处的汽笛声。')
        self.assertEqual(other.get('/preferences')['items']['inkdesk.shelf.markers'],
                         prefs['inkdesk.shelf.markers'])
        comics = other.get('/comics')['items']
        self.assertEqual(len(comics), 1)
        chapter = other.get('/comics/detail/' + comics[0]['id'])['chapters'][0]['id']
        image = other.client.get('/api/comics/chapters/' + chapter + '/pages/0')
        self.assertEqual(image.content, (api.root / '原位置已变更/1.png').read_bytes())
        self.assertEqual(api.get('/bootstrap')['generation'], api.generation)

    def test_old_middle_and_latest_receipts_replay_after_restore(self):
        api = self.api
        path = api.book()
        writes = [dict(base_revision=i, chapter=i % 3, offset=0, duration_seconds=3, request_id=uid())
                  for i in range(11)]
        replies = [api.send(path + '/state', **request) for request in writes]
        api.send(path + '/bookmarks', chapter=2, offset=1)
        snapshot = api.get(path)
        self.restore(self.backups.create()['path'])
        for i in (0, 5, 10):
            self.assertEqual(api.send(path + '/state', **writes[i]), replies[i])
        current = api.get(path)
        for name in ('state', 'bookmarks', 'duration_seconds'):
            self.assertEqual(snapshot[name], current[name])
        with self.store.read() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM book_state_receipts').fetchone()[0], 11)
