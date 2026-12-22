"""漫画真实图片目录、补页、进度回执和分类整理，全部在合成库运行。"""
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image
from inkdesk.app import create_app


class ComicContinuityTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = create_app(root / 'data')
        self.store = app.state.store
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.generation = self.store.generation()
        self.root = root / '渡口'
        self.folder = self.root / '第1话'
        self.folder.mkdir(parents=True)
        self.add_page('001', 'red')
        self.add_page('002', 'green')

    def add_page(self, name, color):
        Image.new('RGB', (24, 32), color).save(self.folder / (name + '.png'))

    def post(self, url, **body):
        return self.client.post('/api/comics/' + url, json={'generation': self.generation, **body})

    def send(self, url, **body):
        response = self.post(url, **body)
        self.assertTrue(response.is_success, response.text[:150])
        return response.json()

    def confirm(self, preview, mode='link'):
        return self.send('import/confirm', token=preview['token'], mode=mode, items=preview['items'])

    def load(self, mode='link'):
        info = self.send('import/preview', paths=[str(self.root)])
        self.key = self.confirm(info, mode)['ids'][0]
        return self.detail()['chapters'][0]['id']

    def detail(self):
        return self.client.get('/api/comics/detail/' + self.key).json()

    def test_same_progress_receipt_does_not_duplicate_time_or_rewind(self):
        first = self.load()
        self.folder = self.root / '第2话'
        self.folder.mkdir()
        self.add_page('001', 'blue')
        self.confirm(self.send('import/rescan', id=self.key))
        second = self.detail()['chapters'][1]['id']
        old = dict(id=self.key, chapter_id=first, page=1, offset=.3, finished=True,
                   request_id=str(uuid4()), seconds=15, settings={'fit': 'width'})
        self.assertEqual(self.send('progress', **old), self.send('progress', **old))
        self.assertEqual(self.detail()['seconds'], 15)
        self.send('progress', **dict(old, request_id=str(uuid4()), finished=False))
        self.assertEqual(self.detail()['seconds'], 30)
        self.send('progress', id=self.key, chapter_id=second, page=0, seconds=3,
                  request_id=str(uuid4()), settings={'fit': 'height'})
        self.send('progress', **old)
        state = self.detail()
        self.assertEqual(state['seconds'], 33)
        self.assertEqual(state['settings']['fit'], 'height')
        self.assertEqual(state['progress']['chapter_id'], second)
        self.assertEqual([r['is_read'] for r in state['chapters']], [1, 0])
        self.assertEqual(self.post('progress', **dict(old, page=0)).status_code, 400)
        self.assertEqual(self.post('progress', **dict(old, request_id='')).status_code, 400)
        self.assertEqual(state, self.detail())

    def test_reread_requires_a_new_completion(self):
        chapter = self.load()

        def read(page=0, finished=False):
            self.send('progress', id=self.key, chapter_id=chapter, page=page, seconds=1,
                      request_id=str(uuid4()), finished=finished)
            return self.detail()['status']

        self.assertEqual(read(), 'reading')
        self.send('edit', ids=[self.key], status='done')
        self.assertEqual(read(), 'done')
        self.send('edit', ids=[self.key], status='reading')
        self.assertEqual(read(), 'reading')
        self.assertEqual(self.detail()['chapters'][0]['is_read'], 1)
        self.assertEqual(read(1, True), 'done')
        self.send('chapters/mark', id=self.key, chapters=[chapter], read=False)
        self.assertEqual(read(1), 'reading')

    def check_append(self, mode):
        chapter = self.load(mode)
        self.send('bookmarks', id=self.key, chapter_id=chapter, page=1, note='灯下')
        self.send('progress', id=self.key, chapter_id=chapter, page=1, finished=True,
                  request_id=str(uuid4()), seconds=2)
        self.send('edit', ids=[self.key], cover_chapter=chapter, cover_page=1)
        before = self.detail()
        page = '/api/comics/chapters/' + chapter + '/pages/1'
        original = self.client.get(page).content
        self.add_page('003', 'blue')
        scan = self.send('import/rescan', id=self.key)
        item = scan['items'][0]
        info = item['chapters'][0]
        self.assertEqual((info['old_pages'], info['pages'], info['added_pages']), (2, 3, 1))
        self.assertEqual(self.confirm(scan)['ids'], [self.key])
        after = self.detail()
        self.assertEqual([(r['id'], r['page_count'], r['is_read']) for r in after['chapters']], [(chapter, 3, 1)])
        for field in ('progress', 'history', 'seconds', 'bookmarks', 'cover_chapter', 'cover_page'):
            self.assertEqual(before[field], after[field])
        self.assertEqual(self.client.get(page).content, original)
        self.assertEqual(self.client.get(page[:-1] + '2').content, (self.folder / '003.png').read_bytes())
        same = self.send('import/rescan', id=self.key)
        self.assertEqual(same['items'][0]['duplicate_count'], 1)
        self.assertEqual(self.confirm(same)['ids'], [])
        self.add_page('000', 'purple')
        moved = self.send('import/rescan', id=self.key)
        self.assertTrue(moved['items'][0]['chapters'][0]['conflict'])
        self.assertEqual(self.post('import/confirm', token=moved['token'], mode=mode,
                                   items=moved['items']).status_code, 400)
        self.assertEqual(after, self.detail())

    def test_append_linked_pages(self):
        self.check_append('link')

    def test_append_copied_pages(self):
        self.check_append('copy')

    def test_replacement_and_changed_preview_cannot_overwrite(self):
        self.load()
        self.add_page('003', 'blue')
        preview = self.send('import/rescan', id=self.key)
        self.add_page('001', 'yellow')
        self.assertEqual(self.post('import/confirm', token=preview['token'], mode='link',
                                   items=preview['items']).status_code, 400)
        conflict = self.send('import/rescan', id=self.key)
        self.assertTrue(conflict['items'][0]['chapters'][0]['conflict'])
        self.assertEqual(len(self.detail()['chapters']), 1)
        self.assertEqual(self.detail()['chapters'][0]['page_count'], 2)

    def test_organization_accepts_200_characters_and_protects_legacy_names(self):
        self.load()
        for field in ('category', 'group_name'):
            for length in (199, 200):
                name = '😀' * length
                self.send('edit', ids=[self.key], **{field: name})
                self.send('edit', ids=[self.key], **{field: '新'})
                self.send('undo-organization', field=field, target='新', previous={self.key: name})
                self.assertEqual(self.detail()[field], name)
            long = '溪' * 201
            self.assertEqual(self.post('edit', ids=[self.key], **{field: long}).status_code, 400)
            with self.store.transaction() as db:
                db.execute(f'UPDATE comics SET {field}=? WHERE id=?', (long, self.key))
            self.send('edit', ids=[self.key], title='旧书', **{field: long})
            move = self.post('edit', ids=[self.key], **{field: '新'})
            self.assertEqual(move.status_code, 400)
            self.assertEqual(self.detail()[field], long)

    def test_registered_folder_and_undo_use_the_same_limit(self):
        self.load()
        for field in ('category', 'group_name'):
            for length in (199, 200):
                name = '🌊' * length
                self.send('folders', kind=field, name=name)
                self.send('edit', ids=[self.key], **{field: name})
                deleted = self.send('delete-organization', field=field, name=name)
                self.send('undo-organization', field=field, target='', previous=deleted['previous'],
                          removed=deleted['removed'])
                self.assertEqual(self.detail()[field], name)
            self.assertEqual(self.post('folders', kind=field, name='🌊' * 201).status_code, 400)

    def test_organization_batch_is_atomic_for_legacy_and_newer_edits(self):
        self.load()
        other = str(uuid4())
        with self.store.transaction() as db:
            db.execute("INSERT INTO comics(id,title,category) VALUES(?,?,?)", (other, '对岸', '夜' * 201))
        keys = [self.key, other]
        self.assertEqual(self.post('edit', ids=keys, category='新').status_code, 400)
        self.assertEqual(self.detail()['category'], '')
        self.send('edit', ids=[other], title='对岸', category='灯')
        self.send('edit', ids=keys, category='新')
        self.send('edit', ids=[other], category='更新')
        self.assertEqual(self.post('undo-organization', field='category', target='新',
                                   previous={self.key: '', other: '灯'}).status_code, 400)
        self.assertEqual(self.detail()['category'], '新')
        with self.store.read() as db:
            self.assertEqual(db.execute('SELECT category FROM comics WHERE id=?', (other,)).fetchone()[0], '更新')
