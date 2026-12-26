"""协作写作站的公开文字目录。按各站独立维护的原创故事索引在本机匹配。"""
import re
from urllib.parse import urlsplit

from . import source_rules as rules
from .novel_index import key


def _source(key, name, domain, genre, license_version='3.0'):
    return dict(id=key, kind=key, name=name, url=f'https://{domain}.wikidot.com/',
                note=f'{genre} · 仅在线阅读 · CC BY-SA {license_version}（特别标注除外）',
                allow_download=False)


SOURCES = [
    _source('scp-cn', 'SCP 基金会中文站', 'scp-wiki-cn', '科幻、奇幻与怪谈'),
    _source('backrooms-cn', '后室中文维基', 'backrooms-wiki-cn', '悬疑、都市传说与科幻'),
    _source('rule-cn', '规则怪谈档案馆', 'rule-wiki', '规则怪谈与悬疑故事'),
    _source('liminal-cn', '阈限档案', 'liminal-archives-cn', '超现实与奇幻故事', '4.0'),
    _source('wanderers', '流浪者图书馆 · 英文原站', 'wanderers-library', '英文原创奇幻与旅行故事'),
    _source('scp-jp', 'SCP 基金会日本分部', 'scp-jp', '日文原创科幻与怪谈'),
    _source('scp-ko', 'SCP 基金会韩国分部', 'scpko', '韩文原创故事 · 按原站目录分页'),
    _source('scp-en', 'SCP 基金会英文站', 'scp-wiki', '英文原站故事 · 按原站目录分页'),
    _source('scp-vn', 'SCP 基金会越南分部', 'scp-vn', '越南文原创故事 · 按原站目录分页'),
    _source('scp-es', 'SCP 基金会西语分部', 'lafundacionscp', '西班牙文原创故事 · 按标题分页'),
    _source('scp-fr', 'SCP 基金会法国分部', 'fondationscp', '法文原创故事 · 按标题浏览'),
    _source('scp-de', 'SCP 基金会德语分部', 'scp-wiki-de', '德文系列关联故事'),
    _source('scp-th', 'SCP 基金会泰国分部', 'scp-th', '泰文原创故事'),
    _source('scp-pt', 'SCP 基金会葡语分部', 'scp-pt-br', '葡萄牙文原创故事 · 按作者浏览'),
    _source('scp-pl', 'SCP 基金会波兰分部', 'scp-pl', '波兰文原创故事'),
    _source('backrooms-en', '后室英文维基', 'backrooms-wiki', '英文故事 · 按原站标题分页'),
]
_BY_KIND = {src['kind']: src for src in SOURCES}
_TABLE = 'td:first-child > a[href^="/"]'
_LIMINAL = '.list-pages-box p > a[href^="/"]'
# 标题、站内固定目录和文章链接选择器。合集顺序与原站目录一致。
_CATALOGS = {
    'scp-cn': [
        ('流浪者图书馆·中文原创', 'wanderers:the-library-cn', '.list-pages-box li > a[href^="/wanderers:"]'),
    ],
    'wanderers': [
        ('The Journal of Aframos Longjourney', 'the-journal-of-aframos-longjourney',
         'p > a[href]'),
        ('Ocular Haze', 'ocular-haze', '.list-pages-item p > a[href^="/"]'),
        ('The Wanderers’ Library · 原站索引', 'the-index', 'li > a[href^="/"]'),
    ],
    'scp-jp': [('財団 Tales · 日本原创', 'foundation-tales-jp', '.wiki-content-table ' + _TABLE)],
    'scp-ko': [('이야기 허브 · 韩国原创近作', 'foundation-tales-ko', '.tale-title > a[href^="/"]')],
    'scp-en': [('Foundation Tales · 英文故事', 'foundation-tales', '.tale-block .title > a[href^="/"]')],
    'scp-vn': [('Ngoại truyện · 越南原创', 'foundation-tales-vn', '.tale-block .title > a[href^="/"]')],
    'scp-es': [('Relatos · 西语原创', 'relatos-por-titulo', _TABLE)],
    'scp-fr': [('Contes français · 法文原创', 'tales-by-title-fr', 'td:first-child strong a[href^="/"]')],
    'scp-de': [('Geschichten · 德语系列故事', 'scp-de-geschichten',
                '.content-panel > ul > li > ul > li > a[href^="/"]')],
    'scp-th': [('นิยาย · 泰文原创', 'foundation-tales-th', _TABLE)],
    'scp-pt': [('Contos da Lusófona · 葡语原创', 'contos-da-fundacao',
                '.content-panel > ul > li > a:first-child[href^="/"]')],
    'scp-pl': [('Polskie Opowieści · 波兰原创', 'foundation-tales-pl',
                '.content-panel ul > li > strong > a[href^="/"]')],
    'backrooms-en': [('The Backrooms · 英文故事', 'tales', _TABLE)],
    'backrooms-cn': [('后室·中文原创', 'tales-cn', _TABLE), ('后室·译作', 'tales', _TABLE)],
    'rule-cn': [('规则怪谈与故事', 'content-list', '.content-panel li a[href^="/"]')],
    'liminal-cn': [('阈限档案·中文原创', 'tales-cn', _LIMINAL), ('阈限档案·译作', 'tales', _LIMINAL)],
}


PAGED = {'scp-ko', 'scp-en', 'scp-vn', 'scp-es', 'backrooms-en'}


def _catalogs(src):
    site = _BY_KIND.get(src['kind'])
    if not site or src['url'] != site['url']:
        raise ValueError('故事来源与内置站点地址不符')
    return {site['url'] + path: (title, selector) for title, path, selector in _CATALOGS[src['kind']]}


def _collection(src, url):
    known = _catalogs(src)
    if url in known:
        return known[url]
    if src['kind'] in PAGED:
        base, _, number = url.rpartition('/p/')
        if base in known and re.fullmatch(r'[2-9]|[1-9][0-9]{1,3}', number):
            title, selector = known[base]
            return f'{title} · 第 {number} 页', selector
    return None


def _article(src, url):
    address = rules.public_url(url, src['url'])
    path = urlsplit(address)
    # Wikidot 的目录、管理操作及分页链接不能作为单篇正文。
    if (address in _catalogs(src) or path.query or
            not re.fullmatch(r'/(?:(?:wanderers(?::pacdeclassified)?|trimmed|archived|old|alternative|alt|agen):)?[a-zA-Z0-9_-]+', path.path)):
        raise ValueError('需要本站公开故事的正文地址')
    return address


def _item(src, title, url, author=''):
    return dict(title=title[:256], url=url, author=author[:160] or src['name'], description=src['note'])


def _load(src, url):
    root = rules.load(src, url)
    if not hasattr(root, 'cssselect') or not root.cssselect('#page-content'):
        raise ValueError('未找到故事页面，请核对来源与网络连接')
    return root


def _stories(src, page, selector):
    results = {}
    section = page.cssselect('#page-content')[0]
    if src['kind'] == 'backrooms-en':
        # 站内同时提供推荐、按标题及多个题材标签，只有第一个可翻页列表是总目录。
        section = next((box for box in section.cssselect('.list-pages-box') if box.cssselect('.pager')), None)
        if section is None:
            raise ValueError('没有找到英文故事分页目录')
    for anchor in section.cssselect(selector + ':not(.newpage)'):
        if src['kind'] == 'wanderers' and anchor.xpath('ancestor::div[@class="collection" or @class="wl-translations"]'):
            continue
        title = ' '.join(anchor.text_content().split())
        if not title:
            continue
        try:
            address = _article(src, anchor.get('href'))
        except ValueError:
            continue
        if src['kind'] == 'scp-pl' and urlsplit(address).path in ('/galeria-slaw', '/series-archive-pl'):
            continue
        if address in results:
            continue
        # 后室目录的第三列可能是原作者，也可能是译者，原站署名随页面保留。
        users = anchor.xpath('ancestor::tr[1]/td[3]//span[contains(@class,"printuser")]')
        if src['kind'] in {'scp-jp', 'scp-es', 'scp-fr', 'scp-th', 'backrooms-en'}:
            users = anchor.xpath('ancestor::tr[1]/td[2]//span[contains(@class,"printuser")]')
        elif src['kind'] == 'scp-ko':
            users = anchor.xpath('ancestor::div[@class="tale-list-box"][1]//span[contains(@class,"printuser")]')
        author = '、'.join(rules._plain(user) for user in users)
        results[address] = _item(src, title, address, author)
        if len(results) > rules.MAX_CHAPTERS:
            raise ValueError('故事目录超过支持的篇数')
    if not results:
        raise ValueError('未找到可阅读的故事，请稍后重试')
    return results


def _lookup(src, *, term='', address=''):
    results = {}
    error = None
    for url, (title, selector) in _catalogs(src).items():
        if not address and term in key(title + src['name'] + src['note']):
            results[url] = _item(src, title, url)
        if not (term or address):
            continue
        try:
            stories = _stories(src, _load(src, url), selector)
        except ValueError as exc:
            # 合集中有一个目录暂时不可达时，仍保留另一个目录的有效匹配。
            error = exc
            continue
        if address:
            if address in stories:
                return {address: stories[address]}
            continue
        for link, story in stories.items():
            if term in key(story['title']) or (story['author'] != src['name'] and term in key(story['author'])):
                results.setdefault(link, story)
    if not results and error:
        raise error
    return results


def search(src, query='', page=1):
    term = key(query)
    if not term and src['kind'] in PAGED:
        base, = _catalogs(src)
        if page == 1:
            return [dict(_item(src, _catalogs(src)[base][0], base), has_next=True)]
        address = base + f'/p/{page}'
        entry = _collection(src, address)
        if not entry:
            return []
        root = _load(src, address)
        current = root.cssselect('#page-content .pager .current')
        if not any(node.text_content().strip() == str(page) for node in current):
            return []
        stories = _stories(src, root, entry[1])
        more = any(rules.public_url(link.get('href'), base) == base + f'/p/{page + 1}'
                   for link in root.cssselect('#page-content .pager a[href^="/"]'))
        item = _item(src, entry[0], address)
        return [dict(item, latest=f'{len(stories)} 篇', has_next=more)]
    return list(_lookup(src, term=term).values()) if page == 1 else []


def book_info(src, item):
    url = rules.public_url(item['url'], src['url'])
    entry = _collection(src, url)
    if entry:
        return _item(src, entry[0], url), url, _load(src, url)

    # 单篇入架和检查更新都以公开目录核对身份，不信任传入的标题或作者。
    address = _article(src, url)
    story = _lookup(src, address=address).get(address)
    if not story:
        raise ValueError('这篇故事已不在当前公开目录中')
    return story, address, None


def chapters(src, toc_url, root):
    entry = _collection(src, toc_url)
    if not entry:
        return [dict(title='正文', url=_article(src, toc_url))]
    items = _stories(src, root, entry[1])
    return [dict(title=item['title'], url=address) for address, item in items.items()]


def content(src, url):
    page = _load(src, _article(src, url))
    article = page.cssselect('#page-content')[0]
    # 保留故事中的折叠段落、表格及脚注，过滤主题代码、评分控件和导航。
    for element in article.cssselect('[hidden], .page-rate-widget-box, .rate-container, .creditRate, .code, #toc, pre'):
        element.drop_tree()
    for element in article.cssselect('[style]:not(.collapsible-block-unfolded)'):
        if 'display:none' in re.sub(r'\s+', '', element.get('style').lower()):
            element.drop_tree()
    if src['kind'] == 'wanderers':
        for element in article.cssselect('.collection, .wl-translations'):
            element.drop_tree()
    text = rules._plain(article)
    if text and src['kind'] not in {'scp-cn', 'backrooms-cn', 'rule-cn', 'liminal-cn'}:
        text += f"\n\n{src['name']} · {src['note']}\n{url}"
    if not text or len(text) > rules.MAX_TEXT:
        raise ValueError('故事页面没有可阅读的正文或篇幅过长')
    return text
