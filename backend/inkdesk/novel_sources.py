"""网络小说的公开目录与静态规则入口。官网账户不接入此服务。"""
import re
import threading
import time
from urllib.parse import unquote, urljoin
from . import comic_net_sources as net, source_rules as rules, classic_catalogs, story_catalogs

WIKI = dict(id='wikisource', name='中文维基文库', url='https://zh.wikisource.org/', kind='wikisource',
            note='公有领域原著 · 维基文库贡献者校对 · CC BY-SA 4.0', allow_download=True)
WORKS = [
    ('西游记', '西遊記', '吴承恩'), ('三国演义', '三國演義', '罗贯中'),
    ('红楼梦', '紅樓夢', '曹雪芹、高鹗'), ('儒林外史', '儒林外史', '吴敬梓'),
    ('水浒传', '水滸傳_(120回本)', '施耐庵'), ('镜花缘', '鏡花緣', '李汝珍'),
    ('三侠五义', '三俠五義', '石玉昆'), ('小五义', '小五義', '石玉昆'),
    ('续小五义', '續小五義', '石玉昆'), ('济公全传', '濟公全傳', '郭小亭'),
    ('东周列国志', '東周列國志', '冯梦龙、蔡元放'), ('隋唐演义', '隋唐演義', '褚人获'),
    ('说唐', '說唐', '鸳湖渔叟'), ('说岳全传', '說岳全傳', '钱彩'),
    ('杨家将演义', '楊家將演義', '佚名'), ('飞龙全传', '飛龍全傳', '吴璿'),
    ('初刻拍案惊奇', '初刻拍案驚奇', '凌濛初'), ('二刻拍案惊奇', '二刻拍案驚奇', '凌濛初'),
    ('喻世明言', '喻世明言', '冯梦龙'), ('警世通言', '警世通言', '冯梦龙'),
    ('醒世恒言', '醒世恆言', '冯梦龙'), ('西游补', '西遊補', '董说'),
    ('绿野仙踪', '綠野仙蹤', '李百川'), ('歧路灯', '歧路燈', '李绿园'),
    ('醒世姻缘传', '醒世姻緣傳', '西周生'), ('老残游记', '老殘遊記', '刘鹗'),
    ('孽海花', '孽海花', '曾朴'), ('文明小史', '文明小史', '李宝嘉'),
    ('二十年目睹之怪现状', '二十年目睹之怪現狀', '吴趼人'),
    ('海上花列传', '海上花列傳', '韩邦庆'), ('花月痕', '花月痕', '魏秀仁'),
    ('黄绣球', '黃繡球', '颐琐'),
]
_CATALOGS = {s['kind']: module for module in (classic_catalogs, story_catalogs) for s in module.SOURCES}
BUILTINS = {s['id']: s for s in [WIKI, *story_catalogs.SOURCES, *classic_catalogs.SOURCES]}
_WIKI_NUMBER = re.compile(r'(?:第|卷)?([0-9]{1,4}|[一二三四五六七八九十百零〇]{1,7})(?:回|卷)?')
_wiki_request = threading.Lock()
_last_request = 0.0


def search(src, query='', page=1):
    if src['kind'] != 'wikisource':
        return _CATALOGS.get(src['kind'], rules).search(src, query, page)
    if page != 1:
        return []
    return [dict(title=title, author=author, url=urljoin(WIKI['url'], 'wiki/' + slug),
                 description=WIKI['note'], latest='全本')
            for title, slug, author in WORKS if query.strip() in (title + slug + author + WIKI['name'])]


def _wiki(src, url):
    global _last_request
    with _wiki_request:
        # 交互阅读、检测和离线任务共用同一个请求间隔。
        delay = _last_request + 1.1 - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        _last_request = time.monotonic()
        return rules.load(src, url)


def book_info(src, item):
    if src['kind'] != 'wikisource':
        return _CATALOGS.get(src['kind'], rules).book_info(src, item)
    record = next((r for r in search(src) if r['url'] == item['url']), None)
    if not record:
        raise ValueError('这部作品不在当前公版目录中')
    return record, record['url'], _wiki(src, record['url'])


def _ordinal(suffix):
    # 部分目录先列出推荐章节，或用「卷一」「第01卷」以及纯数字作为地址。
    match = _WIKI_NUMBER.fullmatch(suffix)
    if not match:
        return None
    value = match[1]
    if value.isascii():
        return int(value)
    digits = '零一二三四五六七八九'
    value = value.replace('〇','零')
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


def chapters(src, toc, root):
    if src['kind'] != 'wikisource':
        return _CATALOGS.get(src['kind'], rules).chapters(src, toc, root)
    records = {}
    for link in root.xpath('//*[@id="mw-content-text"]//a[@href and not(contains(@class,"new"))]'):
        url = unquote(urljoin(toc, link.get('href')))
        if not url.startswith(toc+'/'):
            continue
        suffix = url[len(toc)+1:]
        index = _ordinal(suffix)
        if index is None:
            continue
        label = ' '.join(link.text_content().split())[:256] or suffix
        if suffix.isascii() and label.isdigit():
            label = '序' if index==0 else f'第 {index} 回'
        if index not in records or len(label)>len(records[index]['title']):
            records[index] = {'title': label, 'url': url}
    if not records:
        raise ValueError('未读到维基文库目录，请稍后重试')
    return [records[k] for k in sorted(records)]


def content(src, url):
    if src['kind'] != 'wikisource':
        module = _CATALOGS.get(src['kind'])
        return module.content(src,url) if module else rules.body(src,url)
    base, _, suffix = url.rpartition('/')
    if _ordinal(suffix) is None or not any(b['url']==base for b in search(src)):
        raise ValueError('章节不属于当前公版目录')
    root = _wiki(src, url)
    rows = root.xpath('//*[@id="mw-content-text"]/*[contains(@class,"mw-parser-output")]/*['
                      'self::p or self::dl or self::blockquote or contains(@class,"poem") or '
                      'self::div[@class="text" or @class="prose"]]')
    text = '\n'.join(t for row in rows if (t := rules._plain(row)))
    if len(text) < 100 or len(text) > rules.MAX_TEXT:
        raise ValueError('当前页面没有可阅读的章节正文')
    return text


def test(src, query):
    stage = '连接'
    try:
        if src['kind'] == 'legado':
            net.request(src, src['url'])
        stage = '搜索'
        items = search(src, query)
        if not items:
            raise ValueError('没有结果，换一个站内确实收录的关键词再检测')
        stage = '详情'
        item, toc, node = book_info(src, items[0])
        stage = '目录'
        rows = chapters(src, toc, node)
        stage = '正文'
        text = content(src, rows[0]['url'])
        return dict(level='readable', stage=stage, error='', sample=f'《{item["title"]}》 · {len(rows)} 章 · 首章 {len(text)} 字')
    except Exception as e:
        return dict(level='failed' if stage == '连接' else 'connected', stage=stage,
                    error=str(e)[:160] if type(e) is ValueError else '站点响应无法解析，请核对规则与网络')
