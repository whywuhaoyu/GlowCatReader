"""真实的阅读落点、重读前的位置与按本机自然日归集的阅读回顾。"""
import json
from datetime import datetime, timezone

from .store import dumps, now


def _place(position):
    # 不复制短原文、搜索词或读者感想。网书只保存可重定位的章节 ID。
    return {k: position[k] for k in ('chapter', 'chapter_id', 'offset', 'scroll', 'page', 'zoom',
                                    'pdf_x', 'pdf_y') if k in position}


def save_place(db, key, session, position):
    """与原进度、计时及幂等回执同事务。一次阅读只更新同一个落点。"""
    db.execute("""INSERT INTO reading_journal(family,work_id,action,entry_id,stamp,location)
                  VALUES('novel',?,'place',?,?,?)
                  ON CONFLICT(family,work_id,action,entry_id) DO UPDATE
                  SET location=excluded.location, stamp=excluded.stamp""",
               (key, session, position['updated_at'], dumps(_place(position))))


def activity_days(stamp, seconds, ticks):
    """将同一批活跃秒按本机日历拆分，旧请求没有逐秒样本时仅按保存时刻归集。"""
    if ticks is not None and (not isinstance(ticks, list) or len(ticks) != seconds or len(ticks) > 60
                              or any(type(t) is not int or not 0 <= t <= 253402214399 for t in ticks)):
        raise ValueError('活跃时间与本次阅读时长不一致')
    if not seconds:
        return {}
    if ticks is None:
        return {datetime.fromisoformat(stamp).astimezone().date(): [stamp, stamp, seconds]}
    spans = {}
    for tick in sorted(ticks):
        instant = datetime.fromtimestamp(tick, timezone.utc)
        value = instant.isoformat()
        span = spans.setdefault(instant.astimezone().date(), [value, value, 0])
        span[1] = value
        span[2] += 1
    return spans


def record_comic(db, key, stamp, seconds, ticks):
    for day, (_, end, duration) in activity_days(stamp, seconds, ticks).items():
        db.execute("""INSERT INTO reading_journal(family,work_id,action,entry_id,stamp,location,seconds)
                      VALUES('comic',?,'comic',?,?,'{}',?)
                      ON CONFLICT(family,work_id,action,entry_id) DO UPDATE
                      SET seconds=reading_journal.seconds+excluded.seconds, stamp=excluded.stamp""",
                   (key, day.isoformat(), end, duration))


def _current(db, key):
    local = db.execute("""SELECT data FROM books WHERE id=? AND json_extract(data,'$.removed_at') IS NULL""",
                       (key,)).fetchone()
    if local:
        return json.loads(local[0]).get('state', {})
    web = db.execute("SELECT position FROM online_books WHERE id=? AND removed=''", (key,)).fetchone()
    if not web:
        raise ValueError('这本书已不在书架上')
    return json.loads(web[0])


def start(store, key, request):
    with store.transaction(request.generation) as db:
        current = _current(db, key)
        prior = db.execute("""SELECT stamp,location FROM reading_journal WHERE family='novel'
                            AND work_id=? AND action=? AND entry_id=?""",
                           (key, request.action, request.entry_id)).fetchone()
        if prior:
            return {'stamp': prior[0], 'location': json.loads(prior[1])}
        if not current.get('updated_at') or current['updated_at'] != request.updated_at:
            raise ValueError('原阅读位置尚未保存或已经改变，请重新打开后再试。')
        stamp, place = now(), _place(current)
        if request.action == 'reread':
            # 保留上一轮的已读事实，只有本次真正打开开篇才切回「在读」。
            local = db.execute("UPDATE books SET status='reading' WHERE id=? AND status='read'", (key,))
            web = db.execute("UPDATE online_books SET status='reading' WHERE id=? AND status='read'", (key,))
            if local.rowcount or web.rowcount:
                place['completed'] = True
        db.execute("""INSERT INTO reading_journal(family,work_id,action,entry_id,stamp,location)
                      VALUES('novel',?,?,?,?,?)""", (key, request.action, request.entry_id, stamp, dumps(place)))
        return {'stamp': stamp, 'location': place}


def journey(store, key, generation):
    with store.transaction(generation) as db:
        _current(db, key)
        entries = db.execute("""SELECT action,stamp,location,entry_id FROM reading_journal
                              WHERE family='novel' AND work_id=? ORDER BY stamp DESC LIMIT 300""", (key,))
        return {'items': [dict(action=row[0], stamp=row[1], location=json.loads(row[2]), id=row[3])
                          for row in entries]}


def almanac(store, request):
    """按书架传入的可见作品再次与在架记录求交集。旧漫画访问记录仅表示到访，绝不分摊累计时长。"""
    sql = """
      WITH novels AS (
        SELECT id FROM books WHERE json_extract(data,'$.removed_at') IS NULL
        AND id IN (SELECT value FROM json_each(:books))
        UNION ALL SELECT id FROM online_books WHERE removed='' AND id IN (SELECT value FROM json_each(:books))
      ), manga AS (
        SELECT id FROM comics WHERE trashed=0 AND id IN (SELECT value FROM json_each(:comics))
      ), activity AS (
        SELECT 'novel' family, book_id id, date(started_at,'localtime') day, duration_seconds seconds,
               0 rereads, 0 reviews, 0 notes, 0 visits
          FROM book_sessions WHERE book_id IN novels AND duration_seconds>0
        UNION ALL SELECT 'novel',book_id,date(started_at,'localtime'),duration_seconds,0,0,0,0
          FROM online_sessions WHERE book_id IN novels AND duration_seconds>0
        UNION ALL SELECT 'novel',work_id,date(stamp,'localtime'),0,action='reread',action='review',0,0
          FROM reading_journal WHERE family='novel' AND action IN ('reread','review') AND work_id IN novels
        UNION ALL SELECT 'novel',book_id,date(created_at,'localtime'),0,0,0,1,0
          FROM book_marks WHERE kind='annotation' AND book_id IN novels
        UNION ALL SELECT 'novel',book_id,date(created_at,'localtime'),0,0,0,1,0
          FROM online_marks WHERE kind='annotation' AND book_id IN novels
        UNION ALL SELECT 'comic',work_id,entry_id,seconds,0,0,0,0
          FROM reading_journal WHERE family='comic' AND action='comic' AND work_id IN manga
        UNION ALL SELECT 'comic',comic_id,date(last_read,'localtime'),0,0,0,0,1
          FROM comic_visits WHERE comic_id IN manga
        UNION ALL SELECT 'comic',c.comic_id,date(b.created_at,'localtime'),0,0,0,1,0
          FROM comic_bookmarks b JOIN comic_chapters c ON c.id=b.chapter_id
          WHERE c.comic_id IN manga AND length(trim(b.note))>0
      )
      SELECT family,id,day,sum(seconds) seconds,sum(rereads) rereads,sum(reviews) reviews,
             sum(notes) notes,sum(visits) visits
      FROM activity WHERE day IS NOT NULL GROUP BY family,id,day ORDER BY day DESC
    """
    with store.transaction(request.generation) as db:
        rows = db.execute(sql, {'books': dumps(list(set(request.book_ids))), 'comics': dumps(list(set(request.comic_ids)))})
        return {'items': [dict(row) for row in rows]}
