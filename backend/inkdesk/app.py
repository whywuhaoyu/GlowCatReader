"""光猫阅读本机接口。前端和接口同源，拒绝跨站写入。"""
from contextlib import asynccontextmanager
import asyncio
import json
import logging
import mimetypes
import os
from pathlib import Path
import threading
from fastapi import Body, FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from . import models as m, responses as r
from .paths import default_data_dir
from .store import LibraryChoiceRequired, Store, dumps, now, uid
from .jobs import Jobs
from .ai import LocalAi
from .backup import Backups
from .migration import register as register_migration
from .materials import Materials
from .workbench import Workbench
from .workbench_routes import register_routes as register_workbench_routes
from .books import Books
from .books_routes import register_routes as register_book_routes


def _local_app(lifespan=None):
    app = FastAPI(title='光猫阅读本机接口', version='0.2.10', lifespan=lifespan)
    app.state.shutdown = threading.Event()
    app.state.recovering = False

    @app.middleware('http')
    async def local_only(request: Request, call_next):
        host = request.headers.get('host', '').split(':')[0]
        if host not in ['127.0.0.1', 'localhost', 'testserver']:
            return JSONResponse({'detail': '仅允许本机访问'}, status_code=403)
        if request.headers.get('sec-fetch-site') in ('same-site', 'cross-site'):
            return JSONResponse({'detail': '拒绝其他页面的跨站请求'}, status_code=403)
        origin = request.headers.get('origin')
        if origin and origin not in [f'http://{request.headers.get("host")}']:
            return JSONResponse({'detail': '拒绝其他页面的跨站请求'}, status_code=403)
        if request.method not in ['GET', 'HEAD']:
            if not request.headers.get('content-type', '').startswith('application/json'):
                return JSONResponse({'detail': '请使用 JSON 请求'}, status_code=415)
            if app.state.recovering:
                return JSONResponse({'detail': '正在恢复数据，请稍后再试'}, status_code=409)
        if (request.url.path in ('/', '/index.html') and request.headers.get('sec-fetch-dest') == 'document'
                and hasattr(app.state, 'store')):
            # 刷新页面也要核实本机尚未同步的隐私选择。探活请求不会暂停队列。
            app.state.store.background_online = None
            if hasattr(app.state, 'phone'):
                await asyncio.to_thread(app.state.phone.stop)
        response = await call_next(request)
        if request.url.path in ('/', '/index.html'):
            response.headers['Cache-Control'] = 'no-cache'
        return response

    def reading_request(request):
        return request.url.path.startswith(('/api/source-feeds', '/api/novel-sources/', '/api/online-books/',
                                            '/api/comics/sources/', '/api/comics/downloads/volumes/', '/api/platforms/check'))

    @app.exception_handler(RequestValidationError)
    async def validation_failed(request, error):
        # 不回显第三方规则、表单中的凭据或带参数的链接。
        if request.url.path.startswith('/api/preferences'):
            return JSONResponse({'detail': '偏好参数无效，请重新核对。'}, status_code=422)
        if reading_request(request):
            return JSONResponse({'detail': '网络阅读参数无效，请检查来源、文件或操作内容。'}, status_code=422)
        return await request_validation_exception_handler(request, error)

    @app.exception_handler(ValueError)
    async def invalid(_, error):
        return JSONResponse({'detail': str(error)}, status_code=400)

    @app.exception_handler(Exception)
    async def unexpected(request, error):
        if reading_request(request):
            logging.error('网络阅读操作失败 (%s)', type(error).__name__)
            return JSONResponse({'detail': '网络阅读操作未完成，请检查来源或重新加载。'}, status_code=500)
        logging.exception('接口操作失败', exc_info=error)
        return JSONResponse({'detail': '操作未完成，已有数据保留。' + str(error)}, status_code=500)

    @app.get('/api/health', response_model=r.Health)
    def health():
        return {'app': 'InkDesk', 'version': '0.2.10', 'pid': os.getpid()}

    return app


def _serve_frontend(app, frontend):
    if frontend.is_dir():
        # WebView2 按模块加载 PDF.js，不能沿用系统对 .mjs 的下载类型。
        mimetypes.add_type('text/javascript', '.mjs')
        app.mount('/', StaticFiles(directory=frontend, html=True), name='web')
    return app


def create_app(root=None, frontend=None):
    location = Path(root or default_data_dir()).resolve()
    frontend = Path(frontend) if frontend else Path(__file__).parent / 'web'
    has_ui = (frontend / 'index.html').is_file()
    try:
        store = Store(location)
    except LibraryChoiceRequired:
        from .store_recovery import register_recovery
        app = _local_app()
        register_recovery(app, location)
        return _serve_frontend(app, frontend)
    jobs = Jobs(store)
    ai = LocalAi(store, jobs)
    backups = Backups(store, jobs)
    materials = Materials(store, None)
    books = Books(store, materials, jobs)
    from .comics import register_comics
    from .phone_transfer import register as register_phone
    from .source_policy import PRIVACY_KEY, read_privacy, valid_privacy
    if has_ui:
        store.background_online = None
    workbench = Workbench(store, materials, ai=ai, books=books)

    @asynccontextmanager
    async def lifespan(app):
        comic_network.start()
        online.start()
        yield
        phone.stop()
        books.index.close()
        online.shutdown()
        comic_network.shutdown()
        ai.stop()
        jobs.cancel_all()
        workbench.shutdown()

    app = _local_app(lifespan)
    app.state.backups = backups
    app.state.store = store
    app.state.jobs, app.state.ai = jobs, ai
    app.state.materials = materials
    app.state.books = books
    phone = app.state.phone = register_phone(app, books, frontend)
    app.state.workbench = workbench
    register_workbench_routes(app, workbench)
    register_book_routes(app, books)
    register_migration(app, store)
    comic_network = register_comics(app, store, backups)
    app.state.comic_network = comic_network
    from .online_routes import register as register_online
    online = register_online(app,store,comic_network)
    app.state.online_books = online
    from .platform_checks import register as register_platform_checks
    register_platform_checks(app,store)

    @app.get('/api/bootstrap')
    def bootstrap():
        if app.state.recovering:
            raise ValueError('书库操作尚未结束，请稍后重新加载。')
        return {'generation':store.generation(),'data_root':str(store.root)}

    @app.get('/api/preferences')
    def preferences_get():
        with store.read() as db:
            items, invalid = {}, []
            for key, raw in db.execute('SELECT key,CAST(value AS BLOB) FROM user_preferences'):
                try:
                    if key == PRIVACY_KEY:
                        value = read_privacy(raw)
                        if value is None:
                            invalid.append(key)
                            continue
                        items[key] = value
                    else:
                        items[key] = json.loads(raw)
                except (ValueError, TypeError, RecursionError):
                    invalid.append(key)  # 原记录留在库内，不回显损坏的内容。
            return {'generation': store.meta(db, 'generation'), 'restored': bool(store.meta(db, 'preferences_restored')),
                    'items': items, 'invalid': invalid}

    @app.post('/api/preferences')
    def preferences_set(payload: m.PreferenceWrite):
        stamp = now()
        with store.transaction(payload.generation) as db:
            for key, value in payload.items.items():
                if not isinstance(key, str) or not key or len(key) > 120:
                    raise ValueError('偏好键名无效')
                if key == PRIVACY_KEY:
                    if not valid_privacy(value):
                        raise ValueError('隐私偏好格式无效，未修改原记录。')
                    row = db.execute('SELECT CAST(value AS BLOB) FROM user_preferences WHERE key=?', (key,)).fetchone()
                    if row and read_privacy(row[0]) is None:
                        raise ValueError('书库隐私偏好损坏，请重新加载后核对或重设。')
                elif key in {'inkdesk.cover.design', 'inkdesk.study.v1', 'inkdesk.desk.v1',
                             'inkdesk.catalogue.v1', 'inkdesk.notebook.v1'}:
                    row = db.execute('SELECT CAST(value AS BLOB) FROM user_preferences WHERE key=?', (key,)).fetchone()
                    if row:
                        try:
                            json.loads(row[0])
                        except (ValueError, TypeError, RecursionError):
                            raise ValueError('书库偏好无法读取，已保留原记录。') from None
                if value is None:
                    db.execute('DELETE FROM user_preferences WHERE key=?', (key,))
                else:
                    encoded = dumps(value)
                    if len(encoded) > 512 * 1024:
                        raise ValueError('单项偏好内容过大')
                    db.execute(
                        'INSERT INTO user_preferences(key,value,updated_at) VALUES(?,?,?) '
                        'ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at',
                        (key, encoded, stamp),
                    )
        if PRIVACY_KEY in payload.items:
            local_only = payload.items[PRIVACY_KEY].get('localOnly', False)
            if store.background_online is not None:
                store.background_online = not local_only
            if local_only:
                phone.stop()
        return {'ok': True}

    @app.post('/api/preferences/confirm')
    def confirm_privacy(generation: str = Body(min_length=1, max_length=100),
                        local_only: bool = Body(alias='localOnly', strict=True)):
        # 只恢复既有工作线程的取任务权限，不重建队列，不重启已在使用的下载。
        with store.transaction(generation) as db:
            row = db.execute('SELECT CAST(value AS BLOB) FROM user_preferences WHERE key=?', (PRIVACY_KEY,)).fetchone()
            saved = read_privacy(row[0]) if row else {}
            if saved is None or saved.get('localOnly', False) != local_only:
                raise ValueError('隐私偏好尚未核实，请重新加载。')
            store.background_online = not local_only
        if local_only:
            phone.stop()
        return {'ok': True}

    @app.post('/api/preferences/privacy-reset')
    def privacy_reset(generation: str = Body(min_length=1, max_length=100), confirmed: bool = Body(strict=True)):
        if not confirmed:
            raise ValueError('请先确认重设隐私偏好。')
        with store.transaction(generation) as db:
            row = db.execute('SELECT CAST(value AS BLOB),updated_at FROM user_preferences WHERE key=?',
                             (PRIVACY_KEY,)).fetchone()
            if not row or read_privacy(row[0]) is not None:
                raise ValueError('隐私偏好状态已改变，请重新加载。')
            # 先原样保全，二者在同一事务中提交。普通偏好接口不会读出这条记录。
            store.set_meta(db, 'privacy_recovery:' + uid(), {'hex': row[0].hex(), 'updated_at': row[1]})
            db.execute('UPDATE user_preferences SET value=?,updated_at=? WHERE key=?',
                       (dumps({'localOnly': True}), now(), PRIVACY_KEY))
        store.background_online = False
        phone.stop()
        return {'ok': True}

    @app.get('/api/ai/status', response_model=r.AiStatus)
    def ai_status():
        return ai.status()

    @app.post('/api/ai/enable', response_model=r.AiStatus)
    def ai_enable():
        return ai.start_owned_async()

    @app.post('/api/ai/disable', response_model=r.AiStatus)
    def ai_disable():
        return ai.disable()

    @app.post('/api/ai/settings', response_model=m.AiSettings)
    def ai_settings(request: m.AiSettings):
        ai.update_settings(request.model_dump())
        return request

    @app.get('/api/backups', response_model=list[r.Backup])
    def backup_list():
        return backups.list()

    @app.post('/api/backups', response_model=r.Backup)
    def backup_create():
        return backups.create()

    @app.post('/api/restore/preview', response_model=r.RestorePreview)
    def restore_preview(request: m.FileAction):
        return backups.inspect(request.path)

    @app.post('/api/restore/commit', response_model=r.RestoreResult)
    def restore_commit(request: m.RestoreCommit):
        app.state.recovering = True
        phone.stop()
        original, previous = store.directory, store.background_online
        if has_ui:
            store.background_online = None
        try:
            workbench.interrupt()
            workbench.bridge.disconnect()
            with comic_network.pause_writes():
                result = backups.restore(request)
                comic_network.reconcile()
                return result
        finally:
            if has_ui and store.directory == original:
                store.background_online = previous
            app.state.recovering = False

    @app.post('/api/shutdown', response_model=r.Ok)
    def stop():
        app.state.recovering = True
        phone.stop()
        with jobs.lock:
            jobs.suspended = True
        try:
            ai.stop()
            jobs.cancel_all()
            workbench.shutdown()
        except Exception:
            app.state.recovering = False
            with jobs.lock:
                jobs.suspended = False
            raise
        app.state.shutdown.set()
        return {'ok': True}

    return _serve_frontend(app, frontend)
