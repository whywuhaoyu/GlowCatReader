"""学习资料 v6 结构；启动升级和备份恢复使用同一增量入口。"""


def create_tables(db):
    statements = '''
        CREATE TABLE IF NOT EXISTS categories(
            id TEXT PRIMARY KEY,
            parent_id TEXT REFERENCES categories(id),
            name TEXT NOT NULL,
            domain TEXT NOT NULL DEFAULT 'learning' CHECK(domain IN ('learning','books')),
            position INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS materials(
            id TEXT PRIMARY KEY,
            kind TEXT NOT NULL CHECK(kind IN ('document','note','video')),
            title TEXT NOT NULL,
            category_id TEXT REFERENCES categories(id),
            document_id TEXT REFERENCES documents(id),
            external_path TEXT,
            format TEXT NOT NULL,
            removed INTEGER NOT NULL DEFAULT 0 CHECK(removed IN (0,1)),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_materials_category_created ON materials(category_id,created_at);
        CREATE TABLE IF NOT EXISTS material_notes(
            material_id TEXT PRIMARY KEY REFERENCES materials(id),
            body TEXT NOT NULL,
            revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),
            format TEXT NOT NULL CHECK(format IN ('markdown','text'))
        );
        CREATE TABLE IF NOT EXISTS note_snapshots(
            material_id TEXT NOT NULL REFERENCES materials(id),
            revision INTEGER NOT NULL CHECK(revision>=0),
            document_id TEXT NOT NULL REFERENCES documents(id),
            PRIMARY KEY(material_id,revision)
        );
        CREATE TABLE IF NOT EXISTS video_progress(
            material_id TEXT PRIMARY KEY REFERENCES materials(id),
            position REAL NOT NULL DEFAULT 0 CHECK(position>=0),
            duration REAL NOT NULL DEFAULT 0 CHECK(duration>=0),
            updated_at TEXT NOT NULL
        );
    '''
    for statement in statements.split(';'):
        if statement.strip():
            db.execute(statement)
    if 'domain' not in {row[1] for row in db.execute('PRAGMA table_info(categories)')}:
        db.execute("ALTER TABLE categories ADD COLUMN domain TEXT NOT NULL DEFAULT 'learning' CHECK(domain IN ('learning','books'))")
        db.execute('DROP INDEX IF EXISTS ix_categories_sibling_name')
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_categories_domain_sibling_name ON categories(domain,COALESCE(parent_id,''),name)")
