"""收书使用独立沙盒，所有测试只监听回环地址。"""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile
from urllib.parse import quote
import socket
import time

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from inkdesk.app import create_app
from inkdesk.phone_transfer import check_name, private_ip


class PhoneTransferTests(TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        web = Path(__file__).resolve().parents[1] / 'frontend' / 'public'
        self.app = create_app(tmp, web)
        self.local = self.enterContext(TestClient(self.app))
        self.enterContext(patch('inkdesk.phone_transfer.interfaces', return_value=['127.0.0.1']))
        self.generation = self.local.get('/api/bootstrap').json()['generation']
        self.start_body = dict(generation=self.generation, address='127.0.0.1')
        self.local.post('/api/preferences/confirm', json={'generation': self.generation, 'localOnly': False})

    def start(self):
        result = self.local.post('/api/phone/start', json=self.start_body)
        self.assertEqual(result.status_code, 200)
        state = result.json()
        self.remote = self.enterContext(httpx.Client(base_url=state['url'], headers={'Origin': state['url']},
                                                     trust_env=False, timeout=8))
        self.port = self.remote.base_url.port
        self.assertEqual(self.remote.get('/').status_code, 200)
        return state

    def pair(self, manual=False):
        state = self.start()
        secret = state['code' if manual else 'invite']
        response = self.remote.post('/pair', headers={'X-Pair': secret})
        self.assertEqual(response.status_code, 200)
        self.remote.headers['Authorization'] = 'Bearer ' + response.json()['key']
        self.assertEqual(self.remote.post('/check').status_code, 200)
        self.assertEqual(self.remote.post('/pair', headers={'X-Pair': secret}).status_code, 409)

    def send(self, name, contents, comic=False, **kwargs):
        return self.remote.post('/send', content=contents, headers={'Content-Type': 'application/octet-stream',
                                'X-Book-Name': quote(name), 'X-Book-As': 'comic' if comic else 'book', **kwargs})

    def status(self):
        return self.local.post('/api/phone/status', json={}).json()

    def test_address_filename_and_origins(self):
        for ip in ('0.0.0.0', '127.0.0.1', '8.8.8.8', '172.32.1.2', '169.254.1.1', '::1', 'example.invalid'):
            self.assertFalse(private_ip(ip))
        for ip in ('192.168.0.8', '172.16.0.8', '10.0.20.1'):
            self.assertTrue(private_ip(ip))
        for name in ('a/b.txt', 'nul.txt', 'A\\x.zip', 'NUL .txt', 'name:other.txt', 'a.html', '.txt', 'a\u202egpj.txt'):
            with self.assertRaises(ValueError):
                check_name(quote(name))
        self.assertFalse(self.status()['active'])
        for arg in (dict(address='0.0.0.0'), dict(generation='old')):
            self.assertNotEqual(self.local.post('/api/phone/start', json={**self.start_body, **arg}).status_code, 200)
        state = self.start()
        self.assertEqual(self.remote.get('/api/bootstrap').status_code, 404)
        self.assertEqual(self.remote.get('/docs').status_code, 404)
        self.assertEqual(self.remote.get('/', headers={'Host': 'example.invalid'}).status_code, 403)
        self.assertEqual(self.remote.post('/pair', headers={'X-Pair': state['code'], 'Origin': 'http://example.invalid'}).status_code, 403)
        self.assertEqual(self.send('空.txt', b'abc').status_code, 403)
        for _ in range(5):
            self.assertEqual(self.remote.post('/pair', headers={'X-Pair': 'invalid'}).status_code, 403)
        self.assertEqual(self.remote.post('/pair', headers={'X-Pair': state['code']}).status_code, 403)
        self.assertEqual(self.remote.post('/pair', headers={'X-Pair': state['invite']}).status_code, 200)

    def test_auto_shelf_duplicate_and_reopen(self):
        self.pair()
        body = ('第一章 海边\n这是一份手机传书测试。\n'*15).encode()
        self.assertEqual(self.send('三月的风.txt', body).status_code, 200)
        self.assertEqual(self.send('另一个名字.txt', body).status_code, 200)
        status = self.status()
        self.assertEqual([h['status'] for h in status['history']], ['added', 'duplicate'])
        self.assertFalse({'code', 'invite', 'key'} & set(status))
        with self.app.state.store.read() as db:
            rows = db.execute('SELECT b.title,d.path FROM books b JOIN documents d ON d.id=b.document_id').fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], '三月的风')
        self.assertEqual((self.app.state.store.directory / rows[0][1]).read_bytes(), body)
        self.assertFalse(list((self.app.state.store.root / 'runtime').glob('phone-*')))
        self.assertFalse(self.local.post('/api/phone/stop', json={}).json()['active'])
        with self.assertRaises(OSError):
            socket.create_connection(('127.0.0.1', self.port), timeout=1).close()
        self.pair(True)
        self.assertEqual(self.status()['history'], [])

    def test_comic_copy_pdf_and_invalid_inputs(self):
        self.pair(True)
        picture, archive, pdf = BytesIO(), BytesIO(), BytesIO()
        with Image.new('RGB', (112, 165), 'teal') as page:
            page.save(picture, 'PNG')
            page.save(pdf, 'PDF')
        with ZipFile(archive, 'w') as cbz:
            cbz.writestr('p01.png', picture.getvalue())
        self.assertEqual(self.send('晚风.cbz', archive.getvalue()).status_code, 200)
        self.assertEqual(self.send('重复.cbz', archive.getvalue()).status_code, 200)
        self.assertEqual(self.send('分镜.pdf', pdf.getvalue(), comic=True).status_code, 200)
        self.assertEqual(self.send('排印.pdf', pdf.getvalue()).status_code, 200)
        self.assertEqual(self.send('../abc.txt', b'abc').status_code, 400)
        self.assertEqual(self.send('test.exe', b'abc').status_code, 400)
        self.assertEqual(self.send('为空.txt', b'').status_code, 411)
        self.assertEqual(self.send('损坏.epub', b'not-an-epub').status_code, 422)
        with patch('inkdesk.phone_transfer.MAX_FILE', 4):
            self.assertEqual(self.send('过大.txt', b'abcde').status_code, 413)
        self.assertEqual([h['status'] for h in self.status()['history']], ['added','duplicate','added','added','invalid'])
        with self.app.state.store.read() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM comics WHERE source='copy' AND source_key=''").fetchone()[0], 2)
        self.assertFalse(list((self.app.state.store.root / 'runtime').glob('phone-*')))

    def test_expiry_privacy_and_revocation(self):
        self.pair()
        self.app.state.phone.inbox.deadline = time.monotonic() - 1
        self.assertFalse(self.status()['active'])
        self.local.post('/api/phone/stop', json={})
        self.pair()
        from inkdesk.source_policy import PRIVACY_KEY
        self.assertEqual(self.local.post('/api/preferences', json={'generation':self.generation,
                         'items': {PRIVACY_KEY: {'localOnly': True}}}).status_code, 200)
        self.assertFalse(self.status()['active'])
        self.assertNotEqual(self.local.post('/api/phone/start',json=self.start_body).status_code, 200)

    def test_privacy_reload_and_lost_stop_reply(self):
        self.pair()
        self.assertEqual(self.send('回执.txt', ('第一章 风\n好天气。'*30).encode()).status_code, 200)
        self.local.post('/api/phone/stop', json={})
        # 模拟停止的返回值被页面丢弃，可以补读一次，但不会把上一轮历史带给新连接。
        self.assertEqual([h['status'] for h in self.status()['history']], ['added'])
        self.assertEqual(self.status()['history'], [])
        self.pair()
        self.local.get('/', headers={'Sec-Fetch-Dest': 'document'})
        self.assertFalse(self.status()['active'])
        self.assertIsNone(self.app.state.store.background_online)
        with self.assertRaises(OSError):
            socket.create_connection(('127.0.0.1', self.port), timeout=1).close()
        self.assertNotEqual(self.local.post('/api/phone/start', json=self.start_body).status_code, 200)

    def test_unconfirmed_settings_stop_listening(self):
        from inkdesk.source_policy import PRIVACY_KEY
        self.pair()
        self.app.state.store.background_online = None
        result = self.local.post('/api/preferences', json={'generation': self.generation,
                                 'items': {PRIVACY_KEY: {'localOnly': True}}})
        self.assertEqual(result.status_code, 200)
        self.assertFalse(self.status()['active'])
        self.assertEqual(self.local.post('/api/preferences/confirm', json={'generation': self.generation,
                          'localOnly': True}).status_code, 200)
        self.assertFalse(self.app.state.store.background_online)
        with self.assertRaises(OSError):
            socket.create_connection(('127.0.0.1', self.port), timeout=1).close()

    def test_incomplete_transfer_and_size_limit(self):
        self.pair()
        with patch('inkdesk.phone_transfer.MAX_TOTAL', 500):
            # 局域网掉线，已传输部分按实际字节计数，不能留下一本空书。
            with socket.create_connection(('127.0.0.1', self.port), timeout=2) as stream:
                url = str(self.remote.base_url).rstrip('/')
                head = ('POST /send HTTP/1.1\r\nHost: 127.0.0.1:' + str(self.port) +
                        '\r\nOrigin: ' + url + '\r\nAuthorization: ' + self.remote.headers['Authorization'] +
                        '\r\nContent-Length: 500\r\nContent-Type: application/octet-stream\r\n'
                        'X-Book-Name: aborted.txt\r\n\r\nshort')
                stream.sendall(head.encode('ascii'))
                for _ in range(60):
                    if (self.status().get('current') or {}).get('received') == 5:
                        break
                    time.sleep(.03)
                self.assertEqual((self.status().get('current') or {}).get('received'), 5)
                self.assertEqual(self.remote.post('/check').json(), {'ok': True, 'busy': True})
                self.assertEqual(self.send('并发.txt', b'abc').status_code, 409)
            for _ in range(60):
                if self.status()['history']:
                    break
                time.sleep(.03)
            self.assertEqual([h['status'] for h in self.status()['history']], ['error'])
            self.assertEqual(self.remote.post('/check').json(), {'ok': True, 'busy': False})
            self.assertEqual(self.send('超限.txt', b'z'*496).status_code, 413)
            self.assertEqual(self.send('重传.txt', b'Hello, reading!\n'*20).status_code, 200)
            with self.app.state.store.read() as db:
                self.assertEqual(db.execute('SELECT count(*) FROM books').fetchone()[0], 1)
            self.assertFalse(list((self.app.state.store.root / 'runtime').glob('phone-*')))

    def test_expiry_during_final_import(self):
        import threading
        from concurrent.futures import ThreadPoolExecutor
        from inkdesk.phone_transfer import put_book
        active, resume = threading.Event(), threading.Event()

        def late(*args):
            active.set()
            if not resume.wait(5):
                raise TimeoutError
            return put_book(*args)

        self.pair()
        with patch('inkdesk.phone_transfer.put_book', late), ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(self.send, '最后一份.txt', b'Last uploaded book\n'*10)
            try:
                self.assertTrue(active.wait(4))
                self.app.state.phone.inbox.deadline = time.monotonic() - 1
                status = self.status()
                self.assertFalse(status['active'])
                self.assertIsNotNone(status['current'])
            finally:
                resume.set()
            self.assertEqual(result.result(timeout=5).status_code, 200)
        status = self.status()
        self.assertIsNone(status['current'])
        self.assertEqual([h['status'] for h in status['history']], ['added'])
