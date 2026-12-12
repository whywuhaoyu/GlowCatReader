"""统一阅读工作台 v7 增量结构；保留 v6 资产与学习语义。"""


def create_tables(db):
    statements = '''
        CREATE TABLE IF NOT EXISTS workbench_reading(
            material_id TEXT PRIMARY KEY REFERENCES materials(id),
            version TEXT NOT NULL,page INTEGER NOT NULL,zoom REAL NOT NULL,
            scroll REAL NOT NULL,updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS workbench_annotations(
            id TEXT PRIMARY KEY,material_id TEXT NOT NULL REFERENCES materials(id),
            version TEXT NOT NULL,page INTEGER NOT NULL,quote TEXT NOT NULL,
            body TEXT NOT NULL,created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS workbench_questions(
            id TEXT PRIMARY KEY,material_id TEXT NOT NULL REFERENCES materials(id),
            data TEXT NOT NULL,remote_id TEXT,instance_id TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_workbench_questions_material
            ON workbench_questions(material_id,created_at);
        CREATE TABLE IF NOT EXISTS workbench_note_links(
            id TEXT PRIMARY KEY,note_id TEXT NOT NULL REFERENCES materials(id),
            material_id TEXT REFERENCES materials(id),source TEXT NOT NULL,created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_workbench_note_links_material ON workbench_note_links(material_id);
        CREATE TABLE IF NOT EXISTS workbench_requests(
            id TEXT PRIMARY KEY,fingerprint TEXT NOT NULL,result TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS workbench_materials(
            material_id TEXT NOT NULL REFERENCES materials(id),version TEXT NOT NULL,
            instance_id TEXT NOT NULL,remote_id TEXT NOT NULL,
            PRIMARY KEY(material_id,version,instance_id)
        );
    '''
    for statement in statements.split(';'):
        if statement.strip():
            db.execute(statement)


def interrupt_pending(db):
    """启动或恢复不把旧进程状态当作当前运行；已保存文字与引用原样保留。"""
    import json
    from .store import dumps, now
    for key, raw in db.execute('SELECT id,data FROM workbench_questions').fetchall():
        data = json.loads(raw)
        if data.get('status') in ('preparing', 'running'):
            data.update(status='interrupted', error='上次问答已中断，已生成内容保留。', updated_at=now())
            db.execute('UPDATE workbench_questions SET data=? WHERE id=?', (dumps(data), key))
