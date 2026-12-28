"""书库、阅读位置和书籍助手记录，原件继续保存在受管文档目录。"""


def create_tables(db):
    statements = '''
        CREATE TABLE IF NOT EXISTS books(
            id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id),
            title TEXT NOT NULL, author TEXT NOT NULL DEFAULT '', category_id TEXT REFERENCES categories(id),
            format TEXT NOT NULL CHECK(format IN ('txt','epub','pdf')), sha256 TEXT NOT NULL UNIQUE,
            status TEXT NOT NULL CHECK(status IN ('want','reading','read')), encoding TEXT NOT NULL DEFAULT '',
            data TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_books_category ON books(category_id,updated_at);
        CREATE TABLE IF NOT EXISTS book_marks(
            id TEXT PRIMARY KEY, book_id TEXT NOT NULL REFERENCES books(id), kind TEXT NOT NULL CHECK(kind IN ('bookmark','annotation')),
            data TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_book_marks_book ON book_marks(book_id,created_at);
        CREATE TABLE IF NOT EXISTS book_sessions(
            id TEXT PRIMARY KEY, book_id TEXT NOT NULL REFERENCES books(id), started_at TEXT NOT NULL,
            updated_at TEXT NOT NULL, duration_seconds INTEGER NOT NULL DEFAULT 0 CHECK(duration_seconds>=0)
        );
        CREATE INDEX IF NOT EXISTS ix_book_sessions_book ON book_sessions(book_id,updated_at);
        CREATE TABLE IF NOT EXISTS reading_journal(
            family TEXT NOT NULL CHECK(family IN ('novel','comic')), work_id TEXT NOT NULL,
            action TEXT NOT NULL CHECK(action IN ('place','reread','review','comic')),
            entry_id TEXT NOT NULL, stamp TEXT NOT NULL, location TEXT NOT NULL,
            seconds INTEGER NOT NULL DEFAULT 0 CHECK(seconds>=0),
            PRIMARY KEY(family,work_id,action,entry_id)
        ) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS ix_journal_work ON reading_journal(family,work_id,stamp);
        CREATE TABLE IF NOT EXISTS book_state_receipts(
            book_id TEXT NOT NULL REFERENCES books(id), request_id TEXT NOT NULL,
            payload_sha256 TEXT NOT NULL, state TEXT NOT NULL, created_at TEXT NOT NULL,
            PRIMARY KEY(book_id,request_id)
        );
        CREATE TABLE IF NOT EXISTS book_fonts(
            id TEXT PRIMARY KEY, name TEXT NOT NULL, format TEXT NOT NULL, path TEXT NOT NULL, sha256 TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS book_workbench_questions(
            id TEXT PRIMARY KEY, book_id TEXT NOT NULL REFERENCES books(id), data TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_book_workbench_questions ON book_workbench_questions(book_id,created_at,id);
    '''
    for statement in statements.split(';'):
        if statement.strip():
            db.execute(statement)


def interrupt_pending(db):
    import json
    from .store import dumps, now
    for key, raw in db.execute('SELECT id,data FROM book_workbench_questions').fetchall():
        data = json.loads(raw)
        if data.get('status') in ('preparing', 'running'):
            data.update(status='interrupted', error='上次问答已中断，已生成内容保留。', updated_at=now())
            db.execute('UPDATE book_workbench_questions SET data=? WHERE id=?', (dumps(data), key))
