"""先显示公开文件大小，用户选择后下载，校验和预览通过再入架。"""
import json
import logging
import shutil
import sqlite3
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Literal

from fastapi import Response
from pydantic import BaseModel, Field

from . import comic_net_sources as net
from .books_models import Write
from .comic_local import scan_download, read_local, _pdf_file, _pdf_volume
from .comic_network import archive_store, failure, matching_volume, safe_path, single, without_tokens
from .store import dumps, now, uid, download_storage_error


class VolumeItem(BaseModel):
    title: str = Field(min_length=1, max_length=512)
    url: str = Field(min_length=1, max_length=4096)
    mode: Literal['file']
    rating: Literal['general','teen','unknown','adult'] = 'unknown'
    ext: str = Field(default='', max_length=8)


class VolumeRequest(BaseModel):
    source: str = Field(min_length=1, max_length=100)
    item: VolumeItem


class VolumeStart(VolumeRequest, Write):
    pass


class VolumeAction(Write):
    id: str = Field(min_length=1, max_length=100)
    action: Literal['add', 'pause', 'retry']


def create_tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS comic_volumes(
        id TEXT PRIMARY KEY, source_id TEXT NOT NULL, item TEXT NOT NULL, status TEXT NOT NULL,
        received INTEGER DEFAULT 0, total INTEGER DEFAULT 0, error TEXT DEFAULT '', updated TEXT NOT NULL,
        folder TEXT DEFAULT '', extension TEXT DEFAULT '', preview TEXT DEFAULT '[]', comic_id TEXT DEFAULT '')''')


def inspect(src, item):
    if not src.get('allow_download', True):
        raise ValueError('请在漫画源管理中确认来源允许下载')
    if src['kind'] not in ('direct','opds','webdav','wolf','densho','commons','open-volumes') or item.get('mode')!='file':
        raise ValueError('该来源没有提供可下载的整卷文件')
    url = item['url']
    if src['kind']=='direct' and url!=src['url']:
        raise ValueError('文件和来源地址不一致')
    if src['kind'] in ('wolf','densho'):
        from .comic_open import files
        if not any(x['url']==url for x in files(src)):
            raise ValueError('原站目录中没有这份文件')
    if src['kind']=='open-volumes':
        from .comic_editions import discover
        if not any(x['url']==url for x in discover(src)):
            raise ValueError('公开卷册目录中没有这份受许可的文件')
        if src['id'] in ('cc-works', 'nylnook', 'wipo-comics'):
            from .comic_publications import verify_volume
            verify_volume(src, url)
    if src['kind']=='commons':
        from .comic_open import commons
        if not any(x['url']==url for x in commons(src)):
            raise ValueError('未找到符合许可的卷册')
    result = net.request(src,url,4*1024**3,method='HEAD')
    ext = net.suffix(url)
    if ext not in net.ARCHIVES:
        ext = net.KNOWN_MIME.get(result['mime']) or item.get('ext')
    if ext not in net.ARCHIVES or result['mime'].startswith('text/'):
        raise ValueError('链接未返回支持的压缩包或 PDF，请到原站获取后导入')
    return dict(size=result['size'],extension=ext,format='ZIP 内含 PDF' if src['kind']=='densho' else ext[1:].upper())


class Volumes:
    def __init__(self, network):
        self.net = network
        self.store = network.store
        self.guard = threading.RLock()
        self.queue_error = ''

    def available(self, db, comic_id):
        rows = db.execute('SELECT downloaded,locator FROM comic_chapters WHERE comic_id=?',(comic_id,)).fetchall()
        if not rows or not all(r[0] for r in rows):
            return False
        try:
            archive_store(self.store,json.loads(rows[0][1]))
            return True
        except (KeyError,ValueError):
            return False

    def authorize(self, key, item):
        src = self.net.source(key, rating=item.get('rating'))
        item = without_tokens(item, src['_secret'])
        ident = net.digest(key+'\n'+item['url'])
        with self.store.read() as db:
            existing = db.execute("""SELECT id,trashed FROM comics WHERE source='network' AND
                (source_key=? OR id=(SELECT comic_id FROM comic_volumes WHERE id=?))""", (ident,ident)).fetchone()
            task = db.execute("SELECT json_extract(item,'$.rating') FROM comic_volumes WHERE id=?", (ident,)).fetchone()
        if task and task[0] == 'adult':
            item['rating'] = 'adult'
        if existing or item.get('rating') == 'adult':
            src = self.net.source(key, rating=item.get('rating'), work=existing[0] if existing else '')
        if not src.get('allow_download', True):
            raise ValueError('请重新确认离线授权')
        return src, item, ident, existing

    def queue(self, key, item, generation):
        src, item, ident, existing = self.authorize(key, item)
        title = item.get('title','').strip()[:256]
        if not title:
            raise ValueError('请提供整卷标题')
        with self.store.transaction(generation) as db:
            src['_guard']()
            if existing:
                if existing[1]:
                    raise ValueError('此卷已在回收站中，请先恢复')
                if self.available(db,existing[0]):
                    return dict(id=existing[0],added=0)
        meta = inspect(src,item)
        item = dict(title=title,url=item['url'],mode='file',ext=meta['extension'],rating=item.get('rating','unknown'))
        with self.store.transaction(generation) as db:
            src['_guard']()
            row = db.execute('SELECT status FROM comic_volumes WHERE id=?',(ident,)).fetchone()
            if row and row[0]=='done':
                current = single(db,'SELECT comic_id FROM comic_volumes WHERE id=?',(ident,))[0]
                if self.available(db,current):
                    return dict(id=current,added=0)
            if not row or row[0] in ('failed','paused','done'):
                db.execute("""INSERT OR REPLACE INTO comic_volumes(id,source_id,item,status,total,updated,comic_id)
                    VALUES(?,?,?,'waiting',?,?,?)""",(ident,key,dumps(item),meta['size'],now(),existing[0] if existing else ''))
        return dict(task=ident,added=0)

    def list(self):
        self.store.check_download_writes('volumes')
        if self.queue_error:
            raise ValueError(self.queue_error)
        with self.store.read() as db:
            rows = db.execute("""SELECT v.*,c.trashed,MIN(h.downloaded) AS complete,
                json_extract(s.data,'$.enabled') AS enabled,COALESCE(json_extract(s.data,'$.allow_download'),1) AS allowed
                FROM comic_volumes v LEFT JOIN comics c ON c.id=v.comic_id AND c.source='network'
                LEFT JOIN comic_chapters h ON h.comic_id=c.id
                LEFT JOIN comic_subscriptions sub ON sub.comic_id=c.id
                LEFT JOIN comic_sources s ON s.id=sub.source_id
                GROUP BY v.id ORDER BY v.updated DESC""")
            items = []
            for row in rows:
                offline = ''
                if row['status'] == 'done':
                    if row['trashed'] is None or row['complete'] is None:
                        offline = 'detached'
                    elif row['trashed']:
                        offline = 'trashed'
                    else:
                        offline = 'available' if row['complete'] else 'missing'
                items.append(dict(id=row['id'], source_id=row['source_id'], title=json.loads(row['item'])['title'],
                                  rating=json.loads(row['item']).get('rating','unknown'),
                                  status=row['status'], received=row['received'], total=row['total'], error=row['error'],
                                  extension=row['extension'], chapters=json.loads(row['preview']), comic_id=row['comic_id'],
                                  offline=offline, can_reacquire=bool(row['enabled'] and row['allowed'])))
            from .comic_network import merge_ratings
            return merge_ratings(db, items)

    def worker(self):
        delay = .65
        while not self.net.stop.wait(delay):
            if not self.store.background_online:
                continue
            try:
                self.run_one()
                self.queue_error = ''
                delay = .65
            except ValueError:
                delay = .65
            except sqlite3.OperationalError:
                self.queue_error = '整卷下载队列暂时无法读取书库，请检查存储空间和访问权限，系统将自动重试。'
                delay = min(delay * 2, 15)
            except Exception as exc:
                logging.error('整卷下载队列异常 (%s)', type(exc).__name__)
                self.queue_error = '整卷下载队列出现异常，请稍后刷新，如未恢复请重启应用。'
                delay = 15

    def run_one(self):
        with self.store.read() as db:
            if self.store.meta(db, 'comic_queue_paused') or not db.execute(
                    "SELECT 1 FROM comic_volumes WHERE status='waiting' LIMIT 1").fetchone():
                return
            gen = self.store.meta(db, 'generation')
        with self.store.transaction(gen) as db:
            if self.net.stop.is_set() or self.store.meta(db,'comic_queue_paused'):
                return
            row = db.execute("SELECT * FROM comic_volumes WHERE status='waiting' ORDER BY updated LIMIT 1").fetchone()
            if not row:
                return
            ident, folder = row['id'], uid()
            db.execute("UPDATE comic_volumes SET folder=?,status='running',received=0,error='',updated=? WHERE id=?",
                       (folder,now(),ident))
        last = 0.0
        def progress(received, total):
            nonlocal last
            if time.monotonic()-last < .35 and received!=total:
                return
            last = time.monotonic()
            with self.store.transaction(gen) as db:
                if self.net.stop.is_set():
                    db.execute("UPDATE comic_volumes SET status='paused' WHERE id=? AND folder=? AND status='running'",(ident,folder))
                elif not self.store.meta(db,'comic_queue_paused'):
                    changed = db.execute("""UPDATE comic_volumes SET received=?,total=CASE WHEN ?>0 THEN ? ELSE total END,
                    updated=? WHERE id=? AND folder=? AND status='running'""",(received,total,total,now(),ident,folder))
                    if changed.rowcount:
                        return
            raise ValueError('下载已暂停')
        try:
            src = self.net.source(row['source_id'],rating=json.loads(row['item']).get('rating'),work=row['comic_id'])
            if not src.get('allow_download',True):
                raise ValueError('此来源未获下载授权')
            item = json.loads(row['item'])
            root = safe_path(self.store,folder)
            root.parent.mkdir(parents=True,exist_ok=True)
            if row['total'] and row['total']>shutil.disk_usage(root.parent).free:
                raise ValueError('保存位置空间不足，请在存储管理中更换位置')
            ext = item['ext']
            if ext not in net.ARCHIVES:
                raise ValueError('不支持该文件格式')
            # 未校验和中断的数据限于本次任务的临时目录。只将通过检查的文件移到待入架目录。
            with TemporaryDirectory(dir=root.parent,prefix='incoming-') as work:
                path = Path(work)/('preview'+ext)
                with path.open('xb') as out:
                    net.request(src,item['url'],4*1024**3,output=out,progress=progress)
                size = path.stat().st_size
                if not size or row['total'] and row['total']!=size:
                    raise ValueError('文件长度与下载前不一致，请重新获取')
                if ext in ('.zip','.cbz') and _pdf_volume(path):
                    # 只保留单本 PDF，阅读时无需反复解压大文件。
                    pdf_path = path.with_suffix('.pdf')
                    with _pdf_file(path,True) as pdf, pdf_path.open('xb') as out:
                        shutil.copyfileobj(pdf,out,1024**2)
                    path,ext = pdf_path,'.pdf'
                fake = SimpleNamespace(directory=root.parent.parent)
                chapters = scan_download(fake,path)
                read_local(fake,chapters[0]['locator'],0)
                preview = [dict(title=item['title'] if len(chapters)==1 else c['title'],pages=c['pages'],
                                sha256=c['locator']['sha256']) for c in chapters]
                with self.guard, self.store.transaction(gen) as db:
                    src['_guard']()
                    # 仍在临时目录时就拒绝同一链接的新版本，使任务可重试。入架时再核对一次。
                    matching_volume(db,ident,chapters)
                    # 在临时目录内判重。相同文件不再落一份永久的大文件，也不覆盖原进度。
                    duplicate = db.execute("""SELECT h.comic_id,c.trashed FROM comic_chapters h
                        JOIN comics c ON c.id=h.comic_id WHERE h.fingerprint=? AND h.downloaded=1
                        AND c.source='network' AND c.source_key!=?""",(chapters[0]['fingerprint'],ident)).fetchone()
                    if duplicate and self.available(db,duplicate[0]):
                        if duplicate[1]:
                            raise ValueError('相同内容已在回收站，请先恢复')
                        db.execute("""UPDATE comic_volumes SET status='done',comic_id=?,folder='',received=?,
                            extension=?,preview=?,updated=? WHERE id=? AND folder=? AND status='running'""",
                            (duplicate[0],size,ext,dumps(preview),now(),ident,folder))
                        return
                    if db.execute("""SELECT 1 FROM comic_volumes WHERE status='ready'
                        AND json_extract(preview,'$[0].sha256')=?""",(preview[0]['sha256'],)).fetchone():
                        raise ValueError('相同文件已在下载管理中等待入架，请先确认已有任务')
                    changed = db.execute('''UPDATE comic_volumes SET status='ready',received=?,extension=?,preview=?,updated=?
                        WHERE id=? AND folder=? AND status='running' ''',(size,ext,dumps(preview),now(),ident,folder))
                    if changed.rowcount:
                        root.mkdir()
                        path.rename(root/path.name)
        except Exception as e:
            message = download_storage_error(e) or failure(e)

            def mark_failed(db):
                db.execute("""UPDATE comic_volumes SET status='failed',error=?,updated=?
                    WHERE id=? AND folder=? AND status='running'""", (message, now(), ident, folder))

            self.store.record_download_error('volumes', gen, self.net.stop, mark_failed)

    def preview(self, ident, chapter, page):
        with self.guard:
            with self.store.read() as db:
                row = single(db,"SELECT * FROM comic_volumes WHERE id=? AND status='ready'",(ident,))
            src = self.net.source(row['source_id'], rating=json.loads(row['item']).get('rating'), work=row['comic_id'])
            if not src.get('allow_download', True):
                raise ValueError('请重新确认离线授权')
            if row['extension'] not in net.ARCHIVES:
                raise ValueError('不支持该文件格式')
            root = safe_path(self.store,row['folder'])
            fake = SimpleNamespace(directory=root.parent.parent)
            chapters = scan_download(fake,root/('preview'+row['extension']))
            if not 0 <= chapter < len(chapters):
                raise ValueError('章节序号无效')
            locator = chapters[chapter]['locator']
            if locator['sha256'] != json.loads(row['preview'])[chapter]['sha256']:
                raise ValueError('文件发生变化，请重新获取')
            result = read_local(fake,locator,page)
            src['_guard']()
            return result

    def action(self, ident, action, generation):
        with self.guard:
            with self.store.transaction(generation) as db:
                row = single(db,'SELECT * FROM comic_volumes WHERE id=?',(ident,))
                if action=='pause':
                    db.execute("UPDATE comic_volumes SET status='paused' WHERE id=? AND status IN ('running','waiting')",(ident,))
                    return {'ok':True}
            if action=='retry' and row['status'] in ('paused','failed'):
                return self.queue(row['source_id'],json.loads(row['item']),generation)
            if action!='add' or row['status']!='ready' or row['extension'] not in net.ARCHIVES:
                raise ValueError('整卷状态已变化，请刷新下载列表')
            src = self.net.source(row['source_id'],rating=json.loads(row['item']).get('rating'),work=row['comic_id'])
            if not src.get('allow_download',True):
                raise ValueError('请重新确认离线授权')
            root = safe_path(self.store,row['folder'])
            path = root/('preview'+row['extension'])
            chapters = scan_download(SimpleNamespace(directory=root.parent.parent),path)
            if chapters[0]['locator']['sha256'] != json.loads(row['preview'])[0]['sha256']:
                raise ValueError('预览后文件发生变化，请重新获取')
            item = json.loads(row['item'])
            return self.net.commit_volume(src,item,generation,ident,path,chapters)


def register(app, network):
    volumes = Volumes(network)
    base = '/api/comics/downloads/volumes'

    @app.get(base)
    def volumes_list():
        return volumes.list()

    @app.get(base+'/{ident}/preview/{chapter}/{page}')
    def volume_preview(ident: str, chapter: int, page: int):
        raw,mime = volumes.preview(ident,chapter,page)
        return Response(raw,media_type=mime,headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})

    @app.post(base+'/inspect')
    def volume_inspect(data: VolumeRequest):
        src, item, *_ = volumes.authorize(data.source, data.item.model_dump())
        return inspect(src,item)

    @app.post(base+'/start')
    def volume_start(data: VolumeStart):
        return volumes.queue(data.source,data.item.model_dump(),data.generation)

    @app.post(base+'/action')
    def volume_action(data: VolumeAction):
        return volumes.action(data.id,data.action,data.generation)

    return volumes
