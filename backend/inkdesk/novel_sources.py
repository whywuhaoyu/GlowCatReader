"""网络小说的公开目录与静态规则入口。官网账户不接入此服务。"""
import re
import threading
import time
from urllib.parse import unquote, urljoin, urlsplit
from . import comic_net_sources as net, source_rules as rules

WIKI = dict(id='wikisource', name='中文维基文库', url='https://zh.wikisource.org/', kind='wikisource',
            note='公有领域原著 · 维基文库贡献者校对 · CC BY-SA 4.0', allow_download=True)
WORKS = [
    ('西游记', '西遊記', '吴承恩'), ('三国演义', '三國演義', '罗贯中'),
    ('红楼梦', '紅樓夢', '曹雪芹、高鹗'), ('儒林外史', '儒林外史', '吴敬梓'),
]
_wiki_request = threading.Lock()
_last_request = 0.0


def search(src, query='', page=1):
    if src['kind'] != 'wikisource':
        return rules.search(src, query, page)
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
        return rules.book_info(src, item)
    record = next((r for r in search(src) if r['url'] == item['url']), None)
    if not record:
        raise ValueError('这部作品不在当前公版目录中')
    return record, record['url'], _wiki(src, record['url'])


def chapters(src, toc, root):
    if src['kind'] != 'wikisource':
        return rules.chapters(src, toc, root)
    records = {}
    path = urlsplit(toc).path + '/'
    for link in root.xpath('//*[@id="mw-content-text"]//a[@href]'):
        url = unquote(urljoin(toc, link.get('href')))
        if not url.startswith(toc + '/'):
            continue
        suffix = urlsplit(url).path.removeprefix(path)
        if re.fullmatch(r'第\d+回', suffix):
            records[url] = {'title': ' '.join(link.text_content().split())[:256] or suffix, 'url': url}
    if not records:
        raise ValueError('未读到维基文库目录，请稍后重试')
    return list(records.values())


def content(src, url):
    if src['kind'] != 'wikisource':
        return rules.body(src, url)
    if not any(url.startswith(b['url'] + '/') and re.fullmatch(r'第\d+回', url[len(b['url']) + 1:]) for b in search(src)):
        raise ValueError('章节不属于当前公版目录')
    root = _wiki(src, url)
    rows = root.xpath('//*[@id="mw-content-text"]/*[contains(@class,"mw-parser-output")]/*[self::p or self::dl or self::poem or self::blockquote or contains(@class,"poem")]')
    text = '\n'.join(t for row in rows if (t := rules._plain(row)))
    if len(text) < 100 or len(text) > rules.MAX_TEXT:
        raise ValueError('当前页面没有可阅读的章节正文')
    return text


def test(src, query):
    stage = '连接'
    try:
        if src['kind'] != 'wikisource':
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
