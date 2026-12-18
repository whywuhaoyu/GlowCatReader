"""SQLite 与数据代次。每次操作短连接，恢复时不留下旧数据库连接。"""
import contextlib
import json
import os
from pathlib import Path
import sqlite3
import threading
from datetime import datetime, timezone
from uuid import uuid4, UUID


SCHEMA_VERSION = 10
def now():
    return datetime.now(timezone.utc).isoformat()


def uid():
    return str(uuid4())


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.pending')
    with temporary.open('w', encoding='utf-8', newline='\n') as handle:
        handle.write(dumps(value))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


class Store:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.maintenance = False
        pointer = self.root / 'current.json'
        if pointer.exists():
            selected = json.loads(pointer.read_text(encoding='utf-8'))['store']
            if str(UUID(selected)) != selected:
                raise ValueError('数据目录标识无效，未覆盖原有数据')
            if not (self.root / 'stores' / selected / 'inkdesk.sqlite3').is_file():
                raise ValueError('已有数据指针对应的数据库缺失。未建立空库，请恢复原数据目录或完整备份。')
        else:
            selected = uid()
            atomic_json(pointer, {'store': selected})
        self.directory = self.root / 'stores' / selected
        self.directory.mkdir(parents=True, exist_ok=True)
        for name in ['assets', 'journal', 'imports']:
            (self.directory / name).mkdir(exist_ok=True)
        for name in ['backups', 'logs', 'runtime']:
            (self.root / name).mkdir(exist_ok=True)
        self._initialize()
        atomic_json(pointer, {'store': selected, 'generation': self.generation()})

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
