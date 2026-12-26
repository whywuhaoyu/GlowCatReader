"""两位作者的正式短篇书目。保留原题、作者与原版许可，排除外站转载和未核实的同人篇目。"""
import re

from . import source_rules as rules
from .novel_index import key, public_index

_GOLDMAN = 'https://www.davidwgoldman.com/'
_RHAPSODIST = 'https://rhapsodistreviews.wordpress.com/'
SOURCES = [
    dict(id='goldman', kind='goldman', name='David W. Goldman · 科幻短篇', url=_GOLDMAN, allow_download=True,
         note='作者正式发布 · 按篇原文阅读 · 限非商业使用，保留署名，不得改作 · CC BY-NC-ND 3.0 US'),
    dict(id='rhapsodist', kind='rhapsodist', name='Mr. Rhapsodist · 微型小说', url=_RHAPSODIST, allow_download=True,
         note='作者发布的英文短篇选集 · 逐篇确认许可 · 仅非商业使用 · CC BY-NC-SA 3.0'),
]
_COLLECTIONS = {
    'goldman': ('Stories by David W. Goldman', 'David W. Goldman', _GOLDMAN, 'by-nc-nd/3.0/us/'),
    'rhapsodist': ('Flash Fiction · Mr. Rhapsodist', 'Alexander Paul Willging', _RHAPSODIST + 'fiction/', 'by-nc-sa/3.0/'),
}
_GOLDMAN_HTML = {
    'Sentinel_Chickens.html', 'The_Axiom_of_Choice.html', 'The_First_Conquest_of_Earth.html',
    'A_Talent_For_Vanessa.html', 'Invasion_of_the_Pattern_Snatchers.html', "The_Last_Man's_First_Year.html",
    'Reunion.html', 'Radical_Acceptance.html', 'The_Story_of_His_Life.html',
}
# 已逐篇核过的原作。排除作者标作同人、授权标识不全、署名不同或本轮未读到的篇目。
_FLASH = {
    1, 3, 4, 5, 6, 7, 8, 9, 11, 12, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29,
    30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 53, 57, 58, 59,
    60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78,
}


def _allowed(src, address):
    if src['kind'] == 'goldman':
        return address.startswith(_GOLDMAN) and address[len(_GOLDMAN):] in _GOLDMAN_HTML
    entry = re.fullmatch(re.escape(_RHAPSODIST) + r'20\d{2}/[01]\d/[0-3]\d/flashfic-([0-9]{1,3})/', address)
    return bool(entry and not entry[1].startswith('0') and int(entry[1]) in _FLASH)


def _license(src, page):
    # 只核对原站中声明的许可链接。早期页面使用 http 文字链接，不向它发起请求。
    code = _COLLECTIONS[src['kind']][3]
    link = 'creativecommons.org/licenses/' + code
    if not any(re.fullmatch('https?://' + re.escape(link.rstrip('/')) + r'(?:/deed\.en_US|/)?', a.get('href'))
               for a in page.cssselect('a[href]')):
        raise ValueError('本页未找到作者声明的使用许可')
    return 'https://' + link


def _catalog(src):
    _, author, url, _ = _COLLECTIONS[src['kind']]
    root = rules.load(src, url)
    if not hasattr(root, 'cssselect'):
        raise ValueError('未识别到作者公开的故事目录')
    _license(src, root)
    if src['kind'] == 'goldman':
        links = ((a.get('href'), rules.field(a.getparent().getparent(), 'p.story@text').partition('\n')[0])
                 for a in root.cssselect('div.story p.storyLink > a[href$=".html"]'))
    else:
        links = ((a.get('href').rstrip('/') + '/', rules._plain(a))
                 for a in root.cssselect('.entry-content p > a[href*="/flashfic-"]'))
    rows = {}
    for href, title in links:
        try:
            address = rules.public_url(href, url)
        except ValueError:
            continue
        if title and _allowed(src, address):
            rows[address] = dict(title=title[:256], url=address, author=author, description=src['note'])
    if not rows:
        raise ValueError('目前没有找到已核实的原版短篇')
    return rows.values()


def _collection(src):
    title, author, url, _ = _COLLECTIONS[src['kind']]
    return dict(title=title, author=author, url=url, description=src['note'])


def search(src, query='', page=1):
    if page != 1:
        return []
    term = key(query)
    book = _collection(src)
    if not term or term in key(book['title'] + book['author'] + src['name']):
        return [book]
    return [row for row in public_index(src, _catalog).values() if term in key(row['title'])]


def book_info(src, item):
    url = rules.public_url(item['url'], src['url'])
    book = _collection(src)
    if url == book['url']:
        return book, url, _catalog(src)
    if _allowed(src, url):
        story = public_index(src, _catalog).get(url)
        if story:
            return story, url, [story]
    raise ValueError('该链接不是作者正式列出的短篇')


def chapters(src, toc, root):
    return [dict(title=row['title'], url=row['url']) for row in root]


def content(src, url):
    url = rules.public_url(url, src['url'])
    if not _allowed(src, url):
        raise ValueError('该篇不在核准的作者书目内')
    doc = rules.load(src, url)
    _, author, _, _ = _COLLECTIONS[src['kind']]
    if not hasattr(doc, 'cssselect'):
        raise ValueError('没有读到原版故事')
    if src['kind'] == 'goldman':
        # 逐篇保留原站完整的 story-container，包括原始署名、版权和标题。
        pages = doc.cssselect('#story-container')
        if not pages or not pages[0].cssselect('#story-legalese') or len(pages[0].cssselect('p')) < 3:
            raise ValueError('作者的原版署名或正文已变化')
    else:
        pages = doc.cssselect('article .entry-content')
        if not pages:
            raise ValueError('作者的原文地址已变化')
        for element in pages[0].cssselect('.sharedaddy, #jp-post-flair'):
            element.drop_tree()
    license_url = _license(src, pages[0])
    text = rules._plain(pages[0])
    if author not in text or len(text) < 250:
        raise ValueError('未能确认作者署名和正文')
    notice = f'\n\n{author}\n{license_url}\n{url}'
    if len(text) + len(notice) > rules.MAX_TEXT:
        raise ValueError('该篇超过当前支持的阅读长度')
    return text + notice
