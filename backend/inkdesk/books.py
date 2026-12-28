"""本地书籍原件、章节与阅读记录。

原书复制到既有 assets，个人标记与阅读状态单独保存；不会改写用户原件。
"""
import base64
import codecs
from datetime import datetime
from functools import lru_cache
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
import stat
import tempfile
import time
import warnings
from urllib.parse import quote, unquote, urlsplit
from xml.etree import ElementTree as ET
import zipfile
import zlib

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

from .store import dumps, now, uid
from .books_models import PdfAnchorEdit
from .books_shelf import BookShelf, check_groups, group_membership
from .books_metadata import suggest, txt_metadata

FORMATS = {'.txt', '.epub', '.pdf'}
FONT_HEADERS = {'.ttf': b'\x00\x01\x00\x00', '.otf': b'OTTO', '.woff': b'wOFF', '.woff2': b'wOF2'}
MAX_FILE = 120 * 1024 * 1024
MAX_ENTRY = 20 * 1024 * 1024
COVER_FORMATS = {'.png': ('PNG', 'image/png'), '.jpg': ('JPEG', 'image/jpeg'),
                 '.jpeg': ('JPEG', 'image/jpeg'), '.webp': ('WEBP', 'image/webp')}
MAX_COVER = 12 * 1024 * 1024
TEXT_PART = 200_000
HEADING = re.compile(r'^[ \t\u3000]*(第[零〇一二三四五六七八九十百千万两0-9]+[章节回卷部篇集][^\r\n]{0,80}|(?:序章|序言|楔子|尾声|后记|番外)[^\r\n]{0,60})[ \t\u3000]*\r?$', re.MULTILINE)


def digest_file(file):
    digest = hashlib.sha256()
    with file.open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def source_path(path):
    """长路径只用于本次文件访问。普通路径和扩展路径归一，显示仍使用原生可读路径。"""
    file = Path(path).expanduser()
    if os.name != 'nt':
        return file
    absolute = os.path.abspath(file)
    if absolute.startswith(('\\\\?\\', '\\\\.\\')) or len(absolute) < 240:
        return Path(absolute)
    if absolute.startswith('\\\\'):
        return Path('\\\\?\\UNC\\' + absolute[2:])
    return Path('\\\\?\\' + absolute)


def display_path(path):
    text = str(path)
    if os.name == 'nt' and text.startswith('\\\\?\\UNC\\'):
        return '\\\\' + text[8:]
    return text[4:] if os.name == 'nt' and re.match(r'^\\\\\?\\[a-zA-Z]:', text) else text


def import_problem(error):
    if isinstance(error, FileNotFoundError):
        return '找不到文件，请检查是否已移动或重命名。'
    if getattr(error, 'winerror', None) in (32, 33):
        return '文件正被其他程序占用，请关闭占用后重试。'
    if isinstance(error, PermissionError):
        return '无法访问文件，请检查读写权限或关闭占用它的程序。'
    if isinstance(error, OSError):
        if getattr(error, 'winerror', None) == 206:
            return '路径过长，请移到较短的目录后再试。'
        return '文件读写失败，请检查存储空间、权限和文件占用情况。'
    return str(error) if isinstance(error, ValueError) and not isinstance(error, UnicodeError) else '文件无法读取，请检查格式和完整性。'


class TextEncodingError(ValueError):
    """待选择编码的文本仍可携带摘要进入导入预览。"""


def encoding_choices(encoding):
    if encoding and encoding not in ('utf-8', 'utf-8-sig', 'gb18030'):
        raise ValueError('文本编码只支持 UTF-8 或 GB18030')
    return (encoding,) if encoding else ('utf-8-sig', 'gb18030')


def text_contents(file, encoding=''):
    raw = file.read_bytes()
    for choice in encoding_choices(encoding):
        try:
            return raw.decode(choice), choice
        except UnicodeDecodeError:
            pass
    raise TextEncodingError('无法识别文字编码，请选择 UTF-8 或 GB18030 后重试')


def text_ranges(body):
    """保留整本文字接口的旧边界，供兼容读取和分块结果核对。"""
    def segments():
        matches = HEADING.finditer(body)
        previous = next(matches, None)
        if previous is None:
            for i, start in enumerate(range(0, max(1, len(body)), TEXT_PART)):
                yield '正文' if not i else f'正文 {i + 1}', start, min(start + TEXT_PART, len(body))
            return
        if body[:previous.start()].strip():
            yield '正文', 0, previous.start()
        for current in matches:
            yield previous.group(1).strip(), previous.end(), current.start()
            previous = current
        yield previous.group(1).strip(), previous.end(), len(body)

    for title, a, b in segments():
        for i, start in enumerate(range(a, max(a + 1, b), TEXT_PART)):
            yield title if not i else f'{title}（续 {i + 1}）', start, min(start + TEXT_PART, b)


def text_chapters(body):
    return [(title, body[start:end]) for title, start, end in text_ranges(body)]


def file_version(path):
    stat = path.stat()
    return stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size


def text_length(text):
    return len(text.encode('utf-16-le')) // 2 if text.strip() else 0


def _text_windows(stream):
    """尽量按完整行切块。单行超长正文按块读取，续块开头不能当成新章。"""
    continued = False
    while block := stream.read(256 * 1024):
        if not block.endswith('\n'):
            extra = stream.readline(TEXT_PART)
            block += extra
            if len(extra) == TEXT_PART and not extra.endswith('\n'):
                # 章名本身一般很短，旧解析也允许超长的缩进、尾空白和章号。
                start = block.rfind('\n') + 1
                if start or not continued:
                    tail = block[start:]
                    if len(tail.lstrip(' \t\u3000')) < 2 or HEADING.fullmatch(tail) or HEADING.fullmatch(tail + '章'):
                        block += stream.readline()
        yield block, 1 if continued else 0
        continued = not block.endswith('\n')


def _scan_text(file, encoding, index):
    codec = 'utf-8' if encoding == 'utf-8-sig' else encoding
    parts = []
    preview = rest = ''
    title = None
    position = count = piece = 0
    preface = False

    def append(chunk, final):
        nonlocal rest, position, count, piece, preface
        if title is None and not preface and chunk.strip():
            preface = True
        text = rest + chunk
        n = (len(text) + (TEXT_PART - 1 if final else 0)) // TEXT_PART
        if final and not piece:
            n = max(1, n)  # 保留空章，确保旧书签的章序不变。
        if index:
            for i in range(n):
                part = text[i * TEXT_PART:(i + 1) * TEXT_PART]
                end = position + len(part.encode(codec))
                label = title or '正文'
                if piece + i:
                    label += f'（续 {piece + i + 1}）'
                parts.append((label, position, end, text_length(part)))
                position = end
        count += n
        piece += n
        rest = text[n * TEXT_PART:]

    with file.open('rb') as raw:
        if encoding == 'utf-8-sig':
            if raw.read(3) == codecs.BOM_UTF8:
                position = 3
            else:
                raw.seek(0)
        # 保留 CRLF、空行和原文字符边界，不能用通用换行转换。
        with io.TextIOWrapper(raw, encoding=codec, newline='\n') as stream:
            for block, start in _text_windows(stream):
                if len(preview) < 600:
                    preview += block[:600 - len(preview)]
                cursor = 0
                for match in HEADING.finditer(block, start):
                    append(block[cursor:match.start()], True)
                    if title is None and not preface:
                        parts.clear()
                        count = 0
                    title = match.group(1).strip()
                    piece = 0
                    cursor = match.end()
                    if index:
                        position += len(match.group().encode(codec))
                append(block[cursor:], False)
        append('', True)
    if title is None:
        for i in range(1, len(parts)):
            parts[i] = (f'正文 {i + 1}', *parts[i][1:])
    # 非规范编码可能无法按相同字节长度反向编码，沿用原解析结果。
    if index and position != file.stat().st_size:
        return encoding, preview, count, None
    return encoding, preview, count, tuple(parts)


def scan_text(file, encoding='', *, index=False):
    """全文件验证编码，返回编码、预览、章数和按需生成的字节区间。"""
    for choice in encoding_choices(encoding):
        try:
            return _scan_text(file, choice, index)
        except UnicodeDecodeError:
            pass
    raise TextEncodingError('无法识别文字编码，请选择 UTF-8 或 GB18030 后重试')


@lru_cache(maxsize=6)
def text_index(path, checksum, encoding, version):
    # 缓存只保存目录；初读、导入和全文检索均不需要把大书整体常驻内存。
    selected, _, _, parts = scan_text(path, encoding, index=True)
    if version != file_version(path):
        raise ValueError('书籍原件已变化，请重新打开')
    return 'utf-8' if selected == 'utf-8-sig' else selected, parts


def txt_part(row, path, index=None):
    version = file_version(path)
    codec, parts = text_index(path, row['sha256'], row['encoding'], version)
    if parts is None:
        chapters = text_chapters(text_contents(path, row['encoding'])[0])
        if index is None:
            return [title for title, _ in chapters]
        if not 0 <= index < len(chapters):
            raise ValueError('章节不存在')
        return chapters[index]
    if index is None:
        return [r[0] for r in parts]
    if not 0 <= index < len(parts):
        raise ValueError('章节不存在')
    title, start, end, _ = parts[index]
    with path.open('rb') as stream:
        stream.seek(start)
        raw = stream.read(end - start)
    if len(raw) != end - start or version != file_version(path):
        raise ValueError('书籍原件已变化，请重新打开')
    return title, raw.decode(codec)


def text_search_sections(row, path, query_length):
    version = file_version(path)
    codec, parts = text_index(path, row['sha256'], row['encoding'], version)
    if parts is None:
        body, _ = text_contents(path, row['encoding'])
        ranges = list(text_ranges(body))

        def sections():
            for _, start, end in ranges:
                yield start, end, body[start:end]
        total = len(ranges)
    else:
        def sections():
            with path.open('rb') as stream:
                for _, start, end, _ in parts:
                    stream.seek(start)
                    data = stream.read(end - start)
                    if len(data) != end - start:
                        raise ValueError('书籍原件已变化，请重新打开')
                    yield start, end, data.decode(codec)
                if version != file_version(path):
                    raise ValueError('书籍原件已变化，请重新打开')
        total = len(parts)

    def joined():
        # 人为分段可跨界匹配，真实章标题两边不拼接。后缀只作匹配，不重复报告。
        previous = None
        for index, (start, end, text) in enumerate(sections()):
            if previous is not None:
                prior_end, prior = previous
                suffix = text[:query_length - 1] if prior_end == start else ''
                yield index - 1, prior + suffix, len(prior)
            previous = end, text
        if previous is not None:
            yield total - 1, previous[1], len(previous[1])

    return total, joined()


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


XHTML_TYPES = ('application/xhtml+xml', 'text/html')
EPUB_READ_ERRORS = (zipfile.BadZipFile, KeyError, OSError, RuntimeError, EOFError, zlib.error)


def _epub_spine(book, opf, items, *, legacy, checking):
    """仅查中央目录。旧书仍按原先收录的正文编号，避免插入替代项导致旧书签错章。"""
    fallbacks = {item.get('id'): item.get('fallback') for item in opf.findall('.//{*}manifest/{*}item')}
    chapters, errors, omitted = [], {}, []
    for number, ref in enumerate(opf.findall('.//{*}spine/{*}itemref'), 1):
        key = ref.get('idref')
        primary = items.get(key)
        required = ref.get('linear') != 'no'
        seen = set()
        path, reason = '', '缺少正文文件'
        while key and key not in seen:
            seen.add(key)
            part = items.get(key)
            if part and part[1] in XHTML_TYPES:
                if book.getinfo(part[0]).file_size <= MAX_ENTRY:
                    path = part[0]
                    break
                reason = '章节内容过大（单章上限 20 MiB）'
            elif part:
                reason = '正文格式不支持，且没有可用的替代正文'
            key = fallbacks.get(key)
        if legacy and (not primary or primary[1] not in XHTML_TYPES):
            if required:
                omitted.append(f'第 {number} 章：' + ('旧版目录未收录替代正文' if path else reason))
            continue
        if not path:
            if not required and not legacy:
                continue
            message = f'第 {number} 章：{reason}'
            if checking:
                raise ValueError('EPUB ' + message + '，请更换文件后重新扫描')
            errors[len(chapters)] = message
        chapters.append(path)
    if not chapters:
        raise ValueError('EPUB 未找到可阅读的正文')
    return chapters, errors, omitted


def epub_navigation(book, opf, items, spine):
    """目录按书内顺序展示，不改变物理章节、书签、进度使用的 spine 序号。"""
    targets = {name: index for index, name in enumerate(spine) if name}
    for item in opf.findall('.//{*}manifest/{*}item'):
        if 'nav' not in item.get('properties', '').split() or item.get('id') not in items:
            continue
        path = items[item.get('id')][0]
        try:
            if book.getinfo(path).file_size > MAX_ENTRY:
                continue
            root = ET.fromstring(book.read(path))
        except (*EPUB_READ_ERRORS, ValueError, ET.ParseError, LookupError):
            continue  # 可选的导航文档损坏，仍可使用物理章节目录。
        for nav in root.findall('.//{*}nav'):
            if 'toc' not in nav.get('{http://www.idpf.org/2007/ops}type', '').split() and nav.get('role') != 'doc-toc':
                continue
            rows, pending = [], [(nav, 0)]
            while pending and len(rows) < 20_000:
                node, depth = pending.pop()
                tag = node.tag.rsplit('}', 1)[-1]
                if tag != 'a':
                    pending.extend((child, depth + (tag == 'ol')) for child in reversed(node))
                    continue
                try:
                    link = urlsplit(node.get('href', ''))
                except ValueError:
                    continue
                if link.scheme or link.netloc or link.query:
                    continue
                target = posixpath.normpath(posixpath.join(posixpath.dirname(path), unquote(link.path))) if link.path else path
                title = ' '.join(''.join(node.itertext()).split())[:256]
                fragment = unquote(link.fragment)
                if title and target in targets and len(fragment) <= 256:
                    rows.append(dict(index=targets[target], title=title, fragment=fragment, depth=max(0, depth - 1)))
            if rows:
                return rows
    return []


def epub_parts(file, *, legacy=False, checking=False, navigation=False):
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
                uri = urlsplit(item.get('href', ''))
                if uri.scheme or uri.netloc or not uri.path:
                    continue
                path = posixpath.normpath(posixpath.join(prefix, unquote(uri.path)))
                if path in names and not path.startswith('../'):
                    items[item.get('id')] = (path, item.get('media-type', ''))
                    if 'cover-image' in item.get('properties', '').split():
                        cover_id = item.get('id')
            sequence, errors, omitted = _epub_spine(book, opf, items, legacy=legacy, checking=checking)
            metadata = opf.find('.//{*}metadata')
            def value(name):
                node = metadata.find('{*}' + name) if metadata is not None else None
                return ''.join(node.itertext()).strip() if node is not None else ''
            return {'title': value('title'), 'author': value('creator'), 'chapters': sequence,
                    'errors': errors, 'omitted': omitted,
                    'navigation': epub_navigation(book, opf, items, sequence) if navigation else [],
                    'cover': items.get(cover_id) if cover_id else None}
    except (*EPUB_READ_ERRORS, ET.ParseError) as error:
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
               'thead', 'tfoot', 'tr', 'td', 'th', 'hr', 'img', 'a', 'aside', 'section', 'article', 'figure', 'figcaption'}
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
        if tag in ('th', 'td'):
            for key in ('rowspan', 'colspan'):
                value = attributes.get(key) or ''
                # rowspan=0 表示跨到当前行组结尾，colspan=0 没有对应语义。
                if re.fullmatch(r'[0-9]{1,4}', value) and (0 if key == 'rowspan' else 1) <= int(value) <= 1000:
                    safe_attrs.append(f'{key}="{int(value)}"')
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
            # 让检索、原书样式和个人排版使用与浏览器相同的换行坐标。
            data = data.replace('\r\n', '\n').replace('\r', '\n')
            self.parts.append(html.escape(data))
            self.original.append(html.escape(data))
            self.plain.append(data)
            if self.heading and len(self.title) < 200:
                self.title += data


def decode_xhtml(raw, *, partial=False):
    """按字节顺序标记或 XML 声明读取，探测标题时保留末尾不完整的字符。"""
    encoding = 'utf-8'
    needs_declaration = False
    if raw.startswith(codecs.BOM_UTF8):
        raw = raw[3:]
    elif raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encoding = 'utf-16-le' if raw.startswith(codecs.BOM_UTF16_LE) else 'utf-16-be'
        raw = raw[2:]
    elif raw.startswith((b'<\x00?\x00', b'\x00<\x00?')):
        encoding = 'utf-16-le' if raw.startswith(b'<') else 'utf-16-be'
        needs_declaration = True
    problem = '正文编码无法识别或与声明不一致，请将章节转换为 UTF-8'
    try:
        markup = codecs.getincrementaldecoder(encoding)(errors='strict').decode(raw, final=not partial)
    except UnicodeDecodeError as error:
        raise ValueError(problem) from error
    if '\x00' in markup:
        raise ValueError(problem)
    declaration = re.match(r'\s*<\?xml\s+([^?]*)\?>', markup, re.I)
    match = declaration and re.search(r"""\bencoding\s*=\s*(['"])(.*?)\1""", declaration[1], re.I)
    if match:
        allowed = {'utf-8': ('utf-8', 'utf8'),
                   'utf-16-le': ('utf-16', 'utf-16le', 'utf-16-le', 'utf16le'),
                   'utf-16-be': ('utf-16', 'utf-16be', 'utf-16-be', 'utf16be')}
        if match[2].lower() not in allowed[encoding]:
            raise ValueError(problem)
    elif needs_declaration:
        raise ValueError(problem)
    return markup


def epub_chapter(file, book_id, parts, index, *, display=False):
    if index in parts['errors']:
        raise ValueError(parts['errors'][index])
    part = parts['chapters'][index]
    try:
        with zipfile.ZipFile(file) as archive:
            if archive.getinfo(part).file_size > MAX_ENTRY:
                raise ValueError('章节内容过大')
            markup = decode_xhtml(archive.read(part))
        parser = SafeChapter(book_id, part, parts['chapters'] if display else ())
        parser.feed(markup)
        return parser, epub_original_styles(file, part, markup) if display else ''
    except ValueError as error:
        raise ValueError(f'第 {index + 1} 章：{error}') from error
    except EPUB_READ_ERRORS as error:
        raise ValueError(f'第 {index + 1} 章：书籍章节无法读取') from error


def epub_original_styles(file, part, raw):
    """仅读取该章节引用的本地 CSS，并去除外部加载与非阅读样式。"""
    with zipfile.ZipFile(file) as archive:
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
            except EPUB_READ_ERRORS:
                # 外链样式不可读时仍显示已通过正文校验的章节。
                continue
        return ''.join(styles)


@lru_cache(maxsize=64)
def epub_text_length(path, checksum, legacy, chapter, version):
    parts = epub_parts(path, legacy=legacy)
    if not 0 <= chapter < len(parts['chapters']):
        raise ValueError('章节不存在')
    parsed, _ = epub_chapter(path, '', parts, chapter)
    return text_length(''.join(parsed.plain))


# 装帧需要分类名。与书目一起查询，分类改名、移动或删除后无需维护第二份资料。
_BOOK_QUERY = ("SELECT b.*,d.path,c.name AS cover_category FROM books b "
               "JOIN documents d ON d.id=b.document_id "
               "LEFT JOIN categories c ON c.id=b.category_id AND c.domain='books'")


class Books:
    def __init__(self, store, materials, jobs=None):
        self.store, self.materials, self.jobs = store, materials, jobs
        from .book_index import LibraryIndex
        self.shelf = BookShelf(self)
        self.index = LibraryIndex(self)

    def categories(self):
        return self.materials.categories(domain='books')

    def category_save(self, request):
        return self.materials.category_save(request, domain='books')

    @staticmethod
    def row(db, book_id, *, include_removed=False):
        row = db.execute(_BOOK_QUERY + ' WHERE b.id=?', (book_id,)).fetchone()
        if not row:
            raise ValueError('书籍不存在')
        if not include_removed and json.loads(row['data']).get('removed_at'):
            raise ValueError('书籍已移入回收站，请先恢复')
        return row

    def file(self, book_id):
        with self.store.transaction() as db:
            row = self.row(db, book_id)
            return self._original(row)

    def _original(self, row):
        path = (self.store.directory / row['path']).resolve()
        if not path.is_relative_to((self.store.directory / 'assets').resolve()) or not path.is_file():
            raise ValueError('书籍原件缺失，请从备份恢复')
        return path

    def _check_offset(self, row, request):
        """在当前书库事务内核对实际正文，不能只信客户端的章长。PDF 使用页内位置。"""
        path = self._original(row)
        index = request.chapter
        if row['format'] == 'txt':
            _, parts = text_index(path, row['sha256'], row['encoding'], file_version(path))
            if parts is not None:
                if not 0 <= index < len(parts):
                    raise ValueError('章节不存在')
                length = parts[index][3]
            else:
                length = text_length(txt_part(row, path, index)[1])
        else:
            legacy = json.loads(row['data']).get('epub_spine') != 2
            length = epub_text_length(path, row['sha256'], legacy, index, file_version(path))
        reported = getattr(request, 'chapter_length', 0)
        if (request.offset > length or (reported and request.offset > reported)
                or (not length and getattr(request, 'scroll', 0) > 1)):
            raise HTTPException(400, detail={'code': 'invalid_reading_position',
                                             'message': '位置超出本章正文范围，请重新定位。'})
        return length


    def chapters(self, row, path, navigation=None):
        if row['format'] == 'txt':
            return [{'index': i, 'title': title} for i, title in enumerate(txt_part(row, path))]
        if row['format'] == 'epub':
            parts = epub_parts(path, legacy=json.loads(row['data']).get('epub_spine') != 2, navigation=navigation is not None)
            if navigation is not None:
                navigation.extend(parts['navigation'])
            titles = []
            with zipfile.ZipFile(path) as archive:
                for i, part in enumerate(parts['chapters']):
                    title, error = f'第 {i + 1} 章', parts['errors'].get(i)
                    if not error:
                        try:
                            parser = SafeChapter(row['id'], part)
                            with archive.open(part) as stream:
                                parser.feed(decode_xhtml(stream.read(65536), partial=archive.getinfo(part).file_size > 65536))
                            title = parser.title.strip() or title
                        except ValueError as exc:
                            error = f'{title}：{exc}'
                        except EPUB_READ_ERRORS:
                            error = f'{title}：书籍章节无法读取'
                    entry = {'index': i, 'title': title}
                    if error:
                        entry['error'] = error
                    titles.append(entry)
            return titles
        with self.store.transaction() as db:
            pages = db.execute('SELECT pages FROM documents WHERE id=?', (row['document_id'],)).fetchone()[0]
        return [{'index': i, 'title': f'第 {i + 1} 页'} for i in range(pages)]

    def item(self, row, chapter_count=None):
        data = json.loads(row['data'])
        state = data.get('state', {'chapter': 0, 'offset': 0, 'page': 1, 'zoom': 1.0, 'scroll': 0.0, 'updated_at': ''})
        state.setdefault('revision', 0)
        count = chapter_count if chapter_count is not None else data.get('chapter_count', 0)
        progress = data.get('progress', 0.0)
        cover = data.get('cover') or {}
        cover_digest = cover.get('sha256')
        return {key: row[key] for key in ('id', 'title', 'author', 'format', 'category_id', 'status', 'sha256', 'created_at', 'updated_at')} | {
            'removed': bool(data.get('removed_at')), 'removed_at': data.get('removed_at'),
            'document_id': row['document_id'], 'encoding': row['encoding'], 'chapter_count': count,
            'state': state, 'progress': progress, 'duration_seconds': data.get('duration_seconds', 0),
            'cover_url': '/api/books/' + quote(row['id'], safe='') + '/cover?v=' + cover_digest if cover_digest else None,
            'cover_sha256': cover_digest, 'cover_previous': 'cover_previous' in data,
            'category': row['cover_category'] or '', 'group_ids': data.get('group_ids', []),
            'last_opened_at': data.get('last_opened_at', ''),
            'assistant_mode': 'fiction',
            'assistant_preferences': data.get('assistant_preferences', '')}

    def listing(self, *, removed=False):
        with self.store.transaction() as db:
            predicate = 'IS NOT NULL' if removed else 'IS NULL'
            order = ("json_extract(b.data,'$.removed_at') DESC,b.created_at DESC" if removed else
                     "MAX(COALESCE(json_extract(b.data,'$.last_opened_at'),''),"
                     "COALESCE(json_extract(b.data,'$.state.updated_at'),'')) DESC,b.created_at DESC")
            rows = db.execute(_BOOK_QUERY + f" WHERE json_extract(b.data,'$.removed_at') {predicate} ORDER BY {order}")
            items = [self.item(row) for row in rows]
            if not removed:
                counts = dict(db.execute("SELECT book_id,COUNT(*) FROM book_marks WHERE kind='annotation' GROUP BY book_id"))
                for item in items:
                    item['note_count'] = counts.get(item['id'], 0)
            return {'items': items}

    def notes(self, request):
        """只读指定书目的摘录。按原书、原位置回跳，不在书桌生成副本，也不解包 EPUB。"""
        clause = (" FROM book_marks m JOIN books b ON b.id=m.book_id"
                  " WHERE m.kind='annotation' AND json_extract(b.data,'$.removed_at') IS NULL"
                  " AND m.book_id IN (SELECT value FROM json_each(?))")
        args = [dumps(list(dict.fromkeys(request.book_ids)))]
        if request.query.strip():
            clause += (" AND (instr(lower(json_extract(m.data,'$.quote')),lower(?))"
                       " OR instr(lower(json_extract(m.data,'$.body')),lower(?)))")
            args.extend([request.query.strip()] * 2)
        with self.store.transaction(request.generation) as db:
            query = ("SELECT m.*" + clause + " ORDER BY m.created_at DESC,m.id DESC LIMIT ? OFFSET ?")
            rows = list(db.execute(query, [*args, request.size + 1, request.start]))
            items = [dict(json.loads(row['data']), id=row['id'], book_id=row['book_id'], created_at=row['created_at'])
                     for row in rows[:request.size]]
            return {'items': items, 'more': len(rows) > request.size}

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

    def health(self, request):
        """只在用户发起检查时读取本地文件。按书反馈，不传回路径和原文。"""
        items = []
        for key in dict.fromkeys(request.book_ids):
            issues = []
            with self.store.transaction(request.generation) as db:
                if db.execute("SELECT 1 FROM online_books WHERE id=? AND removed=''", (key,)).fetchone():
                    from .library_health import online_issues
                    items.append({'id': key, 'issues': online_issues(db, key)})
                    continue
                row = self.row(db, key)
                data = json.loads(row['data'])
                try:
                    _, path = self.materials.managed_document(db, row['document_id'])
                    if not path.is_file():
                        raise ValueError()
                except (ValueError, OSError):
                    issues.append('原件缺失或无法读取')
                    path = None
            if path is not None:
                try:
                    if row['format'] == 'pdf':
                        from .imports import PDF_LOCK, pdfium
                        with PDF_LOCK, pdfium.PdfDocument(path) as pdf:
                            count = len(pdf)
                    else:
                        chapters = self.chapters(row, path)
                        count = len(chapters)
                        if any(c.get('error') for c in chapters):
                            issues.append('有章节无法解析')
                    if not count or data.get('chapter_count') not in (None, count):
                        issues.append('章节或页数需要核对')
                    if digest_file(path) != row['sha256']:
                        issues.append('原件自入库后已变化')
                except (OSError, ValueError, RuntimeError, LookupError, zipfile.BadZipFile):
                    issues.append('原件无法解析')
            if data.get('cover'):
                try:
                    image, _ = self._checked_cover(data['cover'])
                    self._validate_cover(image.read_bytes(), image.suffix.lower())
                except (OSError, ValueError):
                    issues.append('封面缺失或已损坏')
            items.append({'id': key, 'issues': issues})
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
                    self._replace_cover(data, self._store_cover(*self._epub_cover(file, epub_parts(file)['cover'])))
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
        navigation = []
        chapters = self.chapters(row, file, navigation)
        return self.item(row, len(chapters)) | {'chapters': chapters, 'navigation': navigation,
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
            title, text = txt_part(row, path, index)
            markup = text_markup(text)
            return {'index': index, 'title': title, 'html': markup, 'text': text}
        if row['format'] == 'epub':
            parts = epub_parts(path, legacy=json.loads(row['data']).get('epub_spine') != 2)
            if index < 0 or index >= len(parts['chapters']):
                raise ValueError('章节不存在')
            parsed, styles = epub_chapter(path, book_id, parts, index, display=True)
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
        skipped = []
        path = self.file(book_id)
        if row['format'] == 'txt':
            total, chapters = text_search_sections(row, path, len(needle))
        else:
            parts = epub_parts(path, legacy=json.loads(row['data']).get('epub_spine') != 2)
            total = len(parts['chapters'])
            skipped.extend(parts['omitted'])
            def epub_sections():
                for index in range(total):
                    if context:
                        context.check()
                    try:
                        parsed, _ = epub_chapter(path, book_id, parts, index)
                        text = ''.join(parsed.plain)
                    except ValueError as error:
                        skipped.append(str(error))
                        text = ''
                    yield index, text, len(text)
            chapters = epub_sections()
        items = []
        last_update = 0.0
        if context:
            context.update(total=total)
        pattern = re.compile(re.escape(needle), re.IGNORECASE)
        for index, text, split_at in chapters:
            if context:
                context.check()
            start = 0
            while len(items) < 100:
                found = pattern.search(text, start)
                if found is None or found.start() >= split_at:
                    break
                position = found.start()
                # 浏览器 DOM 的字符偏移按 UTF-16 代码单元计数。
                offset = len(text[:position].encode('utf-16-le')) // 2
                items.append({'chapter': index, 'offset': offset,
                              'quote': text[max(0, position - 32):position + len(needle) + 32]})
                if found.end() > split_at:
                    items[-1]['continued'] = True
                start = found.end()
            if context and (time.monotonic() - last_update >= .25 or index + 1 == total or len(items) >= 100):
                context.update(items=items, completed=index + 1, total=total, skipped=skipped)
                last_update = time.monotonic()
            if len(items) >= 100:
                break
        return {'items': items, 'skipped': skipped, 'partial': bool(skipped)}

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
            return self.jobs.create_preview('book_search', generation, {
                'book_id': book_id, 'query': query.strip(), 'items': [], 'completed': 0, 'total': 0}, self.search_job)

    def search_job(self, context, payload):
        self.search(payload['book_id'], payload['query'], context)

    def search_status(self, book_id, job_id):
        data = self.jobs.preview('book_search', job_id)
        if data.get('book_id') != book_id:
            raise ValueError('搜索任务不属于当前书籍')
        with self.store.read() as db:
            self.row(db, book_id)
        return {'id': job_id, 'status': data['status'], 'items': data['items'],
                'completed': data['completed'], 'total': data['total'],
                'skipped': data.get('skipped', []), 'partial': bool(data.get('skipped')),
                'error': data.get('message', '') if data['status'] == 'failed' else ''}

    def search_cancel(self, book_id, job_id, generation):
        if self.jobs.preview('book_search', job_id, generation).get('book_id') != book_id:
            raise ValueError('搜索任务不存在')
        self.jobs.cancel(job_id)

    def resource(self, book_id, name):
        path = self.file(book_id)
        if path.suffix.lower() != '.epub':
            raise ValueError('当前书籍没有 EPUB 图片')
        # 查询参数已由 FastAPI 解码，字面百分号属于 ZIP 成员名。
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
        file = source_path(path)
        if file.suffix.lower() not in FORMATS:
            raise ValueError('格式不受支持，请选择 TXT、EPUB 或 PDF。')
        file = file.resolve(strict=True)
        info = file.stat()
        if not stat.S_ISREG(info.st_mode):
            raise ValueError('请选择可读取的普通文件。')
        if info.st_size == 0 or info.st_size > MAX_FILE:
            raise ValueError('书籍为空或超过 120 MB')
        kind = file.suffix.lower()[1:]
        title, author, encoding, preview, count = file.stem, '', '', '', 0
        if kind == 'txt':
            encoding, preview, count, _ = scan_text(file, encoding_hint)
        elif kind == 'epub':
            details = epub_parts(file, checking=True)
            title, author = details['title'] or title, details['author']
            count = len(details['chapters'])
            parsed, _ = epub_chapter(file, '', details, 0)
            preview = ''.join(parsed.plain)[:600]
        else:
            from .imports import PDF_LOCK, pdfium
            try:
                with PDF_LOCK, file.open('rb') as stream, pdfium.PdfDocument(stream) as pdf:
                    count = len(pdf)
            except pdfium.PdfiumError as error:
                if error.err_code in (pdfium.raw.FPDF_ERR_PASSWORD, pdfium.raw.FPDF_ERR_SECURITY):
                    raise ValueError('PDF 需要密码或受保护，请选择可直接打开的副本。') from error
                if error.err_code == pdfium.raw.FPDF_ERR_FORMAT:
                    raise ValueError('PDF 格式不完整或已损坏，请重新获取完整文件。') from error
                raise ValueError('PDF 无法读取，请检查文件权限和完整性。') from error
            if count < 1:
                raise ValueError('PDF 没有可阅读页面')
        return {'path': display_path(file), 'title': title, 'author': author, 'format': kind, 'sha256': digest_file(file),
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
            path = source_path(source)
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
            existing = {row[0]: (row[1], bool(row[2]), row[3]) for row in db.execute(
                "SELECT b.sha256,b.id,json_extract(b.data,'$.removed_at'),d.path "
                "FROM books b JOIN documents d ON b.document_id=d.id")}
        items, seen = [], {}
        last_report = time.monotonic()
        for file, reason in files.items():
            if context:
                context.check()
            result = {'path': display_path(file), 'title': file.stem, 'author': '', 'format': file.suffix.lower().lstrip('.'),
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
                        result['error'] = import_problem(read_error)
                except (OSError, ValueError, zipfile.BadZipFile, RuntimeError) as error:
                    result['error'] = import_problem(error)
            digest = result['sha256']
            if digest in existing:
                book_id, in_trash, managed = existing[digest]
                missing = not (self.store.directory / managed).is_file()
                result.update(status='missing_source' if missing else 'duplicate', duplicate_id=book_id, in_trash=in_trash,
                              error='托管副本缺失，可用相同原件补回。' if missing else
                              '这本书已在回收站，请前往回收站恢复' if in_trash else '')
            elif digest:
                if digest in seen:
                    result.update(status='batch_duplicate', duplicate_path=seen[digest], error='本批次已包含相同内容')
                else:
                    seen[digest] = result['path']
            items.append(result)
            # 按时间合并进度，避免每检查一本书就重新发布整批预览。
            if context and (len(items) == len(files) or time.monotonic() - last_report >= .25):
                context.update(items=items, completed=len(items), total=len(files))
                last_report = time.monotonic()
        return {'items': items}

    def start_scan(self, generation, paths, max_depth=1):
        if not self.jobs:
            raise ValueError('扫描服务不可用')
        return self.jobs.create_preview('book_scan', generation, {
            'paths': paths, 'max_depth': max_depth, 'items': [], 'completed': 0, 'total': 0}, self.scan_job)

    def scan_job(self, context, payload):
        self.scan(payload['paths'], payload.get('max_depth', 1), context)

    def scan_status(self, job_id):
        data = self.jobs.preview('book_scan', job_id)
        return {'id': job_id, 'status': data['status'], 'items': data['items'],
                'completed': data['completed'], 'total': data['total'],
                'error': data.get('message', '') if data['status'] == 'failed' else ''}

    def scan_cancel(self, job_id, generation):
        self.jobs.preview('book_scan', job_id, generation)
        self.jobs.cancel(job_id)

    def _repair_original(self, row, source):
        # 只补缺失的受管副本。原书、书籍 ID、阅读位置、引用和回收站状态均不变。
        root = self.store.directory / 'assets'
        target = root / row['document_id'] / ('source.' + row['format'])
        if (self.store.directory / row['path'] != target or target.resolve() != target
                or not target.is_relative_to(root) or source.suffix.lower() != target.suffix):
            raise ValueError('托管路径或格式不匹配，请从备份恢复。')
        target.parent.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, suffix='.pending', delete=False) as output:
            temporary = Path(output.name)
        try:
            with source.open('rb') as original, temporary.open('wb') as copy:
                total = 0
                while block := original.read(1024 * 1024):
                    total += len(block)
                    if total > MAX_FILE:
                        raise ValueError('文件已变化，请重新扫描。')
                    copy.write(block)
                copy.flush()
                os.fsync(copy.fileno())
            if digest_file(temporary) != row['sha256']:
                raise ValueError('原件在复制期间发生变化，未补回。请重新扫描。')
            if os.name == 'nt':
                temporary.rename(target)  # Windows 重名时失败，不替换已存在的目标。
            else:
                os.link(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)

    def import_items(self, request):
        output = []
        group_ids = list(dict.fromkeys(request.group_ids))
        for entry in request.items:
            path = entry.path
            try:
                file = source_path(path)
                if file.is_symlink() or file.is_junction():
                    raise ValueError('已跳过符号链接或目录联接')
                details = self.inspect_file(path, entry.encoding)
                if details['sha256'] != entry.sha256:
                    raise ValueError('文件在预览后发生变化，请重新扫描')
                with self.store.transaction(request.generation) as db:
                    self.materials.require_category(db, entry.category_id, 'books')
                    duplicate = db.execute(_BOOK_QUERY + ' WHERE b.sha256=?', (details['sha256'],)).fetchone()
                    if entry.repair_id and (not duplicate or duplicate['id'] != entry.repair_id):
                        raise ValueError('待补回的书籍与原件不匹配，请重新扫描。')
                    if duplicate:
                        book = self.item(duplicate)
                        status = 'duplicate'
                        message = '这本书已在回收站，请前往回收站恢复' if book['removed'] else ''
                        if not (self.store.directory / duplicate['path']).is_file():
                            if entry.repair_id:
                                self._repair_original(duplicate, file)
                                status = 'repaired'
                            else:
                                status, message = 'missing_source', '托管副本缺失，请确认后补回。'
                        output.append({'path': path, 'status': status, 'book': book, 'duplicate_id': book['id'],
                                       'in_trash': book['removed'], 'error': message})
                        continue
                    if group_ids:
                        check_groups(self.store, db, group_ids)
                    existing = db.execute('SELECT id,path FROM documents WHERE sha256=?', (details['sha256'],)).fetchall()
                    document_id = next((item['id'] for item in existing
                                        if Path(item['path']).suffix.lower() == '.' + details['format']
                                        and (self.store.directory / item['path']).is_file()), None)
                    if document_id is None:
                        document_id, _ = self.materials.copy_document(db, source_path(details['path']),
                                                                      expected_sha256=details['sha256'])
                    key, stamp = uid(), now()
                    data = {'chapter_count': details['chapter_count'], 'progress': 0, 'duration_seconds': 0}
                    if details['format'] == 'epub':
                        data['epub_spine'] = 2  # 支持 OPF 替代正文，旧书维持既有目录编号。
                    if group_ids:
                        data['group_ids'] = group_ids
                    db.execute('INSERT INTO books VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                               (key, document_id, details['title'], details['author'], entry.category_id, details['format'],
                                details['sha256'], 'want', details['encoding'], dumps(data), stamp, stamp))
                    book = self.item(self.row(db, key))
                output.append({'path': path, 'status': 'imported', 'book': book, 'in_trash': False, 'error': ''})
            except (OSError, ValueError) as error:
                output.append({'path': path, 'status': 'error', 'book': None, 'in_trash': False, 'error': import_problem(error)})
        return {'items': output}

    def preview(self, request):
        file = source_path(request.path).resolve()
        if not file.is_file() or file.suffix.lower() != '.txt' or file.stat().st_size > MAX_FILE:
            raise ValueError('请选择有效的 TXT 文件')
        if digest_file(file) != request.sha256:
            raise ValueError('文件在预览后发生变化，请重新扫描')
        encoding, preview, _, _ = scan_text(file, request.encoding)
        return {'encoding': encoding, 'preview': preview}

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

    def _read_cover(self, source):
        try:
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
        except (OSError, RuntimeError) as error:
            raise ValueError('无法读取所选图片，请重新选择') from error
        if (len(content) != before.st_size or after.st_size != before.st_size
                or after.st_mtime_ns != before.st_mtime_ns):
            raise ValueError('封面文件在读取时发生变化，请重新选择')
        return content, extension, self._validate_cover(content, extension)

    def cover_preview(self, book_id, generation, source):
        """仅读取所选图片，在内存中制作不含原路径和元数据的缩略图。"""
        with self.store.read() as db:
            if self.store.meta(db, 'generation') != generation:
                raise ValueError('书库已切换，请重新选择封面')
            self.row(db, book_id)
        content, _, (width, height) = self._read_cover(source)
        thumbnail = io.BytesIO()
        with Image.open(io.BytesIO(content)) as image:
            image.thumbnail((480, 700), Image.Resampling.LANCZOS)
            scaled = ImageOps.exif_transpose(image).convert('RGBA')
            scaled.info.clear()
            scaled.save(thumbnail, 'PNG')
        return {'width': width, 'height': height, 'sha256': hashlib.sha256(content).hexdigest(),
                'preview': 'data:image/png;base64,' + base64.b64encode(thumbnail.getvalue()).decode('ascii')}

    def cover_import(self, book_id, generation, source, sha256=None, expected_cover_sha256=None):
        """验证本地图片后保存受管副本，成功写入前保留原封面。"""
        content, extension, dimensions = self._read_cover(source)
        if sha256 and sha256 != hashlib.sha256(content).hexdigest():
            raise ValueError('所选图片在预览后已变化，请重新选择')
        with self.store.transaction(generation) as db:
            row = self.row(db, book_id)
            data = json.loads(row['data'])
            if sha256 and (data.get('cover') or {}).get('sha256') != expected_cover_sha256:
                raise ValueError('书籍封面在预览后已变化，请刷新书架后重试')
            self._replace_cover(data, self._store_cover(content, extension, dimensions))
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
            with tempfile.TemporaryDirectory(prefix='cover-', dir=self.store.root / 'runtime') as folder_name:
                pending = Path(folder_name) / target.name
                with pending.open('xb') as handle:
                    handle.write(content)
                    handle.flush()
                    os.fsync(handle.fileno())
                if digest_file(pending) != digest:
                    raise ValueError('封面副本校验失败，已保留原封面')
                pending.rename(target)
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

    def _replace_cover(self, data, cover):
        # 只交换受管副本的引用。原图、原书、阅读位置均不在本操作的写入范围内。
        if data.get('cover') == cover:
            return
        previous = data.get('cover')
        if previous is not None:
            try:
                self._checked_cover(previous)
            except (ValueError, OSError):
                # 重新选图也用于修复丢失的封面。失效引用不能让下一份备份无法还原。
                previous = data.get('cover_previous')
                if previous is not None:
                    try:
                        self._checked_cover(previous)
                    except (ValueError, OSError):
                        previous = None
        if previous == cover or (previous is None and data.get('cover') is not None):
            data.pop('cover_previous', None)
        else:
            data['cover_previous'] = previous
        if cover is None:
            data.pop('cover', None)
        else:
            data['cover'] = cover

    def restore_cover(self, book_id, request):
        with self.store.transaction(request.generation) as db:
            row = self.row(db, book_id)
            data = json.loads(row['data'])
            if 'cover_previous' not in data:
                raise ValueError('没有可恢复的上一次封面')
            if (data.get('cover') or {}).get('sha256') != request.expected_cover_sha256:
                raise ValueError('当前封面已变化，请重新打开封面工坊')
            previous = data['cover_previous']
            if previous is not None:
                self._checked_cover(previous)
            self._replace_cover(data, previous)
            db.execute('UPDATE books SET data=?,updated_at=? WHERE id=?', (dumps(data), now(), book_id))
            return self.item(self.row(db, book_id))

    def cover_file(self, book_id):
        with self.store.transaction() as db:
            cover = json.loads(self.row(db, book_id, include_removed=True)['data']).get('cover') or {}
            return self._checked_cover(cover)

    def _checked_cover(self, cover):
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
            # 显式清除与工坊的“使用原图”不同，清除后快照不能再次带入已撤掉的私人图片。
            data.pop('cover', None)
            data.pop('cover_previous', None)
            db.execute('UPDATE books SET data=?,updated_at=? WHERE id=?', (dumps(data), now(), book_id))
            return self.item(self.row(db, book_id))

    @staticmethod
    def _record_activity(db, book_id, request, stamp):
        # 与进度及回执共用事务。旧客户端无时间样本，依旧以服务端时间归集。
        from .reading_journal import activity_days
        by_day = activity_days(stamp, request.duration_seconds, request.active_seconds)
        if not by_day:
            return
        original = db.execute('SELECT book_id,started_at FROM book_sessions WHERE id=?', (request.session_id,)).fetchone()
        first = datetime.fromisoformat(original[1]).astimezone().date() if original else next(iter(by_day))
        if original and original[0] != book_id:
            raise ValueError('阅读记录不属于当前书籍')
        for day, (begin, end, seconds) in by_day.items():
            session = request.session_id if day == first else f'{request.session_id}@{day}'
            row = db.execute('INSERT INTO book_sessions(id,book_id,started_at,updated_at,duration_seconds) VALUES(?,?,?,?,?) '
                             'ON CONFLICT(id) DO UPDATE SET updated_at=MAX(updated_at,excluded.updated_at),'
                             'duration_seconds=book_sessions.duration_seconds+excluded.duration_seconds '
                             'WHERE book_id=excluded.book_id', (session, book_id, begin, end, seconds))
            if row.rowcount != 1:
                raise ValueError('阅读记录不属于当前书籍')

    def save_state(self, book_id, request):
        with self.store.transaction(request.generation) as db:
            row = self.row(db, book_id)
            if (request.pdf_x is not None or request.pdf_y is not None) and row['format'] != 'pdf':
                raise ValueError('仅 PDF 可以保存页内坐标')
            request_hash = None
            if request.request_id:
                # 先匹配回执。即使之后已有更新，应答丢失的请求也不再累计阅读时间。
                excluded = {'generation', 'request_id'}
                if request.active_seconds is None:
                    excluded.add('active_seconds')
                if request.pdf_x is None:
                    excluded.add('pdf_x')  # 没有横向位置的旧版回执仍能重放。
                if request.pdf_y is None:
                    excluded.add('pdf_y')  # 保留旧版带基准版本和不带基准版本的两种请求摘要。
                if request.base_revision is None:
                    excluded.add('base_revision')  # 兼容 v0.2.1 已保存的请求摘要。
                request_hash = hashlib.sha256(dumps(request.model_dump(exclude=excluded)).encode('utf-8')).hexdigest()
                receipt = db.execute('SELECT payload_sha256,state FROM book_state_receipts WHERE book_id=? AND request_id=?',
                                     (book_id, request.request_id)).fetchone()
                if receipt:
                    if receipt['payload_sha256'] != request_hash:
                        raise ValueError('阅读记录请求编号已用于其他内容，请重新保存')
                    return json.loads(receipt['state'])
            data = json.loads(row['data'])
            count = data.get('chapter_count', 0)
            if count and (request.chapter >= count or (row['format'] == 'pdf' and request.page > count)):
                raise HTTPException(400, detail={'code': 'invalid_reading_position', 'message': '阅读位置超出书籍范围，请重新定位。'})
            if row['format'] != 'pdf':
                length = self._check_offset(row, request)
            current = self.item(row)['state']
            if request.base_revision != current['revision']:
                raise HTTPException(409, detail={
                    'code': 'reading_conflict', 'current': current, 'format': row['format'],
                    'message': '还有一条未确认的阅读记录，请核对要继续的位置。',
                })
            state = {'chapter': request.chapter, 'offset': request.offset, 'page': request.page, 'zoom': request.zoom,
                     'scroll': request.scroll, 'updated_at': now(), 'revision': current['revision'] + 1}
            if request.pdf_x is not None:
                state['pdf_x'] = request.pdf_x
            if request.pdf_y is not None:
                state['pdf_y'] = request.pdf_y
            data['state'] = state
            data['duration_seconds'] = data.get('duration_seconds', 0) + request.duration_seconds
            if request.session_id:
                self._record_activity(db, book_id, request, state['updated_at'])
                from .reading_journal import save_place
                save_place(db, book_id, request.session_id, state)
            if row['format'] == 'pdf':
                position = request.page
            else:
                # 无文字锚点的章节使用归一化滚动位置。旧记录默认为章首。
                within = request.offset / length if length else request.scroll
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
                if request.image_anchor is not None:
                    if row['format'] != 'epub' or request.offset:
                        raise ValueError('图片位置仅适用于纯图 EPUB 章节的书签')
                    anchor = request.image_anchor.model_dump()
                    data['image_anchor'] = anchor
                    # 短时间重复点击或回复丢失时，沿用该图同一区域的现有书签。
                    for mark in db.execute("SELECT id,data,created_at FROM book_marks WHERE book_id=? AND kind='bookmark'",
                                           (book_id,)):
                        value = json.loads(mark['data'])
                        pos = value.get('image_anchor')
                        if (value['chapter'] == request.chapter and pos and pos['index'] == anchor['index']
                                and abs(pos['y'] - anchor['y']) <= .02):
                            return value | {'id': mark['id'], 'kind': kind, 'created_at': mark['created_at']}
            else:
                if not request.quote.strip():
                    raise ValueError('请先选中需要摘录的正文')
                data.update(quote=request.quote, body=request.body)
                if request.pdf_anchor is not None:
                    if row['format'] != 'pdf':
                        raise ValueError('仅 PDF 摘录可以保存页内引文位置')
                    data['pdf_anchor'] = request.pdf_anchor.model_dump()
            key, stamp = uid(), now()
            if kind == 'annotation' and request.request_id:
                key = request.request_id
                saved = db.execute('SELECT * FROM book_marks WHERE id=?', (key,)).fetchone()
                if saved:
                    if saved['book_id'] != book_id or saved['kind'] != kind or json.loads(saved['data']) != data:
                        raise ValueError('该摘录已保存且内容已变更，请重新打开后核对。')
                    return data | {'id': key, 'kind': kind, 'created_at': saved['created_at']}
            if row['format'] != 'pdf':
                self._check_offset(row, request)
            db.execute('INSERT INTO book_marks VALUES(?,?,?,?,?)', (key, book_id, kind, dumps(data), stamp))
            return data | {'id': key, 'kind': kind, 'created_at': stamp}

    def edit_annotation(self, book_id, mark_id, request):
        with self.store.transaction(request.generation) as db:
            row = self.row(db, book_id)
            mark = db.execute("SELECT data,created_at FROM book_marks WHERE book_id=? AND id=? AND kind='annotation'",
                              (book_id, mark_id)).fetchone()
            if not mark:
                raise ValueError('摘录不存在，请重新打开书籍。')
            data = json.loads(mark['data'])
            if isinstance(request, PdfAnchorEdit):
                if row['format'] != 'pdf':
                    raise ValueError('仅 PDF 摘录可以更新页内引文位置')
                # 明确选择位置只更新锚点，保留其他窗口刚保存的笔记正文。
                data.update(offset=request.offset, pdf_anchor=request.pdf_anchor.model_dump())
            else:
                data['body'] = request.body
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
                   'arrowStep': ('lines', 'half', 'page'), 'verticalMargin': ('compact', 'standard', 'wide')}
        for key, allowed in choices.items():
            if key in request.settings and request.settings[key] not in allowed:
                raise ValueError('阅读操作设置无效，请重新选择')
        if 'fontWeight' in request.settings and (type(request.settings['fontWeight']) is not int
                or request.settings['fontWeight'] not in (400, 500, 600, 700)):
            raise ValueError('正文字重无效，请重新选择')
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
