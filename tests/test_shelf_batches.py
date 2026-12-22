"""仅对合成目录验证本地图书分批处理、失败和短时撤销。"""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from inkdesk.app import create_app
from inkdesk.store import now


class ShelfBatches(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('离线测试')))
        app = create_app(root / 'store')
        self.client = self.enterContext(TestClient(app))
        self.store = app.state.store
        self.generation = self.store.generation()
        self.ids = [f'local-{i}' for i in range(2002)]
        stamp = now()
        with self.store.transaction() as db:
            db.execute("INSERT INTO documents VALUES('doc','合成','fixture.txt',0,'test')")
            db.executemany("""INSERT INTO books VALUES(?,'doc',?,'',NULL,'txt',?,'want','utf-8','{}',?,?)""",
                           [(key, key, key, stamp, stamp) for key in self.ids])

    def organize(self, ids, **overrides):
        data = {'generation': self.generation, 'book_ids': ids, 'action': 'status', 'status': 'reading', **overrides}
        return self.client.post('/api/books/organize', json=data)

    def undo(self, reply):
        return self.client.post('/api/books/organize/undo',
                                json={'generation': self.generation, 'token': reply.json()['undo_token']})

    def in_progress(self):
        with self.store.read() as db:
            return {row[0] for row in db.execute("SELECT id FROM books WHERE status='reading'")}

    def test_count_and_undo_limits(self):
        self.assertEqual(422, self.organize(self.ids[:2001]).status_code)
        self.assertFalse(self.in_progress())
        for size in (1999, 2000):
            with self.subTest(size=size):
                reply = self.organize(self.ids[:size])
                self.assertEqual(200, reply.status_code)
                self.assertEqual(size, reply.json()['changed'])
                self.assertEqual(set(self.ids[:size]), self.in_progress())
                self.assertEqual(200, self.undo(reply).status_code)
                self.assertFalse(self.in_progress())
                self.assertEqual(400, self.undo(reply).status_code)

    def test_failed_second_batch_and_retry_leave_first_intact(self):
        first = self.organize(self.ids[:2000])
        self.assertEqual(200, first.status_code)
        self.assertEqual(400, self.organize([self.ids[2000], 'web-not-local']).status_code)
        self.assertEqual(set(self.ids[:2000]), self.in_progress())
        second = self.organize([self.ids[2000]])
        self.assertEqual(1, second.json()['changed'])
        self.assertEqual(set(self.ids[:2001]), self.in_progress())
        self.assertEqual(400, self.undo(first).status_code)
        self.assertEqual(200, self.undo(second).status_code)
        self.assertEqual(set(self.ids[:2000]), self.in_progress())

    def test_changed_status_or_expired_receipt_cannot_overwrite(self):
        first = self.organize(self.ids[:2])
        with self.store.transaction() as db:
            db.execute("UPDATE books SET status='read' WHERE id=?", (self.ids[1],))
        self.assertEqual(400, self.undo(first).status_code)
        self.assertEqual({self.ids[0]}, self.in_progress())
        second = self.organize(self.ids[2:3])
        with patch('inkdesk.books_shelf.time') as clock:
            clock.monotonic.return_value = float('inf')
            self.assertEqual(400, self.undo(second).status_code)
        self.assertEqual({self.ids[0], self.ids[2]}, self.in_progress())
