"""創意漫畫大亂鬥的公开连载、短篇与四格。只读原站目录和按话提供的 XML 图页清单。"""
import re
from urllib.parse import urljoin

from lxml import etree

from . import comic_catalogs, comic_net_sources as net
from .novel_index import key
from .source_rules import document, field, image_url

BASE = 'https://www.weicomic.com/'
SERIES = re.compile(re.escape(BASE) + r'bookcase/([a-zA-Z0-9_-]+)\.htm')
VIEWER = re.compile(re.escape(BASE) + r'comicview-(strcomic|shocomic|4)/([a-zA-Z0-9_-]+)/')
PAGE = re.compile(r'comic/(?:[a-z0-9_-]+/)+[a-z0-9_-][a-z0-9_.-]*\.(?:jpe?g|png|gif|webp)', re.I | re.ASCII)
SHORT = ('c.html', 'cgirl.html')
FOUR_PANEL = ('f.html',)


def _link(base, href):
    try:
        return urljoin(base, href)
    except ValueError:
        return ''


def _genres(card, page):
    # 短篇的分类图标只有“分類”字样，不根据图片文件名推测。连载和四格有可读的标签。
    form = '连载' if page == 'b.html' else '四格' if page in FOUR_PANEL else '短篇'
    badge = field(card, '.genre-badge || .tag-badge')
    labels = [tag if tag.isascii() else key(tag) for tag in re.split(r'[．.、·・/\s]+', badge)
              if 0 < len(tag) <= 16]
    return list(dict.fromkeys([*labels[:6], form]))


def _catalog(src, pages):
    # 连载、短篇和少女短篇的列表均提供署名，部分旧作品的 XML 仍沿用了其他漫画的标题和作者。
    if src['url'] != BASE:
        raise ValueError('创意漫画来源地址异常')
    loaded = False
    for page in pages:
        try:
            root = document(net.request(src, BASE + page))
        except ValueError:
            # 某个分类暂不可用时仍可浏览其余分类，不能吞掉来源停用或切库信号。
            if src.get('_guard'):
                src['_guard']()
            if not loaded and page == pages[-1]:
                raise
            continue
        loaded = True
        for card in root.cssselect('article.comic-card'):
            url = _link(BASE, field(card, 'a.card-cover@href'))
            rating = 'unknown'
            if page == 'b.html':
                if not SERIES.fullmatch(url):
                    continue
                label = re.sub(r'\s+', '', field(card, '.card-footer'))
                if label == '適合一般老少觀賞':
                    rating = 'general'
                elif label not in ('', '本漫畫為女性向作品'):
                    # 连载页还会提示年龄、暴力或其他不适宜内容。未识别的新提示也留在原站。
                    continue
            else:
                viewer = VIEWER.fullmatch(url)
                four = page in FOUR_PANEL
                if not viewer or viewer[1] != ('4' if four else 'shocomic'):
                    continue
                label = re.sub(r'\s+', '', field(card, '.card-warning'))
                if label == '本漫畫適合一般老少觀賞':
                    rating = 'general'
                elif four or label:
                    continue
            title = field(card, '.card-title')
            author = re.sub(r'^作者\s*[:：]\s*', '', field(card, '.author'))
            if title and author:
                yield net.entry(title, url, 'series', author=author[:160], rating=rating, genres=_genres(card, page),
                                description=field(card, '.card-desc')[:3000])


def search(src, query=''):
    return comic_catalogs.chinese_books(src, _catalog(src, ('b.html', *SHORT, *FOUR_PANEL)), query)


def episodes(src, item):
    url = item['url']
    series, viewer = SERIES.fullmatch(url), VIEWER.fullmatch(url)
    if not series and not (viewer and viewer[1] in ('shocomic', '4')):
        raise ValueError('创意漫画作品地址无效')
    # 入架接口只传标题和地址。以原站卡片恢复署名，丢弃已撤下的作品。
    pages = ('b.html',) if series else FOUR_PANEL if viewer[1] == '4' else SHORT
    book = next((b for b in _catalog(src, pages) if b['url'] == url), None)
    if not book:
        raise ValueError('原站目录中未找到这部作品或作者署名')
    item.update(book)
    if not series:
        links = images(src, item)
        return [net.entry(book['title'], url, 'images', images=links, count=len(links))]

    # 原站表格里有重复的占位链接和指向其他作品的链接。只保留本作带集数的章节。
    chapters = {}
    root = document(net.request(src, url))
    for href in root.xpath('//a[@href]/@href'):
        link = _link(url, href)
        chapter = VIEWER.fullmatch(link)
        if chapter and chapter[1] == 'strcomic':
            number = re.fullmatch(re.escape(series[1]) + r'[a-zA-Z_-]*([0-9]{1,5})', chapter[2])
            if number:
                index = int(number[1])
                chapters.setdefault(index, net.entry(f'第 {index} 话', link, 'weicomic'))
    if not chapters:
        raise ValueError('这部连载没有可阅读的章节')
    return [chapters[n] for n in sorted(chapters)]


def images(src, episode):
    viewer = VIEWER.fullmatch(episode['url'])
    if src['url'] != BASE or not viewer:
        raise ValueError('创意漫画章节地址无效')
    url = f'{BASE}{viewer[1]}/{viewer[2]}.xml'
    try:
        root = net.xml_root(net.request(src, url))
    except etree.XMLSyntaxError:
        raise ValueError('原站漫画图页清单格式无效') from None
    if root.tag != '漫畫' or root.getroottree().docinfo.doctype:
        raise ValueError('原站漫画图页清单格式无效')
    pages = root.findall('./漫畫內容區/頁')
    if not 0 < len(pages) <= 5000:
        raise ValueError('漫画没有图片或单话超过 5000 页')
    result = []
    for page in pages:
        path = page.get('圖片', '')
        if not PAGE.fullmatch(path):
            raise ValueError('漫画图片地址不在原站允许的图页目录中')
        result.append(image_url(src, url, path))
    return result
