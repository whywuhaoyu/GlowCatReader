"""启动阶段仅使用临时书库。候选库必须经明确选择才能成为当前库。"""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from inkdesk.app import create_app
from inkdesk.store import Store


class LibrarySelectionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.data = self.root / '新书库 #中文'
        self.pointer = self.data / 'current.json'

    def client(self):
        return self.enterContext(closing(TestClient(create_app(self.data))))

    def sample(self, title='港口'):
        source = self.root / str(uuid4())
        client = self.enterContext(closing(TestClient(create_app(source))))
        generation = client.get('/api/bootstrap').json()['generation']
        book = self.root / (title + '.txt')
        book.write_text('第1章 晴日\n\n海面上飘着一盏小灯。\n\n第2章 启程\n\n下一站，山口。', encoding='utf-8')
        result = client.post('/api/books/import', json={'generation': generation, 'items': [
            {'path': str(book), 'sha256': hashlib.sha256(book.read_bytes()).hexdigest()}]})
        self.assertEqual(result.json()['items'][0]['status'], 'imported', result.text[:250])
        book_id = result.json()['items'][0]['book']['id']
        mark = client.post('/api/books/' + book_id + '/bookmarks',
                           json=dict(generation=generation, title='灯', chapter=0, offset=3))
        self.assertEqual(mark.status_code, 200)
        work = client.post('/api/workbench/writing/projects',
                           json=dict(generation=generation, title='港湾', request_id=str(uuid4())))
        self.assertEqual(work.status_code, 200)
        directory = client.app.state.store.directory
        dest = self.data / 'stores' / directory.name
        shutil.copytree(directory, dest)
        return dest, generation, book_id

    def locked(self):
        client = self.client()
        boot = client.get('/api/bootstrap').json()
        self.assertFalse(self.pointer.exists())
        self.assertEqual(boot['data_root'], str(self.data.resolve()))
        self.assertIsNone(boot['generation'])
        self.assertEqual(client.get('/api/health').status_code, 200)
        return client, boot['recovery']['candidates']

    @staticmethod
    def choice(row):
        return {k: row[k] for k in ('store', 'generation', 'stamp')}

    def test_new_library_only_publishes_after_success(self):
        with patch.object(Store, '_initialize', side_effect=OSError('模拟首建写入中断')):
            with self.assertRaises(OSError):
                Store(self.data)
        self.assertFalse(self.pointer.exists())
        with patch.object(Store, 'generation', side_effect=sqlite3.OperationalError('模拟首建读取失败')):
            with self.assertRaises(sqlite3.OperationalError):
                Store(self.data)
        self.assertFalse(self.pointer.exists())
        store = Store(self.data)
        self.assertEqual(store.generation(), Store(self.data).generation())
        self.assertEqual(list((self.data.resolve() / 'stores').iterdir()), [store.directory])
        self.assertEqual(json.loads(self.pointer.read_bytes())['store'], store.directory.name)

    def test_first_pointer_io_error_leaves_one_recoverable_candidate(self):
        with patch('inkdesk.store.publish_first_pointer', side_effect=OSError('模拟发布失败')):
            with self.assertRaises(OSError):
                Store(self.data)
        client, rows = self.locked()
        self.assertEqual(len(rows), 1)
        choice = self.choice(rows[0])
        with patch('inkdesk.store_recovery.publish_first_pointer', side_effect=OSError('模拟写入失败')):
            result = client.post('/api/recovery/select', json=choice)
        self.assertEqual(result.status_code, 400)
        self.assertFalse(self.pointer.exists())
        self.assertEqual(client.post('/api/recovery/select', json=choice).status_code, 200)
        self.assertEqual(Store(self.data).generation(), choice['generation'])
        self.assertEqual(len(list((self.data / 'stores').iterdir())), 1)

    def test_invalid_existing_pointer_never_falls_back(self):
        self.sample()
        for value in ['../unknown', str(uuid4())]:
            content = json.dumps(dict(store=value)).encode()
            self.pointer.write_bytes(content)
            with self.assertRaises(ValueError):
                self.client()
            self.assertEqual(self.pointer.read_bytes(), content)

    def test_one_choice_is_explicit_and_read_only_until_restart(self):
        directory, gen, key = self.sample()
        def digests():
            return {p: hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in directory.rglob('*') if p.is_file()}
        original = digests()
        client, rows = self.locked()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row['books'], row['bookmarks'], row['projects']), (1, 1, 1))
        self.assertEqual(row['generation'], gen)
        self.assertEqual(client.get('/api/books').status_code, 404)
        self.assertEqual(client.post('/api/backups', json={}).status_code, 404)
        path, choice = '/api/recovery/select', self.choice(row)
        self.assertEqual(client.post(path, json=choice, headers={'Origin': 'https://example.invalid'}).status_code, 403)
        self.assertEqual(client.post(path, json={**choice, 'store': '../other'}).status_code, 422)
        self.assertFalse(self.pointer.exists())
        self.assertEqual(client.post(path, json=choice).status_code, 200)
        self.assertEqual(client.get('/api/bootstrap').json()['recovery']['selected'], directory.name)
        self.assertEqual(client.post(path, json=choice).status_code, 409)
        self.assertEqual(original, digests())
        self.assertEqual(client.post('/api/shutdown', json={}).status_code, 200)
        reopened = self.client()
        self.assertEqual(reopened.get('/api/bootstrap').json()['generation'], gen)
        self.assertEqual(reopened.get('/api/books/' + key).json()['bookmarks'][0]['title'], '灯')
        self.assertEqual(reopened.get('/api/workbench/writing/projects').json()[0]['title'], '港湾')

    def test_multiple_choices_recheck_before_publishing(self):
        old, gen, key = self.sample()
        other = self.sample('远山')[0]
        damaged = self.data / 'stores' / str(uuid4())
        damaged.mkdir()
        (damaged / 'inkdesk.sqlite3').write_bytes(b'bad file')
        client, rows = self.locked()
        self.assertEqual(len(rows), 3)
        self.assertTrue(next(x for x in rows if x['store'] == damaged.name)['error'])
        valid = next(x for x in rows if x['store'] == old.name)
        path, choice = '/api/recovery/select', self.choice(valid)
        for replace in [dict(store=other.name), dict(store=damaged.name), dict(generation=str(uuid4()))]:
            self.assertEqual(client.post(path, json={**choice, **replace}).status_code, 409)
        with closing(sqlite3.connect(old / 'inkdesk.sqlite3')) as db:
            db.execute('UPDATE books SET title=? WHERE id=?', ('改名了', key))
            db.commit()
        self.assertEqual(client.post(path, json=choice).status_code, 409)
        self.assertFalse(self.pointer.exists())
        checked = client.get('/api/bootstrap').json()['recovery']['candidates']
        renewed = self.choice(next(x for x in checked if x['store'] == old.name))
        self.assertEqual(client.post(path, json=renewed).status_code, 200)
        self.assertEqual(json.loads(self.pointer.read_bytes()), {'store': old.name, 'generation': gen})
        self.assertEqual(self.client().get('/api/books/' + key).json()['title'], '改名了')

    def test_incompatible_library_and_concurrent_pointer_are_preserved(self):
        folder, _, _ = self.sample()
        other = self.sample('山谷')[0]
        with closing(sqlite3.connect(folder / 'inkdesk.sqlite3')) as db:
            Store.set_meta(db, 'schema_version', 999)
            db.commit()
        client, rows = self.locked()
        self.assertIn('版本', next(x for x in rows if x['store'] == folder.name)['error'])
        content = b'{"store":"another-process"}'
        self.pointer.write_bytes(content)
        choice = self.choice(next(x for x in rows if x['store'] == other.name))
        self.assertEqual(client.post('/api/recovery/select', json=choice).status_code, 409)
        self.assertEqual(self.pointer.read_bytes(), content)

    def test_uncheckpointed_wal_is_read_on_a_copy(self):
        folder, _, key = self.sample()
        with closing(sqlite3.connect(folder / 'inkdesk.sqlite3')) as db:
            db.execute('PRAGMA wal_autocheckpoint=0')
            db.execute("INSERT INTO book_marks SELECT ?,book_id,kind,data,created_at FROM book_marks WHERE book_id=?",
                       (str(uuid4()), key))
            db.commit()
            wal = folder / 'inkdesk.sqlite3-wal'
            before = wal.read_bytes()
            self.assertTrue(before)
            _, rows = self.locked()
            self.assertEqual(rows[0]['bookmarks'], 2)
            self.assertEqual(before, wal.read_bytes())

    def test_publish_race_leaves_the_other_pointer_intact(self):
        from inkdesk.store import publish_first_pointer
        self.sample()
        (self.data / 'runtime').mkdir()
        original = b'{"store":"concurrent"}'
        self.pointer.write_bytes(original)
        with self.assertRaises(FileExistsError):
            publish_first_pointer(self.data, str(uuid4()), str(uuid4()))
        self.assertEqual(self.pointer.read_bytes(), original)
