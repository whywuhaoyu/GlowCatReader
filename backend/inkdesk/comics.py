"""漫画库与阅读状态。文件和网络来源仅由服务端解析，客户端只使用作品及章节 ID。"""
from base64 import b64decode
from collections import OrderedDict
import hashlib
from io import BytesIO
import json
from pathlib import PurePosixPath
import threading

from fastapi import Response
from PIL import Image, ImageOps

from .store import dumps, uid, now


def create_comic_tables(db):
    from .comic_network import create_network_schema
    db.execute("""CREATE TABLE IF NOT EXISTS comics(
        id TEXT PRIMARY KEY,title TEXT NOT NULL,author TEXT DEFAULT '',source TEXT DEFAULT 'local',
        source_key TEXT DEFAULT '',category TEXT DEFAULT '',group_name TEXT DEFAULT '',
        description TEXT DEFAULT '',tags TEXT DEFAULT '',favorite INTEGER DEFAULT 0,
        trashed INTEGER DEFAULT 0,status TEXT DEFAULT 'want',cover_chapter TEXT,cover_page INTEGER DEFAULT 0,
        progress TEXT DEFAULT '{}',settings TEXT DEFAULT '{}',seconds INTEGER DEFAULT 0,
        last_read TEXT DEFAULT '',created_at TEXT,updated_at TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS comic_chapters(
        id TEXT PRIMARY KEY,comic_id TEXT NOT NULL REFERENCES comics(id),title TEXT NOT NULL,
        position INTEGER NOT NULL,page_count INTEGER NOT NULL CHECK(page_count>0),
        locator TEXT NOT NULL,fingerprint TEXT DEFAULT '',is_read INTEGER DEFAULT 0,
        downloaded INTEGER DEFAULT 0,is_new INTEGER DEFAULT 0)""")
    db.execute('CREATE INDEX IF NOT EXISTS ix_comic_order ON comic_chapters(comic_id,position)')
    db.execute('CREATE INDEX IF NOT EXISTS ix_comic_fingerprint ON comic_chapters(fingerprint)')
    db.execute("""CREATE TABLE IF NOT EXISTS comic_bookmarks(
        id TEXT PRIMARY KEY,chapter_id TEXT NOT NULL REFERENCES comic_chapters(id),page INTEGER,
        offset REAL,note TEXT,created_at TEXT, UNIQUE(chapter_id,page))""")
    db.execute("""CREATE TABLE IF NOT EXISTS comic_visits(
        comic_id TEXT REFERENCES comics(id),chapter_id TEXT REFERENCES comic_chapters(id),
        page INTEGER,last_read TEXT,PRIMARY KEY(comic_id,chapter_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS comic_progress_receipts(
        comic_id TEXT NOT NULL REFERENCES comics(id),generation TEXT NOT NULL,request_id TEXT NOT NULL,
        payload_sha256 TEXT NOT NULL,PRIMARY KEY(comic_id,generation,request_id)) WITHOUT ROWID""")
    db.execute('''CREATE TABLE IF NOT EXISTS comic_covers(
        comic_id TEXT PRIMARY KEY REFERENCES comics(id), image BLOB NOT NULL)''')
    # 新表与旧版两列的上传图表分离，切换内页只改引用，上传图仍可取回。
    db.execute("""CREATE TABLE IF NOT EXISTS comic_cover_state(
        comic_id TEXT PRIMARY KEY REFERENCES comics(id) ON DELETE CASCADE,
        revision TEXT NOT NULL, mode TEXT NOT NULL, previous TEXT NOT NULL, previous_image BLOB)""")
    db.execute("""CREATE TABLE IF NOT EXISTS comic_bookmark_halves(
        mark_id TEXT PRIMARY KEY REFERENCES comic_bookmarks(id) ON DELETE CASCADE,
        half TEXT NOT NULL CHECK(half IN ('left','right')))""")
    if 'visit_half' not in {r[1] for r in db.execute('PRAGMA table_info(comic_chapters)')}:
        db.execute("ALTER TABLE comic_chapters ADD COLUMN visit_half TEXT")
    # 旧版本按四列写入 comic_visits，图内位置随章节保存以兼容旧版重开和快照恢复。
    if 'visit_offset' not in {r[1] for r in db.execute('PRAGMA table_info(comic_chapters)')}:
        db.execute('ALTER TABLE comic_chapters ADD COLUMN visit_offset REAL NOT NULL DEFAULT 0')
    if 'missing' not in {r[1] for r in db.execute('PRAGMA table_info(comic_chapters)')}:
        db.execute('ALTER TABLE comic_chapters ADD COLUMN missing INTEGER NOT NULL DEFAULT 0')
    if 'completed' not in {r[1] for r in db.execute('PRAGMA table_info(comics)')}:
        db.execute('ALTER TABLE comics ADD COLUMN completed INTEGER')
    create_network_schema(db)


def validate_comic_archive(db, files):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='comic_chapters'").fetchone():
        return
    for raw, count in db.execute('SELECT locator,page_count FROM comic_chapters'):
        loc = json.loads(raw)
        if loc.get('kind') not in ('local', 'copy', 'network', 'download') or count < 1:
            raise ValueError('漫画章节来源或页数无效')
        if loc['kind'] == 'download':
            path = PurePosixPath(loc.get('path', ''))
            if (len(path.parts) != 3 or path.parts[0] != 'comic-downloads' or path.stem != 'archive'
                    or str(path) in files and files[str(path)]['sha256'] != loc.get('sha256')):
                raise ValueError('下载漫画的文件位置或校验信息无效')
        if loc['kind'] == 'copy':
            path = loc.get('path', '')
            if (PurePosixPath(path).parent != PurePosixPath('assets/comics') or path not in files
                    or files[path]['sha256'] != loc.get('sha256')):
                raise ValueError('漫画入库文件缺失或损坏，请核对原文件')


def _bookmarks(db, key):
    return [dict(r) for r in db.execute("""SELECT b.*,p.half FROM comic_bookmarks b
        LEFT JOIN comic_bookmark_halves p ON p.mark_id=b.id
        JOIN comic_chapters c ON c.id=b.chapter_id WHERE c.comic_id=? ORDER BY c.position,b.page""", (key,))]


def _generation(body):
    generation = body.get('generation')
    if not isinstance(generation, str) or not generation.strip():
        raise ValueError('漫画阅读会话缺少书库代次，请刷新页面后重新打开漫画')
    return generation


def _chapter(db, key, chapter_id, page):
    row = db.execute('SELECT * FROM comic_chapters WHERE comic_id=? AND id=?', (key, chapter_id)).fetchone()
    if not row or not isinstance(page, int) or not 0 <= page < row['page_count']:
        raise ValueError('当前页不存在，请重新打开章节')
    return row


_COVER_COLUMNS = """
    COALESCE(v.revision,'original') AS cover_revision,
    COALESCE(v.mode,CASE WHEN u.comic_id IS NOT NULL THEN 'custom'
                         WHEN c.cover_chapter IS NOT NULL THEN 'page' ELSE 'original' END) AS cover_source,
    u.comic_id IS NOT NULL AS has_custom, c.cover_chapter IS NOT NULL AS has_cover_page,
    v.comic_id IS NOT NULL AS cover_previous"""
_COVER_JOINS = """ LEFT JOIN comic_cover_state v ON v.comic_id=c.id
    LEFT JOIN comic_covers u ON u.comic_id=c.id """


def _change_cover(db, key, body, custom):
    """在一次书库事务中切换来源并记住上一步。绝不从请求接收旧图片、文件路径或任意卷序。"""
    row = db.execute('SELECT c.cover_chapter,c.cover_page,' + _COVER_COLUMNS +
                     ' FROM comics c ' + _COVER_JOINS + ' WHERE c.id=? AND c.trashed=0', (key,)).fetchone()
    if not row:
        raise ValueError('漫画已移入回收站或不存在')
    if 'expected_cover_revision' in body and row['cover_revision'] != body['expected_cover_revision']:
        raise ValueError('漫画封面已变化，请重新打开后再试')
    before = dict(mode=row['cover_source'], chapter=row['cover_chapter'], page=row['cover_page'])
    chapter, page = before['chapter'], before['page']
    # 仅更换上传图时保存旧图字节。来回切换内页不拷贝图片。
    mode = body.get('cover_action')
    if custom is not None:
        mode = 'custom'
    elif 'cover_chapter' in body:
        mode, chapter, page = 'page', body['cover_chapter'], body.get('cover_page', 0)
    elif mode == 'restore':
        saved = db.execute('SELECT previous,previous_image FROM comic_cover_state WHERE comic_id=?', (key,)).fetchone()
        if not saved:
            raise ValueError('没有可恢复的上一步封面')
        prev = json.loads(saved[0])
        mode, chapter, page, custom = prev['mode'], prev['chapter'], prev['page'], saved[1]
    if mode == 'page':
        entry = _chapter(db, key, chapter, page)
        if not entry['downloaded'] and (entry['missing'] or json.loads(entry['locator']).get('revised')):
            raise ValueError('原内页已撤下或页序改变，没有完整离线副本。已保留当前封面。')
    elif mode == 'custom':
        if not row['has_custom'] and custom is None:
            raise ValueError('没有可恢复的上传图片')
    elif mode != 'original':
        raise ValueError('请选择有效的漫画封面来源')
    old_image = None
    if custom is not None:
        existing = db.execute('SELECT image FROM comic_covers WHERE comic_id=?', (key,)).fetchone()
        old_image = existing[0] if existing else None
    if (mode, chapter, page) == (before['mode'], before['chapter'], before['page']) and (
            custom is None or old_image == custom):
        return
    if custom is not None:
        db.execute('INSERT OR REPLACE INTO comic_covers(comic_id,image) VALUES(?,?)', (key, custom))
    db.execute('''INSERT OR REPLACE INTO comic_cover_state(comic_id,revision,mode,previous,previous_image)
                  VALUES(?,?,?,?,?)''', (key, uid(), mode, dumps(before), old_image))
    db.execute('UPDATE comics SET cover_chapter=?,cover_page=?,updated_at=? WHERE id=?', (chapter, page, now(), key))


def _shelf(db, store):
    from .comic_network import merge_ratings
    # 封面和统计信息放在一次查询中，列表不传输图片和整部漫画的页面索引。
    rows = db.execute("SELECT " + _COVER_COLUMNS + """,c.id,c.title,c.author,c.category,c.group_name,c.tags,c.source,s.source_id,json_extract(s.item,'$.rating') AS rating,
        json_extract(s.item,'$.mode') AS mode,
        c.favorite,c.trashed,c.completed,c.status,c.last_read,c.created_at,c.updated_at,c.seconds,c.progress,
        COALESCE(SUM(NOT h.missing),0) AS count,COALESCE(SUM(h.is_read AND NOT h.missing),0) AS read_count,
        COALESCE(SUM(h.is_new AND NOT h.missing),0) AS new_count,COALESCE(SUM(h.downloaded),0) AS downloads,
        COALESCE(SUM(h.missing),0) AS withdrawn,COALESCE(SUM(h.missing AND h.downloaded),0) AS archived_downloads,
        MAX(CASE WHEN h.id=json_extract(c.progress,'$.chapter_id') THEN h.title END) AS current_title,
        MAX(CASE WHEN h.id=json_extract(c.progress,'$.chapter_id') THEN h.missing ELSE 0 END) AS current_missing,
        MAX(CASE WHEN c.source!='network' AND json_extract(h.locator,'$.kind')!=c.source THEN 1 ELSE 0 END) AS mixed_source
        FROM comics c """ + _COVER_JOINS + """ LEFT JOIN comic_subscriptions s ON s.comic_id=c.id
        LEFT JOIN comic_chapters h ON c.id=h.comic_id GROUP BY c.id
        ORDER BY c.last_read DESC,c.created_at DESC""")
    items = merge_ratings(db,[dict(row) for row in rows])
    for item in items:
        item['progress'] = json.loads(item['progress'])
        if item['status'] == 'done' and item['read_count'] < item['count']:
            item['status'] = 'reading'
    return {'items': items, 'folders': store.meta(db, 'comic_folders') or {'category': [], 'group_name': []}}


def _visible_missing(db, missing, private):
    from . import source_policy as policy
    from .comic_network import merge_ratings
    if not missing:
        return []
    prefs = policy.settings(db)
    works = policy.mapping(prefs,'works')
    visible, hidden = {}, set()
    for row in merge_ratings(db,missing):
        work = policy.mapping(works,row['comic_id'])
        restricted = row.get('rating') == 'adult'
        personal = work.get('private') or work.get('hideTitle')
        allowed = (personal or restricted) if private else not (personal or restricted and prefs.get('separate') is not False)
        if allowed and (not restricted or prefs.get('showAdult') is True):
            visible[row['path']] = row
        else:
            hidden.add(row['path'])
    # 若一个路径由多部作品共用，不能通过可见的作品带出另一部的隐藏目录。
    return [row for path,row in visible.items() if path not in hidden]


def register_comics(app, store, backups):
    from .comic_local import register_local, read_local, linked_usage
    from .comic_network import register_network, download_files, require_display, merge_ratings
    register_local(app, store)
    network = register_network(app, store)
    from .comic_storage import register_storage
    register_storage(app, store, network)
    covers, cover_lock = OrderedDict(), threading.Lock()

    @app.get('/api/comics')
    def shelf():
        with store.transaction() as db:
            return _shelf(db, store)

    @app.post('/api/comics/health')
    def health(body: dict):
        from .library_health import comic_health
        return comic_health(store, body.get('id'), _generation(body))

    @app.get('/api/comics/detail/{key}')
    def detail(key: str):
        with store.transaction() as db:
            row = db.execute('SELECT * FROM comics WHERE id=? AND trashed=0', (key,)).fetchone()
            if not row:
                raise ValueError('漫画已移入回收站或不存在')
            item = dict(row)
            item.pop('source_key')
            item.update(dict(db.execute('SELECT ' + _COVER_COLUMNS + ' FROM comics c ' + _COVER_JOINS +
                                        ' WHERE c.id=?', (key,)).fetchone()))
            if item['source'] == 'network':
                from . import source_policy
                sub = db.execute('''SELECT c.data,s.item FROM comic_subscriptions s
                    JOIN comic_sources c ON s.source_id=c.id WHERE s.comic_id=?''', (key,)).fetchone()
                if sub:
                    src, meta = (json.loads(v) for v in sub)
                    capability = source_policy.metadata(src, 'comic', source_policy.settings(db))
                    item.update(source_id=src['id'],source_name=src['name'],source_enabled=src['enabled'],
                                rating=meta.get('rating') or capability['rating'],mode=meta.get('mode'),
                                language=meta.get('language') or capability['language'],version=meta.get('version',''))
            merge_ratings(db,[item])
            item['progress'] = json.loads(item['progress'])
            item['settings'] = {**(store.meta(db, 'comic_reader') or {}), **json.loads(item['settings'])}
            item['chapters'] = [dict(r) for r in db.execute("""SELECT id,title,position,page_count,is_read,
                downloaded,is_new,missing,json_extract(locator,'$.kind') AS source,
                coalesce(json_extract(locator,'$.revised'),0) AS revised
                FROM comic_chapters WHERE comic_id=? ORDER BY position""", (key,))]
            # 换源必须按稳定 ID 找到原话，目录重排或撤下后也保留原有位置。
            current = next((ch for ch in item['chapters'] if ch['id'] == item['progress'].get('chapter_id')), None)
            item['current_title'] = current['title'] if current else None
            item['current_missing'] = current['missing'] if current else 0
            if item['status'] == 'done' and any(not ch['missing'] and not ch['is_read'] for ch in item['chapters']):
                item['status'] = 'reading'
            item['bookmarks'] = _bookmarks(db, key)
            item['history'] = [dict(r) for r in db.execute("""SELECT v.*,h.visit_offset AS offset,h.visit_half AS half
                FROM comic_visits v JOIN comic_chapters h ON h.id=v.chapter_id AND h.comic_id=v.comic_id
                WHERE v.comic_id=? ORDER BY v.last_read DESC""", (key,))]
            if item['source'] != 'network':
                item['requires_relink'] = bool(db.execute(
                    "SELECT 1 FROM comic_chapters WHERE comic_id=? AND json_extract(locator,'$.requires_relink')=1 LIMIT 1",
                    (key,)).fetchone())
                item['locations'] = [r[0] for r in db.execute(
                    "SELECT DISTINCT json_extract(locator,'$.path') FROM comic_chapters WHERE comic_id=?", (key,))]
            return item

    def read(raw, index, purpose='read'):
        loc = json.loads(raw)
        if loc['kind'] in ('network', 'download'):
            return network.read_page(loc, index, purpose=purpose)
        return read_local(store, loc, index)

    @app.get('/api/comics/chapters/{chapter_id}/pages/{index}')
    def page(chapter_id: str, index: int, thumbnail: bool = False):
        with store.transaction() as db:
            row = db.execute("""SELECT h.locator,h.comic_id FROM comic_chapters h JOIN comics c ON h.comic_id=c.id
                WHERE h.id=? AND c.trashed=0 AND ? BETWEEN 0 AND h.page_count-1""", (chapter_id, index)).fetchone()
            if not row:
                raise ValueError('该漫画页面不存在')
            require_display(db, row['comic_id'])
        if thumbnail:
            loc = json.loads(row[0])
            # 目录预览只读取本地副本或已浏览的网络缓存，不能顺带下载整话。
            image = network.read_page(loc, index, cached_only=True) if loc['kind'] == 'network' else read(row[0], index)
            if image is None:
                return Response(status_code=404, headers={'Cache-Control': 'no-store'})
            with Image.open(BytesIO(image[0])) as im:
                im.draft('RGB', (220, 320))
                preview = im.crop((0, 0, im.width, max(1, int(im.width * 1.5)))) if im.height > im.width * 1.85 else im
                preview.thumbnail((220, 320))
                out = BytesIO()
                ImageOps.exif_transpose(preview).convert('RGB').save(out, 'JPEG', quality=80)
            return Response(out.getvalue(), media_type='image/jpeg', headers={'Cache-Control': 'private, no-store'})
        data, mime = read(row[0], index)
        return Response(data, media_type=mime, headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})

    @app.get('/api/comics/cover/{key}')
    def cover(key: str):
        with store.read() as db:
            require_display(db, key, cover=True)
            state = db.execute('SELECT ' + _COVER_COLUMNS + ' FROM comics c ' + _COVER_JOINS +
                               ' WHERE c.id=?', (key,)).fetchone()
            if not state:
                raise ValueError('漫画已不存在')
            mode = state['cover_source']
            custom = (db.execute('SELECT image FROM comic_covers WHERE comic_id=?', (key,)).fetchone()
                      if mode in (None, 'custom') else None)
            if custom:
                return Response(custom[0], media_type='image/jpeg', headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})
            row = db.execute("""SELECT h.id,h.locator,
                CASE WHEN ? THEN c.cover_page ELSE 0 END, c.updated_at,h.fingerprint
                FROM comics c JOIN comic_chapters h ON h.comic_id=c.id WHERE c.id=?
                AND (h.downloaded=1 OR (h.missing=0 AND NOT coalesce(json_extract(h.locator,'$.revised'),0)))
                AND (? OR (h.id=c.cover_chapter AND c.cover_page BETWEEN 0 AND h.page_count-1))
                ORDER BY h.missing,h.position LIMIT 1""", (mode == 'page', key, mode != 'page')).fetchone()
            if not row:
                raise ValueError('尚无封面')
            identity = (store.directory, key, row[0], row[2], row[3], row[4], hashlib.sha256(row[1].encode()).digest())
        with cover_lock:
            cached = covers.get(identity)
        if not cached:
            data, _ = read(row[1], row[2], 'cover')
            with Image.open(BytesIO(data)) as im:
                im.draft('RGB', (360, 540))
                if im.height > im.width * 2:
                    im = im.crop((0, 0, im.width, int(im.width * 1.5)))
                im.thumbnail((360, 540))
                buf = BytesIO()
                ImageOps.exif_transpose(im).convert('RGB').save(buf, 'JPEG', quality=84)
                cached = buf.getvalue()
            with cover_lock:
                covers[identity] = cached
                if len(covers) > 128:
                    covers.popitem(last=False)
        with store.read() as db:
            require_display(db, key, cover=True)
        return Response(cached, media_type='image/jpeg', headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})

    @app.get('/api/comics/settings')
    def default_layout():
        with store.read() as db:
            return {'reader': store.meta(db, 'comic_reader') or {}}

    @app.post('/api/comics/settings')
    def settings(body: dict):
        if not isinstance(body.get('reader'), dict):
            raise ValueError('阅读选项格式无效')
        with store.transaction(_generation(body)) as db:
            store.set_meta(db, 'comic_reader', body['reader'])
        return {'ok': True}

    def folder_exists(db, field, names, name):
        # 漫画详情中填写的分类不一定登记在独立目录中。
        return name in names or bool(db.execute(
            f'SELECT 1 FROM comics WHERE {field}=? AND trashed=0 LIMIT 1', (name,)).fetchone())

    @app.post('/api/comics/folders')
    def folder(body: dict):
        kind, name = body.get('kind'), str(body.get('name') or '').strip()
        previous = body.get('previous') or ''
        if kind not in ('category', 'group_name') or not name or len(name) > 200:
            raise ValueError('请输入 1 至 200 个字符的分类或分组名称')
        with store.transaction() as db:
            groups = store.meta(db, 'comic_folders') or {'category': [], 'group_name': []}
            names = groups[kind]
            if previous and (not isinstance(previous, str) or not folder_exists(db, kind, names, previous)):
                raise ValueError('原分类或分组已变化，请刷新后再试')
            if name == previous:
                return {'ok': True}
            if folder_exists(db, kind, names, name):
                raise ValueError('名称已存在')
            if previous:
                db.execute(f'UPDATE comics SET {kind}=? WHERE {kind}=?', (name, previous))
            if previous in names:
                names[names.index(previous)] = name
            else:
                names.append(name)
            store.set_meta(db, 'comic_folders', groups)
        return {'ok': True}

    @app.post('/api/comics/edit')
    def edit(body: dict):
        ids = body.get('ids')
        if not isinstance(ids, list) or not ids or not all(isinstance(key, str) for key in ids):
            raise ValueError('请先选择漫画')
        changes = {}
        custom = None
        if body.get('custom_cover'):
            try:
                if len(body['custom_cover']) > 1500000:
                    raise ValueError
                with Image.open(BytesIO(b64decode(body['custom_cover'], validate=True))) as im:
                    if im.width > 1024 or im.height > 1024:
                        raise ValueError
                    buf = BytesIO()
                    im.convert('RGB').save(buf, 'JPEG', quality=90)
                    custom = buf.getvalue()
            except (ValueError, OSError, TypeError) as exc:
                raise ValueError('无法识别封面图片，请重新选择') from exc
        for field in ('title', 'author', 'description', 'category', 'group_name', 'tags', 'status'):
            if field in body:
                changes[field] = str(body[field]).strip()
        if changes.get('title') == '' or changes.get('status', 'want') not in ('want', 'reading', 'done'):
            raise ValueError('请核对漫画名称和阅读状态')
        if 'completed' in body:
            if body['completed'] not in (None, 0, 1):
                raise ValueError('请选择有效的连载状态')
            changes['completed'] = body['completed']
        for field in ('favorite', 'trashed'):
            if field in body:
                changes[field] = int(bool(body[field]))
        cover_changes = sum((custom is not None, 'cover_chapter' in body, 'cover_action' in body))
        if cover_changes > 1:
            raise ValueError('请一次选择一种漫画封面来源')
        with store.transaction(_generation(body) if cover_changes else body.get('generation')) as db:
            for key in set(ids):
                for field in ('category', 'group_name'):
                    if field not in changes:
                        continue
                    old = db.execute(f'SELECT {field} FROM comics WHERE id=?', (key,)).fetchone()
                    if old and old[0] == changes[field]:
                        continue
                    if len(changes[field]) > 200:
                        raise ValueError('漫画分类或分组名称不能超过 200 个字符')
                    if old and len(old[0] or '') > 200 and 'title' not in changes:
                        raise ValueError('原分类或分组超过 200 个字符，无法安全撤销。请先在漫画资料中修改名称，本次未移动。')
                if cover_changes:
                    _change_cover(db, key, body, custom)
                if 'status' in changes and changes['status'] != 'reading':
                    done = int(changes['status'] == 'done')
                    db.execute('UPDATE comic_chapters SET is_read=?,is_new=CASE WHEN ? THEN 0 ELSE is_new END WHERE comic_id=? AND missing=0',
                               (done, done, key))
                if changes:
                    fields = ','.join(f'{k}=?' for k in changes)
                    if not db.execute(f'UPDATE comics SET {fields} WHERE id=?', (*changes.values(), key)).rowcount:
                        raise ValueError('漫画已不存在')
                    if changes.get('favorite') == 0:
                        # 取消追更只影响未来的新话，不触碰已有任务和文件。
                        db.execute('UPDATE comic_subscriptions SET auto=0 WHERE comic_id=?', (key,))
        return {'ok': True}

    @app.post('/api/comics/delete-organization')
    def delete_organization(body: dict):
        field = body.get('field')
        name = str(body.get('name') or '').strip()
        if field not in ('category', 'group_name') or not name:
            raise ValueError('请选择要删除的分类或分组')
        if len(name) > 200:
            raise ValueError('原分类或分组超过 200 个字符，无法安全撤销。请先在漫画资料中修改名称，本次未删除。')
        with store.transaction() as db:
            rows = db.execute(f'SELECT id,{field} FROM comics WHERE {field}=? AND trashed=0', (name,)).fetchall()
            previous = {row['id']: row[field] for row in rows}
            groups = store.meta(db, 'comic_folders') or {'category': [], 'group_name': []}
            names = groups[field]
            removed = None
            if name in names:
                removed = {'name': name, 'position': names.index(name)}
                names.remove(name)
                store.set_meta(db, 'comic_folders', groups)
            elif not previous:
                raise ValueError('分类或分组已变化，请刷新后再试')
            if previous:
                db.execute(f'UPDATE comics SET {field}=? WHERE {field}=? AND trashed=0', ('', name))
        return {'ok': True, 'affected': len(previous), 'previous': previous, 'removed': removed}

    @app.post('/api/comics/undo-organization')
    def undo_organization(body: dict):
        field, target = body.get('field'), body.get('target')
        previous, removed = body.get('previous'), body.get('removed')
        if (field not in ('category', 'group_name') or not isinstance(target, str)
                or not isinstance(previous, dict) or not (previous or removed)):
            raise ValueError('请选择要撤销的漫画整理记录')
        with store.transaction() as db:
            if removed is not None:
                if not isinstance(removed, dict):
                    raise ValueError('原目录记录无效')
                name, position = removed.get('name'), removed.get('position')
                if (target or not isinstance(name, str) or not name.strip() or len(name) > 200
                        or type(position) is not int or position < 0 or any(old != name for old in previous.values())):
                    raise ValueError('原目录记录无效')
                groups = store.meta(db, 'comic_folders') or {'category': [], 'group_name': []}
                if folder_exists(db, field, groups[field], name):
                    raise ValueError('已存在同名分类或分组，无法撤销')
                groups[field].insert(min(position, len(groups[field])), name)
                store.set_meta(db, 'comic_folders', groups)
            for key, value in previous.items():
                if not isinstance(value, str) or len(value) > 200:
                    raise ValueError('原分类或分组无效')
                if not db.execute(f'UPDATE comics SET {field}=? WHERE id=? AND {field}=? AND trashed=0',
                                  (value, key, target)).rowcount:
                    raise ValueError('漫画或归类已变化，请刷新后再整理')
        return {'ok': True}

    @app.post('/api/comics/chapters/mark')
    def mark(body: dict):
        key = body.get('id')
        with store.transaction(_generation(body)) as db:
            for chapter in body.get('chapters', []):
                row = _chapter(db, key, chapter, 0)
                clause = 'missing=0 AND position<=?' if body.get('through') else 'id=?'
                done = int(bool(body.get('read')))
                db.execute(f'UPDATE comic_chapters SET is_read=?,is_new=CASE WHEN ? THEN 0 ELSE is_new END WHERE comic_id=? AND {clause}',
                           (done, done, key, row['position'] if body.get('through') else chapter))
            remaining = db.execute('SELECT COUNT(*) FROM comic_chapters WHERE comic_id=? AND missing=0 AND is_read=0', (key,)).fetchone()[0]
            db.execute('UPDATE comics SET status=? WHERE id=?', ('reading' if remaining else 'done', key))
        return {'ok': True}

    @app.post('/api/comics/progress')
    def progress(body: dict):
        key, chapter, index = body.get('id'), body.get('chapter_id'), body.get('page')
        generation, request_id = _generation(body), body.get('request_id')
        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 128:
            raise ValueError('漫画进度批次无效，请刷新页面后重新打开漫画')
        digest = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        with store.transaction(generation) as db:
            receipt = db.execute("""SELECT payload_sha256 FROM comic_progress_receipts
                WHERE comic_id=? AND generation=? AND request_id=?""", (key, generation, request_id)).fetchone()
            if receipt:
                if receipt[0] != digest:
                    raise ValueError('同一漫画进度批次的内容不一致，请重新打开漫画')
                return {'ok': True}
            row = _chapter(db, key, chapter, index)
            position = dict(chapter_id=chapter, page=index, offset=max(0, min(1, float(body.get('offset', 0)))))
            if body.get('half') in ('left', 'right'):
                position['half'] = body['half']
            stamp = now()
            finished = body.get('finished') is True
            db.execute('UPDATE comic_chapters SET is_new=0,is_read=MAX(is_read,?),visit_offset=?,visit_half=? WHERE id=?',
                       (int(finished), position['offset'], position.get('half'), chapter))
            # 重读时保留逐话标记。只有新读完最后一话或补齐最后一条未读记录才自动完成。
            complete = finished and not row['missing'] and not db.execute("""SELECT 1 FROM comic_chapters WHERE comic_id=? AND missing=0
                AND (is_read=0 OR (? AND position>?)) LIMIT 1""", (key, row['is_read'], row['position'])).fetchone()
            settings = dumps(body['settings']) if isinstance(body.get('settings'), dict) else None
            updated = db.execute("""UPDATE comics SET progress=?,last_read=?,seconds=seconds+?,
                status=CASE WHEN ? THEN 'done' WHEN status='want' THEN 'reading' ELSE status END,
                settings=COALESCE(?,settings) WHERE id=? AND trashed=0""",
                (dumps(position), stamp, max(0, int(body.get('seconds', 0))), complete, settings, key))
            if not updated.rowcount:
                raise ValueError('漫画已移入回收站或不存在，请重新打开漫画')
            db.execute('INSERT OR REPLACE INTO comic_visits VALUES(?,?,?,?)', (key, chapter, index, stamp))
            seconds = max(0, int(body.get('seconds', 0)))
            if seconds:
                from .reading_journal import record_comic
                record_comic(db, key, stamp, seconds, body.get('active_seconds'))
            db.execute('INSERT INTO comic_progress_receipts VALUES(?,?,?,?)', (key, generation, request_id, digest))
        return {'ok': True}

    @app.post('/api/comics/bookmarks')
    def bookmarks(body: dict):
        key = body.get('id')
        with store.transaction(_generation(body)) as db:
            if body.get('remove_id'):
                removed = db.execute("""DELETE FROM comic_bookmarks WHERE id=? AND note=?
                    AND chapter_id IN (SELECT id FROM comic_chapters WHERE comic_id=?)""",
                    (body['remove_id'], body.get('note', ''), key))
                if not removed.rowcount:
                    raise ValueError('书签或备注已变化，请重新打开漫画后核对')
            else:
                chapter, index = body.get('chapter_id'), body.get('page')
                _chapter(db, key, chapter, index)
                db.execute("""INSERT INTO comic_bookmarks VALUES(?,?,?,?,?,?) ON CONFLICT(chapter_id,page)
                    DO UPDATE SET offset=excluded.offset,note=excluded.note""",
                    (uid(), chapter, index, body.get('offset', 0), str(body.get('note', '')), now()))
                # 旧客户端、笔记中心只改备注时原来的半页仍然有效。
                if 'half' in body:
                    mark_id = db.execute("SELECT id FROM comic_bookmarks WHERE chapter_id=? AND page=?",
                                         (chapter, index)).fetchone()[0]
                    if body['half'] in ('left', 'right'):
                        db.execute("INSERT OR REPLACE INTO comic_bookmark_halves VALUES(?,?)",
                                   (mark_id, body['half']))
                    else:
                        db.execute("DELETE FROM comic_bookmark_halves WHERE mark_id=?", (mark_id,))
            return {'bookmarks': _bookmarks(db, key)}

    @app.get('/api/comics/storage')
    def storage(private: bool = False):
        def total(folder):
            return sum(f.stat().st_size for f in folder.rglob('*') if f.is_file() and not f.is_symlink())
        with store.read() as db:
            refs = [dict(json.loads(raw),comic_id=key,source_id=sid,rating=rating)
                    for key,raw,sid,rating in db.execute("""SELECT h.comic_id,h.locator,s.source_id,json_extract(s.item,'$.rating')
                        FROM comic_chapters h LEFT JOIN comic_subscriptions s ON s.comic_id=h.comic_id
                        WHERE json_extract(h.locator,'$.kind')='local'""")]
            usage = linked_usage(refs)
            usage['missing'] = _visible_missing(db,usage['missing'],private)
        with cover_lock:
            cover_size = sum(map(len, covers.values()))
        return {**usage, 'copies': total(store.directory / 'assets/comics'),
                'downloads': sum(p.stat().st_size for p in download_files(store).values()), 'cache': network.cache_size,
                'covers': cover_size}

    @app.post('/api/comics/cache/clear')
    def clear_cache():
        network.clear_cache()
        with cover_lock:
            covers.clear()
        return {'ok': True}

    @app.post('/api/comics/export')
    def export(body: dict):
        with network.pause_writes():
            return backups.export_comics(body.get('linked') is True)

    return network
