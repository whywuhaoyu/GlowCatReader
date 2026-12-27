"""阅道原站的公开书架、篇目与小节。每本需有单独的非商业许可。"""
import re

from . import source_rules as rules
from .novel_index import indexed_book, key, page_of, public_index


_BASE = 'https://readao.io/'
_LICENSE = 'https://creativecommons.org/licenses/by-nc/4.0/deed.zh-hans'
_BOOK = re.compile(r'/books/[a-z0-9]+(?:-[a-z0-9]+)*')
_CHAPTER = re.compile(r'(/books/[a-z0-9]+(?:-[a-z0-9]+)*)/articles/[0-9]{1,4}/sections/[0-9]{1,4}')
CATEGORIES = ('汉末无名录', '小说与其他', '反焦虑三部曲')
# 以阅道公开目录页的标题和作者简介为据。书架不展示单书题材，检索时也不逐本请求详情。
# 仅给地址和书名都一致的版本使用这些标签，其余保留原栏目，避免把整栏随笔当作小说。
_GENRES = {
    ('shen-ming-zai-xiang-kou', '神明在巷口'): '悬疑',
    ('hu-di-zhi-cheng', '湖底之城'): '科幻、悬疑',
    ('huang-shi-zhi-xia', '黄石之下'): '科幻、硬科幻',
    ('jun-qun-yi-zhi', '菌群意志'): '科幻、生物科幻',
    ('ti-ni-huo-yi-tian', '替你活一天'): '科幻、情感',
    ('xia-yi-xiao-shi', '下一小时'): '科幻、现实主义',
    ('chang-shu-zhi-men', '常数之门'): '科幻、硬科幻',
    ('hui-sheng-yu-zhou', '回声宇宙'): '科幻',
    ('si-wang-shen-qing', '死亡申请'): '科幻、未来',
    ('jin-zi-ta-zhi-xia', '金字塔之下'): '科幻、硬科幻',
    ('hei-an-mu-chang', '黑暗牧场'): '科幻、硬科幻',
    ('zuo-ri-di-qiu', '昨日地球'): '科幻、硬科幻、悬疑',
    ('kan-bu-jian-de-yin-guo', '看不见的因果'): '科幻、都市、悬疑、怪谈',
    ('di-qiu-shi-yong-shuo-ming', '地球使用说明'): '科幻',
    ('yi-bai-ge-kan-jian', '一百个看见'): '寓言',
    ('an-ceng', '暗层'): '科幻、硬科幻',
    ('di-shi-san-dong-de-shui-sheng', '第十三洞的水声'): '悬疑',
    ('ting-jian-feng-de-ren', '听见风的人'): '哲学、随笔',
    ('star-bow', '星弓'): '科幻、硬科幻、太空',
    ('silicon-valley-ai-pilgrimage', '去硅谷取一部真经'): '冒险、人工智能',
    ('california-monsters', '十三岁那年，天快塌了'): '校园、奇幻',
    ('human-garden', '人类花园'): '科幻、未来',
}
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
            fallback = '历史' if group == '汉末无名录' else group
            genres = _GENRES.get((path.removeprefix('/books/'), name), fallback).split('、')
            yield dict(title=name[:256], author=author[:160], url=_BASE + path[1:], genres=genres,
                       language='英文' if path == '/books/the-monster-that-holds-its-breath' else '简体中文',
                       description=' · '.join(filter(None, [group, size, src['note']])),
                       _group=group, _match=key(' '.join((name, author, group, src['name'], *genres))))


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
