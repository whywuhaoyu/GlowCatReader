"""四个中文协作写作站的公开文字目录。关键词只在本机匹配。"""
import re
from urllib.parse import urlsplit

from . import source_rules as rules


def _source(key, name, domain, genre, license_version='3.0'):
    return dict(id=key, kind=key, name=name, url=f'https://{domain}.wikidot.com/',
                note=f'{genre} · 仅在线阅读 · CC BY-SA {license_version}（特别标注除外）',
                allow_download=False)


SOURCES = [
    _source('scp-cn', 'SCP 基金会中文站', 'scp-wiki-cn', '科幻、奇幻与怪谈'),
    _source('backrooms-cn', '后室中文维基', 'backrooms-wiki-cn', '悬疑、都市传说与科幻'),
    _source('rule-cn', '规则怪谈档案馆', 'rule-wiki', '规则怪谈与悬疑故事'),
    _source('liminal-cn', '阈限档案', 'liminal-archives-cn', '超现实与奇幻故事', '4.0'),
]
_BY_KIND = {src['kind']: src for src in SOURCES}
_TABLE = 'td:first-child > a[href^="/"]'
_LIMINAL = '.list-pages-box p > a[href^="/"]'
# 标题、站内固定目录和文章链接选择器。合集顺序与原站目录一致。
_CATALOGS = {
    'scp-cn': [
        ('流浪者图书馆·中文原创', 'wanderers:the-library-cn', '.list-pages-box li > a[href^="/wanderers:"]'),
    ],
    'backrooms-cn': [('后室·中文原创', 'tales-cn', _TABLE), ('后室·译作', 'tales', _TABLE)],
    'rule-cn': [('规则怪谈与故事', 'content-list', '.content-panel li a[href^="/"]')],
    'liminal-cn': [('阈限档案·中文原创', 'tales-cn', _LIMINAL), ('阈限档案·译作', 'tales', _LIMINAL)],
}


def _catalogs(src):
    site = _BY_KIND.get(src['kind'])
    if not site or src['url'] != site['url']:
        raise ValueError('故事来源与内置站点地址不符')
    return {site['url'] + path: (title, selector) for title, path, selector in _CATALOGS[src['kind']]}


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
    for anchor in page.cssselect('#page-content ' + selector + ':not(.newpage)'):
        title = ' '.join(anchor.text_content().split())
        if not title:
            continue
        try:
            address = _article(src, anchor.get('href'))
        except ValueError:
            continue
        if address in results:
            continue
        # 后室目录的第三列可能是原作者，也可能是译者，原站署名随页面保留。
        users = anchor.xpath('ancestor::tr[1]/td[3]//span[contains(@class,"printuser")]')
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
        if not address and term in (title + src['name'] + src['note']).casefold():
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
            if term in story['title'].casefold() or (story['author'] != src['name'] and term in story['author'].casefold()):
                results.setdefault(link, story)
    if not results and error:
        raise error
    return results


def search(src, query='', page=1):
    if page != 1:
        return []
    return list(_lookup(src, term=query.strip().casefold()).values())


def book_info(src, item):
    url = rules.public_url(item['url'], src['url'])
    catalogs = _catalogs(src)
    if url in catalogs:
        return _item(src, catalogs[url][0], url), url, _load(src, url)

    # 单篇入架和检查更新都以公开目录核对身份，不信任传入的标题或作者。
    address = _article(src, url)
    story = _lookup(src, address=address).get(address)
    if not story:
        raise ValueError('这篇故事已不在当前公开目录中')
    return story, address, None


def chapters(src, toc_url, root):
    catalogs = _catalogs(src)
    if toc_url not in catalogs:
        return [dict(title='正文', url=_article(src, toc_url))]
    items = _stories(src, root, catalogs[toc_url][1])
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
    text = rules._plain(article)
    if not text or len(text) > rules.MAX_TEXT:
        raise ValueError('故事页面没有可阅读的正文或篇幅过长')
    return text
