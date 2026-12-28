"""书桌和笔记中心只读已许可范围。定位和预览不得修改阅读记录。"""
import unittest
import test_recovery


class ReadingDeskTests(unittest.TestCase):
    def setUp(self):
        self.api = test_recovery.RecoveryTests()
        self.addCleanup(self.api.doCleanups)
        self.api.setUp()
        self.book = self.api.book()
        self.key = self.book.split('/')[-1]

    def test_counts_and_note_search_are_read_only_and_keep_original_anchors(self):
        self.api.send(self.book + '/bookmarks', chapter=0, offset=0)
        for i in [0, 2, 4]:
            self.api.send(self.book + '/annotations', chapter=i, offset=i, quote='晨光', body='第' + str(i) + '段 Notes')
        self.assertEqual(self.api.get('/books')['items'][0]['note_count'], 3)
        before = self.api.get(self.book)
        page = self.api.send('/books/notes', book_ids=[self.key, self.key], query='notes', size=2)
        rest = self.api.send('/books/notes', book_ids=[self.key], query='晨光', size=2, start=2)
        self.assertTrue(page['more'])
        self.assertFalse(rest['more'])
        self.assertEqual(sorted((v['chapter'], v['offset']) for v in page['items'] + rest['items']),
                         [(0, 0), (2, 2), (4, 4)])
        items = self.api.send('/books/notes', book_ids=[self.key], query='第2段')['items']
        self.assertEqual(items[0]['book_id'], self.key)
        self.assertEqual(items[0]['id'], before['annotations'][1]['id'])
        self.assertEqual(self.api.get(self.book), before)

    def test_notes_do_not_escape_explicit_scope_or_return_from_trash(self):
        self.api.send(self.book + '/annotations', chapter=0, offset=0, quote='晨光')
        self.assertFalse(self.api.post('/books/notes', book_ids=[], size=1).is_success)
        self.assertFalse(self.api.post('/books/notes', book_ids=[self.key], generation='old').is_success)
        self.assertEqual(self.api.send('/books/notes', book_ids=['not-readable'])['items'], [])
        self.api.send('/books/remove', book_ids=[self.key])
        self.assertEqual(self.api.send('/books/notes', book_ids=[self.key])['items'], [])
        self.api.send('/books/restore', book_ids=[self.key])
        self.assertEqual(len(self.api.send('/books/notes', book_ids=[self.key])['items']), 1)
