"""SQLite 与数据代次。每次操作短连接，恢复时不留下旧数据库连接。"""
import contextlib
import errno
import json
import os
from pathlib import Path
import sqlite3
import threading
import tempfile
from datetime import datetime, timezone
from uuid import uuid4, UUID


SCHEMA_VERSION = 10
def now():
    return datetime.now(timezone.utc).isoformat()


def uid():
    return str(uuid4())


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def download_storage_error(error):
    # 不输出数据库、缓存目录或系统异常原文，网络、解析错误仍由来源模块解释。
    if (isinstance(error, OSError) and error.errno == errno.ENOSPC or
            isinstance(error, sqlite3.Error) and getattr(error, 'sqlite_errorcode', None) == sqlite3.SQLITE_FULL):
        return '本机存储空间不足，请释放空间后重试。'
    if isinstance(error, sqlite3.OperationalError):
        return '暂时无法读写书库，请检查存储空间和访问权限后重试。'
    return ''


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.pending')
    with temporary.open('w', encoding='utf-8', newline='\n') as handle:
        handle.write(dumps(value))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


class LibraryChoiceRequired(ValueError):
    """没有活动指针，但存在待核对的历史目录。"""


def publish_first_pointer(root, name, generation):
    # 不替换核对期间其他实例刚刚发布的指针。
    pointer = root / 'current.json'
    value = {'store': name, 'generation': generation}
    if os.name == 'nt':
        # Windows 的 rename 遇到已存在的目标会失败。写入失败时仅保留本次独立的暂存文件。
        source = root / 'runtime' / ('current-' + uid() + '.json')
        atomic_json(source, value)
        source.rename(pointer)
    else:
        # POSIX rename 会覆盖已有文件。硬链接仅在目标不存在时生效。
        with tempfile.TemporaryDirectory(dir=root / 'runtime') as staging:
            source = Path(staging) / 'current.json'
            atomic_json(source, value)
            os.link(source, pointer)


class Store:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.maintenance = False
        # 仅约束后台取新任务。桌面端核实当前书库隐私前为 None，仅本地时为 False。
        self.background_online: bool | None = True
        self._pending_download_errors = set()
        pointer = self.root / 'current.json'
        libraries = self.root / 'stores'
        for name in ('logs', 'runtime', 'backups'):
            (self.root / name).mkdir(exist_ok=True)
        if pointer.is_symlink() or libraries.is_symlink() or libraries.resolve() != libraries:
            raise ValueError('书库目录或指针链接异常，未覆盖原有数据')
        existing = pointer.exists()
        if existing:
            previous = json.loads(pointer.read_text(encoding='utf-8'))
            selected = previous['store']
            if str(UUID(selected)) != selected:
                raise ValueError('数据目录标识无效，未覆盖原有数据')
            self.directory = libraries / selected
            if not self.database.is_file() or self.database.resolve() != self.database:
                raise ValueError('已有数据指针对应的数据库缺失。未建立空库，请恢复原数据目录或完整备份。')
        else:
            libraries.mkdir(exist_ok=True)
            if any(libraries.iterdir()):
                raise LibraryChoiceRequired('发现已有书库，请核对后选择。')
            selected = uid()
            # 未完成的初建留在运行目录，不作为可选的历史库，也不阻止下次重试。
            self.directory = self.root / 'runtime' / ('initial-' + selected)
            self.directory.mkdir()
        for name in ['assets', 'journal', 'imports']:
            (self.directory / name).mkdir(exist_ok=True)
        self._initialize()
        generation = self.generation()
        if not generation:
            raise ValueError('书库代次读取失败，未发布新指针')
        if not existing:
            self.directory = self.directory.rename(libraries / selected)
            publish_first_pointer(self.root, selected, generation)
        elif previous.get('generation') != generation:
            atomic_json(pointer, {'store': selected, 'generation': generation})

    @property
    def database(self):
        return self.directory / 'inkdesk.sqlite3'

    @contextlib.contextmanager
    def read(self):
        if self.maintenance:
            raise ValueError('正在恢复数据，请稍后再试')
        connection = sqlite3.connect(self.database, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA busy_timeout=15000')
        connection.execute('PRAGMA foreign_keys=ON')
        try:
            yield connection
        finally:
            connection.close()

    @contextlib.contextmanager
    def transaction(self, generation=None):
        with self.lock:
            if self.maintenance:
                raise ValueError('正在恢复数据，请稍后再试')
            connection = sqlite3.connect(self.database, timeout=15)
            connection.row_factory = sqlite3.Row
            connection.execute('PRAGMA busy_timeout=15000')
            connection.execute('PRAGMA foreign_keys=ON')
            try:
                if generation and self.meta(connection, 'generation') != generation:
                    raise ValueError('数据已恢复或重新载入，请刷新当前页面后再操作')
                connection.execute('BEGIN IMMEDIATE')
                yield connection
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()

    def record_download_error(self, queue, generation, stop, update):
        # 下载失败后，磁盘仍满时连失败状态也可能写不进去。只补写原任务的结果，
        # 不重新请求来源。等待期间放开库锁，任务撤销、换库和关机均可正常进行。
        key = (queue, threading.get_ident())
        try:
            while True:
                try:
                    with self.transaction(generation) as db:
                        update(db)
                    return
                except sqlite3.OperationalError:
                    with self.lock:
                        self._pending_download_errors.add(key)
                    if stop.wait(2):
                        return
                except ValueError:
                    # 已进入维护或书库代次变化，不能将旧任务结果带进新库。
                    return
        finally:
            with self.lock:
                self._pending_download_errors.discard(key)

    def check_download_writes(self, queue):
        with self.lock:
            if any(name == queue for name, _ in self._pending_download_errors):
                raise ValueError('下载结果暂时无法保存，请检查存储空间和访问权限。恢复后会自动核对。')

    def _initialize(self):
        with self.lock:
            with contextlib.closing(sqlite3.connect(self.database, timeout=15)) as wal_db:
                wal_db.execute('PRAGMA busy_timeout=15000')
                wal_db.execute('PRAGMA journal_mode=WAL')
                wal_db.execute('PRAGMA synchronous=NORMAL')
        with self.transaction() as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone():
                version = self.meta(db, 'schema_version')
                if version != SCHEMA_VERSION:
                    raise ValueError('数据库版本不兼容，未修改原数据')
            statements = '''
                CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS migrations(fingerprint TEXT PRIMARY KEY,created_at TEXT NOT NULL,report TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,kind TEXT NOT NULL,status TEXT NOT NULL,data TEXT NOT NULL,created_at TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS ix_jobs_parent ON jobs(json_extract(data,'$.parent_job'),kind);
                CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY,name TEXT NOT NULL,path TEXT NOT NULL,pages INTEGER NOT NULL DEFAULT 0,sha256 TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS user_preferences(key TEXT PRIMARY KEY,value TEXT NOT NULL,updated_at TEXT NOT NULL);
            '''
            for statement in statements.split(';'):
                if statement.strip():
                    db.execute(statement)
            version = self.meta(db, 'schema_version')
            if version and version != SCHEMA_VERSION:
                raise ValueError('数据库版本不兼容，未修改原数据')
            from .material_schema import create_tables as create_material_tables
            create_material_tables(db)
            from .workbench_schema import create_tables as create_workbench_tables, interrupt_pending
            create_workbench_tables(db)
            from .books_schema import create_tables as create_book_tables, interrupt_pending as interrupt_book_questions
            create_book_tables(db)
            from .comics import create_comic_tables
            create_comic_tables(db)
            from .online_schema import create_tables as create_online_tables
            create_online_tables(db)
            interrupt_book_questions(db)
            interrupt_pending(db)
            product = self.meta(db, 'product')
            if product is not None and product != 'InkDesk':
                raise ValueError('此数据目录属于其他应用')
            self.set_meta(db, 'product', 'InkDesk')
            if not self.meta(db, 'generation'):
                self.set_meta(db, 'generation', uid())
            if not self.meta(db, 'ai'):
                self.set_meta(db, 'ai', {'enabled': False, 'auto_apply': False, 'model': 'qwen3:4b'})
            db.execute("UPDATE jobs SET status='paused' WHERE status IN ('running','queued')")
            self.set_meta(db, 'schema_version', SCHEMA_VERSION)

    @staticmethod
    def meta(db, key):
        row = db.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
        value = json.loads(row[0]) if row else None
        if key == 'ai' and isinstance(value, dict):
            value['auto_apply'] = False
        return value

    @staticmethod
    def set_meta(db, key, value):
        if key == 'ai' and isinstance(value, dict):
            value = dict(value, auto_apply=False)
        db.execute('INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, dumps(value)))

    def generation(self):
        with self.transaction() as db:
            return self.meta(db, 'generation')
