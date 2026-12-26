"""光猫内置网络阅读接口。写入沿用书库代次校验，外部站点无访问权限。"""
import json
from typing import Literal
from fastapi import HTTPException, Query, Response
from pydantic import BaseModel, Field
from . import books_models as m, source_import
from .online_books import BOOKS, OnlineBooks, catalog_id, detail, one, source, summary
from .store import dumps, now


class Search(BaseModel):
    source: str
    query: str = Field(default='',max_length=160)
    page: int = Field(default=1,ge=1,le=1000)
    purpose: Literal['', 'search', 'discovery', 'private', 'random'] = ''
    category: str = Field(default='',max_length=60)


class Item(BaseModel):
    url: str = Field(min_length=1,max_length=4096)
    title: str = Field(min_length=1,max_length=256)
    author: str = Field(default='',max_length=160)
    description: str = Field(default='',max_length=3000)
    cover_url: str = Field(default='',max_length=4096)
    finished: bool | None = Field(default=None, strict=True)
    rating: Literal['unknown', 'general', 'teen', 'adult'] = 'unknown'


class Add(m.Write):
    source: str
    item: Item


class Trial(Add):
    chapter_id: str = Field(pattern=r'^[0-9a-f]{64}$')


class Passage(BaseModel):
    before: str = Field(max_length=24)
    after: str = Field(max_length=32)


class Position(m.State):
    chapter_id: str = ''
    anchor: Passage | None = None


class Bookmark(m.Bookmark):
    chapter_id: str = ''
    quote: str = Field(default='', max_length=40)


class Annotation(m.Annotation):
    chapter_id: str = ''


class Queue(m.Write):
    book_id: str
    scope: Literal['selected','current','unread','all']
    ids: list[str] = Field(default_factory=list,max_length=20000)


class Action(m.Write):
    book_id: str
    action: Literal['pause','resume','retry']
    chapter_id: str = ''


class Follow(m.Write):
    enabled: bool


class Update(m.Write):
    book_id: str = ''


class Finish(m.Write):
    catalog_id: str = Field(min_length=64, max_length=64)


def register(app, store, comics):
    from . import source_feeds
    source_feeds.register(app, store)
    library = OnlineBooks(store)
    source_import.register(app, store)
    source_import.register(app, store, comic_network=comics)
    base = '/api/online-books'
    book = base+'/{book_id}'

    @app.post('/api/novel-sources/search')
    def novel_search(data: Search, response: Response):
        return library.search(data.source,data.query,data.page,data.purpose,data.category,response.headers)

    @app.post('/api/novel-sources/detail')
    def novel_detail(data: Add):
        return library.add(data,preview=True)

    @app.post('/api/novel-sources/trial')
    def novel_trial(data: Trial):
        return library.trial(data)

    @app.post(base+'/add')
    def add_online(data: Add):
        return library.add(data)

    @app.get(base)
    def online_shelf():
        with store.read() as db:
            return dict(items=[summary(db,r) for r in db.execute(BOOKS+'ORDER BY b.created DESC')],
                        scheduled=store.meta(db,'novel_scheduled') is True)

    @app.post(base+'/updates/schedule')
    def schedule_novels(data: Follow):
        with store.transaction(data.generation) as db:
            store.set_meta(db,'novel_scheduled',data.enabled)
        return {'enabled':data.enabled}

    @app.post(base+'/updates/check')
    def update_novels(data: Update):
        if store.generation()!=data.generation:
            raise ValueError('书库已切换，请重新载入')
        return library.check(data.book_id)

    @app.post(base+'/downloads/queue')
    def queue_novels(data: Queue):
        return library.enqueue(data)

    @app.post(base+'/downloads/action')
    def novel_download_action(data: Action):
        return library.action(data)

    @app.get(base+'/downloads')
    def novel_downloads():
        return library.tasks()

    @app.get(book)
    def online_detail(book_id: str):
        with store.read() as db:
            return detail(db,book_id)

    @app.get(book+'/cover')
    def online_cover(book_id: str):
        data, mime = library.cover(book_id)
        return Response(data,media_type=mime,headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})

    @app.post(book+'/open')
    def open_online(book_id: str, data: m.Write):
        with store.transaction(data.generation) as db:
            db.execute("""UPDATE online_books SET opened=?,status=CASE WHEN status='want' THEN 'reading' ELSE status END
                WHERE id=? AND removed=''""",(now(),book_id))
        return {'ok':True}

    @app.post(book+'/follow')
    def follow_online(book_id: str, data: Follow):
        with store.transaction(data.generation) as db:
            sid = one(db,"SELECT source_id FROM online_books WHERE id=? AND removed=''",(book_id,))[0]
            if data.enabled:
                source(db,sid)
            db.execute('UPDATE online_books SET follow=? WHERE id=?',(int(data.enabled),book_id))
        return {'ok':True}

    @app.post(book+'/finish')
    def finish_online(book_id: str, data: Finish):
        with store.transaction(data.generation) as db:
            one(db, "SELECT 1 FROM online_books WHERE id=? AND removed=''", (book_id,))
            ids = db.execute("SELECT id FROM online_chapters WHERE book_id=? AND missing=0 ORDER BY ordinal", (book_id,))
            if catalog_id(row[0] for row in ids) != data.catalog_id:
                raise HTTPException(409, detail=dict(code='catalog_changed', message='目录已变化，请核对当前目录后再标为已读。'))
            db.execute("UPDATE online_books SET status='read',updated=? WHERE id=? AND status!='read'",(now(),book_id))
        return {'ok':True}

    @app.post(book+'/visibility')
    def online_visibility(book_id: str, data: Follow):
        with store.transaction(data.generation) as db:
            db.execute("UPDATE online_books SET removed=?,follow=0 WHERE id=?",('' if data.enabled else now(),book_id))
            if not data.enabled:
                db.execute("""UPDATE online_downloads SET status='paused',ticket='',updated=?
                    WHERE book_id=? AND status IN ('waiting','running')""",(now(),book_id))
        return {'ok':True}

    @app.get(book+'/chapters/{index}')
    def online_chapter(book_id: str, index: int, response: Response, chapter_id: str=''):
        response.headers['Cache-Control']='no-store'
        return library.read(book_id,index,chapter_id)

    @app.post(book+'/state')
    def online_state(book_id: str, data: Position):
        library.save_state(book_id,data)
        return {'ok':True}

    @app.get(book+'/sessions')
    def online_sessions(book_id: str):
        with store.read() as db:
            rows = db.execute('''SELECT id,started_at,updated_at,duration_seconds FROM online_sessions
                WHERE book_id=? ORDER BY updated_at DESC LIMIT 200''',(book_id,))
            return dict(items=[dict(row) for row in rows])

    @app.get(book+'/search')
    def search_offline(book_id: str, q: str=Query(min_length=1,max_length=500)):
        return dict(items=library.cached_search(book_id,q))

    @app.post(book+'/bookmarks')
    def online_bookmark(book_id: str, data: Bookmark):
        return library.mark(book_id,data,'bookmark')

    @app.post(book+'/annotations')
    def online_annotation(book_id: str, data: Annotation):
        return library.mark(book_id,data,'annotation')

    @app.post(book+'/annotations/{mark_id}/edit')
    def edit_online_note(book_id: str, mark_id: str, data: m.AnnotationEdit):
        with store.transaction(data.generation) as db:
            db.execute("UPDATE online_marks SET body=? WHERE id=? AND book_id=? AND kind='annotation'",(data.body,mark_id,book_id))
            return dict(one(db,'''SELECT m.*,c.ordinal chapter FROM online_marks m JOIN online_chapters c
                ON m.book_id=c.book_id AND m.chapter_id=c.id
                WHERE m.book_id=? AND m.id=? AND m.kind='annotation' ''',(book_id,mark_id)))

    @app.post(book+'/{kind}/{mark_id}/delete')
    def remove_online_mark(book_id: str, kind: Literal['bookmarks','annotations'], mark_id: str, data: m.Write):
        with store.transaction(data.generation) as db:
            db.execute('DELETE FROM online_marks WHERE book_id=? AND id=? AND kind=?',(book_id,mark_id,kind[:-1]))
        return {'ok':True}
    return library
