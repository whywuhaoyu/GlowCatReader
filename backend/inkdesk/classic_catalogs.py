"""中文名著、现代文学和青空文库。作品索引与正文分开，打开目录时再取原站内容。"""
import csv
from io import BytesIO, TextIOWrapper
from urllib.parse import quote, urljoin
from zipfile import BadZipFile, ZipFile
import re

from . import comic_net_sources as net, source_rules as rules
from .novel_index import indexed_book, key, page_of, public_index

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

_LUXUN = {
    '03': '呐喊', '04': '彷徨', '05': '野草', '06': '朝花夕拾', '07': '故事新编', '25': '中国小说史略',
    '01': '坟', '02': '热风', '08': '华盖集', '09': '华盖集续编', '10': '华盖集续编补编',
    '11': '而已集', '12': '三闲集', '13': '二心集', '14': '南腔北调集', '15': '伪自由书',
    '16': '准风月谈', '17': '花边文学', '18': '且介亭杂文', '19': '且介亭杂文二集',
    '20': '且介亭杂文末编', '21': '且介亭杂文附集', '22': '集外集', '23': '集外集拾遗',
    '24': '集外集拾遗补编', '26': '中国小说的历史的变迁', '27': '汉文学史纲要',
    '28': '古籍序跋集', '29': '译文序跋集', '30': '鲁迅诗集',
}
LUXUN_CATEGORIES = {
    '小说集': ('03', '04', '07'), '散文与散文诗': ('05', '06'), '诗集': ('30',),
    '杂文': ('01', '02', *(f'{n:02d}' for n in range(8, 22))), '文史研究': ('25', '26', '27'),
    '集外文字与序跋': ('22', '23', '24', '28', '29'),
}
AOZORA_CATEGORIES = ('中文译名精选', '公开作品书目', '夏目漱石', '太宰治', '宫泽贤治', '芥川龙之介', '中岛敦', '江户川乱步')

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
            catalog = 'index.htm' if number == '02' else '000.htm'
            yield dict(title=title, author='鲁迅', url=urljoin(src['url'], number + '/' + catalog),
                       description=src['note'])
    else:
        for chinese, title, author, card in _AOZORA:
            yield dict(title=chinese+' · '+title, author=author, url=urljoin(src['url'], card+'.html'),
                       description=src['note'])


def _aozora_index(src):
    # 青空文库专供检索的单一 CSV。只取官方标记为著作权已到期且提供 XHTML 的条目。
    raw = net.request(src, urljoin(src['url'], '/index_pages/list_person_all_extended.zip'))
    try:
        with ZipFile(BytesIO(raw)) as bundle:
            listing, = bundle.infolist()
            if listing.filename != 'list_person_all_extended.csv' or listing.file_size > 32 * 1024 * 1024:
                raise ValueError('青空文库书目包的格式或大小已变化')
            with bundle.open(listing) as stream, TextIOWrapper(stream, encoding='cp932', errors='replace') as file:
                for row in csv.DictReader(file):
                    card = row['図書カードURL']
                    if (row['作品著作権フラグ'] != 'なし' or row['役割フラグ'] != '著者'
                            or not row['XHTML/HTMLファイルURL'] or not _card_link(src, card)):
                        continue
                    author = (row['姓'] + row['名']).strip()
                    title = '　'.join(filter(None, (row['作品名'], row['副題'])))
                    if title:
                        yield dict(title=title[:256], author=author[:160], url=card, description=src['note'],
                                   updated=row['最終更新日'], _match=key(' '.join((
                                       title, author, row['作品名読み'], row['姓読み'], row['名読み'], row['原題'],
                                       row['姓ローマ字'], row['名ローマ字']))))
    except (BadZipFile, csv.Error, RuntimeError, KeyError, TypeError, ValueError):
        raise ValueError('无法读取青空文库公开书目，请稍后重试') from None


def _card_link(src, url):
    return bool(url and re.fullmatch(re.escape(src['url']) + r'\d{6}/card\d{1,8}\.html', url))


def _aozora_search(src, term, page):
    all_cards = src.get('_category') == '公开作品书目'
    picks = list(_index(src))
    if not term and page == 1 and not all_cards:
        # 首屏保留读者熟悉的中文译名。继续浏览时才按需取约 2 MB 的官方书目压缩包。
        return [dict(item, has_next=True) for item in picks]
    famous = {item['url']: item for item in picks}
    if term and any(term == key(chinese) or len(term) >= 2 and term in key(chinese) for chinese, *_ in _AOZORA):
        return [item for item in picks if term in key(item['title'])] if page == 1 else []
    # 中文常见译名也可以找到同一作者的其他青空作品。
    for chinese, japanese in (('芥川龙之介', '芥川竜之介'), ('芥川龍之介', '芥川竜之介'),
                              ('宫泽贤治', '宮沢賢治'), ('中岛敦', '中島敦'), ('江户川乱步', '江戸川乱歩')):
        if term == key(chinese):
            term = key(japanese)
            break
    rows = public_index(src, _aozora_index).values()
    found = [row for row in rows if (term and term in row['_match']) or (not term and (all_cards or row['url'] not in famous))]
    found.sort(key=lambda row: row['updated'], reverse=True)
    page_rows = page_of(found, page if term or all_cards else page - 1)
    return [dict({k: v for k, v in row.items() if k != '_match'}, **famous.get(row['url'], {})) for row in page_rows]


# 民国专题支持原站分页。其余四个专题在本次核验中各为独立单页。
TOPICS = (('古典小说', 'sida-mingzhu'), ('课本古文', 'keben-guwen'), ('四书五经', 'jingdian'),
           ('史学名著', 'shi-ji'), ('民国名家', 'minguo-mingjia'))


ERAS = {
    '先秦精选': 'xianqin', '秦汉精选': 'han', '魏晋南北朝精选': 'weijin', '隋唐五代精选': 'sui-tang',
    '宋辽金精选': 'song', '元代精选': 'yuan', '明代精选': 'ming', '清代精选': 'qing', '民国精选': 'minguo',
}


def _liber_entry(src, link, title, author, more=False):
    url = rules.public_url(link.get('href'), src['url'])
    if title and re.fullmatch(re.escape(src['url']) + r'shu/[0-9]+-[a-z0-9]+/?', url):
        return dict(title=title[:256], author=author[:160], url=url, description=src['note'], has_next=more)


def _liber_era(src, era, page):
    if page != 1:
        return []
    root = rules.load(src, urljoin(src['url'], 'chaodai/' + ERAS[era]))
    result = {}
    for card in root.cssselect('main a.bcard[href^="/zh-hans/shu/"]'):
        entry = _liber_entry(src, card, rules.field(card, '.title@text'), rules.field(card, '.au@text'))
        if entry:
            result[entry['url']] = entry
    if not result:
        raise ValueError('暂未读到该朝代的精选书目')
    return list(result.values())


def _liber_author(src, root, query):
    # 仅在书库返回同名作者时访问其公开资料页。先取原站排首位的同名档案，避免跨人混合。
    for link in root.cssselect('main a.acard[href^="/zh-hans/zuozhe/"]'):
        name = rules.field(link, 'strong@text')
        if not name or key(name) != key(query):
            continue
        address = rules.public_url(link.get('href'), src['url'])
        if not re.fullmatch(re.escape(src['url']) + r'zuozhe/[a-z0-9-]+/?', address):
            continue
        page = rules.load(src, address)
        if key(rules.field(page, 'main h1@text')) != key(name):
            raise ValueError('作者档案与检索结果不符')
        for work in page.cssselect('main ul.works a[href^="/zh-hans/shu/"]'):
            item = _liber_entry(src, work, rules._plain(work), name)
            if item:
                yield item
        break


def _liber_search(src, query, page):
    if query in ERAS:
        return _liber_era(src, query, page)
    topic = dict(TOPICS).get(query)
    if query and not topic:
        address = 'sousuo?q=' + quote(query, safe='')
    else:
        if topic and page > 1 and topic != 'minguo-mingjia':
            return []
        topic = topic or TOPICS[min(page, len(TOPICS)) - 1][1]
        remote_page = page if query else max(1, page - len(TOPICS) + 1)
        address = 'zhuanti/' + topic + (f'?page={remote_page}' if remote_page > 1 else '')
    base = urljoin(src['url'], address)
    root = rules.load(src, base)
    if not hasattr(root, 'cssselect'):
        raise ValueError('未能获取简体书库的公开书目')
    has_next = bool(topic and (
        (not query and page < len(TOPICS)) or
        root.cssselect(f'a[href^="/zh-hans/zhuanti/{topic}?page={remote_page + 1}"]')))
    result = {}
    for link in root.cssselect('a[href^="/zh-hans/shu/"]'):
        if not topic:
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
        item = _liber_entry(src, link, title, author, has_next)
        if item:
            result[item['url']] = item
    if not result and not root.cssselect('main'):
        raise ValueError('未能识别简体书库目录，请核对原站访问条件')
    if topic:
        return list(result.values())
    try:
        for item in _liber_author(src, root, query):
            result[item['url']] = item
    except ValueError:
        if not result or page > 1:
            raise
        if src.get('_guard'):
            src['_guard']()
    return page_of(list(result.values()), page)


def search(src, query='', page=1):
    term = query.strip()
    if not key(term) or len(key(term)) > 1 and key(term) in key(src['name']):
        term = ''
    category = src.get('_category')
    if src['kind'] == 'libershelf':
        return _liber_search(src, category or term, page)
    if src['kind'] == 'aozora':
        if category == '中文译名精选':
            return list(_index(src)) if page == 1 else []
        if category == '公开作品书目':
            return _aozora_search(src, '', page)
        return _aozora_search(src, key(category or term), page)
    if page != 1:
        return []
    volumes = LUXUN_CATEGORIES.get(category, _LUXUN)
    return [b for b in _index(src) if b['url'].split('/')[-2] in volumes and key(term) in key(b['title'] + b['author'])]


def book_info(src, item):
    url = rules.public_url(item['url'],src['url'])
    if src['kind'] == 'libershelf':
        if not re.fullmatch(re.escape(src['url'])+r'shu/[0-9]+-[a-z0-9]+/?',url):
            raise ValueError('无效的简体书库作品地址')
        root = rules.load(src, url)
        info = dict(item, description=src['note'])
        title = rules.field(root, 'h1.t-h1@text')
        if title:
            info['title'] = title[:256]
            author = rules.field(root, 'p.meta > :first-child@text')
            if author:
                info['author'] = author[:160]
            facts = rules.field(root, 'p.book-facts@text')
            if facts:
                info['description'] = (facts + '\n' + src['note'])[:3000]
        return info, url, root
    else:
        info = next((b for b in _index(src) if b['url']==url), None)
        if not info and src['kind'] == 'aozora' and _card_link(src, url):
            info = indexed_book(src, _aozora_index, url)
        if not info:
            raise ValueError('这部作品不在当前书源的选集内')
    return info, url, rules.load(src,url)


def chapters(src, toc, root):
    kind = src['kind']
    if kind == 'aozora':
        if not _card_link(src, toc):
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
        folder = toc.rsplit('/', 1)[0]
        path = re.escape(folder) + (r'/[0-9]{3}\.htm' if folder.endswith('/02') else r'/(?!000)[0-9]{3}\.htm')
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
        entry = re.fullmatch(re.escape(src['url'])+r'(\d{2})/(\d{3})\.htm', url)
        if not entry or entry[1] not in _LUXUN or entry[2] == '000' and entry[1] != '02':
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
