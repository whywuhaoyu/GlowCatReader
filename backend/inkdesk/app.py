"""InkDesk 本机接口。前端和接口同源，拒绝跨站写入。"""
from contextlib import asynccontextmanager
import json
import logging
import mimetypes
import os
from pathlib import Path
import threading
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from . import models as m, responses as r
from .paths import default_data_dir
from .store import Store, dumps, now, uid
from .jobs import Jobs
from .ai import LocalAi
from .backup import Backups
from .migration import register as register_migration
from .materials import Materials
from .workbench import Workbench
from .workbench_routes import register_routes as register_workbench_routes
from .books import Books
from .books_routes import register_routes as register_book_routes


def create_app(root=None, frontend=None):
    store = Store(root or default_data_dir())
    jobs = Jobs(store)
    ai = LocalAi(store, jobs)
    backups = Backups(store, jobs)
    materials = Materials(store, None)
    books = Books(store, materials, jobs)
    from .comics import register_comics
    workbench = Workbench(store, materials, ai=ai, books=books)
    shutdown = threading.Event()

    @asynccontextmanager
    async def lifespan(app):
        comic_network.start()
        yield
        comic_network.shutdown()
        ai.stop()
        jobs.cancel_all()
        workbench.shutdown()

    app = FastAPI(title='InkDesk 本机接口', version='0.1.0', lifespan=lifespan)
    app.state.backups = backups
    app.state.store, app.state.shutdown = store, shutdown
    app.state.jobs, app.state.ai = jobs, ai
    app.state.materials = materials
    app.state.books = books
    app.state.workbench = workbench
    app.state.recovering = False
    register_workbench_routes(app, workbench)
    register_book_routes(app, books)
    register_migration(app, store)
    comic_network = register_comics(app, store, backups)
    app.state.comic_network = comic_network

    @app.middleware('http')
    async def local_only(request: Request, call_next):
        host = request.headers.get('host', '').split(':')[0]
        if host not in ['127.0.0.1', 'localhost', 'testserver']:
            return JSONResponse({'detail': '仅允许本机访问'}, status_code=403)
        origin = request.headers.get('origin')
        if origin and origin not in [f'http://{request.headers.get("host")}']:
            return JSONResponse({'detail': '拒绝其他页面的跨站请求'}, status_code=403)
        if request.method not in ['GET', 'HEAD']:
            if not request.headers.get('content-type', '').startswith('application/json'):
                return JSONResponse({'detail': '请使用 JSON 请求'}, status_code=415)
            if app.state.recovering:
                return JSONResponse({'detail': '正在恢复数据，请稍后再试'}, status_code=409)
        response = await call_next(request)
        if request.url.path in ('/', '/index.html'):
            response.headers['Cache-Control'] = 'no-cache'
        return response

    @app.exception_handler(ValueError)
    async def invalid(_, error):
        return JSONResponse({'detail': str(error)}, status_code=400)

    @app.exception_handler(Exception)
    async def unexpected(_, error):
        logging.exception('接口操作失败', exc_info=error)
        return JSONResponse({'detail': '操作未完成，已有数据保留。' + str(error)}, status_code=500)

    @app.get('/api/health', response_model=r.Health)
    def health():
        return {'app': 'InkDesk', 'version': '0.1.0', 'pid': os.getpid()}

    @app.get('/api/bootstrap')
    def bootstrap():
        return {'generation':store.generation(),'data_root':str(store.root)}

    @app.get('/api/preferences')
    def preferences_get():
        with store.read() as db:
            rows = db.execute('SELECT key,value,updated_at FROM user_preferences').fetchall()
            return {'items': {row['key']: json.loads(row['value']) for row in rows}}

    @app.post('/api/preferences')
    def preferences_set(payload: dict):
        items = payload.get('items') if isinstance(payload, dict) else None
        if not isinstance(items, dict):
            raise ValueError('偏好设置格式无效')
        stamp = now()
        with store.transaction() as db:
            for key, value in items.items():
                if not isinstance(key, str) or not key or len(key) > 120:
                    raise ValueError('偏好键名无效')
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
        try:
            workbench.interrupt()
            workbench.bridge.disconnect()
            with comic_network.pause_writes():
                result = backups.restore(request)
                comic_network.reconcile()
                return result
        finally:
            app.state.recovering = False

    @app.post('/api/shutdown', response_model=r.Ok)
    def stop():
        app.state.recovering = True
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
        shutdown.set()
        return {'ok': True}

    front = Path(frontend) if frontend else Path(__file__).parent / 'web'
    if front.is_dir():
        # WebView2 按模块加载 PDF.js，不能沿用系统对 .mjs 的下载类型。
        mimetypes.add_type('text/javascript', '.mjs')
        app.mount('/', StaticFiles(directory=front, html=True), name='web')
    return app
