"""阅道原站的公开书架、篇目与小节。每本需有单独的非商业许可。"""
import re

from . import source_rules as rules
from .novel_index import indexed_book, key, page_of, public_index


_BASE = 'https://readao.io/'
_LICENSE = 'https://creativecommons.org/licenses/by-nc/4.0/deed.zh-hans'
_BOOK = re.compile(r'/books/[a-z0-9]+(?:-[a-z0-9]+)*')
_CHAPTER = re.compile(r'(/books/[a-z0-9]+(?:-[a-z0-9]+)*)/articles/[0-9]{1,4}/sections/[0-9]{1,4}')
CATEGORIES = ('汉末无名录', '小说与其他', '反焦虑三部曲')
SOURCES = [dict(id='readao', kind='readao', name='阅道 · 原创书架', url=_BASE,
                note='原站小说、历史系列与随笔 · 按篇、节阅读 · 仅非商业使用 · CC BY-NC 4.0', allow_download=True)]


def _licensed(node, *, book=False):
    links = node.xpath('//footer//p/a[@href=$url]', url=_LICENSE)
    if not any(rules._plain(link) == 'CC BY-NC 4.0' and '非商业' in link.getparent().text_content() for link in links):
        raise ValueError('阅道未显示原站的非商业许可')
    if book and not any('本作品采用 CC BY-NC 4.0' in p.text_content() and '允许署名、非商业转载、复制和改编' in p.text_content()
                        for p in node.xpath('//main/p')):
        raise ValueError('阅道未显示本作品的 CC BY-NC 4.0 非商业许可')


def _catalog(src):
    root = rules.load(src, _BASE)
    _licensed(root)
    for section in root.xpath('//main/section'):
        group = section.xpath('string(.//h2)').strip()
        if group not in CATEGORIES:
            continue
        for a in section.xpath('.//a[@href]'):
            path = a.get('href')
            if not _BOOK.fullmatch(path):
                continue
            name = a.xpath('string(p[1])').strip()
            author = a.xpath('string(.//span[text()][1])').strip()
            if not name or not author:
                continue
            size = a.xpath('string(p[2])').strip()
            yield dict(title=name[:256], author=author[:160], url=_BASE + path[1:],
                       language='英文' if path == '/books/the-monster-that-holds-its-breath' else '简体中文',
                       description=' · '.join(filter(None, [group, size, src['note']])),
                       _group=group, _match=key(name + author + group + src['name']))


def search(src, query='', page=1):
    term = key(query)
    group = src.get('_category')
    rows = [row for row in public_index(src, _catalog).values()
            if (not group or row['_group'] == group) and term in row['_match']]
    rows.sort(key=lambda row: CATEGORIES.index(row['_group']))
    return [{k: v for k, v in row.items() if not k.startswith('_')} for row in page_of(rows, page, 24)]


def _sections(src, book):
    root = rules.load(src, book['url'])
    _licensed(root, book=True)
    if root.xpath('string(//main//h1)').strip() != book['title']:
        raise ValueError('原站书名与目录不一致，请重新浏览阅道书架')
    count = 0
    for group in root.xpath('//main//details[@data-article="true"]'):
        label = ' '.join(s.strip() for s in group.xpath('./summary/span[position()<=2]/text()') if s.strip())
        for a in group.cssselect('a.toc-link[href]'):
            path = a.get('href')
            match = _CHAPTER.fullmatch(path)
            if not match or _BASE + match[1][1:] != book['url']:
                raise ValueError('阅道目录出现了不属于本书的章节')
            names = a.xpath('./span/text()')
            if len(names) < 2 or not label or not names[1].strip():
                raise ValueError('阅道小节标题不完整')
            count += 1
            if count > rules.MAX_CHAPTERS:
                raise ValueError('阅道小节数量超出可用范围')
            yield dict(title=f'{label} · {names[0]} {names[1]}'[:256], url=_BASE + path[1:], _name=names[1].strip())
    if not count:
        raise ValueError('阅道未提供公开小节目录')


def _toc(src, book, *, refresh=False):
    # 单独缓存已核对的目录，避免每读一节都重复请求整本数百节的目录页。
    scope = dict(src, _section=book['url'])
    return public_index(scope, lambda _: _sections(src, book), refresh=refresh)


def book_info(src, item):
    book = indexed_book(src, _catalog, item['url'])
    book.pop('_group', None)
    return book, book['url'], _toc(src, book, refresh=True)


def chapters(src, toc, root):
    return [dict(title=row['title'], url=url) for url, row in root.items()]


def content(src, url):
    url = rules.public_url(url, _BASE)
    match = _CHAPTER.fullmatch(url.removeprefix(_BASE[:-1]))
    if not match:
        raise ValueError('无效的阅道小节地址')
    book = indexed_book(src, _catalog, _BASE + match[1][1:])
    section = _toc(src, book).get(url)
    if not section:
        raise ValueError('小节不在这本书的已核对目录内')
    root = rules.load(src, url)
    articles = root.cssselect('main article.prose-reader')
    if (len(articles) != 1 or root.xpath('string(//main/header/h1)').strip() != section['_name']
            or not root.xpath('//a[@href=$path]', path=match[1])):
        raise ValueError('阅道返回的内容与所选作品、章节不一致')
    text = rules._plain(articles[0])
    notice = f'\n\n《{book["title"]}》 · {book["author"]} · 阅道\n{url}\n原文分段排版 · CC BY-NC 4.0\n{_LICENSE}'
    if len(text) < 40 or len(text) + len(notice) > rules.MAX_TEXT:
        raise ValueError('未能取得完整的阅道小节')
    return text + notice
