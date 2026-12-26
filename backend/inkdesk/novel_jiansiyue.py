"""简思阅公开的十部古典书籍。仅访问核对过的公版目录和连续章号。"""
import re

from . import source_rules as rules
from .novel_index import key

_BASE = 'https://api.gitcode.com/api/v5/repos/chuanyuezhifeng/public-books/raw/'
SOURCES = [dict(id='jiansiyue', kind='jiansiyue', name='简思阅 · 古典公版书', url=_BASE,
                note='简体公版选本。四大名著、蒙学与诸子，目录来自简思阅 public-books 项目。可按章离线。',
                allow_download=True)]
CATEGORIES = ('章回小说', '蒙学', '诸子')
_BOOKS = {
    'xiyouji': ('西游记', '吴承恩', 100, '章回小说'),
    'hongloumeng': ('红楼梦', '曹雪芹', 120, '章回小说'),
    'shuihuzhuan': ('水浒传', '施耐庵', 120, '章回小说'),
    'sanguoyanyi': ('三国演义', '罗贯中', 120, '章回小说'),
    'sanzijing': ('三字经', '王应麟', 1, '蒙学'),
    'baijiaxing': ('百家姓', '佚名', 1, '蒙学'),
    'qianziwen': ('千字文', '周兴嗣', 1, '蒙学'),
    'zengguangxianwen': ('增广贤文', '佚名', 1, '蒙学'),
    'lunyu': ('论语', '孔门弟子', 20, '诸子'),
    'daodejing': ('道德经', '老子', 81, '诸子'),
}
_CARDS = {_BASE + f'books/{slug}.json': slug for slug in _BOOKS}


def _info(url):
    title, author, count, genre = _BOOKS[_CARDS[url]]
    return dict(title=title, author=author, url=url, chapters=count, finished=True,
                genres=[genre], description=f'简思阅 · 简体公版选本 · {genre} · 共 {count} 章')


def search(src, query='', page=1):
    if page != 1:
        return []
    term = key(query)
    rows = []
    for url in _CARDS:
        book = _info(url)
        genre = book['genres'][0]
        if src.get('_category') and src['_category'] != genre:
            continue
        keywords = '四大名著 古典小说' if genre == '章回小说' else ''
        if term in key(' '.join((book['title'], book['author'], genre, keywords, src['name']))):
            rows.append(book)
    return rows


def book_info(src, item):
    url = rules.public_url(item['url'], _BASE)
    if url not in _CARDS:
        raise ValueError('未收录这个公版书目')
    book = _info(url)
    data = rules.load(src, url)
    slug = _CARDS[url]
    if (not isinstance(data, dict) or data.get('name') != book['title']
            or data.get('author') != book['author'] or data.get('tocUrl') != f'{slug}/toc.json'):
        raise ValueError('简思阅书目或版本已变化，请核对原站')
    return book, url, None


def chapters(src, toc, root):
    if toc not in _CARDS:
        raise ValueError('当前版本没有对应的公版目录')
    slug = _CARDS[toc]
    base = _BASE + f'books/{slug}/'
    data = rules.load(src, base + 'toc.json')
    rows = data.get('chapters') if isinstance(data, dict) else None
    if not isinstance(rows, list) or len(rows) != _BOOKS[slug][2]:
        raise ValueError('简思阅目录不完整或版次已变化')
    entries = []
    for i, row in enumerate(rows, 1):
        path = f'chapters/{i:03}.json'
        name = row.get('title') if isinstance(row, dict) else None
        if not isinstance(name, str) or not name.strip() or len(name) > 256 or row.get('url') != path:
            raise ValueError('简思阅章节名称或顺序已变化')
        entries.append(dict(title=name.strip(), url=base + path))
    return entries


def content(src, url):
    part = re.fullmatch(re.escape(_BASE) + r'books/([a-z]+)/chapters/([0-9]{3})\.json', url)
    if not part or part[1] not in _BOOKS or not 1 <= int(part[2]) <= _BOOKS[part[1]][2]:
        raise ValueError('章节不属于这份公版目录')
    data = rules.load(src, url)
    text = data.get('content') if isinstance(data, dict) else None
    if not isinstance(text, str) or not text.strip() or len(text) > rules.MAX_TEXT:
        raise ValueError('此章没有有效的公版正文')
    return text.strip()
