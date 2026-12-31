"""漫画来源、网络阅读、离线队列与增量追更。"""
from collections import OrderedDict
from types import SimpleNamespace
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
from io import BytesIO
import json
import os
import shutil
from pathlib import Path
import threading
import time
from uuid import UUID

from fastapi import Response
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from .store import uid, now, dumps, atomic_json, download_storage_error
from . import comic_net_sources as net, source_policy as policy


def create_network_schema(db):
    from . import comic_volumes
    comic_volumes.create_tables(db)
    db.execute('''CREATE TABLE IF NOT EXISTS comic_sources(
        id TEXT PRIMARY KEY, data TEXT NOT NULL, priority INTEGER NOT NULL,
        checked TEXT DEFAULT '', error TEXT DEFAULT '')''')
    db.execute('''CREATE TABLE IF NOT EXISTS comic_subscriptions(
        comic_id TEXT PRIMARY KEY REFERENCES comics(id) ON DELETE CASCADE, source_id TEXT NOT NULL,
        item TEXT NOT NULL, auto INTEGER DEFAULT 0, checked TEXT DEFAULT '', error TEXT DEFAULT '')''')
    if 'renamed' not in {r[1] for r in db.execute('PRAGMA table_info(comic_subscriptions)')}:
        db.execute("ALTER TABLE comic_subscriptions ADD COLUMN renamed INTEGER NOT NULL DEFAULT 0")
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
            previous = json.loads(old[0])
            data = dict(src,enabled=bool(previous.get('enabled')))
            if any(previous.get(k) != data.get(k) for k in ('kind','url','domains','rules')):
                invalidate_source_pages(db,src['id'])
            if dumps(data)!=old[0]:
                db.execute('UPDATE comic_sources SET data=? WHERE id=?',(dumps(data),src['id']))
            continue
        db.execute('''INSERT OR IGNORE INTO comic_sources(id,data,priority)
                      SELECT ?,?,COALESCE(MAX(priority),-1)+1 FROM comic_sources''',
                   (src['id'], dumps(dict(src, enabled=False))))


def _drop_page_list(locator, protected):
    # 还原和改规则都不能沿用旧的图页地址。保留已下载版本的顺序摘要以防错拼。
    urls = locator.pop('images', None)
    embedded = locator.get('episode', {}).pop('images', None)
    if (protected or locator.get('episode', {}).get('mode') == 'images') and (urls or embedded):
        locator['page_signature'] = net.digest(dumps(urls or embedded))
    locator['refresh'] = True
    locator['revision'] = uid()


def invalidate_source_pages(db, key):
    rows = db.execute("""SELECT h.id,h.locator,h.downloaded OR coalesce(d.done,0)>0
        FROM comic_chapters h JOIN comic_subscriptions s ON s.comic_id=h.comic_id
        LEFT JOIN comic_downloads d ON d.chapter_id=h.id
        WHERE s.source_id=? AND json_extract(h.locator,'$.kind')='network'""", (key,))
    for chapter, raw, protected in rows.fetchall():
        loc = json.loads(raw)
        _drop_page_list(loc, protected)
        db.execute('UPDATE comic_chapters SET locator=? WHERE id=?', (dumps(loc),chapter))


def _page_count(episode, fallback=1):
    links = episode.get('images')
    count = len(links) if isinstance(links,list) else episode.get('count',fallback)
    if type(count) is not int or not 0 < count <= 30000:
        raise ValueError('该话没有可阅读的图片或页数过多')
    return count


def _same_pages(locator, links, count):
    old = locator.get('images') or locator.get('episode',{}).get('images')
    signature = locator.get('page_signature')
    if len(links) < count:
        return False
    return old == links[:count] if old else bool(signature and signature == net.digest(dumps(links[:count])))


def _refresh_chapter(db, row, chapter, position, stamp):
    loc = json.loads(row['locator'])
    links = chapter.get('images')
    count = _page_count(chapter, row['page_count'])
    protected = row['downloaded'] or row['done']
    if protected and ((links and not _same_pages(loc, links, row['page_count']))
                      or (not links and count != row['page_count'])):
        # 旧版完整时仍可离线阅读。存在部分文件时，不继续混入另一个版本的页码。
        loc['revised'] = True
        count = row['page_count']
    else:
        if links:
            loc.pop('revised', None)
            loc.pop('page_signature', None)
            loc.pop('refresh', None)
            loc['images'] = links
        elif not protected and row['task'] != 'running':
            loc.pop('images', None)
            loc.pop('refresh', None)
            loc.pop('revised', None)
            loc.pop('page_signature', None)
        loc['episode'] = {k:v for k,v in chapter.items() if k != 'images'}
    grew = count > row['page_count']
    raw = dumps(loc)
    if (row['task'] == 'running' and raw != row['locator']) or (grew and row['downloaded']) or loc.get('revised'):
        hint = '原站页序或版本已变更，保留原有文件，请核对离线副本' if loc.get('revised') else '目录已更新，请确认后继续下载'
        db.execute("""UPDATE comic_downloads SET status='paused',updated=?,error=? WHERE chapter_id=?
                   AND status IN ('waiting','running','done') AND NOT (? AND status='done')""",
                   (stamp,hint,row['id'],int(not grew)))
    if raw != row['locator'] or row['missing'] or row['position'] != position or row['title'] != chapter['title'] or count != row['page_count']:
        db.execute("""UPDATE comic_chapters SET title=?,position=?,missing=0,locator=?,page_count=?,
                   is_read=CASE WHEN ? THEN 0 ELSE is_read END, is_new=MAX(is_new,?),
                   downloaded=CASE WHEN ? THEN 0 ELSE downloaded END WHERE id=?""",
                   (chapter['title'],position,raw,count,grew,grew,grew,row['id']))
    return grew or row['missing'] and not row['is_read']


def has_album_position(db, key):
    return db.execute("""SELECT 1 FROM comic_visits WHERE chapter_id=?
        UNION ALL SELECT 1 FROM comic_bookmarks WHERE chapter_id=?
        UNION ALL SELECT 1 FROM comics WHERE id=(SELECT comic_id FROM comic_chapters WHERE id=?)
          AND (json_extract(progress,'$.chapter_id')=? OR cover_chapter=?)
        UNION ALL SELECT 1 FROM comic_cover_state WHERE comic_id=(SELECT comic_id FROM comic_chapters WHERE id=?)
          AND json_extract(previous,'$.chapter')=?
        LIMIT 1""", (key,key,key,key,key,key,key)).fetchone() is not None


def _keep_previous_album(db, row, chapter):
    # 完整副本仍可读。已改序的残页不得续拼，旧书签也不能指向另一张图。
    if row['downloaded']:
        return False
    links = chapter.get('images')
    loc = json.loads(row['locator'])
    if not links and not loc.get('revised'):
        return False
    if links and _same_pages(loc, links, row['page_count']):
        return False
    key = row['id']
    if not row['done'] and not has_album_position(db, key):
        return False
    loc['revised'] = True
    db.execute('UPDATE comic_chapters SET locator=?,fingerprint=? WHERE id=?',
               (dumps(loc), net.digest('previous:'+key), key))
    return True


def _merge_chapters(db, comic_id, src, episodes, updating):
    stamp = now()
    current = {net.digest(ch['url']): ch for ch in episodes}
    known = {row['fingerprint']:row for row in db.execute("""
        SELECT h.*,d.status task,coalesce(d.done,0) done FROM comic_chapters h
        LEFT JOIN comic_downloads d ON h.id=d.chapter_id WHERE h.comic_id=? ORDER BY h.position""", (comic_id,))}
    # 拉取目录期间可能已取消收藏，在写入同一事务中核对当前状态。
    auto = single(db, '''SELECT s.auto AND c.favorite AND NOT c.trashed
                        AND json_extract(s.item,'$.mode') IN ('series','webimages')
                        FROM comic_subscriptions s JOIN comics c ON c.id=s.comic_id
                        WHERE s.comic_id=?''', (comic_id,))[0]
    added = renamed = 0
    more = False
    for pos,(fingerprint,chapter) in enumerate(current.items()):
        row = known.pop(fingerprint, None)
        revised = row is not None and _keep_previous_album(db,row,chapter)
        if revised:
            # 旧 ID 继续承载原进度、书签和历史。当前版由读者手动从目录选取。
            known['previous:'+row['id']] = row
            more = True
        elif row:
            renamed += row['title'] != chapter['title']
            if _refresh_chapter(db,row,chapter,pos,stamp):
                more = True
            continue
        chapter_id = uid()
        loc = dict(kind='network', chapter_id=chapter_id, source_id=src['id'],
                   episode={k:v for k,v in chapter.items() if k != 'images'})
        if chapter.get('images'):
            loc['images'] = chapter['images']
        db.execute('''INSERT INTO comic_chapters(id,comic_id,title,position,page_count,locator,fingerprint,is_new)
                      VALUES(?,?,?,?,?,?,?,?)''',
                   (chapter_id,comic_id,chapter['title'],pos,_page_count(chapter),dumps(loc),fingerprint,int(updating and not revised)))
        # 正传首话的第一页是题图，同站短篇按原始首图展示。
        if not updating and src['id'] == 'pepper' and pos == 0 and chapter.get('mode') == 'pepper':
            db.execute('UPDATE comics SET cover_page=1,cover_chapter=? WHERE id=?', (chapter_id,comic_id))
        if updating and not revised and auto and src.get('allow_download',True):
            db.execute("INSERT INTO comic_downloads(chapter_id,status,updated) VALUES(?,'waiting',?)", (chapter_id,stamp))
        if not revised:
            added += 1
    # 保留原 ID、进度、书签和文件。撤下话数不参与新目录的完成度与自动下载。
    for pos,row in enumerate(known.values(),len(current)):
        if not row['missing'] or row['position'] != pos:
            db.execute("UPDATE comic_chapters SET missing=1,position=? WHERE id=?", (pos,row['id']))
            db.execute("""UPDATE comic_downloads SET status='failed',updated=?,error='该话已从原站撤下'
                       WHERE chapter_id=? AND status IN ('waiting','running')""", (stamp,row['id']))
    if added or more:
        db.execute("""UPDATE comics SET updated_at=?,status=CASE WHEN status='done' THEN 'reading' ELSE status END
                      WHERE id=?""", (stamp,comic_id))
    db.execute("""UPDATE comic_subscriptions SET checked=?,last_success=?,renamed=?,error='' WHERE comic_id=?""",
               (stamp,stamp,renamed,comic_id))
    return added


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


class SharedLocation(ValueError):
    """离线核验不可依赖网络共享或映射盘。"""


def is_shared(path):
    if path.drive.startswith('\\\\'):
        return True
    if path.drive and os.name == 'nt':
        from ctypes import windll
        return windll.kernel32.GetDriveTypeW(str(path.anchor)) == 4  # DRIVE_REMOTE
    return False


def archive_store(store, locator, *, local_only=False):
    path = Path(locator['path'])
    if (len(path.parts)!=3 or path.parts[0]!='comic-downloads' or path.stem!='archive'
            or path.suffix not in net.ARCHIVES or str(UUID(path.parts[1])) != path.parts[1]):
        raise ValueError('漫画下载地址无效')
    shared = False
    for directory in _locations(store)[1]:
        if local_only and is_shared(directory):
            shared = True
            continue
        file = directory / path
        if file.resolve() == file and file.is_file():
            return SimpleNamespace(directory=directory)
    if shared:
        raise SharedLocation()
    raise ValueError('离线文件缺失，请重新获取')


def safe_path(store, chapter_id, *, local_only=False):
    if str(UUID(chapter_id)) != chapter_id:
        raise ValueError('章节标识无效')
    paths = _locations(store)[1]
    root = None
    shared = False
    for parent in paths:
        if local_only and is_shared(parent):
            shared = True
            continue
        if (parent/'comic-downloads'/chapter_id).is_dir():
            root = parent/'comic-downloads'
            break
    if root is None:
        if shared:
            raise SharedLocation()
        root = paths[0]/'comic-downloads'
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


def merge_ratings(db, items):
    """列表缺失来源中心数据时也不能降级。每个涉及的来源只解析一次。"""
    prefs = policy.settings(db)
    works = policy.mapping(prefs, 'works')
    source_ids = {row.get('source_id') for row in items if row.get('source_id')}
    ratings = {}
    if source_ids:
        rows = db.execute("SELECT id,data FROM comic_sources WHERE id IN (SELECT value FROM json_each(?))",
                          (dumps(list(source_ids)),))
        ratings = {key:policy.metadata(json.loads(raw), 'comic', prefs)['rating'] for key,raw in rows}
    for item in items:
        local = policy.mapping(works, item.get('comic_id') or item.get('id'))
        rating = ratings.get(item.get('source_id'))
        if rating == 'adult' or local.get('rating') == 'adult':
            item['rating'] = 'adult'
        elif rating and item.get('rating') in (None, 'unknown'):
            item['rating'] = rating
    return items


def require_display(db, key, *, cover=False):
    """本地副本也遵守分级和封面选择。仅本地模式不禁止读取已保存的作品。"""
    prefs = policy.settings(db)
    work = policy.mapping(policy.mapping(prefs, 'works'), key)
    if cover and work.get('hideCover'):
        raise ValueError('已隐藏此封面')
    record = db.execute("""SELECT o.data,json_extract(s.item,'$.rating') FROM comic_subscriptions s
                            JOIN comic_sources o ON o.id=s.source_id WHERE s.comic_id=?""", (key,)).fetchone()
    restricted = work.get('rating') == 'adult'
    if record:
        restricted |= record[1] == 'adult' or policy.metadata(json.loads(record[0]), 'comic', prefs)['rating'] == 'adult'
    if restricted:
        if prefs.get('showAdult') is not True:
            raise ValueError('当前内容分级设置不允许访问')
        if cover and prefs.get('covers') not in ('blur','show'):
            raise ValueError('已隐藏此封面')


def _hidden_example(db, src, item):
    """复制规则时可能没有来源 ID，按真实作品地址核对已有的隐藏设置。"""
    prefs = policy.settings(db)
    meta = policy.permit(db, src, 'comic', purpose='search')
    if not policy.visible_result(dict(item),meta,prefs,'search'):
        return True
    if (item.get('rating') == 'adult' or meta['rating'] == 'adult') and prefs.get('covers') != 'show':
        return True
    for key in db.execute("SELECT comic_id FROM comic_subscriptions WHERE json_extract(item,'$.url')=?", (item['url'],)):
        work = policy.mapping(policy.mapping(prefs, 'works'), key[0])
        if work.get('private') or work.get('hideTitle') or work.get('hideCover'):
            return True
        try:
            require_display(db, key[0], cover=True)
        except ValueError:
            return True
        if policy.restricted_work(db,'comic',key[0]) or work.get('rating') == 'adult':
            return True
    return False


class ActivityChange(BaseModel):
    model_config = ConfigDict(extra='forbid')
    generation: str = Field(min_length=1)
    scheduled: StrictBool | None = None
    paused: StrictBool | None = None


def _record_unavailable(db, key, damaged, index):
    page = f'第 {index+1} 页' if index is not None else '离线文件'
    hint = (page+'异常，原文件已保留。请从完好备份恢复，或将异常页另存并移出后重试' if damaged else
            page+'缺失，请在下载管理中重新获取')
    db.execute("""UPDATE comic_chapters SET downloaded=0,
               locator=json_set(locator,'$.damaged',?,'$.damaged_page',?) WHERE id=?""",
               (int(damaged),index if damaged else None,key))
    db.execute("UPDATE comic_downloads SET status='failed',updated=?,error=? WHERE chapter_id=?", (now(),hint,key))
    return hint


def _download_permission(db, key, store=None):
    row = single(db, """SELECT h.comic_id,h.missing,h.downloaded,o.data,c.trashed,
          h.page_count,json_extract(h.locator,'$.damaged_page') AS damaged_page,
          json_extract(h.locator,'$.revised') AS revised,json_extract(h.locator,'$.damaged') AS damaged
          FROM comic_chapters h JOIN comics c ON c.id=h.comic_id
          JOIN comic_subscriptions s ON s.comic_id=h.comic_id JOIN comic_sources o ON o.id=s.source_id WHERE h.id=?""",(key,))
    if row['trashed'] or row['missing']:
        raise ValueError('漫画已在回收站或这话已从原站撤下')
    if row['revised']:
        raise ValueError('原站页序已变更，请核对离线副本和备份')
    if row['damaged']:
        # 仅允许用户明确重试已移出原位置的异常页。原件在位或路径不确定时不接续。
        page = row['damaged_page']
        if not store or type(page) is not int or not 0 <= page < row['page_count']:
            raise ValueError('该话有异常文件，请先核对备份')
        try:
            (safe_path(store,key) / f'{page}.page').lstat()
        except FileNotFoundError:
            pass
        except OSError:
            raise ValueError('无法检查异常页，请先核对备份') from None
        else:
            raise ValueError('异常文件仍在原位置，请先核对备份')
    src = json.loads(row['data'])
    policy.permit(db,src,'comic',work=row['comic_id'])
    if not src['enabled'] or not src.get('allow_download', True):
        raise ValueError('来源已停用或未获离线授权')
    return bool(row['damaged'])


def _active_download(db, key, ticket):
    if not db.execute("SELECT 1 FROM comic_downloads WHERE chapter_id=? AND status='running' AND updated=?",
                      (key,ticket)).fetchone():
        return False
    try:
        _download_permission(db,key)
    except ValueError as error:
        db.execute("UPDATE comic_downloads SET status='paused',updated=?,error=? WHERE chapter_id=?", (now(),str(error),key))
        return False
    return True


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
                invalid = False
                index = None
                if loc['kind'] == 'network':
                    try:
                        folder = safe_path(self.store, row['id'])
                        for index in range(row['page_count']):
                            path = folder / f'{index}.page'
                            if path.is_symlink() or path.exists() and (not path.is_file() or not 0 < path.stat().st_size <= net.MAX_IMAGE):
                                invalid = True
                            if invalid or not path.is_file():
                                break
                        else:
                            continue
                    except (OSError, ValueError):
                        invalid = True
                else:
                    try:
                        archive_store(self.store,loc)
                        continue
                    except (OSError,ValueError):
                        pass
                _record_unavailable(db,row['id'],invalid,index)

    def source(self, key, *, disabled=False, work='', purpose='read', rating=''):
        def allowed(db, data):
            policy.permit(db, data, 'comic', work=work, purpose=purpose)
            if rating == 'adult' and policy.settings(db).get('showAdult') is not True:
                raise ValueError('当前内容分级设置不允许访问')
        with self.store.read() as db:
            generation = self.store.meta(db,'generation')
            saved = single(db, 'SELECT data FROM comic_sources WHERE id=?', (key,))[0]
            data = json.loads(saved)
            allowed(db, data)
        if not disabled and not data['enabled']:
            raise ValueError('该来源已停用，已下载内容仍可离线查看')
        def guard():
            with self.store.read() as db:
                allowed(db, data)
                if (self.stop.is_set() or generation != self.store.meta(db,'generation')
                        or single(db, 'SELECT data FROM comic_sources WHERE id=?', (key,))[0] != saved):
                    raise ValueError('漫画源已更改、停用或书库已切换，请重新打开')
        data['_guard'] = guard
        data['_secret'] = (net.credential(self.store.root, data)
                           if data['kind'] in ('site','direct','opds','webdav') else {})
        return data

    def save(self, data):
        key = data.get('id') or uid()
        generation = data.get('generation')
        if not isinstance(generation, str) or not generation:
            raise ValueError('请刷新来源中心后保存')
        with ExitStack() as rollback:
            with self.store.transaction(generation) as db:
                src = self._save_source(db, data, key, rollback)
            rollback.pop_all()
            if data.get('clear') or any(data.get(k) for k in ('user','password','token')):
                self.clear_cache()
            return src

    def _save_source(self, db, data, key, rollback):
        secret = None
        old = db.execute('SELECT data,priority FROM comic_sources WHERE id=?', (key,)).fetchone()
        if not old and data.get('id'):
            raise ValueError('漫画源已失效，请重新添加')
        if key in net.BUILTIN_MAP:
            src = dict(json.loads(old[0]), enabled=bool(data.get('enabled', False)))
        elif old and json.loads(old[0])['kind']=='legado':
            src = dict(json.loads(old[0]), enabled=bool(data.get('enabled',False)))
        else:
            previous = json.loads(old[0]) if old else {}
            labels = {k: previous[k] for k in ('glowRating','glowLanguage','glowGenres') if k in previous}
            changed_rules = previous.get('rules') != data.get('rules') or previous.get('kind') != data.get('kind')
            src = dict(net.validate_source({**labels, **data}, check_rules=changed_rules), id=key)
            if previous.get('glowRating') == 'adult':
                src['glowRating'] = 'adult'
            if previous.get('kind') == 'direct' and (src['kind'] != 'direct' or previous['url'] != src['url']):
                using = db.execute("""SELECT 1 FROM comic_subscriptions WHERE source_id=?
                                      UNION ALL SELECT 1 FROM comic_volumes WHERE source_id=? LIMIT 1""",
                                   (key,key)).fetchone()
                if using:
                    raise ValueError('这条直链已关联整卷或下载任务。请另建来源，以便原卷仍可补取')
            # 本机凭据不入库。随机版本号仅用于阻断修改账号前已经开始的请求。
            supplied = any(data.get(field) for field in ('user','password','token'))
            if supplied and data.get('clear'):
                raise ValueError('请在更换凭据和清空凭据中选择一种操作')
            if supplied or data.get('clear'):
                secret = {k: str(data.get(k) or '') for k in ('user', 'password', 'token')}
                src['access_version'] = uid()
            elif previous.get('access_version'):
                src['access_version'] = previous['access_version']
            unchanged = old and secret is None and all(
                previous.get(k)==src.get(k) for k in ('url','kind','domains','lan','rules'))
            src['allow_download'] = bool(unchanged and previous.get('allow_download', True))
            if not unchanged:
                policy.revoke(db, 'comic', key)
                if old:
                    invalidate_source_pages(db,key)
                db.execute("DELETE FROM source_tests WHERE family='comic' AND id=?",(key,))
        if src['enabled'] and not (old and json.loads(old[0])['enabled'] and policy.confirmed(db, 'comic', key)):
            policy.enable(db, src, 'comic')
        if not src['enabled']:
            policy.revoke(db, 'comic', key)
        priority = old[1] if old else db.execute('SELECT COALESCE(MAX(priority),0)+1 FROM comic_sources').fetchone()[0]
        db.execute('''INSERT INTO comic_sources(id,data,priority) VALUES(?,?,?)
            ON CONFLICT(id) DO UPDATE SET data=excluded.data,error='',checked='' ''', (key, dumps(src), priority))
        if not src['enabled'] or not src.get('allow_download', True):
            from .source_import import pause
            pause(db,key,True)
        if secret is not None:
            # 验证和写库语句均成功后才替换加密文件，提交异常时恢复原文件。
            path = net.credential_path(self.store.root,src)
            prior = path.read_bytes() if path.is_file() else None
            if data.get('clear'):
                # 导出和订阅通过该专属文件是否存在判断本机凭据，不能留下空的加密记录。
                if prior is not None:
                    path.unlink()
                    rollback.callback(path.write_bytes, prior)
            else:
                net.credential(self.store.root, src, secret)
                if prior is None:
                    rollback.callback(path.unlink, missing_ok=True)
                else:
                    rollback.callback(path.write_bytes, prior)
        return src

    def search(self, key, query='', folder='', test=False, volumes=False, page=1, purpose='', category='', headers=None):
        if type(page) is not int or not 1 <= page <= 1000:
            raise ValueError('页码应在 1 到 1000 之间')
        if not isinstance(query, str) or len(query) > 160 or purpose not in ('', 'search', 'discovery', 'private', 'random'):
            raise ValueError('检索内容或范围无效')
        purpose = purpose or ('search' if query.strip() else 'discovery')
        src = self.source(key, purpose=purpose)
        src.update(_page=page, _category=category)
        with self.store.read() as db:
            meta = policy.permit(db, src, 'comic', purpose=purpose)
            prefs = policy.settings(db)
            allow_cover = meta['rating'] != 'adult' or prefs.get('covers') in ('blur', 'show')
            if src['kind'] in net.SERIES:
                # 单系列站点按已入架作品决定是否能取图。不能先下载图片，等返回时才遮掉。
                for work, rating in db.execute("SELECT comic_id,json_extract(item,'$.rating') FROM comic_subscriptions WHERE source_id=?", (key,)):
                    local = policy.mapping(policy.mapping(prefs, 'works'), work)
                    if local.get('private') or local.get('hideTitle') or local.get('hideCover'):
                        allow_cover = False
                    if rating == 'adult' or local.get('rating') == 'adult':
                        allow_cover = False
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
                allow_cover = allow_cover and all(r.get('rating') != 'adult' for r in rows)
                chapters = net.episodes(src, dict(url=src['url']))
                if not chapters:
                    raise ValueError('来源未返回可阅读的章节')
                if not test and allow_cover and not src.get('_cover') and src['kind']!='sss':
                    try:
                        src['_cover'] = net.image_urls(src,chapters[0])[0]
                    except (ValueError,IndexError):
                        pass
                for item in rows:
                    item.update(latest=chapters[-1]['title'],count=len(chapters))
                    if not test and allow_cover and src.get('_cover'):
                        try:
                            item['cover'] = thumbnail(src,src['_cover'])
                        except ValueError:
                            pass
            for row in rows:
                row.setdefault('language',meta['language'])
                row.setdefault('region',src.get('region','其他'))
                row['source_name'] = src['name']
            result = dict(items=[dict(i, source=key) for i in without_tokens(rows, src['_secret'])], error='')
        except Exception as e:
            result = dict(items=[], error=failure(e))
        with self.store.transaction(generation) as db:
            src['_guard']()
            db.execute('UPDATE comic_sources SET checked=?,error=? WHERE id=?', (now(), result['error'], key))
            had_items = bool(result['items'])
            if had_items:
                meta = policy.permit(db, src, 'comic', purpose=purpose)
                prefs = policy.settings(db)
                known = {r[0]: r[1:] for r in db.execute("""SELECT c.source_key,c.id,c.favorite,c.trashed,json_extract(s.item,'$.rating')
                    FROM comics c JOIN comic_subscriptions s ON s.comic_id=c.id WHERE s.source_id=?""", (key,))}
                for item in result['items']:
                    match = known.get(net.digest(key + '\n' + item['url']))
                    if match:
                        item.update(comic_id=match[0], favorite=bool(match[1]), trashed=bool(match[2]))
                        if match[3] == 'adult':
                            item['rating'] = 'adult'
                result['items'] = [r for r in result['items']
                                   if policy.visible_result(r, meta, prefs, purpose, r.get('comic_id'), headers)]
            if headers is not None and not result['error']:
                if '_has_next' in src:
                    headers['X-GlowCat-Continue'] = '1' if src['_has_next'] else '0'
                elif not result['items'] and (had_items or src.get('_filtered_page')):
                    headers['X-GlowCat-Continue'] = '1'
        return result

    def import_item(self, key, item, *, existing=None):
        generation = self.store.generation()
        if not isinstance(item, dict) or not isinstance(item.get('url'), str):
            raise ValueError('来源作品信息不完整，请重新搜索')
        source_key = net.digest(key + '\n' + item['url'])
        with self.store.read() as db:
            match = db.execute("SELECT id FROM comics WHERE source='network' AND source_key=?", (source_key,)).fetchone()
        src = self.source(key, work=match[0] if match else '', rating=item.get('rating'))
        details = {k:item[k][:size] for k,size in [('author',160),('description',3000),('language',40),('version',120)]
                   if isinstance(item.get(k),str)}
        if item.get('rating') in policy.RATINGS:
            details['rating'] = item['rating']
        if src['kind'] == 'legado' and isinstance(item.get('finished'), bool):
            if any(src['rules'].get(section, {}).get('bookStatus') for section in ('ruleSearch', 'ruleExplore')):
                details['finished'] = item['finished']
        item = {k: item[k] for k in ('url', 'mode', 'title', 'count', 'ext') if k in item}
        item.update(details)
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
            if src['kind'] not in ('direct','opds','webdav','densho','wolf','commons','open-volumes'):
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
            added = _merge_chapters(db,comic_id,src,episodes,bool(existing))
        return dict(id=comic_id, added=added)

    def _series(self, db, src, item, source_key):
        row = db.execute("SELECT id,trashed FROM comics WHERE source='network' AND source_key=?", (source_key,)).fetchone()
        if row:
            if row['trashed']:
                raise ValueError('已移入回收站，无法更新')
            return row['id']
        comic_id = uid()
        # 入架后以读者标注为准，原站更新不覆盖手动修改或清空。
        db.execute('''INSERT INTO comics(id,title,author,source,source_key,description,favorite,completed,created_at,updated_at)
                      VALUES(?,?,?,'network',?,?,1,?,?,?)''',
                   (comic_id, item['title'][:256], item.get('author') or src.get('author',''), source_key, item.get('description') or src.get('note') or src['name'],
                    item.get('finished'), now(), now()))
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

    def chapter_source(self, key, source_id, purpose='read'):
        with self.store.read() as db:
            work = single(db, 'SELECT comic_id FROM comic_chapters WHERE id=?', (key,))[0]
        return self.source(source_id, work=work, purpose=purpose)

    def prepare(self, chapter_id, *, purpose='read'):
        with self.guards[hash(chapter_id) % len(self.guards)]:
            with self.store.read() as db:
                generation = self.store.meta(db,'generation')
                row = single(db, """SELECT h.*,s.item,coalesce(d.done,0) done FROM comic_chapters h
                     LEFT JOIN comic_subscriptions s ON h.comic_id=s.comic_id
                     LEFT JOIN comic_downloads d ON h.id=d.chapter_id WHERE h.id=?""", (chapter_id,))
                require_display(db,row['comic_id'],cover=purpose=='cover')
            loc = json.loads(row['locator'])
            if loc['kind'] != 'network' or row['downloaded']:
                return loc, row['page_count']
            if row['missing']:
                raise ValueError('该话已从原站撤下，未完整下载')
            if loc.get('revised'):
                raise ValueError('原站页序已变更。请检查更新，再从目录选择新版。原有阅读记录已保留。')
            if loc.get('images'):
                return loc, len(loc['images'])
            src = self.chapter_source(chapter_id, loc['source_id'], purpose)
            if loc.get('refresh'):
                # 恢复旧库或换规则后，以新目录校验稳定身份，不能复用旧的内嵌图片或临时域名。
                rows = without_tokens(net.episodes(src,json.loads(row['item'])),src['_secret'])
                episode = next((ch for ch in rows if net.digest(ch['url'])==row['fingerprint']), None)
                if not episode:
                    raise ValueError('新目录没有这话，请先检查更新或切换来源')
            else:
                episode = loc['episode']
            images = without_tokens(net.image_urls(src, episode), src['_secret'])
            if not 0 < len(images) <= 30000:
                raise ValueError('该话没有可阅读的图片或页数过多')
            conflict = row['done'] and not _same_pages(loc,images,row['page_count'])
            if not row['done'] and loc.get('page_signature') and not _same_pages(loc, images, row['page_count']):
                raise ValueError('原站图册页序已改变。请先检查更新，再从目录选择新版。')
            if conflict:
                loc['revised'] = True
            else:
                loc['episode'] = {k:v for k,v in episode.items() if k != 'images'}
                loc['images'] = images
                loc.pop('refresh', None)
                loc.pop('page_signature', None)
            with self.store.transaction(generation) as db:
                src['_guard']()
                changed = db.execute("""UPDATE comic_chapters SET locator=?,page_count=? WHERE id=?
                    AND locator=? AND missing=0 AND downloaded=0""",
                    (dumps(loc),row['page_count'] if conflict else len(images),chapter_id,row['locator']))
                if changed.rowcount != 1:
                    raise ValueError('目录已更新，请重新打开这话')
            if conflict:
                raise ValueError('新页表与已有离线页不一致，已停止补页并保留原文件')
            return loc, len(images)

    def clear_cache(self):
        with self.cache_lock:
            self.cache.clear()
            self.cache_size = 0

    def _mark_damaged(self, generation, key, damaged, index):
        with self.store.transaction(generation) as db:
            hint = _record_unavailable(db,key,damaged,index)
        raise ValueError(hint)

    def read_page(self, locator, index, *, cached_only=False, purpose='read'):
        generation = self.store.generation()
        if locator.get('kind') == 'download':
            from .comic_local import read_local
            try:
                return read_local(archive_store(self.store,locator), locator, index)
            except (OSError, ValueError):
                with self.store.transaction(generation) as db:
                    db.execute("""UPDATE comic_chapters SET downloaded=0 WHERE json_extract(locator,'$.kind')='download'
                                AND json_extract(locator,'$.path')=?""",(locator['path'],))
                raise ValueError('离线整卷无法读取，原文件已保留，请重新获取或恢复备份') from None
        key = locator['chapter_id']
        with self.store.read() as db:
            row = single(db, """SELECT comic_id,missing,downloaded,locator,page_count FROM comic_chapters WHERE id=?""", (key,))
            require_display(db,row['comic_id'],cover=purpose=='cover')
        locator = json.loads(row['locator'])
        if not 0 <= index < row['page_count']:
            raise ValueError('页码不在有效范围内')
        if row['missing'] and not row['downloaded']:
            raise ValueError('该话已从原站撤下，未完整下载')
        if locator.get('revised') and not row['downloaded']:
            raise ValueError('原站页序已变更，请核对已有的离线页')
        if locator.get('refresh') and not row['downloaded']:
            if cached_only:
                return None
            # 原图接口可能先于阅读器的准备请求抵达，局部文件也要先核对页序。
            locator, count = self.prepare(key,purpose=purpose)
            if index >= count:
                raise ValueError('页码不在有效范围内')
        try:
            path = safe_path(self.store, key) / f'{index}.page'
            if path.is_symlink() or path.exists():
                from .comic_storage import _safe_file
                identity = _safe_file(self.store,path)
                if not 0 < identity[3] <= net.MAX_IMAGE:
                    raise ValueError('离线页大小异常')
                data = net.verify_image(path.read_bytes())
                # verify() 不解码 JPEG，截断文件还需要检查像素是否可读。
                with Image.open(BytesIO(data[0])) as image:
                    image.load()
                return data
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            self._mark_damaged(generation,key,True,index)
        if row['downloaded']:
            self._mark_damaged(generation,key,False,index)
        if cached_only:
            loc = locator
            if not loc.get('images') or loc.get('revised'):
                return None
        else:
            loc, count = self.prepare(key, purpose=purpose)
            if not loc.get('images') or not 0 <= index < count:
                raise ValueError('目录已更新，请重新打开这话')
            if loc.get('damaged'):
                raise ValueError('该话含损坏的离线文件，请先核对备份')
        cache_key = (generation,key,index,loc.get('revision'),loc['images'][index])
        with self.cache_lock:
            if cache_key in self.cache:
                self.cache.move_to_end(cache_key)
                return self.cache[cache_key]
        if cached_only:
            return None
        src = self.chapter_source(key, loc['source_id'], purpose)
        url = loc['images'][index]
        data = net.verify_image(net.request(src, url, net.MAX_IMAGE), page_url=url)
        self._guard(generation)
        src['_guard']()
        with self.store.read() as db:
            current = single(db,'SELECT missing,locator FROM comic_chapters WHERE id=?',(key,))
            if current['missing'] or json.loads(current['locator']) != loc:
                raise ValueError('目录已变更，请重新打开这话')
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
            policy.permit(db, source, 'comic', work=comic_id)
            if not source['enabled'] or not source.get('allow_download',True):
                raise ValueError('来源已停用或未获离线授权')
            if json.loads(row[0])['mode'] == 'file':
                raise ValueError('此来源提供整本文件，请使用重新获取文件')
            ids = {r[0] for r in db.execute("""SELECT id FROM comic_chapters WHERE comic_id=? AND downloaded=0 AND missing=0
                       AND coalesce(json_extract(locator,'$.revised'),0)=0 AND coalesce(json_extract(locator,'$.damaged'),0)=0""", (comic_id,))}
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
            return (key, generation, ticket) if _active_download(db,key,ticket) else None

    def _worker(self):
        while not self.stop.wait(.35):
            if not self.store.background_online:
                continue
            key = None
            try:
                claim = self._claim_download()
                if not claim:
                    continue
                key, generation, ticket = claim
                self._download(key, generation, ticket)
            except Exception as e:
                if key:
                    message = download_storage_error(e) or failure(e)

                    def mark_failed(db):
                        if _active_download(db, key, ticket):
                            db.execute("UPDATE comic_downloads SET status='failed',error=? WHERE chapter_id=?", (message, key))

                    self.store.record_download_error('pages', generation, self.stop, mark_failed)
            finally:
                if key:
                    self.speeds.pop(key,None)

    def _download(self, key, generation, ticket):
        with self.store.transaction(generation) as db:
            if not _active_download(db,key,ticket):
                return
        loc, count = self.prepare(key)
        folder = safe_path(self.store, key)
        started, received, written = time.monotonic(), 0, 0
        for i in range(count):
            if self.stop.is_set():
                return
            with self.store.transaction(generation) as db:
                if not _active_download(db,key,ticket):
                    return
            path = folder / f'{i}.page'
            data, _ = self.read_page(loc, i)
            with self.write_lock, self.store.transaction(generation) as db:
                if self.stop.is_set() or not _active_download(db,key,ticket):
                    return
                folder.mkdir(exist_ok=True, parents=True)
                if path.exists() or path.is_symlink():
                    from .comic_storage import _safe_file
                    existing = _safe_file(self.store,path)
                    if existing[3] != len(data) or path.read_bytes() != data:
                        raise ValueError('本机离线文件已变化，已保留，请核对原文件')
                else:
                    try:
                        with Image.open(BytesIO(data)) as image:
                            image.load()
                    except (OSError, SyntaxError, Image.DecompressionBombError):
                        raise ValueError('图页内容不完整，已暂停写入') from None
                    # 书库可能位于深目录。缩短临时名，仍排他创建，只清理由本次打开的文件。
                    tmp = folder / (uid().replace('-', '')[:12] + '.pending')
                    try:
                        output = tmp.open('xb')
                        try:
                            with output:
                                output.write(data)
                            # Windows 上目标已存在时拒绝覆盖。
                            tmp.rename(path)
                        finally:
                            tmp.unlink(missing_ok=True)
                    except OSError:
                        raise ValueError('无法保存离线图页，请检查书库路径长度、磁盘空间和写入权限') from None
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
                rows = db.execute("""SELECT s.*,o.data AS source_config FROM comic_subscriptions s JOIN comics c ON s.comic_id=c.id
                    JOIN comic_sources o ON o.id=s.source_id WHERE c.trashed=0 AND json_extract(o.data,'$.enabled')=1
                    AND ((?='' AND c.favorite=1) OR s.comic_id=?)""", (comic_id,comic_id)).fetchall()
            total, errors = 0, []
            for row in rows:
                self._guard(generation)
                if not comic_id:
                    with self.store.read() as db:
                        src = json.loads(single(db,'SELECT data FROM comic_sources WHERE id=?',(row['source_id'],))[0])
                        try:
                            policy.permit(db, src, 'comic', work=row['comic_id'])
                        except ValueError:
                            continue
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
                        db.execute("""UPDATE comic_subscriptions SET error=?,checked=?
                                   WHERE comic_id=? AND item=? AND EXISTS (
                                       SELECT 1 FROM comic_sources o
                                       WHERE o.id=comic_subscriptions.source_id AND o.data=?)""",
                                   (errors[-1],now(),row['comic_id'],row['item'],row['source_config']))
            return dict(added=total, errors=errors)
        finally:
            self.check_lock.release()

    def _schedule(self):
        while not self.stop.is_set():
            if not self.store.background_online:
                self.stop.wait(.5)
                continue
            try:
                self.check(scheduled=True)
            except Exception:
                # 恢复资料、手动检查或退出时留待下一轮。
                pass
            if self.stop.wait(300):
                break


def thumbnail(src,url, *, sample=False):
    from base64 import b64encode
    blob = net.verify_image(net.request(src,url,net.MAX_IMAGE), page_url=url)[0]
    with Image.open(BytesIO(blob)) as image:
        image.thumbnail((1300,2400) if sample else (360,400))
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
            prefs = policy.settings(db)
            return [dict(src, checked=row['checked'],error=row['error'], **policy.metadata(src,'comic',prefs))
                    for row in db.execute('SELECT * FROM comic_sources ORDER BY priority') for src in [json.loads(row['data'])]]

    @app.post(base+'sources/save')
    def save_source(data: dict):
        return network.save(data)

    @app.post(base+'sources/reorder')
    def reorder(data: dict):
        generation, ids = data.get('generation'), data.get('ids')
        if not isinstance(generation,str) or not generation or not isinstance(ids,list) or not all(isinstance(k,str) for k in ids):
            raise ValueError('请刷新来源中心后排序')
        with store.transaction(generation) as db:
            keys = {r[0] for r in db.execute('SELECT id FROM comic_sources')}
            if keys != set(ids) or len(keys) != len(ids):
                raise ValueError('来源列表已变化，请重新排序')
            db.executemany('UPDATE comic_sources SET priority=? WHERE id=?', enumerate(ids))
        return True

    @app.post(base+'sources/load')
    def load_rule(data: dict):
        from .source_import import rule_guard
        guard = rule_guard(store, store.generation())
        guard()
        src = net.validate_source(dict(name='配置文件',url=data['url'],kind='direct'))
        try:
            rule = json.loads(net.request(dict(src, _guard=guard),src['url'],32768))
            result = net.validate_source(dict(rule,lan=False), check_rules=True)
        except Exception:
            guard()
            raise ValueError('无法读取规则文件，请提供公开的 HTTPS JSON 配置链接') from None
        guard()
        return result

    @app.post(base+'sources/search')
    def search(data: dict, response: Response):
        return network.search(data['source'],data.get('query',''),data.get('folder',''),data.get('test',False),
                              volumes=data.get('volumes',False) and data['source']=='commons',
                              page=data.get('page',1), purpose=data.get('purpose',''), category=data.get('category',''),
                              headers=response.headers)

    @app.post(base+'sources/check-rule')
    def check_rule(data: dict):
        if not isinstance(data.get('source'),dict) or data.get('step') not in (1,2,3,4,5):
            raise ValueError('请提供站点配置和检测步骤')
        src = net.validate_source(data['source'])
        src['id'] = data['source'].get('id','')
        if src['kind'] != 'site':
            raise ValueError('仅支持自定义站点规则预览')
        generation = store.generation()
        def guard():
            with store.read() as db:
                if store.meta(db,'generation') != generation:
                    raise ValueError('书库已切换，请重新检测')
                policy.permit(db, src, 'comic', purpose='search')
        src['_guard'] = guard
        guard()
        try:
            step = data['step']
            if step == 1:
                net.request(src,src['url'])
                return {'message':'已连接站点首页'}
            hits = net.discover(src,data.get('query',''))
            if not hits:
                raise ValueError('没有搜索结果')
            hidden = {'message':f"找到 {len(hits)} 条，首条样本已隐藏，请更换关键词"}
            with store.read() as db:
                if _hidden_example(db,src,hits[0]):
                    return hidden
            if step == 2:
                return {'message':f"找到 {len(hits)} 条，首条为 {hits[0]['title']}"}
            if step == 3:
                detail = net.details(src,hits[0])
                result = {'message':' · '.join(str(detail.get(k)) for k in ('title','author','description') if detail.get(k))[:200]}
            else:
                episodes = net.episodes(src,hits[0])
                if step == 4:
                    result = {'message':f"共 {len(episodes)} 话，第一话为 {episodes[0]['title']}"}
                else:
                    images = net.image_urls(src, episodes[0])
                    with store.read() as db:
                        if _hidden_example(db,src,hits[0]):
                            return hidden
                    result = {'message':f"首话共 {len(images)} 页", 'cover':thumbnail(src,images[0])}
            guard()
            with store.read() as db:
                return hidden if _hidden_example(db,src,hits[0]) else result
        except Exception as e:
            raise ValueError(failure(e)) from None

    @app.post(base+'sources/preview')
    def preview(data: dict):
        item = data['item']
        if not isinstance(item, dict) or not isinstance(item.get('url'), str):
            raise ValueError('来源作品信息不完整，请重新搜索')
        with store.read() as db:
            key = net.digest(data['source']+'\n'+item['url'])
            saved = db.execute("SELECT id FROM comics WHERE source='network' AND source_key=?", (key,)).fetchone()
        src = network.source(data['source'], work=saved[0] if saved else '', rating=item.get('rating'))
        page = data.get('page', 0)
        chapter = data.get('chapter_id', '')
        sample = data.get('sample') is True
        if type(page) is not int or not 0 <= page < 30000 or not isinstance(chapter, str):
            raise ValueError('试读位置无效，请从目录重新选择')
        try:
            if src['kind'] == 'site':
                item = net.details(src,item)
            episodes = without_tokens(net.episodes(src, item), src['_secret'])
            if not episodes:
                raise ValueError('未读到有效目录，请稍后重试')
            entries = [dict(title=row['title'], id=net.digest(row['url'])) for row in episodes]
            idx = next((i for i,c in enumerate(entries) if c['id'] == chapter), -1) if chapter else 0
            if idx < 0:
                raise ValueError('原站目录已变更，请重新选择章节')
            result = dict(chapters=len(episodes), first=entries[0]['title'], pages=0, page=page,
                          chapter_id=entries[idx]['id'], titles=entries, cover='',
                          author=item.get('author',''), description=item.get('description',''))
            if data.get('directory') is True:
                src['_guard']()
                return result
            links = net.image_urls(src, episodes[idx])
            if not 0 <= page < len(links) <= 30000:
                raise ValueError('没有可读的这一页，请重新选择')
            result['pages'] = len(links)
            with store.read() as db:
                try:
                    policy.permit(db, src, 'comic', purpose='read' if sample else 'cover', work=saved[0] if saved else '')
                    if not sample and item.get('rating') == 'adult' and policy.settings(db).get('covers') not in ('blur', 'show'):
                        return result
                except ValueError:
                    if sample:
                        raise
                    return result
            result['cover'] = thumbnail(src, links[page], sample=True) if sample else thumbnail(src,links[0])
            src['_guard']()
            return result
        except Exception as e:
            raise ValueError(failure(e)) from None

    @app.post(base+'sources/add')
    def add(data: dict):
        try:
            generation = data.get('generation', store.generation())
            if generation != store.generation():
                raise ValueError('书库已切换，请重新打开作品')
            result = network.import_item(data['source'],data['item'])
            # 试读转入架后只按同一来源的章节身份续读。目录变化时进入新书目录手选。
            if data.get('chapter_id') and result.get('id'):
                with store.transaction(generation) as db:
                    match = db.execute('SELECT id FROM comic_chapters WHERE comic_id=? AND fingerprint=?',
                                       (result['id'], data['chapter_id'])).fetchone()
                    if match:
                        result['chapter_id'] = match[0]
            return result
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
        with store.read() as db:
            return merge_ratings(db, [dict(row) for row in db.execute("""SELECT s.comic_id,s.source_id,c.title,c.favorite,c.completed,c.updated_at,s.checked,s.last_success,s.error,s.auto,s.renamed,
                json_extract(o.data,'$.enabled') AS enabled,COALESCE(json_extract(o.data,'$.allow_download'),1) AS allow_download,
                (SELECT title FROM comic_chapters WHERE comic_id=c.id AND missing=0 ORDER BY position DESC LIMIT 1) AS latest,
                (SELECT title FROM comic_chapters WHERE comic_id=c.id AND id=json_extract(c.progress,'$.chapter_id')) AS current_title,
                json_extract(c.progress,'$.page') AS page,
                MAX(CASE WHEN h.id=json_extract(c.progress,'$.chapter_id') THEN h.missing ELSE 0 END) AS current_missing,
                (SELECT id FROM comic_chapters WHERE comic_id=c.id AND missing=0 AND is_read=0 ORDER BY position LIMIT 1) AS next_unread,
                SUM(h.is_read AND NOT h.missing) AS read_count,SUM(h.downloaded AND NOT h.missing) AS downloaded,
                SUM(h.missing) AS withdrawn, SUM(coalesce(json_extract(h.locator,'$.revised'),0)) AS revised,
                json_extract(s.item,'$.mode') AS mode,json_extract(s.item,'$.rating') AS rating,json_extract(o.data,'$.name') AS source,
                SUM(NOT h.missing) AS total,SUM(h.is_new AND NOT h.missing) AS added FROM comic_subscriptions s
                JOIN comics c ON c.id=s.comic_id JOIN comic_chapters h ON c.id=h.comic_id
                JOIN comic_sources o ON o.id=s.source_id WHERE c.trashed=0 GROUP BY c.id ORDER BY added DESC,c.updated_at DESC""")])

    @app.post(base+'updates/check')
    def check(data: dict):
        return network.check(data.get('id',''))

    @app.post(base+'updates/auto')
    def toggle(data: dict):
        with store.transaction() as db:
            if data.get('auto'):
                config, following, mode = single(db, '''SELECT o.data,c.favorite AND NOT c.trashed,json_extract(s.item,'$.mode')
                    FROM comic_subscriptions s JOIN comic_sources o ON s.source_id=o.id
                    JOIN comics c ON c.id=s.comic_id WHERE s.comic_id=?''', (data['id'],))
                if not following or mode not in ('series', 'webimages'):
                    raise ValueError('仅收藏中的连载漫画可以自动下载新话')
                src = json.loads(config)
                policy.permit(db, src, 'comic', work=data['id'])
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
        store.check_download_writes('pages')
        with store.read() as db:
            rows = db.execute("""
                SELECT d.*,h.title,h.page_count,h.position,h.missing,c.title AS series,c.id AS comic_id,s.source_id,
                    json_extract(s.item,'$.rating') AS rating, coalesce(json_extract(h.locator,'$.damaged'),0) AS damaged,
                    coalesce(json_extract(h.locator,'$.revised'),0) AS revised
                FROM comic_downloads d JOIN comic_chapters h ON h.id=d.chapter_id JOIN comics c ON c.id=h.comic_id
                LEFT JOIN comic_subscriptions s ON s.comic_id=c.id WHERE c.trashed=0 ORDER BY
                CASE d.status WHEN 'running' THEN 0 WHEN 'waiting' THEN 1 ELSE 2 END,d.updated DESC""")
            items, denied = [], {}
            for row in rows:
                item = dict(row,speed=network.speeds.get(row['chapter_id'],0),can_retry=False)
                if item['status'] in ('failed','cancelled','paused') and not (row['missing'] or row['revised']):
                    key = row['chapter_id'] if row['damaged'] else row['comic_id']
                    if key not in denied:
                        try:
                            _download_permission(db,row['chapter_id'],store)
                            denied[key] = ''
                        except ValueError as error:
                            denied[key] = str(error)
                    item.update(can_retry=not denied[key],retry_reason=denied[key])
                    if row['damaged'] and item['can_retry']:
                        item['error'] = '异常页已移出，可以重新获取缺失的图片'
                items.append(item)
            return merge_ratings(db, items)

    @app.post(base+'downloads')
    def enqueue(data: dict):
        with store.transaction() as db:
            sub = single(db,'SELECT * FROM comic_subscriptions WHERE comic_id=?',(data['id'],))
            item = json.loads(sub['item'])
            selected = data.get('chapters')
            if data.get('new'):
                selected = [r[0] for r in db.execute('SELECT id FROM comic_chapters WHERE comic_id=? AND missing=0 AND is_new=1', (data['id'],))]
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
        generation = data.get('generation')
        if not isinstance(generation, str) or not generation:
            raise ValueError('请刷新当前书库后操作下载任务')
        with store.transaction(generation) as db:
            marks = ','.join('?' for _ in allowed)
            if status=='waiting':
                for key in set(keys):
                    if _download_permission(db,key,store):
                        db.execute(f"""UPDATE comic_chapters SET locator=json_remove(locator,'$.damaged','$.damaged_page')
                                   WHERE id=? AND downloaded=0 AND EXISTS (SELECT 1 FROM comic_downloads
                                   WHERE chapter_id=comic_chapters.id AND status IN ({marks}))""",(key,*allowed))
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
    from .backup_validation import canonical_uuid
    builtins = {src['id']:src for src in net.BUILTINS}
    for key, raw in list(db.execute('SELECT id,data FROM comic_sources')):
        src = json.loads(raw)
        if key in builtins:
            restored = dict(builtins[key])
        else:
            if not canonical_uuid(key) or not isinstance(src, dict) or src.get('id') != key:
                raise ValueError('无法识别漫画来源，请核对书库版本和来源标识')
            if src.get('kind')=='legado':
                from . import source_rules
                restored = dict(source_rules.normalize(src['rules'], True),id=key,allow_download=False)
            else:
                restored = dict(net.validate_source(src), id=key, allow_download=False)
        restored['enabled'] = False
        db.execute("UPDATE comic_sources SET data=?,error='',checked='' WHERE id=?",(dumps(restored),key))
    for key, source_id, raw, protected in db.execute("""SELECT h.id,s.source_id,h.locator,h.downloaded OR coalesce(d.done,0)>0
            FROM comic_chapters h LEFT JOIN comic_subscriptions s ON s.comic_id=h.comic_id
            LEFT JOIN comic_downloads d ON d.chapter_id=h.id WHERE json_extract(h.locator,'$.kind')='network'""").fetchall():
        loc = json.loads(raw)
        if loc.get('chapter_id') != key or loc.get('source_id') != source_id or not canonical_uuid(key):
            raise ValueError('备份中漫画网络章节与来源不匹配')
        _drop_page_list(loc, protected)
        db.execute('UPDATE comic_chapters SET locator=? WHERE id=?',(dumps(loc),key))
    db.execute("UPDATE comic_downloads SET status='paused' WHERE status IN ('waiting','running')")
    db.execute("UPDATE comic_subscriptions SET auto=0,checked=?", (now(),))
    db.execute("DELETE FROM comic_volumes WHERE status!='done'")
    db.execute("UPDATE meta SET value='false' WHERE key='comic_scheduled'")
