"""无活动指针时只提供书库核对，不启动写入服务、下载或资料迁移。"""
from contextlib import closing, nullcontext
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import shutil
import sqlite3
import tempfile
import threading
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field

from .models import Contract
from .store import SCHEMA_VERSION, Store, publish_first_pointer

class LibraryChoice(Contract):
    store: str = Field(pattern=r'^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$')
    generation: str = Field(min_length=1, max_length=64)
    stamp: str = Field(pattern=r'^[a-f0-9]{64}$')

def _identity(files):
    values = []
    for path in files:
        if path.is_symlink() or path.resolve() != path:
            raise ValueError('书库引用了其他目录')
        if path.is_file():
            info = path.stat()
            values.append((path.name, info.st_ino, info.st_size, info.st_mtime_ns))
    return values

def _candidate(root, directory):
    name = directory.name
    database = directory / 'inkdesk.sqlite3'
    wal = directory / 'inkdesk.sqlite3-wal'
    files = [database, wal]
    try:
        if str(UUID(name)) != name or directory.resolve() != directory or not database.is_file():
            return dict(store=name, error='目录标识无效或缺少数据库')
        before = _identity(files)
        if (directory / 'inkdesk.sqlite3-journal').exists():
            return dict(store=name, error='存在未完成的数据库日志，请先保留整个目录')
        # immutable 不读取 WAL。仅存在未合并的事务时创建副本并在副本中重建共享索引。
        needs_copy = wal.is_file() and wal.stat().st_size > 0
        with (tempfile.TemporaryDirectory(dir=root / 'runtime') if needs_copy else nullcontext()) as staging:
            uri = database.as_uri() + '?mode=ro&immutable=1'
            if staging is not None:
                copy = Path(staging) / database.name
                shutil.copyfile(database, copy)
                shutil.copyfile(wal, copy.with_name(wal.name))
                uri = copy.as_uri() + '?mode=ro'
            with closing(sqlite3.connect(uri, uri=True)) as db:
                db.execute('PRAGMA trusted_schema=OFF')
                if Store.meta(db, 'product') != 'InkDesk':
                    return dict(store=name, error='不属于光猫阅读')
                if Store.meta(db, 'schema_version') != SCHEMA_VERSION:
                    return dict(store=name, error='书库版本不兼容')
                generation = Store.meta(db, 'generation')
                if (not isinstance(generation, str) or str(UUID(generation)) != generation
                        or db.execute('PRAGMA quick_check(1)').fetchone()[0] != 'ok'
                        or db.execute('PRAGMA foreign_key_check').fetchone()):
                    return dict(store=name, error='书库代次或完整性校验失败')
                books = db.execute('SELECT COUNT(*) FROM books').fetchone()[0]
                marks = db.execute("SELECT COUNT(*) FROM book_marks WHERE kind='bookmark'").fetchone()[0]
                projects = db.execute("SELECT COUNT(*) FROM meta WHERE key GLOB 'writing_project:*'").fetchone()[0]
                comics = db.execute('SELECT COUNT(*) FROM comics').fetchone()[0]
        if _identity(files) != before:
            return dict(store=name, error='书库正在变化，请稍后重新核对')
        updated = datetime.fromtimestamp(max(row[3] for row in before) / 1e9, timezone.utc)
        stamp = hashlib.sha256(repr((name, generation, before)).encode()).hexdigest()
        return dict(store=name, generation=generation, stamp=stamp, updated=updated.isoformat(),
                    books=books, bookmarks=marks, projects=projects, comics=comics)
    except (OSError, ValueError, sqlite3.Error, OverflowError):
        return dict(store=name, error='无法只读核对，请检查文件和读写权限')

def register_recovery(app, root):
    lock = threading.Lock()
    checked = {}
    selected = ''

    @app.get('/api/bootstrap')
    def bootstrap():
        with lock:
            rows = []
            if not selected:
                libraries = root / 'stores'
                if libraries.resolve() != libraries or (root / 'current.json').exists():
                    raise ValueError('书库目录已变化，请关闭并重新打开光猫阅读。')
                rows = [_candidate(root, folder) for folder in sorted(libraries.iterdir())]
                checked.clear()
                checked.update((row['store'], row) for row in rows if 'error' not in row)
            return dict(generation=None, data_root=str(root), recovery=dict(candidates=rows, selected=selected))

    @app.post('/api/recovery/select')
    def select(request: LibraryChoice):
        nonlocal selected
        with lock:
            row = checked.get(request.store)
            if (selected or (root / 'current.json').exists() or not row
                    or row['generation'] != request.generation or row['stamp'] != request.stamp
                    or _candidate(root, root / 'stores' / request.store) != row):
                raise HTTPException(409, '候选书库或活动指针已变化，请重新核对。')
            try:
                publish_first_pointer(root, request.store, request.generation)
            except FileExistsError as error:
                raise HTTPException(409, '已有活动指针，请重新启动。') from error
            except OSError as error:
                raise ValueError('无法保存书库选择，请检查空间和权限后重新核对。') from error
            selected = request.store
            return {'selected': selected}

    @app.post('/api/shutdown')
    def shutdown():
        app.state.shutdown.set()
        return {'ok': True}
