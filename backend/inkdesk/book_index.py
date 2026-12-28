"""本机全文检索。仅在用户启用后构建，索引随本次进程和书库代次失效，不落入备份。"""
import json
import re
import sqlite3
import threading

from .books import epub_chapter, epub_parts, file_version, text_search_sections
from .store import dumps


class _Stopped(Exception):
    pass


class LibraryIndex:
    def __init__(self, books):
        self.books = books
        self.condition = threading.Condition()
        self.thread = self.db = self.owner = None
        self.running = self.paused = self.cancel = False
        self.indexed = {}
        self.current = None
        self.stats = {}

    def _session(self, generation):
        # 先核对书库代次，再进入索引锁。索引线程不会带着锁等待书库事务。
        if generation != self.books.store.generation():
            raise ValueError('书库已更新，请刷新后重试')
        with self.condition:
            if self.owner != generation:
                self._clear()
                self.owner = generation

    def _clear(self):
        self.owner = None
        self.paused = False
        self.cancel = True
        self.condition.notify_all()
        if self.db is not None:
            self.db.close()
        self.db = None
        self.indexed.clear()
        self.stats = {}

    def close(self):
        with self.condition:
            self._clear()
            worker = self.thread
        if worker and worker.is_alive():
            worker.join(timeout=4)

    def _status(self):
        return {**self.stats, 'running': self.running, 'paused': self.paused,
                'cancelling': self.running and self.cancel, 'indexed': list(self.indexed)}

    def control(self, request):
        self._session(request.generation)
        with self.condition:
            if request.generation != self.owner:
                raise ValueError('索引已更换')
            if request.action == 'clear':
                self._clear()
            elif self.running and request.action != 'status':
                if request.action == 'cancel':
                    self.cancel = True
                self.paused = request.action == 'pause' and not self.cancel
                self.condition.notify_all()
            return self._status()

    def start(self, request):
        self._session(request.generation)
        with self.condition:
            if self.running or request.generation != self.owner:
                raise ValueError('上一轮索引尚未结束，请稍后重试')
            if self.db is None:
                db = sqlite3.connect(':memory:', check_same_thread=False, isolation_level=None)
                try:
                    db.execute('PRAGMA temp_store=MEMORY')
                    db.execute('PRAGMA max_page_count=49152')
                    db.execute("CREATE VIRTUAL TABLE corpus USING fts5(book UNINDEXED,chapter UNINDEXED,"
                               "caption UNINDEXED,chars UNINDEXED,body,tokenize='trigram',detail=none,columnsize=0)")
                except sqlite3.Error as error:
                    db.close()
                    raise ValueError('当前运行环境未提供本地全文索引') from error
                self.db = db
            keys = list(dict.fromkeys(request.book_ids))
            self.stats = dict(total=len(keys), done=0, unchanged=0, failed=0, empty=0, partial=0, message='')
            self.running, self.cancel, self.paused = True, False, False
            self.thread = threading.Thread(target=self._build, args=(request.generation, keys, request.rebuild),
                                           name='glowcat-local-index', daemon=True)
            self.thread.start()
            return self._status()

    def _check(self, owner):
        with self.condition:
            while owner == self.owner and self.paused and not self.cancel:
                self.condition.wait()
            if self.cancel or self.owner != owner:
                raise _Stopped()

    def _source(self, owner, key):
        with self.books.store.transaction(owner) as db:
            row = dict(self.books.row(db, key))
            _, path = self.books.materials.managed_document(db, row['document_id'])
        version = (row['sha256'], row['encoding'], json.loads(row['data']).get('epub_spine'), file_version(path))
        return row, path, version

    def _sections(self, owner, row, path, version, skipped):
        if row['format'] == 'txt':
            _, sections = text_search_sections(row, path, 500)
            for i, text, length in sections:
                yield i, '', text, length
        elif row['format'] == 'epub':
            parts = epub_parts(path, legacy=version[2] != 2)
            skipped.extend(parts['omitted'])
            for i in range(len(parts['chapters'])):
                self._check(owner)
                try:
                    parsed, _ = epub_chapter(path, row['id'], parts, i)
                    text = ''.join(parsed.plain)
                    yield i, parsed.title.strip()[:140], text, len(text)
                except ValueError:
                    skipped.append(i)
        else:
            from .imports import PDF_LOCK, pdfium
            with PDF_LOCK:
                pdf = pdfium.PdfDocument(path)
            try:
                with PDF_LOCK:
                    count = len(pdf)
                for i in range(count):
                    self._check(owner)
                    with PDF_LOCK:
                        page = pdf[i]
                        try:
                            layer = page.get_textpage()
                            try:
                                text = layer.get_text_bounded()
                            finally:
                                layer.close()
                        finally:
                            page.close()
                    yield i, '', text, len(text)
            finally:
                with PDF_LOCK:
                    pdf.close()

    def _one(self, owner, key, force):
        row, path, version = self._source(owner, key)
        with self.condition:
            self._check(owner)
            previous = self.indexed.get(key)
            if previous and version == previous[0] and not force:
                return 'unchanged'
            self.current = key
            self.db.execute('BEGIN')
        skipped = []
        first = last = None
        try:
            if previous:
                with self.condition:
                    self._check(owner)
                    self.db.execute('DELETE FROM corpus WHERE rowid BETWEEN ? AND ?', previous[1:])
            for i, caption, text, length in self._sections(owner, row, path, version, skipped):
                self._check(owner)
                if not text.strip():
                    continue
                # 限制单次写入的文本量，大章每 4 万字符可响应一次暂停和取消。
                for start in range(0, length, 40000):
                    with self.condition:
                        self._check(owner)
                        body = text[start:start + 40499]
                        offset = len(text[:start].encode('utf-16-le')) // 2
                        last = self.db.execute('INSERT INTO corpus VALUES(?,?,?,?,?)',
                                               (key, i, caption, f'{offset}:{min(40000, length - start)}', body)).lastrowid
                        if first is None:
                            first = last
            if version != self._source(owner, key)[2]:
                raise ValueError('原件已变化')
            with self.condition:
                self._check(owner)
                self.db.execute('COMMIT')
                if first is None:
                    self.indexed.pop(key, None)
                    return 'failed' if skipped else 'empty'
                self.indexed[key] = (version, first, last)
                return 'partial' if skipped else ''
        except BaseException:
            with self.condition:
                if self.db is not None and self.owner == owner and self.db.in_transaction:
                    self.db.rollback()
            raise

    def _build(self, owner, keys, force):
        message = '本轮索引已完成'
        try:
            for key in keys:
                self._check(owner)
                try:
                    state = self._one(owner, key, force)
                except (OSError, ValueError, RuntimeError, LookupError):
                    state = 'failed'
                with self.condition:
                    self._check(owner)
                    self.stats['done'] += 1
                    if state:
                        self.stats[state] += 1
        except _Stopped:
            message = '已取消，完整建立的索引仍可查询'
        except sqlite3.Error:
            message = '本次索引空间不足或不可用，请缩小范围后重试'
        except Exception:
            message = '无法继续处理部分文件，已保留完整索引'
        finally:
            with self.condition:
                if self.owner == owner:
                    self.stats['message'] = message
                self.current = None
                self.running = self.paused = False
                self.condition.notify_all()

    def search(self, request):
        owner, query = request.generation, request.query.strip()
        self._session(owner)
        if not query or '\x00' in query:
            raise ValueError('请输入搜索文字')
        # 每次以调用方当前可见范围和书库中仍在架的 ID 取交集。
        with self.books.store.transaction(owner) as db:
            allowed = {r[0] for r in db.execute(
                "SELECT id FROM books WHERE json_extract(data,'$.removed_at') IS NULL"
                " AND id IN (SELECT value FROM json_each(?))", (dumps(request.book_ids),))}
        stale = set()
        while True:
            matches, indexed = self._matches(owner, query, allowed - stale)
            invalid = set()
            for key in {item['book_id'] for item in matches}:
                try:
                    if self._source(owner, key)[2] != indexed[key][0]:
                        invalid.add(key)
                except (ValueError, OSError):
                    invalid.add(key)
            with self.condition:
                if self.owner != owner:
                    raise ValueError('书库已切换，请重新查询')
            stale.update(invalid)
            # 找满一页后才发现失效来源，排除整本失效书再取，不能截掉后续书籍的有效结果。
            if not invalid or len(matches) <= 200:
                valid = [m for m in matches if m['book_id'] not in stale]
                return {'items': valid[:200], 'more': len(valid) > 200, 'stale': len(stale)}

    def _matches(self, owner, query, allowed):
        with self.condition:
            if self.owner != owner or not self.db:
                return [], {}
            if self.db.in_transaction and self.running:
                # 单书替换期间不向任何查询暴露部分索引。
                allowed.discard(self.current)
            indexed = {k: v for k, v in self.indexed.items() if k in allowed}
            if not indexed:
                return [], {}
            clause, values = '', []
            if len(query) >= 3:
                tokens = dict.fromkeys([query[:3], query[-3:]])
                clause = 'corpus MATCH ? AND '
                values.append(' AND '.join('"' + t.replace('"', '""') + '"' for t in tokens))
            sql = ('SELECT rowid,book,chapter,caption,chars,body FROM corpus WHERE ' + clause +
                   'book IN (SELECT value FROM json_each(?))')
            values.append(dumps(list(indexed)))
            pattern = re.compile(re.escape(query), re.IGNORECASE)
            matches = []
            for rowid, key, chapter, caption, chars, text in self.db.execute(sql, values):
                if not indexed[key][1] <= rowid <= indexed[key][2]:
                    continue
                base, length = (int(v) for v in chars.split(':'))
                previous = 0
                for match in pattern.finditer(text):
                    pos = match.start()
                    if pos >= length:
                        break
                    base += len(text[previous:pos].encode('utf-16-le')) // 2
                    previous = pos
                    matches.append(dict(book_id=key, chapter=chapter, title=caption, offset=base,
                                        quote=text[max(0, pos-90):match.end()+130]))
                    if len(matches) > 200:
                        break
                if len(matches) > 200:
                    break
            return matches, indexed


def notebook_items(store, request):
    """仅投影当前范围内的原始书签与摘录。网络章节按稳定 ID 取最新序号。"""
    query = """
        WITH allowed_books AS (SELECT value FROM json_each(?)),
             allowed_comics AS (SELECT value FROM json_each(?)),
             entries AS (
                SELECT 'novel' family, m.id id,m.book_id book_id,m.kind kind,m.created_at created_at,m.data data
                FROM book_marks m JOIN books b ON b.id=m.book_id
                WHERE json_extract(b.data,'$.removed_at') IS NULL AND m.book_id IN allowed_books
                UNION ALL
                SELECT 'novel',m.id,m.book_id,m.kind,m.created_at,json_object(
                    'chapter',c.ordinal,'chapter_id',c.id,'heading',c.title,'title',m.title,'quote',m.quote,
                    'body',m.body,'offset',m.offset,'missing',c.missing AND c.content IS NULL)
                FROM online_marks m JOIN online_books b ON b.id=m.book_id
                JOIN online_chapters c ON c.book_id=m.book_id AND c.id=m.chapter_id
                WHERE b.removed='' AND m.book_id IN allowed_books
                UNION ALL
                SELECT 'comic',m.id,b.id,'bookmark',m.created_at,json_object(
                    'chapter',c.position,'chapter_id',c.id,'heading',c.title,'title',m.note,'page',m.page,
                    'offset',m.offset,'half',h.half,'missing',c.missing AND NOT c.downloaded)
                FROM comic_bookmarks m JOIN comic_chapters c ON c.id=m.chapter_id
                LEFT JOIN comic_bookmark_halves h ON h.mark_id=m.id
                JOIN comics b ON b.id=c.comic_id
                WHERE b.trashed=0 AND b.id IN allowed_comics
             )
        SELECT * FROM entries
    """
    args = [dumps(request.book_ids), dumps(request.comic_ids)]
    query += ' WHERE 1=1'
    if request.kind:
        query += ' AND kind=?'
        args.append(request.kind)
    if request.query.strip():
        query += """ AND instr(lower(COALESCE(json_extract(data,'$.quote'),'')||' '||
                       COALESCE(json_extract(data,'$.body'),'')||' '||
                       COALESCE(json_extract(data,'$.title'),'')||' '||
                       COALESCE(json_extract(data,'$.heading'),'')),lower(?)) """
        args.append(request.query.strip())
    query += ' ORDER BY created_at DESC,family,book_id,id LIMIT ? OFFSET ?'
    with store.transaction(request.generation) as db:
        rows = list(db.execute(query, [*args, request.size + 1, request.start]))
    return {'items': [dict(json.loads(row['data']), id=row['id'], created_at=row['created_at'],
                           kind=row['kind'], family=row['family'], book_id=row['book_id'])
                      for row in rows[:request.size]], 'more': len(rows) > request.size}
