"""本地书籍原件、章节与阅读记录。

原书复制到既有 assets，个人标记与阅读状态单独保存；不会改写用户原件。
"""
import hashlib
import html
from html.parser import HTMLParser
import io
import json
import mimetypes
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import time
import warnings
from urllib.parse import quote, unquote, urlsplit
from xml.etree import ElementTree as ET
import zipfile

from PIL import Image, UnidentifiedImageError

from .store import dumps, now, uid
from .books_shelf import BookShelf, check_groups, group_membership
from .books_metadata import suggest, txt_metadata

FORMATS = {'.txt', '.epub', '.pdf'}
FONT_HEADERS = {'.ttf': b'\x00\x01\x00\x00', '.otf': b'OTTO', '.woff': b'wOFF', '.woff2': b'wOF2'}
MAX_FILE = 120 * 1024 * 1024
MAX_ENTRY = 20 * 1024 * 1024
COVER_FORMATS = {'.png': ('PNG', 'image/png'), '.jpg': ('JPEG', 'image/jpeg'),
                 '.jpeg': ('JPEG', 'image/jpeg'), '.webp': ('WEBP', 'image/webp')}
MAX_COVER = 12 * 1024 * 1024
HEADING = re.compile(r'^[ \t\u3000]*(第[零〇一二三四五六七八九十百千万两0-9]+[章节回卷部篇集][^\r\n]{0,80}|(?:序章|序言|楔子|尾声|后记|番外)[^\r\n]{0,60})[ \t\u3000]*\r?$', re.MULTILINE)


def digest_file(file):
    digest = hashlib.sha256()
    with file.open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


class TextEncodingError(ValueError):
    """待选择编码的文本仍可携带摘要进入导入预览。"""


def text_contents(file, encoding=''):
    raw = file.read_bytes()
    choices = [encoding] if encoding else ['utf-8-sig', 'gb18030']
    for choice in choices:
        if choice not in ('utf-8', 'utf-8-sig', 'gb18030'):
            raise ValueError('文本编码只支持 UTF-8 或 GB18030')
        try:
            return raw.decode(choice), choice
        except UnicodeDecodeError:
            pass
    raise TextEncodingError('无法识别文字编码，请选择 UTF-8 或 GB18030 后重试')


def text_chapters(body):
    matches = list(HEADING.finditer(body))
    chunks = []
    if matches:
        if matches[0].start() > 0 and body[:matches[0].start()].strip():
            chunks.append(('正文', body[:matches[0].start()]))
        for index, match in enumerate(matches):
            end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
            chunks.append((match.group(1).strip(), body[match.end():end]))
    else:
        # 没有可识别标题时分段装载；不改写原文，不将整本长篇塞入 DOM。
        chunks = [('正文' if index == 0 else f'正文 {index + 1}', body[start:start + 200_000])
                  for index, start in enumerate(range(0, len(body), 200_000))]
    bounded = []
    for title, text in chunks or [('正文', '')]:
        if not text:
            bounded.append((title, text))
            continue
        for segment, start in enumerate(range(0, len(text), 200_000)):
            bounded.append((title if segment == 0 else f'{title}（续 {segment + 1}）', text[start:start + 200_000]))
    return bounded


def text_markup(text):
    """按原始行显示段落；隐藏分隔符作为文本节点保留 UTF-16 原文偏移。"""
    result = []
    start = 0
    for match in re.finditer(r'\r\n|\r|\n', text):
        result.append('<p>' + html.escape(text[start:match.start()]) + '</p>')
        separator = ''.join('&#13;' if char == '\r' else '&#10;' for char in match.group())
        result.append('<span hidden aria-hidden="true">' + separator + '</span>')
        start = match.end()
    if start < len(text) or not result:
        result.append('<p>' + html.escape(text[start:]) + '</p>')
    return ''.join(result)


def epub_parts(file):
    try:
        with zipfile.ZipFile(file) as book:
            entries = book.infolist()
            if len(entries) > 20_000 or sum(entry.file_size for entry in entries) > 500 * 1024 * 1024:
                raise ValueError('书籍内容过大，无法安全导入')
            names = set()
            for entry in entries:
                name = entry.filename
                path = PurePosixPath(name)
                if name.startswith('/') or '\\' in name or '..' in path.parts or name in names:
                    raise ValueError('EPUB 包含不安全或重复的文件路径')
                names.add(name)
            if 'META-INF/encryption.xml' in names:
                raise ValueError('暂不支持加密或受保护的 EPUB')
            def read(name):
                info = book.getinfo(name)
                if info.file_size > MAX_ENTRY:
                    raise ValueError('EPUB 中的单个文件过大')
                return book.read(info)
            container = ET.fromstring(read('META-INF/container.xml'))
            rootfile = container.find('.//{*}rootfile')
            if rootfile is None:
                raise ValueError('EPUB 缺少书籍目录')
            opf_name = rootfile.get('full-path', '')
            if opf_name not in names:
                raise ValueError('EPUB 书籍目录不存在')
            opf = ET.fromstring(read(opf_name))
            for meta in opf.findall('.//{*}metadata/{*}meta'):
                if meta.get('property') == 'rendition:layout' and (meta.text or '').strip() == 'pre-paginated':
                    raise ValueError('暂不支持固定版式的 EPUB')
            prefix = posixpath.dirname(opf_name)
            items = {}
            cover_id = next((node.get('content') for node in opf.findall('.//{*}metadata/{*}meta')
                             if node.get('name') == 'cover'), None)
            for item in opf.findall('.//{*}manifest/{*}item'):
                path = posixpath.normpath(posixpath.join(prefix, unquote(urlsplit(item.get('href', '')).path)))
                if path in names and not path.startswith('../'):
                    items[item.get('id')] = (path, item.get('media-type', ''))
                    if 'cover-image' in item.get('properties', '').split():
                        cover_id = item.get('id')
            sequence = []
            for entry in opf.findall('.//{*}spine/{*}itemref'):
                part = items.get(entry.get('idref'))
                if part and part[1] in ('application/xhtml+xml', 'text/html'):
                    sequence.append(part[0])
            if not sequence:
                raise ValueError('EPUB 未找到可阅读的正文')
            metadata = opf.find('.//{*}metadata')
            def value(name):
                node = metadata.find('{*}' + name) if metadata is not None else None
                return ''.join(node.itertext()).strip() if node is not None else ''
            return {'title': value('title'), 'author': value('creator'), 'chapters': sequence,
                    'cover': items.get(cover_id) if cover_id else None}
    except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError) as error:
        raise ValueError('EPUB 已损坏或结构不受支持') from error


SAFE_CSS_PROPERTIES = {'color', 'background-color', 'font-family', 'font-size', 'font-style', 'font-weight',
                       'text-align', 'text-indent', 'text-decoration', 'line-height', 'letter-spacing',
                       'word-spacing', 'white-space', 'vertical-align', 'margin', 'margin-top', 'margin-bottom',
                       'margin-left', 'margin-right', 'padding', 'padding-left', 'padding-right',
                       'border', 'border-bottom', 'border-top', 'width', 'max-width', 'height'}


def safe_declarations(value):
    safe = []
    for declaration in value.split(';'):
        key, sep, val = declaration.partition(':')
        key, val = key.strip().lower(), val.strip()
        if (sep and key in SAFE_CSS_PROPERTIES and 0 < len(val) <= 300
                and re.fullmatch(r"""[\w\s.,#%()'"+*/-]+""", val, re.UNICODE)
                and not re.search(r'url\s*\(|expression|javascript|@|var\s*\(', val, re.I)):
            safe.append(key + ':' + val)
    return ';'.join(safe)


def safe_stylesheet(value):
    value = re.sub(r'/\*.*?\*/', '', value, flags=re.S)
    # 只丢弃外部导入声明，不能让它吞掉同一文件后面的正文规则。
    value = re.sub(r'@(?:import|charset)\b[^;{}]*;', '', value, flags=re.I)
    rules = []
    for match in re.finditer(r'([^{}]+)\{([^{}]*)\}', value):
        selectors, declarations = match.group(1).strip(), safe_declarations(match.group(2))
        if not declarations or '@' in selectors:
            continue
        scoped = []
        for selector in selectors.split(','):
            selector = selector.strip()
            if not selector or len(selector) > 200 or not re.fullmatch(r'[\w\s.#>+~*-]+', selector, re.UNICODE):
                continue
            if selector in ('html', 'body', ':root'):
                scoped.append('.book-epub-content')
            else:
                selector = re.sub(r'^(?:html|body)\s+', '', selector)
                scoped.append('.book-epub-content ' + selector)
        if scoped:
            rules.append(','.join(scoped) + '{' + declarations + '}')
    return ''.join(rules)


class SafeChapter(HTMLParser):
    allowed = {'p', 'div', 'span', 'br', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote', 'pre',
               'code', 'em', 'strong', 'b', 'i', 'u', 'sup', 'sub', 'ul', 'ol', 'li', 'table', 'tbody',
               'thead', 'tr', 'td', 'th', 'hr', 'img', 'a'}
    void = {'br', 'hr', 'img'}

    def __init__(self, book_id, part, chapters=()):
        super().__init__(convert_charrefs=True)
        self.book_id, self.part, self.parts, self.original, self.plain, self.hidden = book_id, part, [], [], [], 0
        self.targets = {name: index for index, name in enumerate(chapters)}
        self.title = ''
        self.heading = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in ('head', 'script', 'style', 'iframe', 'object', 'svg', 'noscript'):
            self.hidden += 1
            return
        if self.hidden:
            return
        if tag in ('h1', 'h2', 'h3') and not self.title:
            self.heading = 1
        if tag not in self.allowed:
            return
        if tag == 'img':
            source = dict(attrs).get('src', '')
            parsed = urlsplit(source)
            if not parsed.scheme and not parsed.netloc and parsed.path:
                path = posixpath.normpath(posixpath.join(posixpath.dirname(self.part), unquote(parsed.path)))
                if not path.startswith('../') and not path.startswith('/'):
                    src = f'/api/books/{self.book_id}/resources?name={quote(path, safe="")}'
                    element = '<img src="' + html.escape(src, quote=True) + '" alt="">'
                    self.parts.append(element)
                    self.original.append(element)
            return
        if tag in ('p', 'div', 'li', 'br', 'h1', 'h2', 'h3', 'h4', 'tr'):
            # 显式换行作为文本节点，保证检索位置和浏览器正文文本偏移一致。
            self.parts.append('\n')
            self.original.append('\n')
            self.plain.append('\n')
        attributes = dict(attrs)
        # 仅向前端传递已登记的书内章节序号，绝不保留原始 href 或事件属性。
        safe_attrs = []
        anchor = attributes.get('id') or attributes.get('name') or ''
        if anchor and len(anchor) <= 256:
            safe_attrs.append('data-anchor="' + html.escape(anchor, quote=True) + '"')
        if tag == 'a' and attributes.get('href'):
            try:
                link = urlsplit(attributes['href'])
            except ValueError:
                link = None
            if link and not (link.scheme or link.netloc or link.query):
                target = posixpath.normpath(posixpath.join(posixpath.dirname(self.part), unquote(link.path))) if link.path else self.part
                if target in self.targets:
                    safe_attrs.extend(['role="link"', 'tabindex="0"', f'data-chapter="{self.targets[target]}"'])
                    if link.fragment:
                        safe_attrs.append('data-fragment="' + html.escape(unquote(link.fragment), quote=True) + '"')
        self.parts.append('<' + tag + (' ' + ' '.join(safe_attrs) if safe_attrs else '') + '>')
        original_attrs = safe_attrs
        for name in ('class', 'id'):
            value = attributes.get(name, '')
            if value and len(value) <= 200 and re.fullmatch(r'[\w\s-]+', value, re.UNICODE):
                original_attrs.append(name + '="' + html.escape(value, quote=True) + '"')
        style = safe_declarations(attributes.get('style', ''))
        if style:
            original_attrs.append('style="' + html.escape(style, quote=True) + '"')
        self.original.append('<' + tag + (' ' + ' '.join(original_attrs) if original_attrs else '') + '>')

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ('head', 'script', 'style', 'iframe', 'object', 'svg', 'noscript') and self.hidden:
            self.hidden -= 1
            return
        if self.hidden:
            return
        if tag in ('h1', 'h2', 'h3'):
            self.heading = 0
        if tag in self.allowed and tag not in self.void:
            self.parts.append('</' + tag + '>')
            self.original.append('</' + tag + '>')

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(html.escape(data))
            self.original.append(html.escape(data))
            self.plain.append(data)
            if self.heading and len(self.title) < 200:
                self.title += data


def epub_chapter(file, book_id, part, chapters=()):
    try:
        with zipfile.ZipFile(file) as archive:
            info = archive.getinfo(part)
            if info.file_size > MAX_ENTRY:
                raise ValueError('章节内容过大')
            raw = archive.read(info)
        parser = SafeChapter(book_id, part, chapters)
        parser.feed(raw.decode('utf-8-sig', errors='replace'))
        return parser
    except (zipfile.BadZipFile, KeyError, OSError) as error:
        raise ValueError('书籍章节无法读取') from error


def epub_original_styles(file, part):
    """仅读取该章节引用的本地 CSS，并去除外部加载与非阅读样式。"""
    with zipfile.ZipFile(file) as archive:
        raw = archive.read(part).decode('utf-8-sig', errors='replace')
        styles = [safe_stylesheet(match.group(1)) for match in re.finditer(
            r'<style\b[^>]*>(.*?)</style\s*>', raw, re.I | re.S)]
        for link in re.finditer(r'<link\b([^>]*)>', raw, re.I):
            attrs = link.group(1)
            if not re.search(r'\brel\s*=\s*[\'"]stylesheet[\'"]', attrs, re.I):
                continue
            href = re.search(r'\bhref\s*=\s*[\'"]([^\'"]+)[\'"]', attrs, re.I)
            if not href:
                continue
            uri = urlsplit(href.group(1))
            if uri.scheme or uri.netloc:
                continue
            name = posixpath.normpath(posixpath.join(posixpath.dirname(part), unquote(uri.path)))
            if name.startswith('../') or name.startswith('/'):
                continue
            try:
                info = archive.getinfo(name)
                if info.file_size <= 2 * 1024 * 1024:
                    styles.append(safe_stylesheet(archive.read(info).decode('utf-8-sig', errors='replace')))
            except KeyError:
                continue
        return ''.join(styles)


class Books:
    def __init__(self, store, materials, jobs=None):
        self.store, self.materials, self.jobs = store, materials, jobs
        self.shelf = BookShelf(self)

    def categories(self):
        return self.materials.categories(domain='books')

    def category_save(self, request):
        return self.materials.category_save(request, domain='books')

    @staticmethod
    def row(db, book_id, *, include_removed=False):
        row = db.execute('SELECT b.*,d.path FROM books b JOIN documents d ON d.id=b.document_id WHERE b.id=?', (book_id,)).fetchone()
        if not row:
            raise ValueError('书籍不存在')
        if not include_removed and json.loads(row['data']).get('removed_at'):
            raise ValueError('书籍已移入回收站，请先恢复')
        return row

    def file(self, book_id):
        with self.store.transaction() as db:
            row = self.row(db, book_id)
            path = (self.store.directory / row['path']).resolve()
            if not path.is_relative_to((self.store.directory / 'assets').resolve()) or not path.is_file():
                raise ValueError('书籍原件缺失，请从备份恢复')
            return path

    def chapters(self, row, path):
        if row['format'] == 'txt':
            body, _ = text_contents(path, row['encoding'])
            return [{'index': i, 'title': title} for i, (title, _) in enumerate(text_chapters(body))]
        if row['format'] == 'epub':
            parts = epub_parts(path)['chapters']
            titles = []
            with zipfile.ZipFile(path) as archive:
                for i, part in enumerate(parts):
                    parser = SafeChapter(row['id'], part)
                    with archive.open(part) as stream:
                        parser.feed(stream.read(65536).decode('utf-8-sig', errors='replace'))
                    titles.append({'index': i, 'title': parser.title.strip() or f'第 {i + 1} 章'})
            return titles
        with self.store.transaction() as db:
            pages = db.execute('SELECT pages FROM documents WHERE id=?', (row['document_id'],)).fetchone()[0]
        return [{'index': i, 'title': f'第 {i + 1} 页'} for i in range(pages)]

    def item(self, row, chapter_count=None):
        data = json.loads(row['data'])
        state = data.get('state', {'chapter': 0, 'offset': 0, 'page': 1, 'zoom': 1.0, 'scroll': 0.0, 'updated_at': ''})
        count = chapter_count if chapter_count is not None else data.get('chapter_count', 0)
        progress = data.get('progress', 0.0)
        cover = data.get('cover') or {}
        cover_digest = cover.get('sha256')
        return {key: row[key] for key in ('id', 'title', 'author', 'format', 'category_id', 'status', 'sha256', 'created_at', 'updated_at')} | {
            'removed': bool(data.get('removed_at')), 'removed_at': data.get('removed_at'),
            'document_id': row['document_id'], 'encoding': row['encoding'], 'chapter_count': count,
            'state': state, 'progress': progress, 'duration_seconds': data.get('duration_seconds', 0),
            'cover_url': '/api/books/' + quote(row['id'], safe='') + '/cover?v=' + cover_digest if cover_digest else None,
            'cover_sha256': cover_digest, 'group_ids': data.get('group_ids', []),
            'last_opened_at': data.get('last_opened_at', ''),
            'assistant_mode': 'fiction',
            'assistant_preferences': data.get('assistant_preferences', '')}

    def listing(self, *, removed=False):
        with self.store.transaction() as db:
            predicate = 'IS NOT NULL' if removed else 'IS NULL'
            order = ("json_extract(b.data,'$.removed_at') DESC,b.created_at DESC" if removed else
                     "MAX(COALESCE(json_extract(b.data,'$.last_opened_at'),''),"
                     "COALESCE(json_extract(b.data,'$.state.updated_at'),'')) DESC,b.created_at DESC")
            rows = list(db.execute("SELECT b.*,d.path FROM books b JOIN documents d ON d.id=b.document_id "
                                   f"WHERE json_extract(b.data,'$.removed_at') {predicate} ORDER BY {order}"))
            return {'items': [self.item(row) for row in rows]}

    def visibility(self, request, removed):
        with self.store.transaction(request.generation) as db:
            rows = [self.row(db, key, include_removed=True) for key in dict.fromkeys(request.book_ids)]
            stamp, items = now(), []
            for row in rows:
                data = json.loads(row['data'])
                if bool(data.get('removed_at')) != removed:
                    if removed:
                        data['removed_at'] = stamp
                        # 仅停止仍在生成的任务；正文、来源和已完成历史均保留。
                        db.execute("UPDATE book_workbench_questions SET data=json_set(data,'$.status','cancelled',"
                                   "'$.error','书籍已移入回收站，已有内容保留。','$.termination_reason','cancelled','$.updated_at',?) "
                                   "WHERE book_id=? AND json_extract(data,'$.status') IN ('preparing','running')",
                                   (stamp, row['id']))
                    else:
                        data.pop('removed_at', None)
                    db.execute('UPDATE books SET data=? WHERE id=?', (dumps(data), row['id']))
                items.append(self.item(self.row(db, row['id'], include_removed=True)))
            return {'items': items}

    def groups(self, db=None):
        if db is None:
            with self.store.transaction() as connection:
                return self.groups(connection)
        groups = self.store.meta(db, 'book_groups') or []
        counts = {item['id']: 0 for item in groups}
        for row in db.execute("SELECT data FROM books WHERE json_extract(data,'$.removed_at') IS NULL"):
            for group_id in set(json.loads(row[0]).get('group_ids', [])):
                if group_id in counts:
                    counts[group_id] += 1
        return {'items': [dict(item, count=counts[item['id']]) for item in groups]}

    def group_write(self, group_id, request):
        name = request.name.strip()
        if not name:
            raise ValueError('请输入分组名称')
        with self.store.transaction(request.generation) as db:
            groups = self.store.meta(db, 'book_groups') or []
            existing = next((item for item in groups if item['id'] == group_id), None)
            if group_id is not None and existing is None:
                raise ValueError('书籍分组不存在')
            if any(item['id'] != group_id and item['name'].casefold() == name.casefold() for item in groups):
                raise ValueError('已存在同名书籍分组')
            stamp = now()
            if existing is None:
                group_id = uid()
                groups.append({'id': group_id, 'name': name, 'created_at': stamp, 'updated_at': stamp})
            else:
                existing.update(name=name, updated_at=stamp)
            self.store.set_meta(db, 'book_groups', groups)
            return next(item for item in self.groups(db)['items'] if item['id'] == group_id)

    def group_delete(self, group_id, generation):
        """删除逻辑分组仅解除书籍关联，不删除书籍和受管文件。"""
        with self.store.transaction(generation) as db:
            groups = self.store.meta(db, 'book_groups') or []
            if not any(item['id'] == group_id for item in groups):
                raise ValueError('书籍分组不存在')
            for row in db.execute('SELECT id,data FROM books').fetchall():
                data = json.loads(row['data'])
                members = data.get('group_ids', [])
                if group_id in members:
                    data['group_ids'] = [key for key in members if key != group_id]
                    db.execute('UPDATE books SET data=?,updated_at=? WHERE id=?', (dumps(data), now(), row['id']))
            self.store.set_meta(db, 'book_groups', [item for item in groups if item['id'] != group_id])

    def group_members(self, group_id, request):
        with self.store.transaction(request.generation) as db:
            result = self._group_members(db, [group_id], request.book_ids, request.action)
            group = next(item for item in result['groups'] if item['id'] == group_id)
            return {'group': group, 'items': result['items']}

    def groups_members(self, request):
        with self.store.transaction(request.generation) as db:
            return self._group_members(db, request.group_ids, request.book_ids, request.action)

    def _group_members(self, db, group_ids, book_ids, action):
        selected = list(dict.fromkeys(group_ids))
        check_groups(self.store, db, selected)
        # 先核对全部组与书籍，再执行修改，任一项失联时整批保持原状。
        rows = [self.row(db, key) for key in dict.fromkeys(book_ids)]
        result = []
        for row in rows:
            data = json.loads(row['data'])
            old = data.get('group_ids', [])
            members = group_membership(old, selected, action)
            if members != old:
                data['group_ids'] = members
                db.execute('UPDATE books SET data=?,updated_at=? WHERE id=?', (dumps(data), now(), row['id']))
            result.append(self.item(self.row(db, row['id'])))
        return {'groups': self.groups(db)['items'], 'items': result}

    def opened(self, book_id, generation):
        """显式打开才记录最近打开时间；不写阅读进度、时长和练习记录。"""
        with self.store.transaction(generation) as db:
            row = self.row(db, book_id)
            data = json.loads(row['data'])
            data['last_opened_at'] = now()
            db.execute('UPDATE books SET data=? WHERE id=?', (dumps(data), book_id))
            return self.item(self.row(db, book_id))

    def summary(self, request):
        """按本机自然日归集会话，使用完整记录而非阅读器最近 100 条。"""
        items = []
        with self.store.transaction(request.generation) as db:
            for key in dict.fromkeys(request.book_ids):
                row = self.row(db, key)
                value = json.loads(row['data'])
                name = db.execute('SELECT name FROM documents WHERE id=?', (row['document_id'],)).fetchone()[0]
                marks = dict(db.execute('SELECT kind,COUNT(*) FROM book_marks WHERE book_id=? GROUP BY kind', (key,)))
                times = db.execute(
                    "SELECT COUNT(*),COALESCE(SUM(CASE WHEN day=date('now','localtime') THEN duration_seconds END),0),"
                    " COALESCE(SUM(CASE WHEN day BETWEEN date('now','localtime','-6 days') AND date('now','localtime')"
                    " THEN duration_seconds END),0) FROM (SELECT date(started_at,'localtime') AS day,duration_seconds"
                    " FROM book_sessions WHERE book_id=? AND duration_seconds>0)", (key,)).fetchone()
                size, error = None, ''
                try:
                    _, file = self.materials.managed_document(db, row['document_id'])
                    size = file.stat().st_size
                except (OSError, ValueError):
                    error = '原件缺失或无法读取'
                items.append({'id': key, 'filename': name, 'size_bytes': size,
                              'chapter_count': value.get('chapter_count', 0),
                              'bookmark_count': marks.get('bookmark', 0), 'annotation_count': marks.get('annotation', 0),
                              'duration_seconds': value.get('duration_seconds', 0), 'session_count': times[0],
                              'today_seconds': times[1], 'week_seconds': times[2], 'error': error})
        return {'items': items}

    def metadata_preview(self, request):
        """只读取书籍自有的来源信息，按书返回建议和读取失败原因。"""
        items = []
        for key in dict.fromkeys(request.book_ids):
            with self.store.transaction(request.generation) as db:
                row = self.row(db, key)
                item = {'id': key, 'title': row['title'], 'author': row['author'],
                        'source': '', 'cover_url': None, 'error': ''}
                try:
                    document, file = self.materials.managed_document(db, row['document_id'])
                except ValueError as error:
                    item['error'] = str(error)
                    items.append(item)
                    continue
            try:
                if row['format'] == 'txt':
                    title, author = txt_metadata(file, row['encoding'])
                elif row['format'] == 'epub':
                    parts = epub_parts(file)
                    title, author = parts['title'], parts['author']
                    if parts['cover']:
                        try:
                            self._epub_cover(file, parts['cover'])
                            item['cover_url'] = '/api/books/' + quote(key, safe='') + '/embedded-cover'
                        except ValueError as error:
                            item['cover_error'] = str(error)
                else:
                    from .imports import PDF_LOCK, pdfium
                    with PDF_LOCK, pdfium.PdfDocument(file) as pdf:
                        title, author = pdf.get_metadata_value('Title'), pdf.get_metadata_value('Author')
                item.update(suggest(row, document['name'], title, author))
            except (OSError, ValueError, RuntimeError, LookupError) as error:
                item['error'] = '读取书籍信息失败：' + str(error)
            items.append(item)
        return {'items': items}

    def metadata_apply(self, request):
        """先核对完整选择再提交。编辑期间其他字段的新状态从数据库现读。"""
        with self.store.transaction(request.generation) as db:
            rows = {}
            for item in request.items:
                if item.id in rows or not item.title.strip():
                    raise ValueError('选择了重复书籍或书名为空')
                row = self.row(db, item.id)
                if (row['title'], row['author']) != (item.expected_title, item.expected_author):
                    raise ValueError('书名或作者在预览后已变化，请重新识别')
                if item.apply_cover:
                    cover = json.loads(row['data']).get('cover') or {}
                    if row['format'] != 'epub' or cover.get('sha256') != item.expected_cover_sha256:
                        raise ValueError('封面在预览后已变化或书籍格式不支持，请重新识别')
                rows[item.id] = row
            changed, stamp = 0, now()
            for item in request.items:
                row = rows[item.id]
                data = json.loads(row['data'])
                if item.apply_cover:
                    _, file = self.materials.managed_document(db, row['document_id'])
                    data['cover'] = self._store_cover(*self._epub_cover(file, epub_parts(file)['cover']))
                title, author = item.title.strip(), item.author.strip()
                if (row['title'], row['author']) != (title, author) or data != json.loads(row['data']):
                    db.execute('UPDATE books SET title=?,author=?,data=?,updated_at=? WHERE id=?',
                               (title, author, dumps(data), stamp, item.id))
                    changed += 1
            return {'items': [self.item(self.row(db, key)) for key in rows], 'changed': changed}

    def detail(self, book_id):
        with self.store.transaction() as db:
            row = dict(self.row(db, book_id))
            marks = [dict(json.loads(item['data']), id=item['id'], created_at=item['created_at'])
                     | {'kind': item['kind']} for item in db.execute('SELECT * FROM book_marks WHERE book_id=? ORDER BY created_at', (book_id,))]
        file = self.file(book_id)
        chapters = self.chapters(row, file)
        return self.item(row, len(chapters)) | {'chapters': chapters,
            'bookmarks': [m for m in marks if m['kind'] == 'bookmark'],
            'annotations': [m for m in marks if m['kind'] == 'annotation'],
            'sessions': self.sessions(book_id)['items']}

    def sessions(self, book_id):
        with self.store.transaction() as db:
            self.row(db, book_id)
            rows = db.execute('SELECT id,started_at,updated_at,duration_seconds FROM book_sessions '
                              'WHERE book_id=? ORDER BY updated_at DESC LIMIT 100', (book_id,))
            return {'items': [dict(row) for row in rows]}

    def chapter(self, book_id, index):
        with self.store.transaction() as db:
            row = dict(self.row(db, book_id))
        path = self.file(book_id)
        if row['format'] == 'txt':
            body, _ = text_contents(path, row['encoding'])
            chapters = text_chapters(body)
            if index < 0 or index >= len(chapters):
                raise ValueError('章节不存在')
            title, text = chapters[index]
            markup = text_markup(text)
            return {'index': index, 'title': title, 'html': markup, 'text': text}
        if row['format'] == 'epub':
            parts = epub_parts(path)['chapters']
            if index < 0 or index >= len(parts):
                raise ValueError('章节不存在')
            parsed = epub_chapter(path, book_id, parts[index], parts)
            styles = epub_original_styles(path, parts[index])
            original = ''.join(parsed.original)
            return {'index': index, 'title': parsed.title.strip() or f'第 {index + 1} 章',
                    'html': ''.join(parsed.parts), 'original_html': original, 'original_css': styles,
                    'text': ''.join(parsed.plain)}
        raise ValueError('PDF 请使用页面阅读器')

    def search(self, book_id, query, context=None):
        needle = query.strip()
        if not needle:
            raise ValueError('请输入搜索文字')
        with self.store.transaction() as db:
            row = dict(self.row(db, book_id))
        if row['format'] == 'pdf':
            raise ValueError('PDF 请使用页面阅读器搜索；扫描件需要先识别文字')
        if context:
            context.check()
        path = self.file(book_id)
        if row['format'] == 'txt':
            body, _ = text_contents(path, row['encoding'])
            sections = text_chapters(body)
            total = len(sections)
            chapters = ((index, text) for index, (_, text) in enumerate(sections))
        else:
            sections = epub_parts(path)['chapters']
            total = len(sections)
            def epub_sections():
                for index, part in enumerate(sections):
                    if context:
                        context.check()
                    yield index, ''.join(epub_chapter(path, book_id, part).plain)
            chapters = epub_sections()
        items = []
        last_update = 0.0
        if context:
            context.update(total=total)
        for index, text in chapters:
            if context:
                context.check()
            start = 0
            while len(items) < 100:
                found = re.search(re.escape(needle), text[start:], re.IGNORECASE)
                if found is None:
                    break
                position = start + found.start()
                # 浏览器 DOM 的字符偏移按 UTF-16 代码单元计数。
                offset = len(text[:position].encode('utf-16-le')) // 2
                items.append({'chapter': index, 'offset': offset,
                              'quote': text[max(0, position - 32):position + len(needle) + 32]})
                start = position + max(1, len(needle))
            if context and (time.monotonic() - last_update >= .25 or index + 1 == total or len(items) >= 100):
                context.update(items=items, completed=index + 1, total=total)
                last_update = time.monotonic()
            if len(items) >= 100:
                break
        return {'items': items}

    def start_search(self, book_id, generation, query):
        if not self.jobs:
            raise ValueError('搜索服务不可用')
        if not query.strip():
            raise ValueError('请输入搜索文字')
        # 按 Jobs -> Store 的既有锁顺序保留代次核验至任务建立，避免恢复在两者之间切库。
        with self.jobs.lock, self.store.lock:
            with self.store.transaction(generation) as db:
                row = self.row(db, book_id)
                if row['format'] == 'pdf':
                    raise ValueError('PDF 请使用页面阅读器搜索；扫描件需要先识别文字')
            return self.jobs.create('book_search', {'book_id': book_id, 'query': query.strip(), 'items': [],
                                                    'completed': 0, 'total': 0}, self.search_job)

    def search_job(self, context, payload):
        self.search(payload['book_id'], payload['query'], context)

    def search_status(self, book_id, job_id):
        with self.store.transaction() as db:
            self.row(db, book_id)
            row = db.execute("SELECT status,data FROM jobs WHERE id=? AND kind='book_search'", (job_id,)).fetchone()
            if not row:
                raise ValueError('搜索任务不存在')
            data = json.loads(row['data'])
            if data.get('book_id') != book_id:
                raise ValueError('搜索任务不属于当前书籍')
            return {'id': job_id, 'status': row['status'], 'items': data.get('items', []),
                    'completed': data.get('completed', 0), 'total': data.get('total', 0),
                    'error': data.get('message', '') if row['status'] == 'failed' else ''}

    def search_cancel(self, book_id, job_id, generation):
        with self.store.transaction(generation) as db:
            row = db.execute("SELECT data FROM jobs WHERE id=? AND kind='book_search'", (job_id,)).fetchone()
            if not row or json.loads(row['data']).get('book_id') != book_id:
                raise ValueError('搜索任务不存在')
        self.jobs.cancel(job_id)

    def resource(self, book_id, name):
        path = self.file(book_id)
        if path.suffix.lower() != '.epub':
            raise ValueError('当前书籍没有 EPUB 图片')
        name = unquote(name)
        if not name or name.startswith('/') or '\\' in name or '..' in PurePosixPath(name).parts:
            raise ValueError('书籍资源路径无效')
        extension = PurePosixPath(name).suffix.lower()
        if extension not in ('.png', '.jpg', '.jpeg', '.gif', '.webp'):
            raise ValueError('不支持的书籍图片格式')
        try:
            with zipfile.ZipFile(path) as book:
                info = book.getinfo(name)
                if info.file_size > MAX_ENTRY:
                    raise ValueError('书籍图片过大')
                return book.read(info), mimetypes.guess_type(name)[0] or 'application/octet-stream'
        except (KeyError, zipfile.BadZipFile) as error:
            raise ValueError('书籍图片不存在') from error

    def inspect_file(self, path, encoding_hint=""):
        file = Path(path).expanduser().resolve()
        if not file.is_file() or file.suffix.lower() not in FORMATS:
            raise ValueError('文件不存在或格式不受支持')
        if file.stat().st_size == 0 or file.stat().st_size > MAX_FILE:
            raise ValueError('书籍为空或超过 120 MB')
        kind = file.suffix.lower()[1:]
        title, author, encoding, preview, count = file.stem, '', '', '', 0
        if kind == 'txt':
            body, encoding = text_contents(file, encoding_hint)
            preview = body[:600]
            count = len(text_chapters(body))
        elif kind == 'epub':
            details = epub_parts(file)
            title, author = details['title'] or title, details['author']
            count = len(details['chapters'])
            preview = ''.join(epub_chapter(file, '', details['chapters'][0]).plain)[:600]
        else:
            from .imports import PDF_LOCK, pdfium
            try:
                with PDF_LOCK, pdfium.PdfDocument(file) as pdf:
                    count = len(pdf)
            except Exception as error:
                raise ValueError('PDF 已损坏或无法打开') from error
            if count < 1:
                raise ValueError('PDF 没有可阅读页面')
        return {'path': str(file), 'title': title, 'author': author, 'format': kind, 'sha256': digest_file(file),
                'encoding': encoding, 'preview': preview, 'chapter_count': count}

    @staticmethod
    def _scan_files(paths, max_depth, context):
        files = {}

        def include(path, reason=''):
            # 重叠目录和直接拖入的同一路径只保留一次；保留不同路径的内容重复项供预览。
            files.setdefault(Path(os.path.abspath(path)), reason)
            if len(files) > 2000:
                raise ValueError('本次扫描超过 2000 个文件，请选择更小的目录')

        def inaccessible(error):
            include(Path(error.filename), '无法访问文件夹，请检查读取权限')

        for source in paths:
            if context:
                context.check()
            path = Path(source).expanduser()
            if path.is_symlink() or path.is_junction():
                include(path, '已跳过符号链接或目录联接')
                continue
            if not path.is_dir():
                include(path)
                continue
            for current, dirs, names in os.walk(path, followlinks=False, onerror=inaccessible):
                if context:
                    context.check()
                root = Path(current)
                if max_depth and len(root.relative_to(path).parts) + 1 >= max_depth:
                    dirs.clear()
                else:
                    dirs[:] = sorted(d for d in dirs if not (root / d).is_symlink() and not (root / d).is_junction())
                for name in sorted(names):
                    file = root / name
                    if file.suffix.lower() in FORMATS and not file.is_symlink():
                        include(file)
        return files

    def scan(self, paths, max_depth=1, context=None):
        files = self._scan_files(paths, max_depth, context)
        if context:
            context.update(total=len(files))
        with self.store.transaction() as db:
            existing = {row[0]: (row[1], bool(row[2])) for row in db.execute(
                "SELECT sha256,id,json_extract(data,'$.removed_at') FROM books")}
        items, seen = [], {}
        last_report = time.monotonic()
        for file, reason in files.items():
            if context:
                context.check()
            result = {'path': str(file), 'title': file.stem, 'author': '', 'format': file.suffix.lower().lstrip('.'),
                      'sha256': '', 'encoding': '', 'preview': '', 'chapter_count': 0,
                      'status': 'error', 'duplicate_id': None, 'in_trash': False, 'error': reason}
            if not reason:
                try:
                    result.update(self.inspect_file(file))
                    result['status'] = 'ready'
                    if result['format'] == 'txt' and ('\ufffd' in result['preview'] or '\x00' in result['preview']):
                        result.update(status='encoding', error='文本可能存在乱码，请先确认编码和预览')
                except TextEncodingError as error:
                    try:
                        result.update(status='encoding', sha256=digest_file(file), error=str(error))
                    except OSError as read_error:
                        result['error'] = str(read_error)
                except (OSError, ValueError, zipfile.BadZipFile, RuntimeError) as error:
                    result['error'] = str(error)
            digest = result['sha256']
            if digest in existing:
                book_id, in_trash = existing[digest]
                result.update(status='duplicate', duplicate_id=book_id, in_trash=in_trash,
                              error='这本书已在回收站，请前往回收站恢复' if in_trash else '')
            elif digest:
                if digest in seen:
                    result.update(status='batch_duplicate', duplicate_path=seen[digest], error='本批次已包含相同内容')
                else:
                    seen[digest] = result['path']
            items.append(result)
            # 每次持久化都会序列化已有预览；按时间合并进度，避免每本重写一次整批结果。
            if context and (len(items) == len(files) or time.monotonic() - last_report >= .25):
                context.update(items=items, completed=len(items), total=len(files))
                last_report = time.monotonic()
        return {'items': items}

    def start_scan(self, generation, paths, max_depth=1):
        if not self.jobs:
            raise ValueError('扫描服务不可用')
        with self.store.transaction(generation):
            pass
        return self.jobs.create('book_scan', {'paths': paths, 'max_depth': max_depth, 'items': [], 'completed': 0, 'total': 0},
                                self.scan_job)

    def scan_job(self, context, payload):
        self.scan(payload['paths'], payload.get('max_depth', 1), context)

    def scan_status(self, job_id):
        with self.store.transaction() as db:
            row = db.execute("SELECT status,data FROM jobs WHERE id=? AND kind='book_scan'", (job_id,)).fetchone()
            if not row:
                raise ValueError('扫描任务不存在')
            data = json.loads(row['data'])
            return {'id': job_id, 'status': row['status'], 'items': data.get('items', []),
                    'completed': data.get('completed', 0), 'total': data.get('total', 0),
                    'error': data.get('message', '') if row['status'] == 'failed' else ''}

    def scan_cancel(self, job_id, generation):
        with self.store.transaction(generation) as db:
            if not db.execute("SELECT 1 FROM jobs WHERE id=? AND kind='book_scan'", (job_id,)).fetchone():
                raise ValueError('扫描任务不存在')
        self.jobs.cancel(job_id)

    def import_items(self, request):
        output = []
        group_ids = list(dict.fromkeys(request.group_ids))
        for entry in request.items:
            path = entry.path
            try:
                if Path(path).is_symlink() or Path(path).is_junction():
                    raise ValueError('已跳过符号链接或目录联接')
                details = self.inspect_file(path, entry.encoding)
                if details['sha256'] != entry.sha256:
                    raise ValueError('文件在预览后发生变化，请重新扫描')
                with self.store.transaction(request.generation) as db:
                    self.materials.require_category(db, entry.category_id, 'books')
                    duplicate = db.execute('SELECT b.*,d.path FROM books b JOIN documents d ON d.id=b.document_id WHERE b.sha256=?', (details['sha256'],)).fetchone()
                    if duplicate:
                        book = self.item(duplicate)
                        output.append({'path': path, 'status': 'duplicate', 'book': book, 'in_trash': book['removed'],
                                       'error': '这本书已在回收站，请前往回收站恢复' if book['removed'] else ''})
                        continue
                    if group_ids:
                        check_groups(self.store, db, group_ids)
                    existing = db.execute('SELECT id,path FROM documents WHERE sha256=?', (details['sha256'],)).fetchall()
                    document_id = next((item['id'] for item in existing
                                        if Path(item['path']).suffix.lower() == '.' + details['format']
                                        and (self.store.directory / item['path']).is_file()), None)
                    if document_id is None:
                        document_id, _ = self.materials.copy_document(db, Path(details['path']))
                        copied = db.execute('SELECT sha256 FROM documents WHERE id=?', (document_id,)).fetchone()[0]
                        if copied != details['sha256']:
                            raise ValueError('文件在导入时发生变化，请重新扫描')
                    key, stamp = uid(), now()
                    data = {'chapter_count': details['chapter_count'], 'progress': 0, 'duration_seconds': 0}
                    if group_ids:
                        data['group_ids'] = group_ids
                    db.execute('INSERT INTO books VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                               (key, document_id, details['title'], details['author'], entry.category_id, details['format'],
                                details['sha256'], 'want', details['encoding'], dumps(data), stamp, stamp))
                    book = self.item(self.row(db, key))
                output.append({'path': path, 'status': 'imported', 'book': book, 'in_trash': False, 'error': ''})
            except (OSError, ValueError) as error:
                output.append({'path': path, 'status': 'error', 'book': None, 'in_trash': False, 'error': str(error)})
        return {'items': output}

    def preview(self, request):
        file = Path(request.path).expanduser().resolve()
        if not file.is_file() or file.suffix.lower() != '.txt' or file.stat().st_size > MAX_FILE:
            raise ValueError('请选择有效的 TXT 文件')
        if digest_file(file) != request.sha256:
            raise ValueError('文件在预览后发生变化，请重新扫描')
        body, encoding = text_contents(file, request.encoding)
        return {'encoding': encoding, 'preview': body[:600]}

    def update(self, book_id, request):
        with self.store.transaction(request.generation) as db:
            row = self.row(db, book_id)
            self.materials.require_category(db, request.category_id, 'books')
            if not request.title.strip():
                raise ValueError('请输入书籍名称')
            data = json.loads(row['data'])
            if request.group_ids is not None:
                check_groups(self.store, db, request.group_ids)
                data['group_ids'] = list(dict.fromkeys(request.group_ids))
            if request.assistant_mode is not None:
                data['assistant_mode'] = 'fiction'
            if request.assistant_preferences is not None:
                data['assistant_preferences'] = request.assistant_preferences.strip()
            db.execute('UPDATE books SET title=?,author=?,category_id=?,status=?,data=?,updated_at=? WHERE id=?',
                       (request.title.strip(), request.author.strip(), request.category_id, request.status,
                        dumps(data), now(), book_id))
            return self.item(self.row(db, book_id))

    def cover_import(self, book_id, generation, source):
        """验证本地图片后保存受管副本，成功写入前保留原封面。"""
        file = Path(source).expanduser().resolve()
        extension = file.suffix.lower()
        if not file.is_file() or extension not in COVER_FORMATS:
            raise ValueError('请选择 PNG、JPEG 或 WebP 封面图片')
        before = file.stat()
        if not 0 < before.st_size <= MAX_COVER:
            raise ValueError('封面图片不能超过 12 MB')
        with file.open('rb') as handle:
            content = handle.read(MAX_COVER + 1)
        after = file.stat()
        if (len(content) != before.st_size or after.st_size != before.st_size
                or after.st_mtime_ns != before.st_mtime_ns):
            raise ValueError('封面文件在读取时发生变化，请重新选择')
        dimensions = self._validate_cover(content, extension)
        with self.store.transaction(generation) as db:
            row = self.row(db, book_id)
            data = json.loads(row['data'])
            data['cover'] = self._store_cover(content, extension, dimensions)
            db.execute('UPDATE books SET data=?,updated_at=? WHERE id=?', (dumps(data), now(), book_id))
            return self.item(self.row(db, book_id))

    @staticmethod
    def _validate_cover(content, extension):
        if not 0 < len(content) <= MAX_COVER or extension not in COVER_FORMATS:
            raise ValueError('封面文件过大或格式无效')
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('error', Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(content)) as image:
                    width, height = image.size
                    if image.format != COVER_FORMATS[extension][0]:
                        raise ValueError('封面格式与文件内容不一致')
                    if width > 8192 or height > 8192 or width * height > 20_000_000:
                        raise ValueError('封面尺寸不能超过 8192 像素，且总像素不能超过 2000 万')
                    if getattr(image, 'n_frames', 1) != 1:
                        raise ValueError('封面只支持静态图片')
                    image.verify()
                # 读取完整像素，拒绝仅有合法文件头的截断或损坏图片。
                with Image.open(io.BytesIO(content)) as image:
                    image.load()
        except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError,
                Image.DecompressionBombWarning) as error:
            raise ValueError('封面图片已损坏或无法读取，请更换图片') from error
        return width, height

    def _store_cover(self, content, extension, dimensions):
        width, height = dimensions
        digest = hashlib.sha256(content).hexdigest()
        folder = self.store.directory / 'assets' / 'covers'
        folder.mkdir(exist_ok=True)
        if folder.is_symlink() or not folder.resolve().is_relative_to(self.store.directory.resolve() / 'assets'):
            raise ValueError('封面托管目录无效，请检查数据目录')
        target = folder / (digest + extension)
        if target.exists():
            if not target.is_file() or target.is_symlink() or digest_file(target) != digest:
                raise ValueError('已有托管封面内容异常，请从备份恢复')
        else:
            with target.open('xb') as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            if digest_file(target) != digest:
                raise ValueError('封面副本校验失败，已保留原封面')
        return {'path': target.relative_to(self.store.directory).as_posix(), 'sha256': digest,
                'format': COVER_FORMATS[extension][0], 'width': width, 'height': height}

    def _epub_cover(self, file, cover):
        if not cover:
            raise ValueError('这本书没有可用的内嵌封面')
        name, media_type = cover
        extension = Path(name).suffix.lower()
        if extension not in COVER_FORMATS or media_type != COVER_FORMATS[extension][1]:
            raise ValueError('内嵌封面仅支持 PNG、JPEG 和 WebP')
        try:
            with zipfile.ZipFile(file) as archive:
                info = archive.getinfo(name)
                if info.file_size > MAX_COVER:
                    raise ValueError('内嵌封面超过 12 MB')
                content = archive.read(info)
        except (OSError, KeyError, zipfile.BadZipFile, RuntimeError) as error:
            raise ValueError('内嵌封面读取失败') from error
        return content, extension, self._validate_cover(content, extension)

    def embedded_cover(self, book_id):
        file = self.file(book_id)
        if file.suffix.lower() != '.epub':
            raise ValueError('此书没有内嵌封面')
        content, extension, _ = self._epub_cover(file, epub_parts(file)['cover'])
        return content, COVER_FORMATS[extension][1]

    def cover_file(self, book_id):
        with self.store.transaction() as db:
            cover = json.loads(self.row(db, book_id, include_removed=True)['data']).get('cover') or {}
            relative, digest = cover.get('path'), cover.get('sha256')
            if not isinstance(relative, str) or not isinstance(digest, str):
                raise ValueError('此书尚未设置封面')
            target = (self.store.directory / relative).resolve()
            if (not target.is_relative_to(self.store.directory.resolve() / 'assets' / 'covers')
                    or not target.is_file() or target.suffix.lower() not in COVER_FORMATS):
                raise ValueError('封面文件缺失或格式无效，请重新设置')
            if target.stat().st_size > MAX_COVER or digest_file(target) != digest:
                raise ValueError('封面文件已变化，请重新设置')
            return target, COVER_FORMATS[target.suffix.lower()][1]

    def cover_reset(self, book_id, generation):
        with self.store.transaction(generation) as db:
            row = self.row(db, book_id)
            data = json.loads(row['data'])
            data.pop('cover', None)
            db.execute('UPDATE books SET data=?,updated_at=? WHERE id=?', (dumps(data), now(), book_id))
            return self.item(self.row(db, book_id))

    def save_state(self, book_id, request):
        with self.store.transaction(request.generation) as db:
            row = self.row(db, book_id)
            request_hash = None
            if request.request_id:
                request_hash = hashlib.sha256(dumps(request.model_dump(exclude={'generation', 'request_id'})).encode('utf-8')).hexdigest()
                receipt = db.execute('SELECT payload_sha256,state FROM book_state_receipts WHERE book_id=? AND request_id=?',
                                     (book_id, request.request_id)).fetchone()
                if receipt:
                    if receipt['payload_sha256'] != request_hash:
                        raise ValueError('阅读记录请求编号已用于其他内容，请重新保存')
                    return json.loads(receipt['state'])
            data = json.loads(row['data'])
            count = data.get('chapter_count', 0)
            if count and (request.chapter >= count or (row['format'] == 'pdf' and request.page > count)):
                raise ValueError('阅读位置超出书籍范围')
            state = {'chapter': request.chapter, 'offset': request.offset, 'page': request.page, 'zoom': request.zoom,
                     'scroll': request.scroll, 'updated_at': now()}
            data['state'] = state
            data['duration_seconds'] = data.get('duration_seconds', 0) + request.duration_seconds
            if request.session_id:
                session = db.execute('SELECT book_id FROM book_sessions WHERE id=?', (request.session_id,)).fetchone()
                if session and session[0] != book_id:
                    raise ValueError('阅读记录不属于当前书籍')
                db.execute('INSERT INTO book_sessions(id,book_id,started_at,updated_at,duration_seconds) VALUES(?,?,?,?,?) '
                           'ON CONFLICT(id) DO UPDATE SET updated_at=excluded.updated_at,'
                           'duration_seconds=book_sessions.duration_seconds+excluded.duration_seconds',
                           (request.session_id, book_id, state['updated_at'], state['updated_at'], request.duration_seconds))
            if row['format'] == 'pdf':
                position = request.page
            else:
                # 无文字锚点的章节使用归一化滚动位置。旧记录默认为章首。
                within = min(1.0, request.offset / request.chapter_length if request.chapter_length else request.scroll)
                position = request.chapter + within
            data['progress'] = round(min(1, max(0, position / max(1, count))) * 100, 1)
            status = 'reading' if row['status'] == 'want' else row['status']
            db.execute('UPDATE books SET data=?,status=?,updated_at=? WHERE id=?', (dumps(data), status, state['updated_at'], book_id))
            if request.request_id:
                db.execute('INSERT INTO book_state_receipts(book_id,request_id,payload_sha256,state,created_at) VALUES(?,?,?,?,?)',
                           (book_id, request.request_id, request_hash, dumps(state), state['updated_at']))
            return state

    def add_mark(self, book_id, request, kind):
        with self.store.transaction(request.generation) as db:
            row = self.row(db, book_id)
            count = json.loads(row['data']).get('chapter_count', 0)
            if count and request.chapter >= count:
                raise ValueError('标记位置超出书籍范围')
            data = {'chapter': request.chapter, 'offset': request.offset}
            if kind == 'bookmark':
                data['title'] = request.title.strip() or '书签'
            else:
                if not request.quote.strip():
                    raise ValueError('请先选中需要摘录的正文')
                data.update(quote=request.quote, body=request.body)
            key, stamp = uid(), now()
            if kind == 'annotation' and request.request_id:
                key = request.request_id
                saved = db.execute('SELECT * FROM book_marks WHERE id=?', (key,)).fetchone()
                if saved:
                    if saved['book_id'] != book_id or saved['kind'] != kind or json.loads(saved['data']) != data:
                        raise ValueError('该摘录已保存且内容已变更，请重新打开后核对。')
                    return data | {'id': key, 'kind': kind, 'created_at': saved['created_at']}
            db.execute('INSERT INTO book_marks VALUES(?,?,?,?,?)', (key, book_id, kind, dumps(data), stamp))
            return data | {'id': key, 'kind': kind, 'created_at': stamp}

    def edit_annotation(self, book_id, mark_id, request):
        with self.store.transaction(request.generation) as db:
            self.row(db, book_id)
            mark = db.execute("SELECT data,created_at FROM book_marks WHERE book_id=? AND id=? AND kind='annotation'",
                              (book_id, mark_id)).fetchone()
            if not mark:
                raise ValueError('摘录不存在，请重新打开书籍。')
            data = json.loads(mark['data']) | {'body': request.body}
            db.execute('UPDATE book_marks SET data=? WHERE id=?', (dumps(data), mark_id))
            return data | {'id': mark_id, 'kind': 'annotation', 'created_at': mark['created_at']}

    def delete_mark(self, book_id, mark_id, generation, kind):
        with self.store.transaction(generation) as db:
            self.row(db, book_id)
            if not db.execute('SELECT 1 FROM book_marks WHERE id=? AND book_id=? AND kind=?', (mark_id, book_id, kind)).fetchone():
                raise ValueError('标记不存在')
            db.execute('DELETE FROM book_marks WHERE id=?', (mark_id,))

    def fonts(self):
        with self.store.transaction() as db:
            return {'items': [{'id': row['id'], 'name': row['name'], 'format': row['format'],
                               'url': '/api/books/fonts/' + row['id'] + '/file'}
                              for row in db.execute('SELECT * FROM book_fonts ORDER BY created_at')]}

    def font_import(self, generation, source):
        file = Path(source).expanduser().resolve()
        ext = file.suffix.lower()
        if not file.is_file() or ext not in FONT_HEADERS:
            raise ValueError('请选择不超过 40 MB 的 TTF、OTF、WOFF 或 WOFF2 字体')
        before = file.stat()
        if before.st_size <= 0 or before.st_size > 40 * 1024 * 1024:
            raise ValueError('请选择不超过 40 MB 的 TTF、OTF、WOFF 或 WOFF2 字体')
        content = file.read_bytes()
        after = file.stat()
        if len(content) != before.st_size or after.st_size != before.st_size or after.st_mtime_ns != before.st_mtime_ns:
            raise ValueError('字体文件在读取时发生变化，请重新选择')
        if content[:4] != FONT_HEADERS[ext]:
            raise ValueError('字体格式与文件内容不一致')
        digest = hashlib.sha256(content).hexdigest()
        with self.store.transaction(generation) as db:
            old = db.execute('SELECT id FROM book_fonts WHERE sha256=?', (digest,)).fetchone()
            if old:
                key = old[0]
            else:
                key, stamp = uid(), now()
                folder = self.store.directory / 'assets' / 'fonts'
                folder.mkdir(exist_ok=True)
                target = folder / (key + ext)
                with target.open('xb') as dst:
                    dst.write(content)
                    dst.flush()
                    os.fsync(dst.fileno())
                with target.open('rb') as written:
                    header = written.read(4)
                if target.stat().st_size != len(content) or header != FONT_HEADERS[ext] or digest_file(target) != digest:
                    raise ValueError('托管字体校验失败，未应用字体，请重新导入')
                db.execute('INSERT INTO book_fonts VALUES(?,?,?,?,?,?)',
                           (key, file.stem[:200], ext[1:], target.relative_to(self.store.directory).as_posix(), digest, stamp))
        return next(item for item in self.fonts()['items'] if item['id'] == key)

    def font_file(self, font_id):
        with self.store.transaction() as db:
            row = db.execute('SELECT path FROM book_fonts WHERE id=?', (font_id,)).fetchone()
            if not row:
                raise ValueError('字体不存在')
            file = (self.store.directory / row[0]).resolve()
            if not file.is_relative_to((self.store.directory / 'assets' / 'fonts').resolve()) or not file.is_file():
                raise ValueError('字体文件不存在')
            return file

    def interface_font(self):
        with self.store.transaction() as db:
            font_id = self.store.meta(db, 'interface_font')
            row = db.execute('SELECT id,name,path FROM book_fonts WHERE id=?', (font_id,)).fetchone() if font_id else None
            if not row:
                return {'font_id': None, 'name': '', 'url': '', 'missing': bool(font_id)}
            path = (self.store.directory / row['path']).resolve()
            if not path.is_relative_to((self.store.directory / 'assets' / 'fonts').resolve()) or not path.is_file():
                return {'font_id': None, 'name': '', 'url': '', 'missing': True}
            return {'font_id': row['id'], 'name': row['name'], 'url': '/api/books/fonts/' + row['id'] + '/file', 'missing': False}

    def save_interface_font(self, request):
        if request.font_id:
            self.font_file(request.font_id)
        with self.store.transaction(request.generation) as db:
            if request.font_id and not db.execute('SELECT 1 FROM book_fonts WHERE id=?', (request.font_id,)).fetchone():
                raise ValueError('字体不存在')
            self.store.set_meta(db, 'interface_font', request.font_id)
        return self.interface_font()

    def settings(self, book_id=None):
        with self.store.transaction() as db:
            global_settings = self.store.meta(db, 'book_reading_settings') or {}
            if book_id and book_id.startswith('web-'):
                from .online_books import one
                book_settings = json.loads(one(db, 'SELECT settings FROM online_books WHERE id=?', (book_id,))[0])
            elif book_id:
                data = json.loads(self.row(db, book_id)['data'])
                book_settings = data.get('settings', {})
            else:
                book_settings = {}
            return {'global_settings': global_settings, 'book_settings': book_settings,
                    'settings': global_settings | book_settings}

    def save_settings(self, request):
        choices = {'chapterBoundary': ('stop', 'next'), 'scrollChapterBoundary': ('stop', 'next'),
                   'arrowStep': ('lines', 'half', 'page')}
        for key, allowed in choices.items():
            if key in request.settings and request.settings[key] not in allowed:
                raise ValueError('阅读操作设置无效，请重新选择')
        if 'arrowLines' in request.settings and (type(request.settings['arrowLines']) is not int
                or not 1 <= request.settings['arrowLines'] <= 20):
            raise ValueError('按键滚动行数应为 1 至 20 行')
        with self.store.transaction(request.generation) as db:
            if request.book_id and request.book_id.startswith('web-'):
                db.execute('UPDATE online_books SET settings=? WHERE id=?',(dumps(request.settings),request.book_id))
            elif request.book_id:
                row = self.row(db, request.book_id)
                data = json.loads(row['data'])
                data['settings'] = request.settings
                db.execute('UPDATE books SET data=? WHERE id=?', (dumps(data), request.book_id))
            else:
                self.store.set_meta(db, 'book_reading_settings', request.settings)
        return self.settings(request.book_id)
