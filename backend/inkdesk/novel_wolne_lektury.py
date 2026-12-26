"""Wolne Lektury 开放文库的叙事文学。按原站整卷读取，不在本地猜测章节。"""
import re

from . import comic_net_sources as net, source_rules as rules
from .novel_index import indexed_book, indexed_search, key

_BASE = 'https://wolnelektury.pl/'
SOURCES = [
    dict(id='wolne-lektury', kind='wolne-lektury', name='Wolne Lektury 波兰文库', url=_BASE,
         note='原站叙事文学目录 · 多卷书按卷阅读 · 保留文本末尾的版本与许可说明', allow_download=True),
]
_BOOK = re.compile(re.escape(_BASE) + r'api/books/([a-z0-9-]{1,200})/')
GENRES = {'长篇小说': 'Powieść', '短篇故事': 'Opowiadanie', '中短篇小说': 'Nowela', '寓言': 'Bajka', '童话': 'Baśń'}
_VOLUME = ['pierwszy', 'drugi', 'trzeci', 'czwarty', 'piąty', 'szósty', 'siódmy', 'ósmy', 'dziewiąty', 'dziesiąty']


def _catalog(src):
    entries = rules.load(src, _BASE + 'api/kinds/epika/books/')
    if not isinstance(entries, list):
        raise ValueError('未能取得波兰文库的叙事文学目录')
    for row in entries:
        if not isinstance(row, dict) or not _BOOK.fullmatch(str(row.get('href'))):
            continue
        name, author, genre = (str(row.get(k) or '').strip() for k in ('title', 'author', 'genre'))
        if not name:
            continue
        yield dict(title=name[:256], author=author[:160], url=row['href'],
                   description=(genre + ' · ' if genre else '') + src['note'],
                   _match=key(name + author + genre + row['href'].split('/')[-2]))


def search(src, query='', page=1):
    return indexed_search(src, _catalog, GENRES.get(src.get('_category'), query), page)


def _details(src, url):
    book = _BOOK.fullmatch(url)
    if not book:
        raise ValueError('无效的波兰文库目录地址')
    record = rules.load(src, url)
    if (not isinstance(record, dict) or record.get('url') != _BASE + 'katalog/lektura/' + book[1] + '/' or
            record.get('preview') is not False):
        raise ValueError('原站未提供这部作品的完整公开版本')
    return record


def book_info(src, item):
    info = indexed_book(src, _catalog, item['url'])
    record = _details(src, info['url'])
    return info, info['url'], record


def _volume_order(item):
    # 原站 children 顺序按标题排序，可能把 tom drugi（第二卷）排在第一卷之前。
    title = item['title'].casefold()
    match = re.search(r'\btom\s+([a-ząćęłńóśźż0-9]+)\b', title)
    if not match:
        return 0
    number = match[1]
    if number.isdigit():
        return int(number)
    if number in _VOLUME:
        return _VOLUME.index(number) + 1
    return 0


def _text_url(toc, record):
    book = _BOOK.fullmatch(toc)
    if not book or record.get('txt') != _BASE + 'media/book/txt/' + book[1] + '.txt':
        raise ValueError('这部作品没有提供可读取的公开纯文本')
    return record['txt']


def chapters(src, toc, root):
    if root.get('txt'):
        _text_url(toc, root)
        return [dict(title='正文 · 原站整卷', url=toc)]
    children = root.get('children')
    if not isinstance(children, list) or not 0 < len(children) <= rules.MAX_CHAPTERS:
        raise ValueError('该版本暂未提供公开分卷或正文')
    result = {}
    for child in children:
        if (not isinstance(child, dict) or not _BOOK.fullmatch(str(child.get('href'))) or
                child['href'] == toc or not isinstance(child.get('title'), str) or not child['title'].strip()):
            raise ValueError('原站的分卷信息不完整')
        result[child['href']] = dict(title=child['title'].strip()[:256], url=child['href'])
    return sorted(result.values(), key=_volume_order) if all(map(_volume_order, result.values())) else list(result.values())


def content(src, url):
    url = rules.public_url(url, src['url'])
    record = _details(src, url)
    address = _text_url(url, record)
    raw = net.request(src, address).decode('utf-8-sig').strip()
    if (raw.startswith(('<', '{', '[')) or 'wolnelektury.pl' not in raw.lower() or
            not 0 < len(raw) <= rules.MAX_TEXT):
        raise ValueError('原站纯文本缺少版本说明、内容为空或整卷过长')
    return re.sub(r'\n{3,}', '\n\n', raw.replace('\r\n', '\n'))
