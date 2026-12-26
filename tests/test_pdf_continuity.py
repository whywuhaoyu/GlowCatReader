"""PDF 页内坐标、摘录锚点和旧版回执的持久化边界。"""
from contextlib import closing
import hashlib
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image
from inkdesk.app import create_app
from inkdesk.store import dumps

class PdfContinuityTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = create_app(root / 'store')
        self.client = self.enterContext(closing(TestClient(app)))
        self.store = app.state.store
        pdf = root / '长页.pdf'
        with Image.new('RGB', (180, 540), 'white') as image:
            image.save(pdf)
        text = root / '文字.txt'
        text.write_text('第1章 窗口\n\n两个相同的句子。', encoding='utf-8')
        items = [dict(path=str(file), sha256=hashlib.sha256(file.read_bytes()).hexdigest())
                 for file in (pdf, text)]
        result = self.send('/books/import', items=items).json()['items']
        self.pdf, self.text = ['/books/' + row['book']['id'] for row in result]
        self.anchor = {'occurrence': 1, 'before': 'Second', 'after': 'end'}
        self.annotation = dict(quote='The sentence', body='笔记', chapter=0, offset=123, request_id=str(uuid4()))

    def send(self, route, **fields):
        return self.client.post('/api' + route, json=dict(generation=self.store.generation(), **fields))

    def detail(self):
        return self.client.get('/api' + self.pdf).json()

    def test_coordinate_receipt_conflict_and_round_trip(self):
        path = self.pdf + '/state'
        payload = dict(base_revision=0, request_id=str(uuid4()), scroll=1610, pdf_y=.42, zoom=1.1, duration_seconds=7)
        first = self.send(path, **payload)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()['pdf_y'], .42)
        self.assertEqual(self.send(path, **payload).json(), first.json())
        self.assertEqual(self.detail()['duration_seconds'], 7)
        self.assertEqual(self.send(path, **{**payload, 'pdf_y': .3}).status_code, 400)
        conflict = self.send(path, base_revision=0, scroll=0, pdf_y=0)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()['detail']['current']['pdf_y'], .42)
        self.assertEqual(self.send(path, base_revision=1, scroll=0, pdf_y=0).json()['pdf_y'], 0)
        self.assertNotIn('pdf_y', self.send(path, base_revision=2, scroll=64).json())
        for invalid in [-.01, 1.001, 'NaN']:
            self.assertEqual(self.send(path, base_revision=3, pdf_y=invalid).status_code, 422)
        self.assertEqual(self.send(self.text + '/state', base_revision=0, pdf_y=.5).status_code, 400)

    def test_horizontal_center_is_pdf_only_and_protected_by_the_receipt(self):
        path = self.pdf + '/state'
        body = dict(base_revision=0, request_id=str(uuid4()), zoom=2, scroll=180, pdf_x=.75, pdf_y=.23)
        saved = self.send(path, **body)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(self.detail()['state']['pdf_x'], .75)
        self.assertEqual(self.send(path, **body).json(), saved.json())
        self.assertEqual(self.send(path, **{**body, 'pdf_x': .25}).status_code, 400)
        self.assertNotIn('pdf_x', self.send(path, base_revision=1, pdf_y=.23).json())
        for invalid in (-.01, 1.001, 'NaN', '0.5', True):
            self.assertEqual(self.send(path, base_revision=2, pdf_x=invalid).status_code, 422)
        self.assertEqual(self.send(self.text + '/state', base_revision=0, pdf_x=.5).status_code, 400)

    def test_old_vertical_only_receipt_does_not_apply_twice(self):
        from inkdesk.books_models import LocalState
        body = dict(base_revision=0, request_id=str(uuid4()),
                    scroll=180.0, pdf_y=.23, zoom=1.3)
        old = LocalState(generation=self.store.generation(), **body).model_dump(
            exclude={'generation', 'request_id', 'active_seconds', 'pdf_x'})
        receipt = dict(page=1, scroll=180, pdf_y=.23, zoom=1.3, updated_at='2026-01-01', revision=1)
        with self.store.transaction() as db:
            db.execute('INSERT INTO book_state_receipts VALUES(?,?,?,?,?)',
                       (self.pdf.split('/')[-1], body['request_id'], hashlib.sha256(dumps(old).encode()).hexdigest(),
                        dumps(receipt), '2026-01-01'))
        self.assertEqual(self.send(self.pdf + '/state', **body).json(), receipt)

    def test_first_batch_hash_without_coordinate_is_still_accepted(self):
        old = dict(chapter=0, offset=0, chapter_length=0, session_id=None, page=1,
                   zoom=1.0, scroll=123.0, duration_seconds=6, base_revision=0)
        digest = hashlib.sha256(dumps(old).encode('utf-8')).hexdigest()
        receipt = dict(chapter=0, offset=0, page=1, zoom=1, scroll=123, updated_at='2026-01-01', revision=1)
        key = str(uuid4())
        with self.store.transaction() as db:
            db.execute('INSERT INTO book_state_receipts VALUES(?,?,?,?,?)',
                       (self.pdf.split('/')[-1], key, digest, dumps(receipt), receipt['updated_at']))
        response = self.send(self.pdf + '/state', request_id=key, **old)
        self.assertEqual(response.json(), receipt)
        self.assertEqual(self.detail()['duration_seconds'], 0)

    def test_anchor_edit_is_independent_and_survives_restore(self):
        url = self.pdf + '/annotations'
        posted = self.send(url, pdf_anchor=self.anchor, **self.annotation)
        self.assertEqual(posted.status_code, 200)
        self.assertEqual(posted.json()['pdf_anchor'], self.anchor)
        self.assertEqual(self.send(url, pdf_anchor=self.anchor, **self.annotation).json(), posted.json())
        edit = url + '/' + posted.json()['id'] + '/edit'
        self.assertEqual(self.send(edit, body='后续笔记').json()['pdf_anchor'], self.anchor)
        other = dict(self.anchor, occurrence=0)
        updated = self.send(edit, offset=0, pdf_anchor=other).json()
        self.assertEqual((updated['offset'], updated['body'], updated['quote']), (0, '后续笔记', 'The sentence'))
        self.assertEqual(self.send(url, pdf_anchor=self.anchor, **self.annotation).status_code, 400)
        self.send(self.pdf + '/state', base_revision=0, scroll=180, pdf_x=.75, pdf_y=.4, zoom=2)
        archive = self.client.post('/api/backups', json={}).json()
        response = self.send('/restore/commit', path=archive['path'], fingerprint=archive['sha256'])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.detail()['annotations'][0], updated)
        self.assertEqual(self.detail()['state']['pdf_y'], .4)
        self.assertEqual(self.detail()['state']['pdf_x'], .75)

    def test_old_marks_are_unchanged_and_other_formats_reject_anchors(self):
        legacy = self.send(self.pdf + '/annotations', **self.annotation).json()
        self.assertNotIn('pdf_anchor', legacy)
        edit = self.pdf + '/annotations/' + legacy['id'] + '/edit'
        self.assertEqual(self.send(edit, pdf_anchor=self.anchor).status_code, 422)
        self.assertEqual(self.send(edit, offset=3, pdf_anchor=dict(self.anchor, after='x'*81)).status_code, 422)
        self.assertEqual(self.send(edit, offset=3, pdf_anchor=dict(self.anchor, occurrence=-1)).status_code, 422)
        self.assertEqual(self.detail()['annotations'][0], legacy)
        self.assertEqual(self.send(self.text + '/annotations', pdf_anchor=self.anchor, **self.annotation).status_code, 400)
