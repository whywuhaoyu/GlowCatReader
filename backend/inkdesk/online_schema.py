"""网络书目独立于本地原件表。章节身份跟随站内链接，阅读位置不依赖目录顺序。"""
import json
from uuid import UUID
from . import source_import, source_rules, novel_sources
from .comic_net_sources import digest
from .store import dumps


def create_tables(db):
    source_import.create_tables(db)
    db.execute('''CREATE TABLE IF NOT EXISTS online_books(
        id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES novel_sources(id),
        url TEXT NOT NULL, title TEXT NOT NULL, author TEXT NOT NULL, description TEXT NOT NULL, cover TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'want', position TEXT NOT NULL DEFAULT '{}', settings TEXT NOT NULL DEFAULT '{}',
        duration INTEGER NOT NULL DEFAULT 0, opened TEXT NOT NULL DEFAULT '', removed TEXT NOT NULL DEFAULT '',
        checked TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '', follow INTEGER NOT NULL DEFAULT 0,
        created TEXT NOT NULL, updated TEXT NOT NULL, UNIQUE(source_id,url))''')
    db.execute('''CREATE TABLE IF NOT EXISTS online_chapters(
        book_id TEXT NOT NULL REFERENCES online_books(id), id TEXT NOT NULL, url TEXT NOT NULL, title TEXT NOT NULL,
        ordinal INTEGER NOT NULL, is_new INTEGER DEFAULT 0, missing INTEGER DEFAULT 0,
        content TEXT, checksum TEXT, PRIMARY KEY(book_id,id))''')
    db.execute('CREATE INDEX IF NOT EXISTS ix_online_ordinal ON online_chapters(book_id,ordinal)')
    db.execute('''CREATE TABLE IF NOT EXISTS online_marks(
        id TEXT PRIMARY KEY, book_id TEXT NOT NULL, chapter_id TEXT NOT NULL, offset INTEGER NOT NULL,
        kind TEXT NOT NULL, title TEXT NOT NULL, quote TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL,
        FOREIGN KEY(book_id,chapter_id) REFERENCES online_chapters(book_id,id))''')
    db.execute('''CREATE TABLE IF NOT EXISTS online_receipts(
        book_id TEXT NOT NULL REFERENCES online_books(id), request_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
        PRIMARY KEY(book_id,request_id))''')
    db.execute('''CREATE TABLE IF NOT EXISTS online_sessions(
        book_id TEXT NOT NULL REFERENCES online_books(id), id TEXT NOT NULL, started_at TEXT NOT NULL,
        updated_at TEXT NOT NULL, duration_seconds INTEGER NOT NULL, PRIMARY KEY(book_id,id))''')
    db.execute('''CREATE TABLE IF NOT EXISTS online_downloads(
        book_id TEXT NOT NULL, chapter_id TEXT NOT NULL, status TEXT NOT NULL, ticket TEXT NOT NULL DEFAULT '',
        error TEXT NOT NULL DEFAULT '', updated TEXT NOT NULL, PRIMARY KEY(book_id,chapter_id),
        FOREIGN KEY(book_id,chapter_id) REFERENCES online_chapters(book_id,id))''')


def validate(db, *, allow_damaged=False):
    issues = []
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='novel_sources'").fetchone():
        return issues
    from .backup_validation import require
    sources = {}
    for key, raw in db.execute('SELECT id,data FROM novel_sources'):
        source = json.loads(raw)
        if key in novel_sources.BUILTINS:
            expected = dict(novel_sources.BUILTINS[key], enabled=bool(source.get('enabled')))
        else:
            require(str(UUID(key)) == key, '小说来源标识不合法')
            expected = dict(source_rules.normalize(source['rules']), id=key, enabled=bool(source.get('enabled')),
                            allow_download=bool(source.get('allow_download')))
        require(expected == source, '小说书源数据与规则不一致')
        sources[key] = expected
    for key, sid, url, cover, state, settings, status in db.execute(
            'SELECT id,source_id,url,cover,position,settings,status FROM online_books ORDER BY id'):
        require(key.startswith('web-') and str(UUID(key[4:])) == key[4:] and sid in sources, '网络书籍标识或来源无效')
        require(status in ('reading','want','read') and isinstance(json.loads(settings), dict), '网络书籍状态无效')
        require(source_rules.public_url(url, sources[sid]['url']) == url, '小说地址不合法')
        if cover:
            source_rules.image_url(sources[sid], url, cover)
        position = json.loads(state)
        require(isinstance(position, dict) and type(position.get('offset',0)) is int and position.get('offset',0) >= 0,
                '网络书籍阅读位置无效')
        if 'anchor' in position:
            anchor = position['anchor']
            require(isinstance(anchor,dict) and set(anchor)=={'before','after'} and
                    all(isinstance(anchor[field],str) and len(anchor[field]) <= size
                        for field,size in [('before',24),('after',32)]), '网络书籍定位原文无效')
        found, count = False, 0
        for cid, link, ordinal, text, checksum in db.execute(
                'SELECT id,url,ordinal,content,checksum FROM online_chapters WHERE book_id=? ORDER BY ordinal',(key,)):
            require(cid == digest(link) and source_rules.public_url(link,url) == link and ordinal == count, '网络章节身份或顺序错误')
            if text is not None or checksum is not None:
                # 只保全仍能完整读取的正文。缺件、结构错误和非法摘要不放行。
                require(isinstance(text, str) and 0 < len(text) <= source_rules.MAX_TEXT
                        and isinstance(checksum, str) and len(checksum) == 64
                        and all(c in '0123456789abcdef' for c in checksum), '离线正文校验失败')
                actual = digest(text)
                if actual != checksum:
                    require(allow_damaged, '离线正文校验失败')
                    issues.append({'kind': 'online_chapter', 'status': 'changed', 'book_id': key,
                                   'chapter_id': cid, 'ordinal': ordinal, 'expected_sha256': checksum,
                                   'actual_sha256': actual})
            found |= cid == position.get('chapter_id')
            count += 1
        require(count > 0 and (not position or found), '网络小说目录缺失或阅读位置已失效')
    for kind, offset in db.execute('SELECT kind,offset FROM online_marks'):
        require(kind in ('bookmark','annotation') and type(offset) is int and offset >= 0, '网络小说笔记无效')
    for status, content in db.execute('''SELECT d.status,c.content IS NOT NULL FROM online_downloads d
            JOIN online_chapters c ON c.book_id=d.book_id AND c.id=d.chapter_id'''):
        require(status in ('waiting','running','paused','failed','done') and (status!='done' or content), '网络小说下载状态无效')
    return issues


def restore(db):
    for key, raw in list(db.execute('SELECT id,data FROM novel_sources')):
        src = json.loads(raw)
        src.update(enabled=False, allow_download=novel_sources.BUILTINS.get(key,{}).get('allow_download', False))
        db.execute('UPDATE novel_sources SET data=? WHERE id=?', (dumps(src),key))
    db.execute("UPDATE online_downloads SET status='paused',ticket='' WHERE status IN ('waiting','running')")
    db.execute("UPDATE online_books SET follow=0")
    db.execute('DELETE FROM source_tests')
    db.execute("UPDATE meta SET value='false' WHERE key='novel_scheduled'")
