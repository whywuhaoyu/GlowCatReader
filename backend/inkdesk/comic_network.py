"""漫画来源、网络阅读、离线队列与增量追更。"""
from collections import OrderedDict
from types import SimpleNamespace
from contextlib import contextmanager
from datetime import datetime, timezone
from io import BytesIO
import json
import shutil
from pathlib import Path
import threading
import time
from uuid import UUID

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from .store import uid, now, dumps, atomic_json
from . import comic_net_sources as net


def create_network_schema(db):
    from . import comic_volumes
    comic_volumes.create_tables(db)
    db.execute('''CREATE TABLE IF NOT EXISTS comic_sources(
        id TEXT PRIMARY KEY, data TEXT NOT NULL, priority INTEGER NOT NULL,
        checked TEXT DEFAULT '', error TEXT DEFAULT '')''')
    db.execute('''CREATE TABLE IF NOT EXISTS comic_subscriptions(
        comic_id TEXT PRIMARY KEY REFERENCES comics(id) ON DELETE CASCADE, source_id TEXT NOT NULL,
        item TEXT NOT NULL, auto INTEGER DEFAULT 0, checked TEXT DEFAULT '', error TEXT DEFAULT '')''')
    if 'last_success' not in {r[1] for r in db.execute('PRAGMA table_info(comic_subscriptions)')}:
        db.execute("ALTER TABLE comic_subscriptions ADD COLUMN last_success TEXT NOT NULL DEFAULT ''")
        db.execute("UPDATE comic_subscriptions SET last_success=checked WHERE error='' AND checked IS NOT NULL")
    db.execute('''CREATE TABLE IF NOT EXISTS comic_downloads(
        chapter_id TEXT PRIMARY KEY REFERENCES comic_chapters(id) ON DELETE CASCADE,
        status TEXT NOT NULL, done INTEGER DEFAULT 0, size INTEGER DEFAULT 0,
        error TEXT DEFAULT '', updated TEXT NOT NULL)''')
    for src in net.BUILTINS:
        old = db.execute('SELECT data FROM comic_sources WHERE id=?',(src['id'],)).fetchone()
        if old:
            data = dict(src,enabled=bool(json.loads(old[0]).get('enabled')))
            if dumps(data)!=old[0]:
                db.execute('UPDATE comic_sources SET data=? WHERE id=?',(dumps(data),src['id']))
            continue
        db.execute('''INSERT OR IGNORE INTO comic_sources(id,data,priority)
                      SELECT ?,?,COALESCE(MAX(priority),-1)+1 FROM comic_sources''',
                   (src['id'], dumps(dict(src, enabled=False))))


def failure(e):
    return str(e)[:150] if type(e) is ValueError else '请求未完成，请核对来源地址、内容格式和网络连接'


def single(db, sql, args):
    row = db.execute(sql, args).fetchone()
    if not row:
        raise ValueError('记录已失效，请刷新后重试')
    return row


def matching_volume(db, source_key, chapters):
    """重新获取只恢复相同版本的文件，不把旧进度套用到修订卷。"""
    existing = db.execute("""SELECT h.id,h.fingerprint,h.page_count FROM comic_chapters h
        JOIN comics c ON c.id=h.comic_id
        WHERE c.source='network' AND c.source_key=? ORDER BY h.position""",(source_key,)).fetchall()
    if existing and [(r[1],r[2]) for r in existing] != [(c['fingerprint'],c['pages']) for c in chapters]:
        raise ValueError('原站文件或章节已变化。已保留原进度，请从原站取得新版本后单独导入')
    return existing


def _locations(store):
    config = store.root / 'runtime' / ('comic-dirs-' + store.directory.name + '.json')
    paths = [store.directory]
    if config.is_file():
        saved = json.loads(config.read_text(encoding='utf-8'))
        for name in saved['locations']:
            path = Path(name)
            if path.is_absolute() and path.parts[-2:] == ('InkDesk-Comics', store.directory.name):
                paths.append(path)
        if saved['active'] in {str(p) for p in paths}:
            active = Path(saved['active'])
            paths.remove(active)
            paths.insert(0, active)
    return config, paths


def download_files(store):
    files = {}
    for parent in _locations(store)[1]:
        base = parent / 'comic-downloads'
        if base.resolve() != base or not base.is_dir():
            continue
        for path in base.glob('*/*'):
            if (not net.re.fullmatch(r'[0-9a-f-]{36}',path.parent.name) or path.resolve() != path or not path.is_file()
                    or not (net.re.fullmatch(r'\d+\.page',path.name) or (path.stem=='archive' and path.suffix in net.ARCHIVES))):
                continue
            files[path.relative_to(parent).as_posix()] = path
    return files


def archive_store(store, locator):
    path = Path(locator['path'])
    if (len(path.parts)!=3 or path.parts[0]!='comic-downloads' or path.stem!='archive'
            or path.suffix not in net.ARCHIVES or str(UUID(path.parts[1])) != path.parts[1]):
        raise ValueError('漫画下载地址无效')
    for directory in _locations(store)[1]:
        file = directory / path
        if file.resolve() == file and file.is_file():
            return SimpleNamespace(directory=directory)
    raise ValueError('离线文件缺失，请重新获取')


def safe_path(store, chapter_id):
    if str(UUID(chapter_id)) != chapter_id:
        raise ValueError('章节标识无效')
    paths = _locations(store)[1]
    root = next((folder/'comic-downloads' for folder in paths if (folder/'comic-downloads'/chapter_id).is_dir()),
                paths[0]/'comic-downloads')
    folder = root / chapter_id
    if root.resolve() != root or folder.resolve() != folder:
        raise ValueError('下载目录不允许链接到其他位置')
    return folder


def without_tokens(data, secret):
    result = dumps(data)
    token = secret.get('token')
    if token:
        result = result.replace(net.quote(token, safe=''), '{token}').replace(token, '{token}')
    clean = json.loads(result)
    # 服务器临时签发的链接也不能返回给界面或进入书库和备份。
    from .source_rules import check_address
    pending = [clean]
    while pending:
        item = pending.pop()
        if isinstance(item,dict):
            pending.extend(item.values())
        elif isinstance(item,list):
            pending.extend(item)
        elif isinstance(item,str) and item.lower().startswith(('http://','https://')):
            check_address(item,placeholder=True)
    return clean


class ActivityChange(BaseModel):
    model_config = ConfigDict(extra='forbid')
    generation: str = Field(min_length=1)
    scheduled: StrictBool | None = None
    paused: StrictBool | None = None


class Network:
    def __init__(self, store):
        self.store = store
        self.stop = threading.Event()
        self.workers = []
        self.write_lock = threading.RLock()
        self.guards = [threading.RLock() for _ in range(31)]
        self.cache = OrderedDict()
        self.cache_lock = threading.Lock()
        self.cache_size = 0
        self.speeds = {}
        self.check_lock = threading.Lock()

    def start(self):
        self.reconcile()
        self.stop.clear()
        for fn in (self._worker, self._worker, self._schedule, self.volumes.worker):
            t = threading.Thread(target=fn, daemon=True, name='comic-' + fn.__name__)
            self.workers.append(t)
            t.start()

    def shutdown(self):
        self.stop.set()
        with self.write_lock:
            with self.store.transaction() as db:
                db.execute("UPDATE comic_downloads SET status='waiting' WHERE status='running'")
        for t in self.workers:
            t.join(timeout=.5)

    @contextmanager
    def pause_writes(self):
        with self.write_lock:
            yield

    def reconcile(self):
        with self.store.transaction() as db:
            db.execute("UPDATE comic_volumes SET status='paused' WHERE status IN ('running','waiting')")
            db.execute("UPDATE comic_downloads SET status='waiting' WHERE status='running'")
            for row in db.execute('''SELECT h.id,h.locator,h.page_count FROM comic_chapters h
                                   JOIN comics c ON h.comic_id=c.id WHERE c.source='network' AND h.downloaded=1'''):
                loc = json.loads(row['locator'])
                if loc['kind'] == 'network':
                    folder = safe_path(self.store, row['id'])
                    ready = all((folder / f'{i}.page').is_file() for i in range(row['page_count']))
                else:
                    try:
                        archive_store(self.store, loc)
                        ready = True
                    except ValueError:
                        ready = False
                if not ready:
                    db.execute('UPDATE comic_chapters SET downloaded=0 WHERE id=?', (row['id'],))
                    db.execute("UPDATE comic_downloads SET status='failed',done=0,error='离线文件缺失，请重新下载' WHERE chapter_id=?", (row['id'],))

    def source(self, key, *, disabled=False):
        with self.store.read() as db:
            generation = self.store.meta(db,'generation')
            saved = single(db, 'SELECT data FROM comic_sources WHERE id=?', (key,))[0]
            data = json.loads(saved)
        if not disabled and not data['enabled']:
            raise ValueError('该来源已停用，已下载内容仍可离线查看')
        def guard():
            with self.store.read() as db:
                if (self.stop.is_set() or generation != self.store.meta(db,'generation')
                        or single(db, 'SELECT data FROM comic_sources WHERE id=?', (key,))[0] != saved):
                    raise ValueError('漫画源已更改、停用或书库已切换，请重新打开')
        data['_guard'] = guard
        data['_secret'] = (net.credential(self.store.root, data)
                           if data['kind'] in ('site','direct','opds','webdav') else {})
        return data

    def save(self, data):
        key = data.get('id') or uid()
        with self.store.transaction() as db:
            old = db.execute('SELECT data,priority FROM comic_sources WHERE id=?', (key,)).fetchone()
            if not old and data.get('id'):
                raise ValueError('漫画源已失效，请重新添加')
            if key in net.BUILTIN_MAP:
                src = dict(json.loads(old[0]), enabled=bool(data.get('enabled', False)))
            elif old and json.loads(old[0])['kind']=='legado':
                src = dict(json.loads(old[0]), enabled=bool(data.get('enabled',False)))
            else:
                src = dict(net.validate_source(data), id=key)
                previous = json.loads(old[0]) if old else {}
                # 新来源与副本只准在线。改了目标或提取规则后需重新确认下载许可。
                unchanged = old and all(previous.get(k)==src.get(k) for k in ('url','kind','domains','lan','rules'))
                src['allow_download'] = bool(unchanged and previous.get('allow_download', True))
                if not unchanged:
                    db.execute("DELETE FROM source_tests WHERE family='comic' AND id=?",(key,))
                if any(data.get(field) for field in ('user', 'password', 'token')) or data.get('clear'):
                    secret = {k: str(data.get(k) or '') for k in ('user', 'password', 'token')}
                    net.credential(self.store.root, src, secret)
            priority = old[1] if old else db.execute('SELECT COALESCE(MAX(priority),0)+1 FROM comic_sources').fetchone()[0]
            db.execute('''INSERT INTO comic_sources(id,data,priority) VALUES(?,?,?)
                ON CONFLICT(id) DO UPDATE SET data=excluded.data,error='',checked='' ''', (key, dumps(src), priority))
            if not src['enabled'] or not src.get('allow_download', True):
                from .source_import import pause
                pause(db,key,True)
        return src

    def search(self, key, query='', folder='', test=False, volumes=False):
        src = self.source(key)
        generation = self.store.generation()
        try:
            if test and src['kind'] == 'direct':
                net.request(src,src['url'],4*1024**3,method='HEAD')
            if volumes and src['kind']=='commons':
                from .comic_open import commons
                rows = [net.entry('民国漫画期刊集粹 · '+r['title'], r['url'], 'file', ext='.pdf',
                                  size=r['size'], author=src['author']) for r in commons(src)]
                rows = [r for r in rows if query.strip() in r['title']]
            else:
                rows = net.discover(src, query.strip(), folder)
            if src['kind'] in net.SERIES and rows and not volumes:
                chapters = net.episodes(src, dict(url=src['url']))
                if not chapters:
                    raise ValueError('来源未返回可阅读的章节')
                if not test and not src.get('_cover') and src['kind']!='sss':
                    try:
                        src['_cover'] = net.image_urls(src,chapters[0])[0]
                    except (ValueError,IndexError):
                        pass
                for item in rows:
                    item.update(latest=chapters[-1]['title'],count=len(chapters))
                    if not test and src.get('_cover'):
                        try:
                            item['cover'] = thumbnail(src,src['_cover'])
                        except ValueError:
                            pass
            for row in rows:
                row.setdefault('language',src.get('language','其他'))
                row.setdefault('region',src.get('region','其他'))
                row['source_name'] = src['name']
            result = dict(items=[dict(i, source=key) for i in without_tokens(rows, src['_secret'])], error='')
        except Exception as e:
            result = dict(items=[], error=failure(e))
        with self.store.transaction(generation) as db:
            db.execute('UPDATE comic_sources SET checked=?,error=? WHERE id=?', (now(), result['error'], key))
            if result['items'] and not test:
                known = {r[0]: r[1:] for r in db.execute("""SELECT c.source_key,c.id,c.favorite,c.trashed
                    FROM comics c JOIN comic_subscriptions s ON s.comic_id=c.id WHERE s.source_id=?""", (key,))}
                for item in result['items']:
                    match = known.get(net.digest(key + '\n' + item['url']))
                    if match:
                        item.update(comic_id=match[0], favorite=bool(match[1]), trashed=bool(match[2]))
        return result

    def import_item(self, key, item, *, existing=None):
        generation = self.store.generation()
        src = self.source(key)
        item = {k: item[k] for k in ('url', 'mode', 'title', 'count', 'ext') if k in item}
        item = without_tokens(item, src['_secret'])
        if not isinstance(item.get('title'), str) or not item['title'].strip():
            raise ValueError('缺少漫画标题')
        source_key = net.digest(key + '\n' + item['url'])
        with self.store.transaction(generation) as db:
            row = db.execute("SELECT id,trashed FROM comics WHERE source='network' AND source_key=?", (source_key,)).fetchone()
            if row and row['trashed']:
                raise ValueError('这部漫画已在回收站中，请先恢复')
            if row and not existing:
                missing = db.execute('SELECT 1 FROM comic_chapters WHERE comic_id=? AND downloaded=0', (row['id'],)).fetchone()
                if item['mode'] != 'file' or not missing:
                    return dict(id=row['id'], added=0)
                existing = row['id']
        if item['mode'] == 'file':
            if not src.get('allow_download',True):
                raise ValueError('请在漫画源管理中确认来源允许下载')
            if src['kind'] not in ('direct','opds','webdav','densho','wolf','commons'):
                raise ValueError('此来源只允许在线阅读')
            return self.volumes.queue(key,item,generation)
        if item['mode'] == 'stream' and not 0 < int(item.get('count',0)) <= 30000:
            raise ValueError('页数无效')
        if src['kind'] == 'site' and not existing:
            item = net.details(src,item)
        episodes = without_tokens(net.episodes(src, item), src['_secret'])
        if not episodes:
            raise ValueError('没有可阅读的章节')
        with self.store.transaction(generation) as db:
            src['_guard']()
            comic_id = self._series(db, src, item, source_key)
            sub = single(db, 'SELECT auto FROM comic_subscriptions WHERE comic_id=?', (comic_id,))
            known = {row[0] for row in db.execute('SELECT fingerprint FROM comic_chapters WHERE comic_id=?', (comic_id,))}
            pos = db.execute('SELECT COALESCE(MAX(position),-1)+1 FROM comic_chapters WHERE comic_id=?', (comic_id,)).fetchone()[0]
            added = 0
            for chapter in episodes:
                fingerprint = net.digest(chapter['url'])
                if fingerprint in known:
                    continue
                chapter_id = uid()
                loc = dict(kind='network', chapter_id=chapter_id, source_id=key, episode=chapter)
                db.execute('''INSERT INTO comic_chapters(id,comic_id,title,position,page_count,locator,fingerprint,is_new)
                              VALUES(?,?,?,?,?,?,?,?)''',
                           (chapter_id, comic_id, chapter['title'], pos + added, chapter.get('count', 1),
                            dumps(loc), fingerprint, int(bool(existing))))
                if not existing and key == 'pepper' and added == 0:
                    db.execute('UPDATE comics SET cover_page=1,cover_chapter=? WHERE id=?', (chapter_id, comic_id))
                if existing and sub['auto'] and src.get('allow_download',True):
                    db.execute("INSERT INTO comic_downloads(chapter_id,status,updated) VALUES(?,'waiting',?)", (chapter_id, now()))
                known.add(fingerprint)
                added += 1
            if added:
                db.execute("""UPDATE comics SET updated_at=?,status=CASE WHEN status='done' THEN 'reading' ELSE status END
                              WHERE id=?""", (now(), comic_id))
            stamp = now()
            db.execute("UPDATE comic_subscriptions SET checked=?,last_success=?,error='' WHERE comic_id=?", (stamp, stamp, comic_id))
        return dict(id=comic_id, added=added)

    def _series(self, db, src, item, source_key):
        row = db.execute("SELECT id,trashed FROM comics WHERE source='network' AND source_key=?", (source_key,)).fetchone()
        if row:
            if row['trashed']:
                raise ValueError('已移入回收站，无法更新')
            return row['id']
        comic_id = uid()
        db.execute('''INSERT INTO comics(id,title,author,source,source_key,description,favorite,created_at,updated_at)
                      VALUES(?,?,?,'network',?,?,1,?,?)''',
                   (comic_id, item['title'][:256], item.get('author') or src.get('author',''), source_key, item.get('description') or src.get('note') or src['name'], now(), now()))
        db.execute('INSERT INTO comic_subscriptions(comic_id,source_id,item,checked) VALUES(?,?,?,?)',
                   (comic_id, src['id'], dumps(item), now()))
        return comic_id

    def commit_volume(self, src, item, generation, source_key, preview, chapters):
        from .comic_storage import record_download
        with self.write_lock:
            self._guard(generation)
            path = preview.with_name('archive'+preview.suffix)
            moved = False
            try:
                with self.store.transaction(generation) as db:
                    src['_guard']()
                    task = single(db,"SELECT * FROM comic_volumes WHERE id=? AND status='ready'",(source_key,))
                    if (task['source_id']!=src['id'] or not src.get('allow_download',True)
                            or task['folder']!=preview.parent.name or path.exists()):
                        raise ValueError('授权或整卷任务已变化，请刷新下载管理')
                    comic_id = self._series(db, src, item, source_key)
                    existing = matching_volume(db,source_key,chapters)
                    for i, chapter in enumerate(chapters):
                        chapter['locator']['path'] = path.relative_to(path.parent.parent.parent).as_posix()
                        locator = dumps(chapter['locator'])
                        if existing:
                            db.execute('UPDATE comic_chapters SET downloaded=1,locator=? WHERE id=?',(locator,existing[i][0]))
                        else:
                            db.execute("""INSERT INTO comic_chapters(id,comic_id,title,position,page_count,locator,fingerprint,downloaded)
                                          VALUES(?,?,?,?,?,?,?,1)""",
                                       (uid(),comic_id,item['title'] if len(chapters)==1 else chapter['title'],
                                        i,chapter['pages'],locator,chapter['fingerprint']))
                    db.execute("UPDATE comic_volumes SET status='done',comic_id=?,updated=? WHERE id=?",
                               (comic_id,now(),source_key))
                    # 原站已改版、书架变化和撤权先在事务内检查。文件落盘或提交失败时恢复待入架状态。
                    preview.rename(path)
                    moved = True
                    record_download(self.store, path)
            except Exception:
                if moved and path.is_file() and not preview.exists():
                    path.rename(preview)
                raise
        return dict(id=comic_id, added=0 if existing else len(chapters))

    def _guard(self, generation):
        if self.stop.is_set() or self.store.generation() != generation:
            raise ValueError('当前任务已暂停，资料状态发生变化')

    def prepare(self, chapter_id):
        with self.guards[hash(chapter_id) % len(self.guards)]:
            generation = self.store.generation()
            with self.store.transaction(generation) as db:
                row = single(db, 'SELECT locator,page_count FROM comic_chapters WHERE id=?', (chapter_id,))
            loc = json.loads(row['locator'])
            if loc['kind'] != 'network':
                return loc, row['page_count']
            if loc.get('images'):
                return loc, len(loc['images'])
            src = self.source(loc['source_id'])
            images = without_tokens(net.image_urls(src, loc['episode']), src['_secret'])
            if not 0 < len(images) <= 30000:
                raise ValueError('该话没有可阅读的图片或页数过多')
            loc['images'] = images
            with self.store.transaction(generation) as db:
                src['_guard']()
                db.execute('UPDATE comic_chapters SET locator=?,page_count=? WHERE id=?', (dumps(loc),len(images),chapter_id))
            return loc, len(images)

    def clear_cache(self):
        with self.cache_lock:
            self.cache.clear()
            self.cache_size = 0

    def read_page(self, locator, index, *, cached_only=False):
        if locator.get('kind') == 'download':
            from .comic_local import read_local
            return read_local(archive_store(self.store,locator), locator, index)
        key = locator['chapter_id']
        generation = self.store.generation()
        path = safe_path(self.store, key) / f'{index}.page'
        if path.is_file() and not path.is_symlink() and path.stat().st_size <= net.MAX_IMAGE:
            return net.verify_image(path.read_bytes())
        cache_key = (generation, key, index)
        with self.cache_lock:
            if cache_key in self.cache:
                self.cache.move_to_end(cache_key)
                return self.cache[cache_key]
        if cached_only:
            return None
        loc, count = self.prepare(key)
        if not 0 <= index < count:
            raise ValueError('页码不在有效范围内')
        src = self.source(loc['source_id'])
        data = net.verify_image(net.request(src, loc['images'][index], net.MAX_IMAGE))
        self._guard(generation)
        if src['kind']=='sss':
            return data
        with self.cache_lock:
            if cache_key not in self.cache:
                self.cache[cache_key] = data
                self.cache_size += len(data[0])
                while self.cache_size > 96 * 1024**2:
                    self.cache_size -= len(self.cache.popitem(last=False)[1][0])
        return data


    def enqueue(self, comic_id, selected):
        with self.store.transaction() as db:
            row = single(db, '''SELECT s.item,o.data FROM comic_subscriptions s JOIN comics c ON c.id=s.comic_id
                                JOIN comic_sources o ON o.id=s.source_id WHERE comic_id=? AND trashed=0''', (comic_id,))
            source = json.loads(row[1])
            if not source['enabled'] or not source.get('allow_download',True):
                raise ValueError('来源已停用或未获离线授权')
            if json.loads(row[0])['mode'] == 'file':
                raise ValueError('此来源提供整本文件，请使用重新获取文件')
            ids = {r[0] for r in db.execute('SELECT id FROM comic_chapters WHERE comic_id=? AND downloaded=0', (comic_id,))}
            if selected is not None:
                ids &= set(selected)
            cursor = db.executemany("""INSERT INTO comic_downloads(chapter_id,status,updated) VALUES(?,'waiting',?)
                              ON CONFLICT(chapter_id) DO UPDATE SET status='waiting',error='',updated=excluded.updated
                              WHERE status NOT IN ('running','waiting')""", [(key,now()) for key in ids])
            return dict(count=cursor.rowcount, queued=len(ids) - cursor.rowcount)

    def _claim_download(self):
        def candidate(db):
            if self.stop.is_set() or self.store.meta(db, 'comic_queue_paused') is True:
                return None
            return db.execute("""SELECT d.chapter_id FROM comic_downloads d
                JOIN comic_chapters h ON h.id=d.chapter_id JOIN comics c ON c.id=h.comic_id
                JOIN comic_subscriptions s ON s.comic_id=c.id
                JOIN comic_sources src ON src.id=s.source_id
                WHERE d.status='waiting' AND c.trashed=0 AND h.downloaded=0
                AND json_extract(src.data,'$.enabled')=1 AND COALESCE(json_extract(src.data,'$.allow_download'),1)=1
                AND NOT EXISTS (
                    SELECT 1 FROM comic_downloads active JOIN comic_chapters other ON active.chapter_id=other.id
                    JOIN comic_subscriptions o ON o.comic_id=other.comic_id
                    WHERE active.status='running' AND o.source_id=s.source_id)
                ORDER BY d.updated LIMIT 1""").fetchone()

        # 空闲时只读。另一个线程可能已领取或暂停，进入写事务后必须重新检查。
        with self.store.read() as db:
            if not candidate(db):
                return None
            generation = self.store.meta(db, 'generation')
        with self.store.transaction(generation) as db:
            row = candidate(db)
            if not row:
                return None
            key, ticket = row[0], now()
            db.execute("UPDATE comic_downloads SET status='running',updated=? WHERE chapter_id=?", (ticket,key))
            return key, generation, ticket

    def _worker(self):
        while not self.stop.wait(.35):
            key = None
            try:
                claim = self._claim_download()
                if not claim:
                    continue
                key, generation, ticket = claim
                self._download(key, generation, ticket)
            except Exception as e:
                if key:
                    try:
                        with self.store.transaction(generation) as db:
                            db.execute("""UPDATE comic_downloads SET status='failed',error=?
                                WHERE chapter_id=? AND status='running' AND updated=?""", (failure(e),key,ticket))
                    except ValueError:
                        pass
            finally:
                if key:
                    self.speeds.pop(key,None)

    def _download(self, key, generation, ticket):
        loc, count = self.prepare(key)
        if not self.source(loc['source_id']).get('allow_download',True):
            raise ValueError('当前来源只允许在线阅读')
        folder = safe_path(self.store, key)
        started, received, written = time.monotonic(), 0, 0
        for i in range(count):
            if self.stop.is_set():
                return
            with self.store.transaction(generation) as db:
                if not db.execute("SELECT 1 FROM comic_downloads WHERE chapter_id=? AND status='running' AND updated=?",
                                  (key,ticket)).fetchone():
                    return
            path = folder / f'{i}.page'
            data, _ = self.read_page(loc, i)
            with self.write_lock, self.store.transaction(generation) as db:
                if self.stop.is_set() or not db.execute("""SELECT 1 FROM comic_downloads d
                    JOIN comic_chapters h ON d.chapter_id=h.id JOIN comics c ON h.comic_id=c.id
                    WHERE d.chapter_id=? AND d.status='running' AND d.updated=? AND c.trashed=0""", (key,ticket)).fetchone():
                    db.execute("""UPDATE comic_downloads SET status='paused' WHERE chapter_id=? AND
                               status='running' AND updated=?""", (key,ticket))
                    return
                folder.mkdir(exist_ok=True, parents=True)
                if not path.is_file():
                    tmp = folder / (uid() + '.pending')
                    with tmp.open('xb') as out:
                        out.write(data)
                    tmp.replace(path)
                    from .comic_storage import record_download
                    record_download(self.store, path)
                    received += len(data)
                    self.speeds[key] = int(received / max(.1,time.monotonic()-started))
                written += len(data)
                db.execute("""UPDATE comic_downloads SET done=?,size=?,status=? WHERE chapter_id=?""",
                           (i+1, written, 'done' if i+1 == count else 'running',key))
                if i+1 == count:
                    db.execute('UPDATE comic_chapters SET downloaded=1 WHERE id=?', (key,))

    def check(self, comic_id='', scheduled=False):
        if not self.check_lock.acquire(blocking=False):
            raise ValueError('已有更新检查正在进行')
        try:
            with self.store.transaction() as db:
                generation = self.store.meta(db,'generation')
                if scheduled and self.store.meta(db, 'comic_scheduled') is not True:
                    return dict(added=0, errors=[])
                rows = db.execute("""SELECT s.* FROM comic_subscriptions s JOIN comics c ON s.comic_id=c.id
                    JOIN comic_sources o ON o.id=s.source_id WHERE c.trashed=0 AND json_extract(o.data,'$.enabled')=1
                    AND ((?='' AND c.favorite=1) OR s.comic_id=?)""", (comic_id,comic_id)).fetchall()
            total, errors = 0, []
            for row in rows:
                self._guard(generation)
                if scheduled:
                    with self.store.read() as db:
                        if self.store.meta(db, 'comic_scheduled') is not True:
                            break
                if scheduled and row['checked'] and (datetime.now(timezone.utc)-datetime.fromisoformat(row['checked'])).total_seconds() < 21600:
                    continue
                item = json.loads(row['item'])
                if item['mode'] not in ('series','webimages'):
                    continue
                try:
                    total += self.import_item(row['source_id'], item, existing=row['comic_id'])['added']
                except Exception as e:
                    errors.append(failure(e))
                    with self.store.transaction(generation) as db:
                        db.execute('UPDATE comic_subscriptions SET error=?,checked=? WHERE comic_id=?', (errors[-1],now(),row['comic_id']))
            return dict(added=total, errors=errors)
        finally:
            self.check_lock.release()

    def _schedule(self):
        while not self.stop.is_set():
            try:
                self.check(scheduled=True)
            except Exception:
                # 恢复资料、手动检查或退出时留待下一轮。
                pass
            if self.stop.wait(300):
                break


def thumbnail(src,url):
    from base64 import b64encode
    blob = net.verify_image(net.request(src,url,net.MAX_IMAGE))[0]
    with Image.open(BytesIO(blob)) as image:
        image.thumbnail((360,400))
        output = BytesIO()
        image.convert('RGB').save(output,'JPEG')
    return 'data:image/jpeg;base64,'+b64encode(output.getvalue()).decode('ascii')


def register_network(app, store):
    network = Network(store)
    from . import comic_volumes
    network.volumes = comic_volumes.register(app,network)
    base = '/api/comics/'

    def activity(db):
        return dict(generation=store.meta(db, 'generation'),
                    scheduled=store.meta(db, 'comic_scheduled') is True,
                    paused=store.meta(db, 'comic_queue_paused') is True)

    @app.get(base+'activity')
    def get_activity():
        with store.transaction() as db:
            return activity(db)

    @app.post(base+'activity')
    def change_activity(data: ActivityChange):
        with store.transaction(data.generation) as db:
            if data.scheduled is not None:
                store.set_meta(db, 'comic_scheduled', data.scheduled)
            if data.paused is not None:
                store.set_meta(db, 'comic_queue_paused', data.paused)
                if data.paused:
                    # 让当前下载票据失效。恢复队列时只接续等待项，手动暂停的条目不重启。
                    db.execute("UPDATE comic_downloads SET status='waiting',updated=? WHERE status='running'", (now(),))
                    db.execute("""UPDATE comic_volumes SET status='waiting',folder='',received=0,updated=?
                                WHERE status='running'""", (now(),))
            return activity(db)

    @app.get(base+'sources')
    def sources():
        with store.transaction() as db:
            return [dict(json.loads(row['data']),checked=row['checked'],error=row['error'])
                    for row in db.execute('SELECT * FROM comic_sources ORDER BY priority')]

    @app.post(base+'sources/save')
    def save_source(data: dict):
        return network.save(data)

    @app.post(base+'sources/reorder')
    def reorder(data: dict):
        with store.transaction() as db:
            for i,key in enumerate(data.get('ids',[])):
                db.execute('UPDATE comic_sources SET priority=? WHERE id=?', (i,key))
        return True

    @app.post(base+'sources/load')
    def load_rule(data: dict):
        src = net.validate_source(dict(name='配置文件',url=data['url'],kind='direct'))
        try:
            rule = json.loads(net.request(src,src['url'],32768))
            return net.validate_source(dict(rule,lan=False))
        except Exception:
            raise ValueError('无法读取规则文件，请提供公开的 HTTPS JSON 配置链接') from None

    @app.post(base+'sources/search')
    def search(data: dict):
        return network.search(data['source'],data.get('query',''),data.get('folder',''),data.get('test',False),
                              volumes=data.get('volumes',False) and data['source']=='commons')

    @app.post(base+'sources/check-rule')
    def check_rule(data: dict):
        src = net.validate_source(data['source'])
        src['id'] = data['source'].get('id','')
        if src['kind'] != 'site':
            raise ValueError('仅支持自定义站点规则预览')
        try:
            step = int(data['step'])
            if step == 1:
                net.request(src,src['url'])
                return {'message':'已连接站点首页'}
            hits = net.discover(src,data.get('query',''))
            if not hits:
                raise ValueError('没有搜索结果')
            if step == 2:
                return {'message':f"找到 {len(hits)} 条，首条为 {hits[0]['title']}"}
            if step == 3:
                detail = net.details(src,hits[0])
                return {'message':' · '.join(str(detail.get(k)) for k in ('title','author','description') if detail.get(k))[:200]}
            episodes = net.episodes(src,hits[0])
            if step == 4:
                return {'message':f"共 {len(episodes)} 话，第一话为 {episodes[0]['title']}"}
            images = net.image_urls(src, episodes[0])
            return {'message':f"首话共 {len(images)} 页", 'cover':thumbnail(src,images[0])}
        except Exception as e:
            raise ValueError(failure(e)) from None

    @app.post(base+'sources/preview')
    def preview(data: dict):
        src = network.source(data['source'])
        try:
            episodes = net.episodes(src, data['item'])
            links = net.image_urls(src, episodes[0])
            return dict(chapters=len(episodes),first=episodes[0]['title'],pages=len(links),cover=thumbnail(src,links[0]))
        except Exception as e:
            raise ValueError(failure(e)) from None


    @app.post(base+'sources/add')
    def add(data: dict):
        try:
            return network.import_item(data['source'],data['item'])
        except Exception as e:
            raise ValueError(failure(e)) from None

    @app.post(base+'network/prepare')
    def prepare(data: dict):
        try:
            return {'page_count':network.prepare(data['chapter_id'])[1]}
        except Exception as e:
            raise ValueError(failure(e)) from None

    @app.get(base+'updates')
    def updates():
        with store.transaction() as db:
            return [dict(row) for row in db.execute("""SELECT s.comic_id,c.title,c.favorite,c.completed,c.updated_at,s.checked,s.last_success,s.error,s.auto,
                json_extract(o.data,'$.enabled') AS enabled,COALESCE(json_extract(o.data,'$.allow_download'),1) AS allow_download,
                (SELECT title FROM comic_chapters WHERE comic_id=c.id ORDER BY position DESC LIMIT 1) AS latest,
                (SELECT title FROM comic_chapters WHERE comic_id=c.id AND id=json_extract(c.progress,'$.chapter_id')) AS current_title,
                json_extract(c.progress,'$.page') AS page,
                (SELECT id FROM comic_chapters WHERE comic_id=c.id AND is_read=0 ORDER BY position LIMIT 1) AS next_unread,
                SUM(h.is_read) AS read_count,SUM(h.downloaded) AS downloaded,
                json_extract(s.item,'$.mode') AS mode,json_extract(o.data,'$.name') AS source,
                COUNT(h.id) AS total,SUM(h.is_new) AS added FROM comic_subscriptions s
                JOIN comics c ON c.id=s.comic_id JOIN comic_chapters h ON c.id=h.comic_id
                JOIN comic_sources o ON o.id=s.source_id WHERE c.trashed=0 GROUP BY c.id ORDER BY added DESC,c.updated_at DESC""")]

    @app.post(base+'updates/check')
    def check(data: dict):
        return network.check(data.get('id',''))

    @app.post(base+'updates/auto')
    def toggle(data: dict):
        with store.transaction() as db:
            if data.get('auto'):
                src = json.loads(single(db, '''SELECT o.data FROM comic_subscriptions s JOIN comic_sources o
                    ON s.source_id=o.id WHERE s.comic_id=?''',(data['id'],))[0])
                if not src['enabled'] or not src.get('allow_download',True):
                    raise ValueError('当前来源不支持自动下载')
            db.execute('UPDATE comic_subscriptions SET auto=? WHERE comic_id=?', (int(bool(data.get('auto'))),data['id']))
        return True

    @app.get(base+'downloads/location')
    def location():
        parent = _locations(store)[1][0]
        try:
            free = shutil.disk_usage(parent).free
        except OSError:
            free = None
        return {'path': str(parent / 'comic-downloads'), 'free': free,
                'used': sum(file.stat().st_size for file in download_files(store).values())}

    @app.post(base+'downloads/location')
    def set_location(data: dict):
        with network.write_lock:
            config, locations = _locations(store)
            if data.get('path'):
                folder = Path(data['path'])
                if not folder.is_absolute() or not folder.is_dir() or folder.resolve() != folder:
                    raise ValueError('请选择本机有效的下载文件夹')
                active = folder/'InkDesk-Comics'/store.directory.name
                if active.resolve() != active:
                    raise ValueError('该目录包含链接，请选择其他文件夹')
                active.mkdir(parents=True, exist_ok=True)
                if active not in locations:
                    locations.append(active)
            else:
                active = store.directory
            atomic_json(config, dict(active=str(active),locations=[str(i) for i in locations if i!=store.directory]))
        return location()

    @app.get(base+'downloads')
    def tasks():
        with store.transaction() as db:
            return [dict(row,speed=network.speeds.get(row['chapter_id'],0)) for row in db.execute('''
                SELECT d.*,h.title,h.page_count,h.position,c.title AS series,c.id AS comic_id
                FROM comic_downloads d JOIN comic_chapters h ON h.id=d.chapter_id JOIN comics c ON c.id=h.comic_id
                WHERE c.trashed=0 ORDER BY CASE d.status WHEN 'running' THEN 0 WHEN 'waiting' THEN 1 ELSE 2 END,d.updated DESC''')]

    @app.post(base+'downloads')
    def enqueue(data: dict):
        with store.transaction() as db:
            sub = single(db,'SELECT * FROM comic_subscriptions WHERE comic_id=?',(data['id'],))
            item = json.loads(sub['item'])
            selected = data.get('chapters')
            if data.get('new'):
                selected = [r[0] for r in db.execute('SELECT id FROM comic_chapters WHERE comic_id=? AND is_new=1', (data['id'],))]
        if item['mode'] == 'file':
            result = network.import_item(sub['source_id'],item)
            return dict(count=result['added'],task=result.get('task'))
        return network.enqueue(data['id'], selected)

    @app.post(base+'downloads/action')
    def action(data: dict):
        status = data.get('status')
        if status not in ('waiting','paused','cancelled'):
            raise ValueError('请选择有效的下载操作')
        keys = data.get('chapter_ids', [data.get('chapter_id')])
        if not isinstance(keys, list) or not keys or not all(isinstance(k, str) and k for k in keys):
            raise ValueError('请选择有效的下载任务')
        allowed = {'paused': ('waiting', 'running'), 'waiting': ('failed', 'paused', 'cancelled'),
                   'cancelled': ('running', 'waiting', 'paused', 'failed')}[status]
        expected = data.get('from_status')
        if expected is not None:
            if expected not in allowed:
                raise ValueError('下载状态已变化，请刷新后重试')
            allowed = (expected,)
        with store.transaction() as db:
            if status=='waiting':
                for key in set(keys):
                    row = single(db, """SELECT o.data FROM comic_chapters h JOIN comic_subscriptions s ON s.comic_id=h.comic_id
                        JOIN comic_sources o ON o.id=s.source_id WHERE h.id=?""",(key,))
                    src = json.loads(row[0])
                    if not src['enabled'] or not src.get('allow_download', True):
                        raise ValueError('来源已停用或未获离线授权')
            marks = ','.join('?' for _ in allowed)
            db.executemany(f"""UPDATE comic_downloads SET status=?,updated=?,error=''
                WHERE chapter_id=? AND status IN ({marks}) AND EXISTS (
                    SELECT 1 FROM comic_chapters h JOIN comics c ON c.id=h.comic_id
                    WHERE h.id=comic_downloads.chapter_id AND h.downloaded=0 AND c.trashed=0)""",
                [(status, now(), key, *allowed) for key in set(keys)])
        return True

    return network



def restore_network(db):
    """恢复配置和离线记录，需重新启用来源、确认自定义来源下载授权。"""
    check = "SELECT 1 FROM sqlite_master WHERE type='table' AND name='comic_sources'"
    if not db.execute(check).fetchone():
        return
    builtins = {src['id']:src for src in net.BUILTINS}
    for key, raw in list(db.execute('SELECT id,data FROM comic_sources')):
        src = json.loads(raw)
        if key in builtins:
            restored = dict(builtins[key])
        else:
            if str(UUID(key)) != key or src.get('id') != key:
                raise ValueError('漫画来源标识与配置不匹配')
            if src.get('kind')=='legado':
                from . import source_rules
                restored = dict(source_rules.normalize(src['rules'], True),id=key,allow_download=False)
            else:
                restored = dict(net.validate_source(src), id=key, allow_download=False)
        restored['enabled'] = False
        db.execute("UPDATE comic_sources SET data=?,error='',checked='' WHERE id=?",(dumps(restored),key))
    for key, source_id, raw in db.execute('''SELECT h.id,s.source_id,h.locator FROM comic_chapters h
        LEFT JOIN comic_subscriptions s ON s.comic_id=h.comic_id WHERE json_extract(h.locator,'$.kind')='network' '''):
        loc = json.loads(raw)
        if loc.get('chapter_id') != key or loc.get('source_id') != source_id or str(UUID(key)) != key:
            raise ValueError('备份中漫画网络章节与来源不匹配')
        # 重新从当前可信来源解析临时图片地址。
        if loc.pop('images', None) is not None:
            db.execute('UPDATE comic_chapters SET locator=? WHERE id=?',(dumps(loc),key))
    db.execute("UPDATE comic_downloads SET status='paused' WHERE status IN ('waiting','running')")
    db.execute("UPDATE comic_subscriptions SET auto=0,checked=?", (now(),))
    db.execute("DELETE FROM comic_volumes WHERE status!='done'")
    db.execute("UPDATE meta SET value='false' WHERE key='comic_scheduled'")
