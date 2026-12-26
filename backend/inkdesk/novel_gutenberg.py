"""古腾堡计划中文古典原著。只从官方列出的 PGLAF 镜像按需读取逐书权利记录及原版文本。"""
from collections import OrderedDict
from hashlib import sha256
import re
from threading import Lock
import time
from typing import NamedTuple

from lxml import etree

from . import comic_net_sources as net, source_rules as rules
from .novel_index import key, page_of


_LANDING = 'https://www.gutenberg.org/ebooks/'
_MIRROR = 'https://gutenberg.pglaf.org/cache/epub/'
SOURCES = [dict(id='gutenberg-zh', kind='gutenberg-zh', name='古腾堡计划 · 中文古典小说',
                url=_LANDING, domains='gutenberg.pglaf.org', allow_download=True,
                note='精选古典原著 · PGLAF 官方镜像 · 美国公版，请核对所在地规则 · 完整许可随书保留')]
_NS = {'d': 'http://purl.org/dc/terms/', 'p': 'http://www.gutenberg.org/2009/pgterms/',
       'r': 'http://www.w3.org/1999/02/22-rdf-syntax-ns#'}
_CHAPTER = re.compile(r'^[^\S\n]*第?[^\S\n]*([零〇○一二三四五六七八九十百廿卅0-9０-９]{1,8})[^\S\n]*'
                      r'[回囘迴](?=[\s:：、]|$)[^\n]{0,95}$', re.M)
_LICENSE_PART = '?part=license'
_LICENSE_TITLE = '原版完整许可'
# 随书英文许可从 START: FULL LICENSE 至文件结尾。变更后须复核条款，不能套用旧版。
_LICENSE_DIGESTS = {
    '1ca70c897f6521114f9035c68740ef2fb07ec0c70c909602adaafc603a759400',
}


class Edition(NamedTuple):
    title: str
    original: str
    author: str
    creator: str
    category: str
    count: int
    digest: str


# 依据官方机器书目和逐书 RDF 审核。固定原版两处标记之间的完整文本，避免换入现代译注或同名异版。
_BOOKS = {
    '23850': Edition('老残游记', '老殘遊記', '刘鹗', 'Liu, E', '世情与讽刺', 20,
                     '4dfceb09f985ddc8d8b96ba288c1004b733a0dd6ffc315ef4205c7a950cf3f67'),
    '23818': Edition('镜花缘', '鏡花緣', '李汝珍', 'Li, Ruzhen', '神魔与传奇', 100,
                     '428a8287d8779871fdd5d20d4e8f8af3c81006f4586e73ef7b8b627170a9ceea'),
    '23962': Edition('西游记', '西遊記', '吴承恩', "Wu, Cheng'en", '神魔与传奇', 100,
                     'b82376f0005f85535276b6a48fb98ea10f55de2060b270e87dd633ead04dcad1'),
    '23950': Edition('三国演义', '三國志演義', '罗贯中', 'Luo, Guanzhong', '历史演义', 120,
                     'cbd24f76abe2318b32617cd9660b3ad2f2c91ad8416a97d76724ec6cb082bd2b'),
    '23835': Edition('隋唐演义', '隋唐演義', '褚人获', 'Chu, Renhu, active 1675-1695', '历史演义', 100,
                     '9106714a34b56a7b473cd3be678a51fb29d367068dac14a62511f7f88d286cdd'),
    '23842': Edition('杨家将', '楊家將', '熊大木', 'Xiong, Damu, active 16th century', '历史演义', 50,
                     'af8a9ad6ec443d2885510a8390b885d1ec2af21e823ec0514320df6b42ac441f'),
    '24099': Edition('二十年目睹之怪现状', '二十年目睹之怪現狀', '吴趼人', 'Wu, Jianren', '世情与讽刺', 108,
                     '36bed1e7b135bc089906949428df6b27b718c62657f3787aaab56c7d559d500e'),
    '24264': Edition('红楼梦', '紅樓夢', '曹雪芹', 'Cao, Xueqin', '世情与讽刺', 120,
                     '6164c43cb8fe60f4dca81a1cec900eef472ebe175208e2b8c2ae44db2f643200'),
    '25128': Edition('孽海花', '孽海花', '曾朴', 'Zeng, Pu', '世情与讽刺', 35,
                     'c3fd8aa4f0b429da72aaf128c01f8fed100495db43d381e360015ea005f21220'),
    '25217': Edition('水浒后传', '水滸後傳', '陈忱', 'Chen, Chen', '历史演义', 40,
                     '5c435bb4c88742adbf14eada499671ac32defface9003ace1a9734f66c6aa66c'),
    '25229': Edition('飞龙全传', '飛龍全傳', '吴璿', 'Wu, Xuan, active 18th century', '历史演义', 60,
                     '4df3891e6b8e7e3476724e78265d51c29274fbd4592302fd7257d50954465099'),
    '25243': Edition('海游记', '海遊記', '无根子', 'Wugenzi, active 1573', '神魔与传奇', 30,
                     '0872ccd8ee88cc5376a9915da08b13e5b1d8ac21d7063dcd4fe9eb4144111c2f'),
    '25248': Edition('平妖传', '平妖傳', '罗贯中', 'Luo, Guanzhong', '神魔与传奇', 20,
                     'ef1ef6d59df28691757bdcc5a2d8446b3d302ff36482dabe5336bb3ebcae2e50'),
    '25376': Edition('三侠五义', '三俠五義', '石玉昆', 'Shi, Yukun, active 19th century', '侠义公案', 120,
                     'd288effa7a1a96b1b76c83147a955f2f8274a6403c002c99467ee73ddd8909f2'),
    '27145': Edition('残唐五代史演义传', '殘唐五代史演義傳', '罗贯中', 'Luo, Guanzhong', '历史演义', 60,
                     'f8cc6ec0278f7666b3eca63b3c0ffd31ea4313526f8511a310e1965a1c9b4204'),
    '29032': Edition('海国春秋', '海國春秋', '汪寄', 'Wang, Ji', '神魔与传奇', 40,
                     'd2492224ce00eee368cbcaaaff498f5ce78133955ba58d25c184c1e0a603eada'),
    '23863': Edition('水浒传', '水滸傳', '施耐庵', "Shi, Nai'an", '历史演义', 70,
                     '7ff239f3875bc99eb63ff5a072d1bbe8f3558cecb283e12702fbf29d0108138d'),
    '25362': Edition('搜神记', '搜神記', '干宝', 'Gan, Bao, active 317-322', '笔记小说', 20,
                     '0b75131138339ba697904395798b003b755fa445000cc6bfff08ae2d3f8a40ef'),
    '24047': Edition('世说新语', '世說新語', '刘义庆', 'Liu, Yiqing', '笔记小说', 36,
                     '34d2666c46b1212e037394cd578b035228473982abaa246caa6fb966aab6884d'),
    '25327': Edition('儿女英雄传', '兒女英雄傳', '文康', 'Wenkang, active 1842-1851', '侠义公案', 40,
                     'b113c8f0c17960a990d677d2a5947cc21638dbd4733433a42a28a38adbb81b0c'),
}
CATEGORIES = tuple(dict.fromkeys(e.category for e in _BOOKS.values()))


def _item(number):
    e = _BOOKS[number]
    unit = {'24047': '篇', '25362': '卷'}.get(number, '回')
    return dict(title=e.title, author=e.author, genres=[e.category], url=_LANDING + number,
                description=f'{e.original} · {e.count} {unit} · 原站书号 {number} · {SOURCES[0]["note"]}')


def search(src, query='', page=1):
    group = src.get('_category')
    term = key(query)
    rows = [_item(number) for number, e in _BOOKS.items() if (not group or group == e.category)
            and term in key(' '.join((e.title, e.original, e.author, number, e.category, src['name'])))]
    return page_of(rows, page, 12)


def _number(url):
    if not isinstance(url, str) or not url.startswith(_LANDING) or url[len(_LANDING):] not in _BOOKS:
        raise ValueError('这部作品不在已核对的古腾堡中文版本中')
    return url[len(_LANDING):]


def license_url(book_url):
    _number(book_url)
    return book_url + _LICENSE_PART


def _verify_rdf(raw, number, edition):
    try:
        doc = etree.fromstring(raw, etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True,
                                                   remove_comments=True, remove_pis=True))
    except etree.XMLSyntaxError:
        raise ValueError('无法核对古腾堡版本权利记录') from None
    records = doc.findall('p:ebook', _NS)
    if doc.getroottree().docinfo.doctype or doc.tag != '{' + _NS['r'] + '}RDF' or len(records) != 1:
        raise ValueError('镜像没有提供有效的单书 RDF 记录')
    book = records[0]
    if (book.get('{' + _NS['r'] + '}about') != 'ebooks/' + number
            or book.xpath('d:title/text()', namespaces=_NS) != [edition.original]
            or book.xpath('d:creator/p:agent/p:name/text()', namespaces=_NS) != [edition.creator]
            or book.xpath('d:type/r:Description/r:value/text()', namespaces=_NS) != ['Text']
            or book.xpath('d:language/r:Description/r:value/text()', namespaces=_NS) != ['zh']
            or book.xpath('d:publisher/text()', namespaces=_NS) != ['Project Gutenberg']
            or book.xpath('d:rights/text()', namespaces=_NS) != ['Public domain in the USA.']
            or book.xpath('d:license/@r:resource', namespaces=_NS) != ['license']
            or book.find('d:contributor', _NS) is not None
            or any(etree.QName(node).namespace not in {_NS['d'], _NS['p']} for node in book)):
        raise ValueError('原站书号、语言、署名或公版状态已变化')
    # RDF 中的文件标识仅供核对大小，不作为网络地址请求。
    sizes = book.xpath('d:hasFormat/p:file[@r:about=$address]/d:extent/text()',
                       namespaces=_NS, address=_LANDING + number + '.txt.utf-8')
    if len(sizes) != 1 or not re.fullmatch(r'[1-9][0-9]{0,7}', sizes[0]) or int(sizes[0]) > net.MAX_META:
        raise ValueError('镜像的 UTF-8 原版记录缺失或篇幅超出限制')
    return int(sizes[0])


# 两种有独立篇目标识的排版，均以原书的书号和文本指纹为前提。
_SPECIAL = {
    '25362': re.compile(r'^第([一二三四五六七八九十]{1,4})卷[^\S\n]*$', re.M),
    '24047': re.compile(r'^\S{2,4}第([一二三四五六七八九十]{1,4})[^\S\n]*$', re.M),
}


def _ordinal(value):
    if value.isdigit():
        return int(value)
    value = value.replace('廿', '二十').replace('卅', '三十').replace('〇', '零').replace('○', '零')
    digits = '零一二三四五六七八九'
    if '十' not in value and '百' not in value:
        return int(''.join(str(digits.index(ch)) for ch in value))
    total = digit = 0
    for ch in value:
        if ch in '十百':
            total += (digit or 1) * (10 if ch == '十' else 100)
            digit = 0
        else:
            digit = digits.index(ch)
    return total + digit


def _edition(raw, number, edition):
    try:
        original = raw.decode('utf-8-sig').replace('\r\n', '\n')
    except UnicodeDecodeError:
        raise ValueError('古腾堡镜像没有返回 UTF-8 原版') from None
    title = edition.original
    start = f'*** START OF THE PROJECT GUTENBERG EBOOK {title} ***'
    end = f'*** END OF THE PROJECT GUTENBERG EBOOK {title} ***'
    head, _, rest = original.partition(start)
    text, _, tail = rest.rpartition(end)
    text = text.strip()
    license_text = tail[tail.find('START: FULL LICENSE'):].strip()
    if (f'[eBook #{number}]' not in head or f'\nTitle: {title}\n' not in head
            or '\nLanguage: Chinese\n' not in head or '\nAuthor: ' not in head
            or _LANDING.removeprefix('https://') + number not in head
            or re.search(r'(?im)^(translator|editor|copyright|annotator):|permission of the copyright holder', head)
            or sha256(license_text.encode()).hexdigest() not in _LICENSE_DIGESTS):
        raise ValueError('原版信息或随书完整许可未通过核对')
    if sha256(text.encode()).hexdigest() != edition.digest:
        raise ValueError('书稿与已核对的原版不符，暂不提供这一版本')
    # 许可要求每次展示均显著保留 1.E.1 原句，整份条款与原版署名在本书固定末章。
    clause = license_text.partition('1.E.1. ')[2].partition('1.E.2. ')[0]
    notice = ' '.join(clause.partition('\n\n')[2].split())
    if not notice.startswith('This eBook is for the use of anyone') or 'Project Gutenberg™ License' not in notice:
        raise ValueError('随书许可缺少可核对的阅读通知')
    opening = f'{notice}\n完整条款见本书目录末章《{_LICENSE_TITLE}》。\n\n'
    markers = []
    for marker in _SPECIAL.get(number, _CHAPTER).finditer(text):
        # 《红楼梦》第四十五回在分隔线两边重印同一回目，只有后一次紧接实际正文。
        if (markers and marker[0].strip() == markers[-1][0].strip()
                and re.fullmatch(r'[\s-]+', text[markers[-1].end():marker.start()])):
            markers.pop()
        markers.append(marker)
    if len(markers) != edition.count or any(_ordinal(m[1]) != i for i, m in enumerate(markers, 1)):
        raise ValueError('本版的章节数量或顺序与已核对目录不符')
    intro = text[:markers[0].start()].strip()
    # 录入者、原题和署名保留在原版说明。实质性卷首文字仍与第一回一同阅读。
    prelude = ''
    front = re.search(r'(?m)^(?:世說新語序目|楔子|緣起|序章|首回|序$)', intro)
    if front or len(intro) > 150:
        offset = front.start() if front else 0
        prelude = intro[offset:].strip() + '\n\n'
        intro = intro[:offset].strip()
    url = _LANDING + number
    rows = {}
    for i, marker in enumerate(markers):
        stop = markers[i + 1].start() if i + 1 < len(markers) else len(text)
        body = text[marker.end():stop].strip()
        if len(body) < 100 or len(opening) + len(body) + len(prelude) > rules.MAX_TEXT:
            raise ValueError('本版缺少完整的章节正文或篇幅过长')
        label = ' '.join(marker[0].split())
        rows[f'{url}?part={i + 1}'] = (label, opening + prelude + body)
        prelude = ''
    credit = (f'{notice}\n\n《{title}》 · {edition.author} · Project Gutenberg #{number}\n'
              f'原版及其他格式　{url}\n'
              '由 PGLAF 镜像提供。仅按原著篇章分段，原版署名、录入说明与完整条款如下。\n\n'
              f'{head.strip()}\n\n{intro}\n\n{tail.strip()}')
    if len(credit) > rules.MAX_TEXT:
        raise ValueError('原版说明及许可过长')
    rows[license_url(url)] = (_LICENSE_TITLE, credit)
    return rows


# 每条网络请求串行，镜像按需读取。同一卷试读、入架、离线保存与切章复用已校验原文。
_LOCK = Lock()
_RECENT = OrderedDict()
_next_request = 0.0


def _check(src):
    if src.get('_guard'):
        src['_guard']()


def _request(src, url, limit):
    global _next_request
    while (delay := _next_request - time.monotonic()) > 0:
        _check(src)
        time.sleep(min(delay, .3))
    sent = False

    def one_hop():
        nonlocal sent
        _check(src)
        if sent:
            # 公共请求层在每次跳转或重试前核对权限。这里不接受转回主站及其他跳转。
            raise ValueError('古腾堡镜像重定向或请求超时，已停止本次读取')
        sent = True

    try:
        return net.request(dict(src, _guard=one_hop), url, limit)
    finally:
        _next_request = time.monotonic() + 2.1


def _load(src, number):
    with _LOCK:
        _check(src)
        now = time.monotonic()
        for old in list(_RECENT):
            if _RECENT[old][0] <= now:
                del _RECENT[old]
        if number in _RECENT:
            _RECENT.move_to_end(number)
            return _RECENT[number][1]
        item = _BOOKS[number]
        base = f'{_MIRROR}{number}/pg{number}'
        size = _verify_rdf(_request(src, base + '.rdf', 256 * 1024), number, item)
        raw = _request(src, base + '.txt', size)
        if len(raw) != size:
            raise ValueError('镜像文件大小与原版记录不符，请稍后重试')
        rows = _edition(raw, number, item)
        _check(src)
        _RECENT[number] = (time.monotonic() + 1800, rows)
        while len(_RECENT) > 3:
            _RECENT.popitem(last=False)
        return rows


def book_info(src, item):
    number = _number(item['url'])
    return _item(number), item['url'], _load(src, number)


def chapters(src, toc, root):
    _number(toc)
    if not root or next(reversed(root)) != license_url(toc):
        raise ValueError('本书缺少原版完整许可')
    return [dict(title=title, url=url) for url, (title, _) in root.items()]


def content(src, url):
    book, _, part = url.partition('?part=')
    number = _number(book)
    if part != 'license' and (not re.fullmatch('[1-9][0-9]{0,3}', part) or int(part) > _BOOKS[number].count):
        raise ValueError('章节不在当前古腾堡原版目录内')
    return _load(src, number)[url][1]
