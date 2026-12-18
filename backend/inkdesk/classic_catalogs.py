"""中文名著、现代文学和青空文库。作品索引与正文分开，打开目录时再取原站内容。"""
from urllib.parse import quote, urljoin
import re

from . import comic_net_sources as net, source_rules as rules

SOURCES = [
    dict(id='libershelf', kind='libershelf', name='LiberShelf 简体书库',
         url='https://libershelf.org/zh-hans/', allow_download=False,
         note='简体中文 · 古典小说、民国名家 · 支持站内搜索 · 维基文库贡献者 · CC BY-SA 4.0'),
    dict(id='luxun', kind='luxun', name='鲁迅文集',
         url='https://www.marxists.org/chinese/reference-books/luxun/', allow_download=False,
         note='中文马克思主义文库 · 小说、散文与文学史 · 仅在线'),
    dict(id='aozora', kind='aozora', name='青空文库', url='https://www.aozora.gr.jp/cards/',
         allow_download=False, note='日文原著 · 支持中文译名检索 · 保留录入与校对署名'),
]

_LUXUN = {'03':'呐喊', '04':'彷徨', '05':'野草', '06':'朝花夕拾', '07':'故事新编', '25':'中国小说史略'}
# 卡片编号是青空文库的作品标识。正文文件名随校订改变，以原站卡片的 XHTML 链接为准。
_AOZORA = [
    ('银河铁道之夜', '銀河鉄道の夜', '宫泽贤治', '000081/card456'),
    ('人间失格', '人間失格', '太宰治', '000035/card301'),
    ('罗生门', '羅生門', '芥川龙之介', '000879/card127'),
    ('我是猫', '吾輩は猫である', '夏目漱石', '000148/card789'),
    ('山月记', '山月記', '中岛敦', '000119/card624'),
    ('要求太多的餐馆', '注文の多い料理店', '宫泽贤治', '000081/card43754'),
    ('风之又三郎', '風の又三郎', '宫泽贤治', '000081/card462'),
    ('心', 'こころ', '夏目漱石', '000148/card773'),
    ('少爷', '坊っちゃん', '夏目漱石', '000148/card752'),
    ('奔跑吧，梅勒斯', '走れメロス', '太宰治', '000035/card1567'),
    ('斜阳', '斜陽', '太宰治', '000035/card1565'),
    ('蜘蛛之丝', '蜘蛛の糸', '芥川龙之介', '000879/card92'),
    ('竹林中', '藪の中', '芥川龙之介', '000879/card179'),
]


def _index(src):
    if src['kind'] == 'luxun':
        for number, title in _LUXUN.items():
            yield dict(title=title, author='鲁迅', url=urljoin(src['url'], number+'/000.htm'),
                       description=src['note'])
    else:
        for chinese, title, author, card in _AOZORA:
            yield dict(title=chinese+' · '+title, author=author, url=urljoin(src['url'], card+'.html'),
                       description=src['note'])


def _liber_search(src, query):
    if query:
        address = 'sousuo?q=' + quote(query, safe='')
    else:
        address = 'zhuanti/sida-mingzhu'
    base = urljoin(src['url'], address)
    root = rules.load(src, base)
    result = {}
    for link in root.cssselect('a[href^="/zh-hans/shu/"]'):
        if query:
            title = rules.field(link, 'h3@text')
            container = link.getparent() if 'best-t' in link.classes else link
        else:
            if 'title' not in link.classes:
                continue
            title = rules._plain(link)
            container = link.getparent()
        if not title:
            continue
        author = rules.field(container, '.t-sm@text').split(' · ')[0]
        address = rules.public_url(link.get('href'),base)
        result[address] = dict(title=title[:256], author=author[:160], url=address, description=src['note'])
    return list(result.values())[:100]


def search(src, query='', page=1):
    if page != 1:
        return []
    term = query.strip()
    if src['kind'] == 'libershelf':
        return _liber_search(src, '' if term and term.casefold() in src['name'].casefold() else term)
    return [b for b in _index(src) if term.casefold() in (b['title']+b['author']+src['name']).casefold()]


def book_info(src, item):
    url = rules.public_url(item['url'],src['url'])
    if src['kind'] == 'libershelf':
        if not re.fullmatch(re.escape(src['url'])+r'shu/[0-9]+-[a-z0-9]+/?',url):
            raise ValueError('无效的简体书库作品地址')
        info = dict(item, description=src['note'])
    else:
        info = next((b for b in _index(src) if b['url']==url), None)
        if not info:
            raise ValueError('这部作品不在当前书源的选集内')
    return info, url, rules.load(src,url)


def chapters(src, toc, root):
    kind = src['kind']
    if kind == 'aozora':
        if not any(b['url']==toc for b in _index(src)):
            raise ValueError('未找到对应的青空文库作品卡')
        if not root.cssselect('a[href*="files/"][href$=".html"]'):
            raise ValueError('原站暂未提供可阅读的 XHTML 版本')
        # 以稳定的作品卡作为单篇章节标识，不把当前校订文件名当作进度键。
        return [dict(title='正文 · 日文原版',url=toc)]
    if kind == 'libershelf':
        links = root.cssselect('.toc-list a.nm') or root.cssselect('.ctas a.main')
        path = re.escape(toc.rstrip('/').replace('/shu/', '/du/'))+r'/[0-9]+/?'
    else:
        links = root.cssselect('td:not([class]) a[href]')
        path = re.escape(toc.rsplit('/',1)[0])+r'/(?!000)[0-9]{3}\.htm'
    result = {}
    for a in links:
        url = rules.public_url(a.get('href'),toc)
        if not re.fullmatch(path,url):
            continue
        title = rules._plain(a)
        if title:
            result[url] = dict(title='正文' if title=='从头开始读' else title[:256],url=url)
    if not result or len(result)>rules.MAX_CHAPTERS:
        raise ValueError('未能识别原站目录，请核对该作品当前的阅读入口')
    return list(result.values())


def _aozora(src, url):
    _, card, root = book_info(src,{'url':url})
    chapters(src,card,root)
    path = root.cssselect('a[href*="files/"][href$=".html"]')[0].get('href')
    address = rules.public_url(path,card)
    prefix = card.rsplit('/',1)[0]+'/files/'
    if not re.fullmatch(re.escape(prefix)+r'[\w.-]+\.html',address):
        raise ValueError('原站正文地址和作品卡不匹配')
    raw = net.request(src,address)
    # 青空文库旧版 XHTML 用 Shift_JIS，先解码再交给纯文本提取。
    enc = 'cp932' if re.search(br'(?i)shift[-_]jis',raw[:1500]) else 'utf-8-sig'
    source = raw.decode(enc).strip()
    if source.startswith('<?xml'):
        source = source.partition('?>')[2]
    doc = rules.document(source.encode('utf-8'))
    for x in doc.cssselect('rt, rp'):
        x.drop_tree()
    body = doc.cssselect('.main_text')
    if not body:
        raise ValueError('青空文库本篇缺少正文')
    return body+doc.cssselect('.bibliographical_information')


def content(src, url):
    url = rules.public_url(url,src['url'])
    if src['kind'] == 'aozora':
        rows = _aozora(src,url)
    elif src['kind'] == 'luxun':
        if not re.fullmatch(re.escape(src['url'])+r'(?:0[3-7]|25)/(?!000)\d{3}\.htm',url):
            raise ValueError('无效的文集章节地址')
        rows = rules.load(src,url).xpath('//td[not(@class) and not(ancestor::td[not(@class)])]')
    else:
        if not re.fullmatch(re.escape(src['url'])+r'du/\d+-[a-z0-9]+/\d+/?',url):
            raise ValueError('无效的简体书库章节地址')
        doc = rules.load(src,url)
        rows = doc.cssselect('article .r-text')
        if rows:
            rows.extend(doc.cssselect('article .attr'))
    text = '\n'.join(s for x in rows if (s:=rules._plain(x)))
    if not text or len(text)>rules.MAX_TEXT:
        raise ValueError('原站章节内容为空或过长')
    return text
