"""内置小说目录的检索键、分批结果和只驻留内存的公开书目。"""
from collections import defaultdict
import ctypes
import re
import sys
import threading
import time
import unicodedata

from . import source_rules as rules


def key(text):
    """仅用于匹配，不改变书名、正文、原站地址和阅读进度的身份。"""
    text = unicodedata.normalize('NFKC', text).casefold()
    text = re.sub(r'[\s《》〈〉]+', '', text)
    if sys.platform == 'win32' and re.search(r'[\u3400-\u9fff]', text) and '\0' not in text:
        # LCMapStringEx 的目标容量按 UTF-16 单元计算，包括结尾的空字符。
        size = len(text.encode('utf-16-le', errors='surrogatepass')) // 2 + 1
        result = ctypes.create_unicode_buffer(size)
        if ctypes.windll.kernel32.LCMapStringEx('zh-CN', 0x02000000, text, -1, result, size, None, None, 0):
            text = result.value
    return text


def page_of(rows, page, size=60):
    start = (page - 1) * size
    return [dict(row, has_next=start + size < len(rows)) for row in rows[start:start + size]]


# 键来自固定的内置目录。仅读取书目数据，不缓存用户查询、书籍正文或凭据。
_indexes = {}
_locks = defaultdict(threading.Lock)


def public_index(src, loader, *, refresh=False):
    key_id = (src['id'], src.get('_section', ''))
    with _locks[key_id]:
        if src.get('_guard'):
            src['_guard']()
        if refresh:
            _indexes.pop(key_id, None)
        cached = _indexes.get(key_id)
        if cached and time.monotonic() < cached[0]:
            return cached[1]
        items = {row['url']: row for row in loader(src)}
        if not items:
            raise ValueError('未能读到原站公开书目，请稍后重试')
        _indexes[key_id] = (time.monotonic() + 6 * 3600, items)
        return items


def indexed_search(src, loader, query, page):
    term = key(query)
    if len(term) > 1 and term in key(src['name']):
        term = ''
    rows = public_index(src, loader).values()
    found = [row for row in rows if not term or term in row['_match']]
    if term:
        # 先列同名整部作品，再列各册及其他标题命中，保留其余条目的原站顺序。
        def rank(row):
            title = key(row['title'])
            return 0 if title == term else 1 if title.startswith(term) else 2
        found.sort(key=rank)
    return [{k: v for k, v in row.items() if k != '_match'} for row in page_of(found, page)]


def indexed_book(src, loader, url):
    row = public_index(src, loader).get(rules.public_url(url, src['url']))
    if not row:
        raise ValueError('这部作品不在当前开放书目中')
    return {k: v for k, v in row.items() if k != '_match'}
