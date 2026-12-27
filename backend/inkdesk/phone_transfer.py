"""临时局域网收书。桌面控制留在回环服务，对手机只提供配对和单向发送。"""
import asyncio
import ipaddress
import secrets
import shutil
import socket
import tempfile
import threading
import time
from pathlib import Path, PureWindowsPath
from urllib.parse import unquote

from fastapi import Body
from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route

from . import books_models
from .books import MAX_FILE
from .source_policy import settings

NETWORKS = tuple(map(ipaddress.IPv4Network, ('192.168.0.0/16', '10.0.0.0/8', '172.16.0.0/12')))
DURATION = 15 * 60
IDLE = 120
MAX_COMIC = 512 * 1024**2
MAX_FILES = 100
MAX_TOTAL = 2 * 1024**3


def private_ip(host):
    try:
        address = ipaddress.IPv4Address(host)
        return any(address in network for network in NETWORKS)
    except ValueError:
        return False


def interfaces():
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        return []
    return sorted(filter(private_ip, addresses), key=lambda ip: (not ip.startswith('192.168.'), ip))


def allowed(store, generation):
    with store.transaction(generation) as db:
        if store.background_online is not True or settings(db).get('localOnly'):
            raise ValueError('请先核实隐私设置并关闭「仅本地阅读」，再开启手机传书。')


def check_name(value):
    name = unquote(value, errors='strict')
    if (not name or name != name.strip() or len(name.encode('utf-16-le')) > 300
            or name.startswith('.') or PureWindowsPath(name).is_reserved()
            or any(c in '<>:"/\\|?*' or ord(c) < 32 or '\u202a' <= c <= '\u202e' for c in name)):
        raise ValueError('请缩短文件名，并去掉特殊字符。')
    if Path(name).suffix.lower() not in {'.txt', '.epub', '.pdf', '.cbz', '.zip'}:
        raise ValueError('只支持 TXT、EPUB、PDF、CBZ 和漫画 ZIP。')
    return name


def put_book(books, generation, file):
    rows = books.scan([str(file)])['items']
    if len(rows) != 1:
        raise ValueError('文件无法识别')
    row = rows[0]
    if row['status'] == 'ready':
        item = books_models.ImportItem(path=str(file), sha256=row['sha256'], encoding=row['encoding'])
        row = books.import_items(books_models.Import(generation=generation, items=[item]))['items'][0]
    if row['status'] == 'imported':
        return 'added', row['book']['id']
    if row['status'] == 'duplicate':
        return ('trash' if row['in_trash'] else 'duplicate'), ''
    if row['status'] == 'encoding':
        return 'encoding', ''
    if row['status'] == 'missing_source':
        return 'missing', ''
    raise ValueError('未入架')


def put_comic(store, generation, file):
    from .comic_local import LocalImport, Paths, Confirm
    importer = LocalImport(store, temporary_source=True)
    preview = importer.preview(Paths(paths=[str(file)]))
    if store.generation() != generation or preview['warnings'] or len(preview['items']) != 1:
        raise ValueError('请通过本地漫画导入核对文件')
    item = preview['items'][0]
    if not item['chapters']:
        raise ValueError('没有漫画页')
    if all(c['duplicate'] for c in item['chapters']):
        return ('trash' if any(c['trash_id'] for c in item['chapters']) else 'duplicate'), ''
    result = importer.confirm(Confirm(token=preview['token'], mode='copy', items=[{
        'title': file.stem if item['title'] == file.parent.name else item['title'],
        'author': item['author'],
        'chapters': [{'key': c['key'], 'title': c['title']} for c in item['chapters']],
    }]))
    return ('added', result['ids'][0]) if result['ids'] else ('duplicate', '')


MESSAGES = {'added': '已入架', 'duplicate': '已在书架，未重复添加', 'trash': '已在回收站，请在电脑恢复',
            'encoding': '文字编码需确认，请在电脑导入', 'missing': '请在电脑上核对缺失的副本',
            'invalid': '无法解析，请检查文件内容或在电脑导入', 'error': '接收中断，请重新发送'}


def reply(message, status=400):
    return JSONResponse({'message': message}, status_code=status)


class Inbox:
    def __init__(self, books, generation, web, sock):
        self.books = books
        self.store = books.store
        self.generation = generation
        self.web = web
        self.sock = sock
        self.host = '%s:%d' % sock.getsockname()
        self.deadline = time.monotonic() + DURATION
        self.heartbeat = time.monotonic()
        self.code = f'{secrets.randbelow(10**8):08d}'
        self.invite = secrets.token_urlsafe(24)
        self.device = self.key = ''
        self.attempts = 0
        self.total = 0
        self.current = None
        self.history = []
        self.closed = threading.Event()
        self.lock = threading.Lock()

    def live(self):
        now = time.monotonic()
        return not self.closed.is_set() and now < self.deadline and now - self.heartbeat < IDLE

    def snapshot(self):
        with self.lock:
            live = self.live()
            if live:
                self.heartbeat = time.monotonic()
            return {'active': live, 'paired': bool(self.key), 'remaining': max(0, int(self.deadline - time.monotonic())),
                    'current': dict(self.current) if self.current else None, 'history': self.history.copy()}

    async def page(self, request):
        return FileResponse(self.web / ('send.html' if request.url.path == '/' else 'sender.js'))

    async def pair(self, request):
        secret = request.headers.get('x-pair', '')
        if not self.invite or self.key:
            return reply('这次接收已配对。换手机请在电脑上重新开启。', 409)
        if not secret.isascii() or not (secrets.compare_digest(secret, self.invite) or
                                        self.attempts < 5 and secrets.compare_digest(secret, self.code)):
            self.attempts += 1
            return reply('请重新扫码或在电脑重新开启接收。' if self.attempts >= 5 else '配对码有误，请核对电脑上的数字。', 403)
        self.device, self.key = request.client.host, secrets.token_urlsafe(32)
        self.invite = self.code = ''
        return JSONResponse({'key': self.key})

    def authenticated(self, request):
        header = request.headers.get('authorization', '')
        return (self.key and self.device == request.client.host and header.isascii()
                and secrets.compare_digest(header, 'Bearer ' + self.key))

    async def check(self, request):
        if not self.authenticated(request):
            return reply('请重新配对。', 403)
        return JSONResponse({'ok': True, 'busy': self.current is not None})

    async def transfer(self, request):
        if not self.authenticated(request):
            return reply('请重新配对。', 403)
        if self.current:
            return reply('上一份文件还在处理，请稍后重试。', 409)
        if request.headers.get('content-type') != 'application/octet-stream':
            return reply('需要原始文件。', 415)
        try:
            name = check_name(request.headers.get('x-book-name', ''))
        except (ValueError, UnicodeError):
            return reply('请检查文件名及扩展名，仅支持 TXT、EPUB、PDF、CBZ 和漫画 ZIP。')
        ext = Path(name).suffix.lower()
        comic = ext in ('.cbz', '.zip') or (ext == '.pdf' and request.headers.get('x-book-as') == 'comic')
        size = request.headers.get('content-length', '')
        if not size.isascii() or not size.isdigit() or len(size) > 10 or not int(size):
            return reply('文件为空或无法获取大小。', 411)
        size = int(size)
        if size > (MAX_COMIC if comic else MAX_FILE):
            return reply('漫画限 512 MB，图书限 120 MB。', 413)
        if len(self.history) >= MAX_FILES or self.total + size > MAX_TOTAL:
            return reply('本次最多发送 100 个文件、共 2 GB。请在电脑重新开启。', 413)
        folder = self.store.root / 'runtime'
        if shutil.disk_usage(folder).free < size * 2 + 16 * 1024**2:
            return reply('电脑存储空间不足。', 507)
        self.current = {'name': name, 'comic': comic, 'size': size, 'received': 0}
        state, target = 'error', ''
        received = 0
        try:
            with tempfile.TemporaryDirectory(prefix='phone-', dir=folder) as temp:
                file = Path(temp) / name
                with file.open('xb') as output:
                    stream = request.stream()
                    while True:
                        async with asyncio.timeout(35):
                            chunk = await anext(stream, None)
                        if chunk is None:
                            break
                        received += len(chunk)
                        if not self.live() or received > size:
                            return reply('接收已停止。', 410)
                        output.write(chunk)
                        self.current['received'] = received
                if received != size or not self.live():
                    return reply('文件未传完，请重新发送。')
                state = 'invalid'
                # 接收与解析串行，窗口关闭时等待已经进入书库事务的那一份完成。
                allowed(self.store, self.generation)
                if comic:
                    state, target = put_comic(self.store, self.generation, file)
                else:
                    state, target = put_book(self.books, self.generation, file)
        except Exception:
            # 任何解析异常都不把电脑路径、书库记录或文件内容发回手机。
            pass
        finally:
            with self.lock:
                self.total += min(received, size)
                self.history.append({'name': name, 'comic': comic, 'status': state, 'id': target, 'message': MESSAGES[state]})
                self.current = None
        return reply(MESSAGES[state], 200 if state in ('added', 'duplicate') else 422)

    async def guard(self, request, next_handler):
        if (request.headers.get('host') != self.host or not request.client or
                (not private_ip(request.client.host) and request.client.host != self.sock.getsockname()[0]) or
                request.method == 'POST' and request.headers.get('sec-fetch-site') in ('cross-site', 'same-site') or
                (request.method == 'POST' and request.headers.get('origin') != 'http://' + self.host)):
            return reply('请在手机浏览器重扫电脑上的二维码。', 403)
        if not self.live():
            return reply('接收已结束。', 410)
        response = await next_handler(request)
        response.headers.update({'Cache-Control': 'no-store', 'Referrer-Policy': 'same-origin',
                                 'Content-Security-Policy': "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; "
                                                            "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
                                 'X-Content-Type-Options': 'nosniff'})
        return response

    def run(self):
        import uvicorn
        app = Starlette(routes=[Route('/', self.page), Route('/sender.js', self.page),
                                Route('/pair', self.pair, methods=['POST']),
                                Route('/check', self.check, methods=['POST']),
                                Route('/send', self.transfer, methods=['POST'])])
        app.add_middleware(BaseHTTPMiddleware, dispatch=self.guard)
        config = uvicorn.Config(app, access_log=False, log_config=None, proxy_headers=False, server_header=False,
                                http='h11', ws='none', lifespan='off', limit_concurrency=12, timeout_keep_alive=3,
                                timeout_graceful_shutdown=3)
        server = uvicorn.Server(config)

        async def serve():
            task = asyncio.create_task(server.serve(sockets=[self.sock]))
            while not task.done() and self.live():
                await asyncio.sleep(.2)
            server.should_exit = True
            await task

        try:
            asyncio.run(serve())
        finally:
            self.closed.set()
            self.sock.close()


class Receiver:
    def __init__(self, app, books, web):
        self.app, self.books, self.web = app, books, web
        self.lock = threading.RLock()
        self.inbox = None
        self.last_report = None

    def start(self, generation: str = Body(min_length=1, max_length=100), address: str = Body(max_length=15)):
        with self.lock:
            allowed(self.books.store, generation)
            if self.app.state.recovering or self.app.state.shutdown.is_set():
                raise ValueError('书库正在切换或关闭。')
            if address not in interfaces():
                raise ValueError('此网络已不可用，请核对 Wi-Fi 并刷新。')
            if not all((self.web / filename).is_file() for filename in ('send.html', 'sender.js')):
                raise ValueError('缺少手机传书页面，请检查程序完整性。')
            if self.inbox and self.inbox.live():
                raise ValueError('上一次手机传书还未结束，请先停止接收。')
            self.stop()
            sock = None
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                sock.bind((address, 0))
                sock.listen(8)
            except OSError:
                if sock is not None:
                    sock.close()
                raise ValueError('暂时无法在此网络接收，请重新选择电脑的局域网地址。') from None
            inbox = self.inbox = Inbox(self.books, generation, self.web, sock)
            self.worker = threading.Thread(target=inbox.run, name='phone-inbox', daemon=True)
            self.worker.start()
            return {'url': 'http://' + inbox.host, 'invite': inbox.invite, 'code': inbox.code, **inbox.snapshot()}

    def status(self):
        with self.lock:
            if self.inbox:
                return self.inbox.snapshot()
            # 停止响应丢失时，桌面还可读回一次最后的入架结果。切库和关闭服务会直接清空。
            report, self.last_report = self.last_report, None
            return report or {'active': False, 'history': []}

    def finish(self):
        with self.lock:
            if not self.inbox:
                return self.status()
            self.last_report = self.stop()
            return self.last_report

    def stop(self):
        with self.lock:
            self.last_report = None
            if not self.inbox:
                return {'active': False, 'history': []}
            self.inbox.closed.set()
            self.worker.join()
            result = self.inbox.snapshot()
            self.inbox = None
            return result


def register(app, books, web):
    receiver = Receiver(app, books, web)

    @app.get('/api/phone/interfaces')
    def addresses():
        return {'addresses': interfaces()}

    app.post('/api/phone/start')(receiver.start)
    app.post('/api/phone/status')(receiver.status)
    app.post('/api/phone/stop')(receiver.finish)
    return receiver
