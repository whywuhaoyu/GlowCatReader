"""网络小说的书架、按章阅读、追更及授权离线任务。网络请求始终在数据库事务之外执行。"""
from datetime import datetime, timezone
import json
import logging
import re
import sqlite3
import threading
import time

from . import novel_gutenberg, novel_sources, source_rules, source_policy as policy
from .books import text_markup
from .comic_net_sources import digest, request as fetch, verify_image
from .store import dumps, now, uid, download_storage_error


def one(db, sql, args):
    row = db.execute(sql, args).fetchone()
    if not row:
        raise ValueError('网络书籍、来源或章节已失效，请刷新书架')
    return row


def error_message(error):
    return str(error)[:160] if type(error) is ValueError else '无法读取站点内容，请核对书源及网络连接'


def source(db, key, *, offline=False, work='', purpose='read'):
    src = json.loads(one(db, 'SELECT data FROM novel_sources WHERE id=?',(key,))[0])
    if not src['enabled']:
        raise ValueError('来源已停用，仍可阅读已下载的章节')
    policy.permit(db, src, 'novel', work=work, purpose=purpose)
    if offline and not src.get('allow_download'):
        raise ValueError('此来源尚未确认离线授权')
    return src


def chapter(db, book, ordinal, stable=''):
    if stable:
        return one(db, 'SELECT * FROM online_chapters WHERE book_id=? AND id=?', (book, stable))
    return one(db, 'SELECT * FROM online_chapters WHERE book_id=? AND ordinal=?', (book, ordinal))


# 发现损坏时保留旧正文，直到用户重试并用新正文原子替换。修复中的缓存不计入可读数。
CHAPTERS = """FROM online_chapters c LEFT JOIN online_downloads d
    ON d.book_id=c.book_id AND d.chapter_id=c.id WHERE c.book_id=?"""


def summary(db, row):
    state = json.loads(row['position'])
    count, cached, fresh, damaged, withdrawn = db.execute("""SELECT sum(c.missing=0),
        sum(c.content IS NOT NULL AND coalesce(d.status,'done')='done'),sum(c.is_new),
        sum(c.content IS NOT NULL AND coalesce(d.status,'done')!='done'),sum(c.missing) """+CHAPTERS,(row['id'],)).fetchone()
    cid = state.get('chapter_id')
    current = chapter(db, row['id'], 0, cid)
    latest = one(db, '''SELECT title FROM online_chapters WHERE book_id=? AND missing=0
        ORDER BY ordinal DESC LIMIT 1''',(row['id'],))[0]
    position = dict(chapter=current['ordinal'], offset=state.get('offset',0), page=1, zoom=1,
                    scroll=state.get('scroll',0), updated_at=state.get('updated_at',''))
    progress = (current['ordinal'] + state.get('fraction',0)) / count * 100 if cid and not current['missing'] else 0
    src = json.loads(row['source'])
    declared = policy.metadata(src, 'novel')['rating']
    rating = 'adult' if declared == 'adult' or row['rating'] == 'adult' else (
        declared if row['rating'] == 'unknown' else row['rating'])
    return dict(id=row['id'],title=row['title'],author=row['author'],format='web',category_id=None,group_ids=[],
                status=row['status'],sha256=digest(row['id']),created_at=row['created'],updated_at=row['updated'],
                state=position,chapter_count=count,progress=100 if row['status']=='read' else min(100,progress),
                duration_seconds=row['duration'],cover_url='/api/online-books/'+row['id']+'/cover' if row['cover'] and src['enabled'] else None,
                cover_sha256=None,removed=bool(row['removed']),removed_at=row['removed'] or None,
                last_opened_at=row['opened'],assistant_mode=None,assistant_preferences='',source_id=src['id'],
                source_name=src['name'],source_enabled=src['enabled'],source_builtin=src['id'] in novel_sources.BUILTINS,
                rating=rating,withdrawn=withdrawn,renamed=row['renamed'],last_success=row['last_success'],
                finished=None if row['finished'] is None else bool(row['finished']),
                allow_download=src.get('allow_download',False),current_missing=bool(current['missing']),damaged=damaged,
                source_note=src.get('note',''),description=row['description'],current_title=current['title'],latest=latest,
                downloaded=cached,fresh=fresh,follow=bool(row['follow']),checked=row['checked'],error=row['error'])


BOOKS = 'SELECT b.*,s.data source FROM online_books b JOIN novel_sources s ON s.id=b.source_id '


def catalog_id(ids):
    # 只按有效章节的稳定 ID 和顺序比较目录，标题修订和历史记录不影响读完确认。
    return digest('\n'.join(ids))


def detail(db, key):
    row = one(db, BOOKS+'WHERE b.id=?', (key,))
    downloading = db.execute("""SELECT 1 FROM online_downloads WHERE book_id=?
                                AND status IN ('waiting','running') LIMIT 1""",(key,)).fetchone()
    item = summary(db, row)
    item['downloading'] = bool(downloading)
    item['state']['anchor'] = json.loads(row['position']).get('anchor')
    item['chapters'] = [dict(index=i,title=name,id=cid,downloaded=bool(cached and done),damaged=bool(cached and not done),
                             missing=bool(missing),fresh=bool(fresh))
                        for i,name,cid,cached,done,missing,fresh in db.execute("""SELECT c.ordinal,c.title,c.id,
                        c.content IS NOT NULL,coalesce(d.status,'done')='done',c.missing,c.is_new """
                        +CHAPTERS+' ORDER BY c.ordinal',(key,))]
    item['catalog_id'] = catalog_id(c['id'] for c in item['chapters'] if not c['missing'])
    marks = [dict(r) for r in db.execute('''SELECT m.*,c.ordinal chapter FROM online_marks m JOIN online_chapters c
        ON c.book_id=m.book_id AND c.id=m.chapter_id WHERE m.book_id=? ORDER BY created_at DESC''',(key,))]
    return dict(item,bookmarks=[m for m in marks if m['kind']=='bookmark'],
                annotations=[m for m in marks if m['kind']=='annotation'])


def catalog(src, item):
    info, toc, node = novel_sources.book_info(src,item)
    rows = novel_sources.chapters(src,toc,node)
    return info, rows


def merge(db, key, rows, update):
    # 移除的章节仍保留在目录末尾，不丢弃旧进度、笔记和离线内容。
    if not rows:
        raise ValueError('未读到有效目录，请稍后重试')
    previous = {r['id']:r for r in db.execute(
        'SELECT id,missing,title FROM online_chapters WHERE book_id=? ORDER BY ordinal',(key,))}
    current = {digest(r['url']):r for r in rows}
    added = [cid for cid in current if cid not in previous or previous[cid]['missing']]
    renamed = sum(row['title'] != previous[cid]['title'] for cid,row in current.items() if cid in previous)
    db.executemany('''INSERT INTO online_chapters(book_id,id,url,title,ordinal,is_new) VALUES(?,?,?,?,?,?)
        ON CONFLICT(book_id,id) DO UPDATE SET title=excluded.title,ordinal=excluded.ordinal,missing=0,
        is_new=CASE WHEN missing THEN excluded.is_new ELSE is_new END''',
        ((key,cid,row['url'],row['title'],i,int(update)) for i,(cid,row) in enumerate(current.items())))
    missing = [cid for cid in previous if cid not in current]
    db.executemany('UPDATE online_chapters SET missing=1,is_new=0,ordinal=? WHERE book_id=? AND id=?',
                   ((i,key,cid) for i,cid in enumerate(missing,len(current))))
    if missing:
        db.execute("""UPDATE online_downloads SET status='failed',ticket='',error='章节已从原站移除',updated=?
            WHERE book_id=? AND status IN ('waiting','running') AND chapter_id IN
            (SELECT id FROM online_chapters WHERE book_id=? AND missing=1)""", (now(), key, key))
    return len(added), renamed


class OnlineBooks:
    def __init__(self, store):
        self.store = store
        self.stop = threading.Event()
        self.threads = []
        self.queue_error = ''
        self.check_lock = threading.Lock()
        # 同一个预览窗口只暂存一份目录和当前试读章。入架核对目录后可交接给阅读器，不写入离线库。
        self.preview_lock = threading.Lock()
        self.preview_catalog = self.preview_chapter = self.transfer = None

    def guarded(self, generation, key, *, offline=False, ticket='', work='', purpose='read'):
        original = None
        def guard():
            if self.stop.is_set():
                raise ValueError('阅读服务已关闭')
            with self.store.read() as db:
                if self.store.meta(db,'generation') != generation:
                    raise ValueError('书库已切换，请重新打开')
                data = source(db,key,offline=offline,work=work,purpose=purpose)
                if original is not None and data != original:
                    raise ValueError('来源规则已更新，请重新打开')
                if ticket and not db.execute("SELECT 1 FROM online_downloads WHERE ticket=? AND status='running'",(ticket,)).fetchone():
                    raise ValueError('下载已暂停')
                return data
        original = guard()
        return dict(original, _guard=guard)

    def search(self, key, query, page, purpose='', category='', headers=None):
        generation = self.store.generation()
        purpose = purpose or ('search' if query.strip() else 'discovery')
        src = self.guarded(generation,key,purpose=purpose)
        src['_category'] = category
        try:
            items = novel_sources.search(src,query,page)
        except Exception as e:
            raise ValueError(error_message(e)) from None
        with self.store.transaction(generation) as db:
            src['_guard']()
            meta = policy.permit(db, source(db,key), 'novel', purpose=purpose)
            prefs = policy.settings(db)
            known = {url: (bid, bool(removed), rating) for url,bid,removed,rating in db.execute(
                'SELECT url,id,removed,rating FROM online_books WHERE source_id=?',(key,))}
        results = []
        for item in items:
            bid, removed, rating = known.get(item['url'], (None, False, 'unknown'))
            result = dict(item,source=key,source_name=src['name'],book_id=bid,removed=removed)
            if rating == 'adult':
                result['rating'] = 'adult'
            if policy.visible_result(result, meta, prefs, purpose, bid, headers):
                results.append(result)
        # 全部被隐私规则隐藏时也按该页实际的续页标记判断，不泄露条目内容。
        if headers is not None and not results and (src.get('_filtered_page') or
                any(item.get('has_next', src['kind'] == 'legado') for item in items)):
            headers['X-GlowCat-Continue'] = '1'
        return results

    def _inspect(self, src, data, *, trial=False):
        url = data.item.url
        item = data.item.model_dump()
        item['url'] = source_rules.public_url(url,src['url'])
        if item['cover_url']:
            item['cover_url'] = source_rules.image_url(src,item['url'],item['cover_url'])
        self._check_preview(src, data, item)
        cache_key = (data.generation, data.source, src.get('rules'), data.item)
        if trial:
            with self.preview_lock:
                cached = self.preview_catalog
            if cached and cached[0] == cache_key and cached[1] > time.monotonic():
                self._check_preview(src, data, cached[2])
                return cached[2], cached[3]
        try:
            info, toc, node = novel_sources.book_info(src,item)
            self._check_preview(src, data, info)
            rows = novel_sources.chapters(src,toc,node)
            if not rows:
                raise ValueError('未读到有效目录，请稍后重试')
        except Exception as e:
            raise ValueError(error_message(e)) from None
        self._check_preview(src, data, info)
        return info, rows

    def _check_preview(self, src, data, info):
        # 显示开关、来源规则和书库都可能在读取详情、试读正文之间改变。
        src['_guard']()
        with self.store.read() as db:
            if self.store.meta(db, 'generation') != data.generation:
                raise ValueError('书库已切换，请重新打开')
            for url in {info.get('url'), data.item.url}:
                stored = db.execute('SELECT id FROM online_books WHERE source_id=? AND url=?',
                                    (data.source, url)).fetchone()
                if stored:
                    policy.permit(db, src, 'novel', work=stored[0])
            if 'adult' in (data.item.rating, info.get('rating')) and policy.settings(db).get('showAdult') is not True:
                raise ValueError('当前内容分级设置不允许访问')

    def _expire_preview(self):
        with self.preview_lock:
            current = time.monotonic()
            for name in ('preview_catalog','preview_chapter','transfer'):
                cached = getattr(self, name)
                if cached and cached[1] <= current:
                    setattr(self, name, None)

    def trial(self, data):
        # 只接受当前来源、作品和目录中校验过的章节标识。
        src = self.guarded(data.generation, data.source)
        info, rows = self._inspect(src, data, trial=True)
        row = next((r for r in rows if digest(r['url']) == data.chapter_id), None)
        if not row:
            raise ValueError('原站目录已变更，请重新打开作品选择试读章节')
        try:
            text = novel_sources.content(src, row['url'])
        except Exception as e:
            raise ValueError(error_message(e)) from None
        self._check_preview(src, data, info)
        if not text.strip() or len(text) > source_rules.MAX_TEXT:
            raise ValueError('试读正文为空或超过允许长度')
        with self.preview_lock:
            self.preview_chapter = ((data.generation, data.source, src.get('rules'), data.item),
                                    time.monotonic()+90, data.chapter_id, text)
        return dict(id=data.chapter_id, title=row['title'], text=text)

    def add(self, data, preview=False):
        generation, sid = data.generation, data.source
        url = data.item.url
        with self.store.transaction(generation) as db:
            existing = db.execute('SELECT id FROM online_books WHERE source_id=? AND url=?',(sid,url)).fetchone()
            if existing:
                source(db, sid, work=existing[0])
                if data.item.rating == 'adult' and policy.settings(db).get('showAdult') is not True:
                    raise ValueError('当前内容分级设置不允许访问')
                return detail(db,existing[0])
        src = self.guarded(generation,sid)
        info, rows = self._inspect(src, data)
        rating = 'adult' if 'adult' in (data.item.rating, info.get('rating')) else data.item.rating
        identity = (generation, sid, src.get('rules'), data.item)
        if preview:
            with self.preview_lock:
                self.preview_catalog = (identity, time.monotonic()+90, info, rows)
            return dict(info,source_id=sid,source_name=src['name'],chapter_count=len(rows),
                        source_note=src.get('note',''), rating=rating,
                        chapters=[dict(index=i,title=row['title'],id=digest(row['url'])) for i,row in enumerate(rows)])
        with self.store.transaction(generation) as db:
            current = source(db,sid)
            if rating == 'adult' and policy.settings(db).get('showAdult') is not True:
                raise ValueError('当前内容分级设置不允许访问')
            if current.get('rules') != src.get('rules'):
                raise ValueError('书源已更新，请重新搜索')
            existing = db.execute('SELECT id FROM online_books WHERE source_id=? AND url=?',(sid,info['url'])).fetchone()
            if existing:
                source(db, sid, work=existing[0])
                if data.item.rating == 'adult' and policy.settings(db).get('showAdult') is not True:
                    raise ValueError('当前内容分级设置不允许访问')
                return detail(db,existing[0])
            key, stamp = 'web-' + uid(), now()
            db.execute('''INSERT INTO online_books(id,source_id,url,title,author,description,cover,created,updated,checked,rating,last_success,finished)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',(key,sid,info['url'],info['title'],info.get('author',''),
                info.get('description',''),info.get('cover_url',''),stamp,stamp,stamp,rating,stamp,info.get('finished')))
            merge(db,key,rows,False)
            added = detail(db,key)
        with self.preview_lock:
            sample = self.preview_chapter
            if sample and sample[0] == identity and sample[1] > time.monotonic():
                if any(c['id'] == sample[2] for c in added['chapters']):
                    self.transfer = ((generation, key, src.get('rules'), sample[2]), sample[1], sample[3])
                self.preview_chapter = None
        return added

    def read(self, key, index, stable=''):
        with self.store.read() as db:
            gen = self.store.meta(db,'generation')
            sid = one(db,"SELECT source_id FROM online_books WHERE id=? AND removed=''",(key,))[0]
            row = chapter(db,key,index,stable)
            text = row['content']
        if text is None:
            if row['missing']:
                raise ValueError('原站已移除此章，且本机没有离线内容')
            src = self.guarded(gen,sid,work=key)
            with self.preview_lock:
                sample = self.transfer
                if sample and sample[0] == (gen, key, src.get('rules'), row['id']) and sample[1] > time.monotonic():
                    text = sample[2]
                    self.transfer = None
            if text is None:
                try:
                    text = novel_sources.content(src,row['url'])
                except Exception as e:
                    raise ValueError(error_message(e)) from None
            src['_guard']()
        elif digest(text) != row['checksum']:
            with self.store.transaction(gen) as db:
                current = chapter(db,key,index,row['id'])
                if current['content'] != text or current['checksum'] != row['checksum']:
                    raise ValueError('离线正文已变更，请重新打开该章')
                db.execute("""INSERT INTO online_downloads(book_id,chapter_id,status,error,updated)
                    VALUES(?,?,'failed','离线正文校验失败',?) ON CONFLICT(book_id,chapter_id) DO UPDATE
                    SET status='failed',error=excluded.error,ticket='',updated=excluded.updated WHERE status='done'""",
                    (key,row['id'],now()))
                src = json.loads(one(db,'SELECT data FROM novel_sources WHERE id=?',(sid,))[0])
                repair = not current['missing'] and src['enabled'] and src.get('allow_download')
            raise ValueError('离线正文校验失败，' + ('请在下载管理中重试该章' if repair else '当前无法重新下载，可从完好的备份恢复'))
        return dict(index=index,id=row['id'],title=row['title'],text=text,html=text_markup(text))

    def cover(self, key):
        with self.store.read() as db:
            sid, url = one(db,'SELECT source_id,cover FROM online_books WHERE id=?',(key,))
            gen = self.store.meta(db,'generation')
        src = self.guarded(gen,sid,work=key,purpose='cover')
        return verify_image(fetch(src,source_rules.image_url(src,src['url'],url),5*1024*1024))

    def save_state(self, key, data):
        with self.store.transaction(data.generation) as db:
            row = chapter(db,key,data.chapter,data.chapter_id)
            token = data.request_id
            if token:
                fingerprint = digest(dumps(data.model_dump(exclude={'active_seconds'} if data.active_seconds is None else None)))
                found = db.execute('SELECT fingerprint FROM online_receipts WHERE book_id=? AND request_id=?',(key,token)).fetchone()
                if found:
                    if found[0] != fingerprint:
                        raise ValueError('阅读记录编号重复，请重新保存')
                    return
                db.execute('INSERT INTO online_receipts VALUES(?,?,?)',(key,token,fingerprint))
            if data.session_id and data.duration_seconds:
                from .reading_journal import activity_days
                daily = activity_days(now(), data.duration_seconds, data.active_seconds)
                original = db.execute('SELECT started_at FROM online_sessions WHERE book_id=? AND id=?',
                                      (key, data.session_id)).fetchone()
                first = datetime.fromisoformat(original[0]).astimezone().date() if original else next(iter(daily))
                for day, (begin, end, seconds) in daily.items():
                    session = data.session_id if day == first else f'{data.session_id}@{day}'
                    db.execute('''INSERT INTO online_sessions VALUES(?,?,?,?,?)
                        ON CONFLICT(book_id,id) DO UPDATE SET updated_at=MAX(updated_at,excluded.updated_at),
                        duration_seconds=online_sessions.duration_seconds+excluded.duration_seconds''',
                        (key,session,begin,end,seconds))
            ratio = data.offset/data.chapter_length if data.chapter_length else data.scroll
            position = dict(chapter_id=row['id'],offset=data.offset,scroll=data.scroll,fraction=min(1,ratio),updated_at=now())
            if data.anchor:
                position['anchor'] = data.anchor.model_dump()
            if data.session_id:
                from .reading_journal import save_place
                save_place(db, key, data.session_id, position)
            # 主动查阅已撤下的缓存不覆盖有效目录的位置。原本就停在该章时仍允许续读。
            db.execute("""UPDATE online_books SET position=CASE WHEN ?=0 OR json_extract(position,'$.chapter_id')=?
                THEN ? ELSE position END,duration=duration+?,updated=?,
                status=CASE WHEN status='want' THEN 'reading' ELSE status END WHERE id=?""",
                (row['missing'],row['id'],dumps(position),data.duration_seconds,now(),key))
            db.execute('UPDATE online_chapters SET is_new=0 WHERE book_id=? AND id=?',(key,row['id']))

    def mark(self, key, data, kind):
        with self.store.transaction(data.generation) as db:
            row = chapter(db,key,data.chapter,data.chapter_id)
            mark_id = getattr(data,'request_id',None) or uid()
            stamp = now()
            params = (mark_id,key,row['id'],data.offset,kind,getattr(data,'title',''),getattr(data,'quote',''),getattr(data,'body',''),stamp)
            old = db.execute('SELECT * FROM online_marks WHERE id=?',(mark_id,)).fetchone()
            if old and tuple(old)[:-1] != params[:-1]:
                raise ValueError('这条摘录的请求编号已使用')
            db.execute('INSERT OR IGNORE INTO online_marks VALUES(?,?,?,?,?,?,?,?,?)',params)
            return dict(one(db,'SELECT * FROM online_marks WHERE id=?',(mark_id,)),chapter=data.chapter)

    def cached_search(self, key, query):
        matches = []
        with self.store.read() as db:
            rows = db.execute("""SELECT c.ordinal,c.content,c.id,c.checksum """+CHAPTERS+
                """ AND c.content IS NOT NULL AND coalesce(d.status,'done')='done' ORDER BY c.ordinal""",(key,))
            for n,text,cid,checksum in rows:
                if digest(text) != checksum:
                    continue
                for m in re.finditer(re.escape(query),text,re.I):
                    matches.append(dict(chapter=n,chapter_id=cid,offset=len(text[:m.start()].encode('utf-16-le'))//2,
                                        quote=text[max(0,m.start()-32):m.end()+32]))
                    if len(matches)>=100:
                        return matches
        return matches

    def check(self, key='', *, scheduled=False):
        if not self.check_lock.acquire(blocking=False):
            raise ValueError('正在检查小说更新')
        try:
            with self.store.read() as db:
                if scheduled and not self.store.meta(db,'novel_scheduled'):
                    return dict(added=0,errors=[])
                generation = self.store.meta(db,'generation')
                records = db.execute(BOOKS+"""WHERE b.removed='' AND
                    ((?='' AND b.follow=1 AND json_extract(s.data,'$.enabled')=1) OR b.id=?)""",(key,key)).fetchall()
            total, errors = 0, []
            for book in records:
                if self.stop.is_set():
                    break
                if not key:
                    with self.store.read() as db:
                        try:
                            policy.permit(db, json.loads(book['source']), 'novel', work=book['id'])
                        except ValueError:
                            continue
                if scheduled and book['checked'] and (datetime.now(timezone.utc)-datetime.fromisoformat(book['checked'])).total_seconds() < 21600:
                    continue
                if scheduled:
                    with self.store.read() as db:
                        if not self.store.meta(db,'novel_scheduled'):
                            break
                try:
                    src = self.guarded(generation,book['source_id'],work=book['id'])
                    original = json.loads(book['source'])
                    if src != dict(original, _guard=src['_guard']):
                        continue
                    info, toc, root = novel_sources.book_info(src,dict(url=book['url'],title=book['title'],author=book['author']))
                    if info.get('rating') == 'adult':
                        # 来源升级分级后即使后续目录读取失败也不能继续作为普通作品显示。
                        with self.store.transaction(generation) as db:
                            if source(db,book['source_id'],work=book['id']) != original:
                                raise ValueError('规则已更新，请重新检查')
                            db.execute("UPDATE online_books SET rating='adult' WHERE id=?",(book['id'],))
                        src['_guard']()
                    rows = novel_sources.chapters(src,toc,root)
                    with self.store.transaction(generation) as db:
                        current = source(db,book['source_id'],work=book['id'])
                        if current != original:
                            raise ValueError('规则已更新，请重新检查')
                        if not db.execute("SELECT 1 FROM online_books WHERE id=? AND removed='' AND (?=0 OR follow=1)",
                                          (book['id'],int(not key))).fetchone():
                            continue
                        added, renamed = merge(db,book['id'],rows,True)
                        stamp = now()
                        db.execute("""UPDATE online_books SET checked=?,last_success=?,error='',renamed=?,
                            finished=COALESCE(?,finished),updated=CASE WHEN ? THEN ? ELSE updated END,
                            status=CASE WHEN ? AND status='read' THEN 'reading' ELSE status END WHERE id=?""",
                            (stamp,stamp,renamed,info.get('finished'),added,stamp,added,book['id']))
                        total += added
                except Exception as e:
                    message = error_message(e)
                    errors.append(message if key else '一本书的目录检查未完成')
                    with self.store.transaction(generation) as db:
                        # 在途请求可能已经换源、停用或取消追更。旧失败不能推迟新配置的检查。
                        try:
                            current = source(db,book['source_id'],work=book['id'])
                        except ValueError:
                            continue
                        if current != json.loads(book['source']):
                            continue
                        db.execute("UPDATE online_books SET checked=?,error=? WHERE id=? AND removed='' AND (? OR follow=1)",
                                   (now(),message,book['id'],int(bool(key))))
            return dict(added=total,errors=errors)
        finally:
            self.check_lock.release()

    def enqueue(self, data):
        with self.store.transaction(data.generation) as db:
            book = one(db,BOOKS+"WHERE b.id=? AND b.removed=''",(data.book_id,))
            source(db,book['source_id'],offline=True,work=data.book_id)
            position = json.loads(book['position'])
            current = chapter(db,data.book_id,0,position.get('chapter_id'))
            wanted = set(data.ids)
            rows = db.execute("""SELECT c.id,c.ordinal,c.is_new """+CHAPTERS+"""
                AND c.missing=0 AND (c.content IS NULL OR d.status IN ('failed','paused')) ORDER BY c.ordinal""",
                (data.book_id,)).fetchall()
            if data.scope == 'selected':
                rows = [r for r in rows if r['id'] in wanted]
            elif data.scope == 'current':
                rows = [r for r in rows if r['id']==current['id']]
            elif data.scope == 'unread':
                rows = [r for r in rows if r['is_new'] or r['ordinal']>current['ordinal'] or
                        (r['id']==current['id'] and position.get('fraction',0)<1)]
            stamp = now()
            cur = db.executemany("""INSERT INTO online_downloads(book_id,chapter_id,status,updated) VALUES(?,?,'waiting',?)
                ON CONFLICT(book_id,chapter_id) DO UPDATE SET status='waiting',ticket='',error='',updated=excluded.updated
                WHERE status IN ('failed','paused')""",((data.book_id,r['id'],stamp) for r in rows))
            return dict(queued=cur.rowcount)

    def action(self, data):
        with self.store.transaction(data.generation) as db:
            sid = one(db,"SELECT source_id FROM online_books WHERE id=? AND removed=''",(data.book_id,))[0]
            if data.action != 'pause':
                source(db,sid,offline=True,work=data.book_id)
            eligible = {'pause':('waiting','running'),'resume':('paused',),'retry':('failed',)}[data.action]
            query = """UPDATE online_downloads SET status=?,error='',ticket='',updated=? WHERE book_id=?
                     AND status IN (""" + ','.join('?' for _ in eligible) + ')'
            args = ['paused' if data.action=='pause' else 'waiting', now(), data.book_id, *eligible]
            if data.action != 'pause':
                query += ' AND chapter_id IN (SELECT id FROM online_chapters WHERE book_id=? AND missing=0)'
                args.append(data.book_id)
            if data.chapter_id:
                query += ' AND chapter_id=?'
                args.append(data.chapter_id)
            return dict(changed=db.execute(query,args).rowcount)

    def tasks(self):
        self.store.check_download_writes('novels')
        if self.queue_error:
            raise ValueError(self.queue_error)
        with self.store.read() as db:
            return [dict(r) for r in db.execute('''SELECT d.book_id,d.chapter_id,d.status,d.error,d.updated,c.ordinal,
                c.missing,c.content IS NOT NULL AND d.status!='done' damaged,
                c.missing=0 AND json_extract(s.data,'$.enabled') AND json_extract(s.data,'$.allow_download') can_retry,
                c.title chapter,b.title,b.rating,b.source_id,json_extract(s.data,'$.name') source_name, length(c.content) chars
                FROM online_downloads d JOIN online_books b ON b.id=d.book_id JOIN novel_sources s ON s.id=b.source_id
                JOIN online_chapters c ON c.book_id=d.book_id AND c.id=d.chapter_id WHERE b.removed=''
                ORDER BY b.title,b.id,c.ordinal''')]

    def run_one(self):
        with self.store.read() as db:
            if not db.execute("SELECT 1 FROM online_downloads WHERE status='waiting' LIMIT 1").fetchone():
                return False
        with self.store.transaction() as db:
            gen = self.store.meta(db,'generation')
            row = db.execute("""SELECT d.book_id,d.chapter_id,b.source_id,c.url,c.missing FROM online_downloads d
                JOIN online_books b ON b.id=d.book_id JOIN online_chapters c ON c.book_id=d.book_id AND c.id=d.chapter_id
                WHERE d.status='waiting' AND b.removed='' ORDER BY d.updated,d.rowid LIMIT 1""").fetchone()
            if not row:
                return False
            key, cid, sid, url, missing = row
            ticket = uid()
            db.execute("UPDATE online_downloads SET status='running',ticket=?,updated=? WHERE book_id=? AND chapter_id=?",
                       (ticket,now(),key,cid))
        try:
            if missing:
                raise ValueError('章节已从原站移除')
            src = self.guarded(gen,sid,offline=True,ticket=ticket,work=key)
            text = novel_sources.content(src,url)
            if not text.strip() or len(text)>source_rules.MAX_TEXT:
                raise ValueError('正文为空或单章过长')
            license_url = ''
            if sid == 'gutenberg-zh':
                # 随书许可是离线副本的一部分，即使读者只选择一回也要一并保存。
                license_url = novel_gutenberg.license_url(url.partition('?')[0])
                credit = text if url == license_url else novel_sources.content(src, license_url)
                if not credit.strip() or len(credit) > source_rules.MAX_TEXT:
                    raise ValueError('原版完整许可不可用，本次未保存离线正文')
            with self.store.transaction(gen) as db:
                if self.stop.is_set():
                    return False
                source(db,sid,offline=True,work=key)
                changed = db.execute("""UPDATE online_downloads SET status='done',ticket='',updated=?
                    WHERE ticket=? AND status='running'""",(now(),ticket))
                if changed.rowcount:
                    if license_url and url != license_url:
                        companion = db.execute("""UPDATE online_chapters SET content=?,checksum=?
                            WHERE book_id=? AND url=? AND missing=0""",(credit,digest(credit),key,license_url))
                        if companion.rowcount != 1:
                            raise ValueError('本书缺少完整许可，请更新目录后重试')
                        db.execute("""UPDATE online_downloads SET status='done',ticket='',error='',updated=?
                            WHERE book_id=? AND chapter_id=? AND status!='done'""",(now(),key,digest(license_url)))
                    db.execute('UPDATE online_chapters SET content=?,checksum=? WHERE book_id=? AND id=?',
                               (text,digest(text),key,cid))
        except Exception as e:
            message = download_storage_error(e) or error_message(e)

            def mark_failed(db):
                db.execute("""UPDATE online_downloads SET status='failed',error=?,ticket='',updated=?
                    WHERE ticket=? AND status='running'""", (message, now(), ticket))

            self.store.record_download_error('novels', gen, self.stop, mark_failed)
        return True

    def start(self):
        with self.store.transaction() as db:
            db.execute("UPDATE online_downloads SET status='waiting',ticket='' WHERE status='running'")
        self.stop.clear()
        self.threads = [threading.Thread(target=self._worker, args=(scheduled,), daemon=True,
                                        name='novel-updates' if scheduled else 'novel-downloads') for scheduled in (True,False)]
        for t in self.threads:
            t.start()

    def _worker(self, scheduled):
        delay = .5
        while not self.stop.wait(delay):
            if not self.store.background_online:
                continue
            try:
                if scheduled:
                    self.check(scheduled=True)
                    delay = 60
                else:
                    self._expire_preview()
                    delay = 1 if self.run_one() else 1.5
                    self.queue_error = ''
            except ValueError:
                # 切库或手动更新期间避开竞争。单条网络错误已写入任务和书架。
                delay = 10 if scheduled else 2
            except sqlite3.OperationalError:
                if not scheduled:
                    self.queue_error = '小说下载队列暂时无法读取书库，请检查存储空间和访问权限，系统将自动重试。'
                delay = min(delay * 2, 60 if scheduled else 15)
            except Exception as exc:
                logging.error('小说%s队列异常 (%s)', '追更' if scheduled else '下载', type(exc).__name__)
                if not scheduled:
                    self.queue_error = '小说下载队列出现异常，请稍后刷新，如未恢复请重启应用。'
                delay = 60 if scheduled else 15

    def shutdown(self):
        self.stop.set()
        with self.preview_lock:
            self.preview_catalog = self.preview_chapter = self.transfer = None
        with self.store.transaction() as db:
            db.execute("UPDATE online_downloads SET status='waiting',ticket='' WHERE status='running'")
        for t in self.threads:
            t.join(timeout=.5)
