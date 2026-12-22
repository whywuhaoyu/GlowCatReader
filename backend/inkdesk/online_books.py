"""网络小说的书架、按章阅读、追更及授权离线任务。网络请求始终在数据库事务之外执行。"""
from datetime import datetime, timezone
import json
import logging
import re
import sqlite3
import threading

from . import novel_sources, source_rules
from .books import text_markup
from .comic_net_sources import digest, request as fetch, verify_image
from .store import dumps, now, uid


def one(db, sql, args):
    row = db.execute(sql, args).fetchone()
    if not row:
        raise ValueError('网络书籍、来源或章节已失效，请刷新书架')
    return row


def error_message(error):
    return str(error)[:160] if type(error) is ValueError else '无法读取站点内容，请核对书源及网络连接'


def source(db, key, *, offline=False):
    src = json.loads(one(db, 'SELECT data FROM novel_sources WHERE id=?',(key,))[0])
    if not src['enabled']:
        raise ValueError('来源已停用，仍可阅读已下载的章节')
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
    count, cached, fresh, damaged = db.execute("""SELECT sum(c.missing=0),
        sum(c.content IS NOT NULL AND coalesce(d.status,'done')='done'),sum(c.is_new),
        sum(c.content IS NOT NULL AND coalesce(d.status,'done')!='done') """+CHAPTERS,(row['id'],)).fetchone()
    cid = state.get('chapter_id')
    current = chapter(db, row['id'], 0, cid)
    latest = one(db, '''SELECT title FROM online_chapters WHERE book_id=? AND missing=0
        ORDER BY ordinal DESC LIMIT 1''',(row['id'],))[0]
    position = dict(chapter=current['ordinal'], offset=state.get('offset',0), page=1, zoom=1,
                    scroll=state.get('scroll',0), updated_at=state.get('updated_at',''))
    progress = (current['ordinal'] + state.get('fraction',0)) / count * 100 if cid and not current['missing'] else 0
    src = json.loads(row['source'])
    return dict(id=row['id'],title=row['title'],author=row['author'],format='web',category_id=None,group_ids=[],
                status=row['status'],sha256=digest(row['id']),created_at=row['created'],updated_at=row['updated'],
                state=position,chapter_count=count,progress=100 if row['status']=='read' else min(100,progress),
                duration_seconds=row['duration'],cover_url='/api/online-books/'+row['id']+'/cover' if row['cover'] and src['enabled'] else None,
                cover_sha256=None,removed=bool(row['removed']),removed_at=row['removed'] or None,
                last_opened_at=row['opened'],assistant_mode=None,assistant_preferences='',source_id=src['id'],
                source_name=src['name'],source_enabled=src['enabled'],source_builtin=src['id'] in novel_sources.BUILTINS,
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
    previous = dict(db.execute('SELECT id,missing FROM online_chapters WHERE book_id=? ORDER BY ordinal',(key,)))
    current = {digest(r['url']):r for r in rows}
    added = [cid for cid in current if previous.get(cid, True)]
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
    return len(added)


class OnlineBooks:
    def __init__(self, store):
        self.store = store
        self.stop = threading.Event()
        self.threads = []
        self.queue_error = ''
        self.check_lock = threading.Lock()

    def guarded(self, generation, key, *, offline=False, ticket=''):
        original = None
        def guard():
            if self.stop.is_set():
                raise ValueError('阅读服务已关闭')
            with self.store.read() as db:
                if self.store.meta(db,'generation') != generation:
                    raise ValueError('书库已切换，请重新打开')
                data = source(db,key,offline=offline)
                if original is not None and data.get('rules') != original.get('rules'):
                    raise ValueError('来源规则已更新，请重新打开')
                if ticket and not db.execute("SELECT 1 FROM online_downloads WHERE ticket=? AND status='running'",(ticket,)).fetchone():
                    raise ValueError('下载已暂停')
                return data
        original = guard()
        return dict(original, _guard=guard)

    def search(self, key, query, page):
        generation = self.store.generation()
        src = self.guarded(generation,key)
        try:
            items = novel_sources.search(src,query,page)
        except Exception as e:
            raise ValueError(error_message(e)) from None
        with self.store.transaction(generation) as db:
            source(db,key)
            known = {url: (bid, bool(removed)) for url,bid,removed in db.execute(
                'SELECT url,id,removed FROM online_books WHERE source_id=?',(key,))}
        results = []
        for item in items:
            bid, removed = known.get(item['url'], (None, False))
            results.append(dict(item,source=key,source_name=src['name'],book_id=bid,removed=removed))
        return results

    def add(self, data, preview=False):
        generation, sid = data.generation, data.source
        url = data.item.url
        with self.store.transaction(generation) as db:
            existing = db.execute('SELECT id FROM online_books WHERE source_id=? AND url=?',(sid,url)).fetchone()
            if existing:
                return detail(db,existing[0])
        src = self.guarded(generation,sid)
        item = data.item.model_dump()
        item['url'] = source_rules.public_url(url,src['url'])
        if item['cover_url']:
            item['cover_url'] = source_rules.image_url(src,item['url'],item['cover_url'])
        try:
            info, rows = catalog(src,item)
        except Exception as e:
            raise ValueError(error_message(e)) from None
        if preview:
            return dict(info,source_id=sid,source_name=src['name'],chapter_count=len(rows),
                        chapters=[dict(index=i,title=row['title'],id=digest(row['url'])) for i,row in enumerate(rows)])
        with self.store.transaction(generation) as db:
            current = source(db,sid)
            if current.get('rules') != src.get('rules'):
                raise ValueError('书源已更新，请重新搜索')
            existing = db.execute('SELECT id FROM online_books WHERE source_id=? AND url=?',(sid,info['url'])).fetchone()
            if existing:
                return detail(db,existing[0])
            key, stamp = 'web-' + uid(), now()
            db.execute('''INSERT INTO online_books(id,source_id,url,title,author,description,cover,created,updated,checked)
                VALUES(?,?,?,?,?,?,?,?,?,?)''',(key,sid,info['url'],info['title'],info.get('author',''),
                info.get('description',''),info.get('cover_url',''),stamp,stamp,stamp))
            merge(db,key,rows,False)
            return detail(db,key)

    def read(self, key, index, stable=''):
        with self.store.read() as db:
            gen = self.store.meta(db,'generation')
            sid = one(db,"SELECT source_id FROM online_books WHERE id=? AND removed=''",(key,))[0]
            row = chapter(db,key,index,stable)
            text = row['content']
        if text is None:
            if row['missing']:
                raise ValueError('原站已移除此章，且本机没有离线内容')
            src = self.guarded(gen,sid)
            try:
                text = novel_sources.content(src,row['url'])
            except Exception as e:
                raise ValueError(error_message(e)) from None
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
        src = self.guarded(gen,sid)
        return verify_image(fetch(src,source_rules.image_url(src,src['url'],url),5*1024*1024))

    def save_state(self, key, data):
        with self.store.transaction(data.generation) as db:
            row = chapter(db,key,data.chapter,data.chapter_id)
            token = data.request_id
            if token:
                fingerprint = digest(dumps(data.model_dump()))
                found = db.execute('SELECT fingerprint FROM online_receipts WHERE book_id=? AND request_id=?',(key,token)).fetchone()
                if found:
                    if found[0] != fingerprint:
                        raise ValueError('阅读记录编号重复，请重新保存')
                    return
                db.execute('INSERT INTO online_receipts VALUES(?,?,?)',(key,token,fingerprint))
            if data.session_id and data.duration_seconds:
                stamp = now()
                db.execute('''INSERT INTO online_sessions VALUES(?,?,?,?,?)
                    ON CONFLICT(book_id,id) DO UPDATE SET updated_at=excluded.updated_at,
                    duration_seconds=online_sessions.duration_seconds+excluded.duration_seconds''',
                    (key,data.session_id,stamp,stamp,data.duration_seconds))
            ratio = data.offset/data.chapter_length if data.chapter_length else data.scroll
            position = dict(chapter_id=row['id'],offset=data.offset,scroll=data.scroll,fraction=min(1,ratio),updated_at=now())
            if data.anchor:
                position['anchor'] = data.anchor.model_dump()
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
                    ((?='' AND b.follow=1) OR b.id=?)""",(key,key)).fetchall()
            total, errors = 0, []
            for book in records:
                if self.stop.is_set():
                    break
                if scheduled and book['checked'] and (datetime.now(timezone.utc)-datetime.fromisoformat(book['checked'])).total_seconds() < 21600:
                    continue
                if scheduled:
                    with self.store.read() as db:
                        if not self.store.meta(db,'novel_scheduled'):
                            break
                try:
                    src = self.guarded(generation,book['source_id'])
                    info, rows = catalog(src,dict(url=book['url'],title=book['title'],author=book['author']))
                    with self.store.transaction(generation) as db:
                        current = source(db,book['source_id'])
                        if current.get('rules') != src.get('rules'):
                            raise ValueError('规则已更新，请重新检查')
                        if not db.execute("SELECT 1 FROM online_books WHERE id=? AND removed='' AND (?=0 OR follow=1)",
                                          (book['id'],int(scheduled))).fetchone():
                            continue
                        added = merge(db,book['id'],rows,True)
                        stamp = now()
                        db.execute("""UPDATE online_books SET checked=?,error='',updated=?,
                            status=CASE WHEN ? AND status='read' THEN 'reading' ELSE status END WHERE id=?""",
                            (stamp,stamp if added else book['updated'],added,book['id']))
                        total += added
                except Exception as e:
                    message = error_message(e)
                    errors.append(book['title'] + ' · ' + message)
                    with self.store.transaction(generation) as db:
                        db.execute('UPDATE online_books SET checked=?,error=? WHERE id=?',(now(),message,book['id']))
            return dict(added=total,errors=errors)
        finally:
            self.check_lock.release()

    def enqueue(self, data):
        with self.store.transaction(data.generation) as db:
            book = one(db,BOOKS+"WHERE b.id=? AND b.removed=''",(data.book_id,))
            source(db,book['source_id'],offline=True)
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
                source(db,sid,offline=True)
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
        if self.queue_error:
            raise ValueError(self.queue_error)
        with self.store.read() as db:
            return [dict(r) for r in db.execute('''SELECT d.book_id,d.chapter_id,d.status,d.error,d.updated,c.ordinal,
                c.missing,c.content IS NOT NULL AND d.status!='done' damaged,
                c.missing=0 AND json_extract(s.data,'$.enabled') AND json_extract(s.data,'$.allow_download') can_retry,
                c.title chapter,b.title,json_extract(s.data,'$.name') source_name, length(c.content) chars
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
            src = self.guarded(gen,sid,offline=True,ticket=ticket)
            text = novel_sources.content(src,url)
            if not text.strip() or len(text)>source_rules.MAX_TEXT:
                raise ValueError('正文为空或单章过长')
            with self.store.transaction(gen) as db:
                if self.stop.is_set():
                    return False
                source(db,sid,offline=True)
                changed = db.execute("""UPDATE online_downloads SET status='done',ticket='',updated=?
                    WHERE ticket=? AND status='running'""",(now(),ticket))
                if changed.rowcount:
                    db.execute('UPDATE online_chapters SET content=?,checksum=? WHERE book_id=? AND id=?',
                               (text,digest(text),key,cid))
        except Exception as e:
            with self.store.transaction(gen) as db:
                db.execute("""UPDATE online_downloads SET status='failed',error=?,ticket='',updated=?
                    WHERE ticket=? AND status='running'""",(error_message(e),now(),ticket))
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
            try:
                if scheduled:
                    self.check(scheduled=True)
                    delay = 60
                else:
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
        with self.store.transaction() as db:
            db.execute("UPDATE online_downloads SET status='waiting',ticket='' WHERE status='running'")
        for t in self.threads:
            t.join(timeout=.5)
