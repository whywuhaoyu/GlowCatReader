"""跨书检索只使用当前代次、当前范围的本机文档。"""
import hashlib
import threading
import unittest
from unittest.mock import patch

import test_recovery


class LibraryIndexTests(unittest.TestCase):
    def setUp(self):
        self.api = test_recovery.RecoveryTests()
        self.addCleanup(self.api.doCleanups)
        self.api.setUp()
        self.index = self.api.app.state.books.index
        self.addCleanup(self.index.close)
        self.book = self.api.book()
        self.key = self.book.rsplit('/', 1)[1]

    def status(self, action='status'):
        return self.api.send('/books/index/control', action=action)

    def build(self, *ids, **kwargs):
        self.api.send('/books/index/build', book_ids=list(ids), **kwargs)
        self.index.thread.join(12)
        self.assertFalse(self.index.thread.is_alive())
        return self.status()

    def search(self, query, *ids):
        return self.api.send('/books/index/query', book_ids=list(ids) or [self.key], query=query)

    def test_incremental_scope_quoted_search_utf16_and_generation(self):
        file = self.api.root / '河岸.txt'
        file.write_text('第1章 海风\n' + '🌊' + '风' * 39998 + '岸边灯塔 "北" 然后回来。', encoding='utf-8')
        second = self.api.send('/books/import', items=[{'path': str(file),
                               'sha256': hashlib.sha256(file.read_bytes()).hexdigest()}])['items'][0]['book']['id']
        before = self.api.get(self.book)
        self.assertEqual(self.search('正文')['items'], [])
        stats = self.build(self.key, second, self.key)
        self.assertEqual(stats['done'], 2, stats)
        self.assertEqual(stats['failed'], 0)
        self.assertEqual(len(self.search('正文')['items']), 8)
        self.assertEqual(len(self.search('这一段是第3章')['items']), 1)
        self.assertEqual(self.search('岸边灯塔')['items'], [])
        found = self.search('岸边灯塔', second)['items']
        self.assertEqual(len(found), 1)
        raw = self.api.get('/books/' + second + '/chapters/0')['text']
        self.assertEqual(found[0]['offset'], len(raw[:raw.index('岸边灯塔')].encode('utf-16-le')) // 2)
        self.assertEqual(len(self.search('"北"', second)['items']), 1)
        self.assertEqual(self.build(second, self.key)['unchanged'], 2)
        self.assertEqual(self.build(second, rebuild=True)['unchanged'], 0)
        self.assertEqual(self.api.get(self.book), before)
        self.assertFalse(self.api.post('/books/index/query', generation='old', book_ids=[self.key], query='正文').is_success)
        self.status('clear')
        self.assertFalse(self.search('正文')['items'])

    def test_pause_resume_cancel_and_rebuild_keep_completed_entries(self):
        self.build(self.key)
        started, release = threading.Event(), threading.Event()
        sections = self.index._sections

        def hold(*args):
            started.set()
            release.wait(5)
            yield from sections(*args)

        with patch.object(self.index, '_sections', hold):
            self.api.send('/books/index/build', book_ids=[self.key], rebuild=True)
            self.assertTrue(started.wait(2))
            self.assertTrue(self.status('pause')['paused'])
            self.assertFalse(self.status('resume')['paused'])
            self.assertTrue(self.status('pause')['paused'])
            self.status('cancel')
            release.set()
            self.index.thread.join(5)
        self.assertFalse(self.status()['running'])
        self.assertEqual(len(self.search('这一段')['items']), 8)
        self.assertEqual(self.build(self.key, rebuild=True)['done'], 1)

    def test_stale_hits_do_not_hide_other_books(self):
        file = self.api.root / '潮声.txt'
        file.write_text('第1章 海岸\n' + '正文' * 250, encoding='utf-8')
        other = self.api.send('/books/import', items=[{'path': str(file),
                              'sha256': hashlib.sha256(file.read_bytes()).hexdigest()}])['items'][0]['book']['id']
        self.build(other, self.key)
        self.assertTrue(self.search('正文', other, self.key)['more'])
        self.api.app.state.books.file(other).write_text('更换', encoding='utf-8')
        result = self.search('正文', other, self.key)
        self.assertEqual(result['stale'], 1)
        self.assertFalse(result['more'])
        self.assertEqual([m['book_id'] for m in result['items']], [self.key] * 8)

    def test_filter_kind_before_pagination(self):
        old = self.api.send(self.book + '/bookmarks', chapter=0, offset=1, title='灯塔')
        with self.api.store.transaction() as db:
            db.executemany("INSERT INTO book_marks VALUES(?,?,'annotation',?,?)", [
                (f'sample-{i}', self.key, '{"chapter":0,"offset":0,"quote":"灯塔","body":""}', '2099-01-01')
                for i in range(125)])
        all_rows = self.api.send('/books/notebook', query='灯塔', book_ids=[self.key], size=120)
        self.assertTrue(all_rows['more'])
        filtered = self.api.send('/books/notebook', book_ids=[self.key], query='灯塔', kind='bookmark', size=120)
        self.assertEqual([n['id'] for n in filtered['items']], [old['id']])
        self.assertFalse(filtered['more'])

    def test_marks_and_missing_source_do_not_change_original_state(self):
        marker = self.api.send(self.book + '/bookmarks', chapter=0, offset=1, title='山岚')
        self.api.send(self.book + '/annotations', chapter=0, offset=0, body='石岸', quote='这一段')
        self.assertEqual(self.api.send('/books/notebook', book_ids=[])['items'], [])
        scope = {'book_ids': [self.key]}
        self.assertTrue(self.api.send('/books/notebook', size=1, **scope)['more'])
        rows = self.api.send('/books/notebook', query='山岚', **scope)['items']
        self.assertEqual([r['id'] for r in rows], [marker['id']])
        self.assertEqual(self.api.send('/books/notebook', query='石岸', **scope)['items'][0]['chapter'], 0)
        self.build(self.key)
        path = self.api.app.state.books.file(self.key)
        path.write_text('此处已修改', encoding='utf-8')
        result = self.search('正文')
        self.assertEqual(result['stale'], 1)
        self.assertFalse(result['items'])
