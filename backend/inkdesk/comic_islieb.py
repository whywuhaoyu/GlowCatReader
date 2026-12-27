"""islieb 作者官网的公开漫画及作者指定的英文版 Hey Ok Yay。"""
import re
from html import unescape
from urllib.parse import urlencode

from .source_rules import document, image_url

ARCHIVE = 'https://islieb.de/comic-archiv/'
ENGLISH = 'https://heyokyay.com/comic-archive/'
POSTS = 'https://islieb.de/wp-json/wp/v2/posts?'
DE_POST = re.compile(r'https://islieb\.de/([a-z0-9_-]+)/')
# 英文站有三篇原题含表情字符，接受 UTF-8 表情编码，不放行编码斜杠和查询参数。
EN_POST = re.compile(r'https://heyokyay\.com/(?:[a-z0-9_-]|%f0%9f(?:%[89ab][0-9a-f]){2})+/', re.I)
IMAGE = r'(?:comics/[0-9]{2}/|blog/wp-content/uploads/[0-9]{4}/[0-9]{2}/)[\w.-]+\.(?:png|jpeg|jpg|gif|webp)'
DE_IMAGE = re.compile(r'https://islieb\.de/' + IMAGE, re.I)
EN_IMAGE = re.compile(r'https://heyokyay\.com/' + IMAGE, re.I)
# 只将核实过的年份编为选集。更早的部分文章只有不安全的 HTTP 原图。
YEARS = range(2026, 2016, -1)


def _license(src):
    from . import comic_net_sources as net

    doc = document(net.request(src, ARCHIVE))
    if not doc.xpath('//a[@href="https://creativecommons.org/licenses/by-nc-nd/4.0/deed.de"]'):
        raise ValueError('作者漫画目录的开放许可已变更，请先回原站确认')


def _images(src, url, doc, english=False):
    selector = 'article.category-comics .comic-post img[src]' if english else '.comic-post img[src]'
    paths = list(dict.fromkeys(img.get('src') for img in doc.cssselect(selector)))
    pattern = EN_IMAGE if english else DE_IMAGE
    # 不采集导航、捐赠入口、配套文字或会员内容，也不把缺页的漫画当作完整正文。
    if not paths or not all(pattern.fullmatch(path) for path in paths):
        return []
    return [image_url(src, url, path) for path in paths]


def _posts(src, **params):
    from . import comic_net_sources as net

    args = dict(categories=1, orderby='date', _fields='date,link,categories,content,title', **params)
    data = document(net.request(src, POSTS + urlencode(args)))
    if not isinstance(data, list) or len(data) > params['per_page']:
        raise ValueError('作者公开漫画目录格式已变化')
    results = {}
    for row in data:
        if not isinstance(row, dict) or 1 not in (row.get('categories') or []):
            continue
        url, content = row.get('link', ''), row.get('content') or {}
        if not DE_POST.fullmatch(url) or content.get('protected') is not False:
            continue
        title = unescape((row.get('title') or {}).get('rendered', '')).strip()
        if not title or not content.get('rendered'):
            continue
        doc = document(('<main>' + content['rendered'] + '</main>').encode())
        images = _images(src, url, doc)
        if images:
            results[url] = net.entry(title, url, 'islieb-de', images=images, count=len(images),
                                     date=row.get('date', '')[:10])
    return list(results.values()), len(data)


def _collections(src):
    from . import comic_net_sources as net

    for year in YEARS:
        yield net.entry(f'islieb · {year} 年选集', f'https://islieb.de/{year}/', language='德文',
                        author=src['author'], description='按发表年编排的公开德文漫画选集 · ' + src['note'])
    yield net.entry('Hey Ok Yay · 英文版', ENGLISH, language='英文', author=src['author'],
                    description='作者英文站的漫画目录，按首次发布顺序阅读 · ' + src['note'])


def _single(src, post):
    from . import comic_net_sources as net

    return net.entry(post['title'] + ' · 单篇', post['url'], language='德文', author=src['author'],
                     cover_url=post['images'][0], description=f"{post['date']} · {post['count']} 页 · {src['note']}")


def search(src, query):
    from .comic_editions import search_key

    page = src.get('_page', 1)
    term = search_key(query)
    author = term in ('', 'islieb', search_key(src['name']))
    rows = [row for row in _collections(src) if author or term in search_key(row['title'] + row['language'])]
    if not author and rows:
        if '_page' in src:
            src['_has_next'] = False
        return rows if page == 1 else []
    args = {} if author else {'search': query.strip()}
    size = 20
    posts, count = _posts(src, per_page=size, offset=(page - 1) * size, order='desc', **args)
    if '_page' in src:
        # 以原站返回的文章数判断，不能用排除非漫画后的结果数或额外加入的选集数。
        src['_has_next'] = count == size
    return (rows if page == 1 else []) + [_single(src, post) for post in posts]


def _german_post(src, url):
    match = DE_POST.fullmatch(url)
    if match:
        posts, _ = _posts(src, slug=match[1], order='desc', per_page=1)
        if posts and posts[0]['url'] == url:
            return posts[0]
    raise ValueError('作者的公开漫画分类中没有这篇可读作品')


def _year(src, year):
    # WordPress 每次至多返回 100 条。范围限定在一个自然年，先按原始条目偏移，再剔除非漫画。
    results = {}
    for offset in range(0, 1000, 100):
        posts, length = _posts(src, after=f'{year - 1}-12-31T23:59:59', before=f'{year+1}-01-01T00:00:00',
                               order='asc', per_page=100, offset=offset)
        if any(p['url'] in results or not p['date'].startswith(str(year) + '-') for p in posts):
            raise ValueError('原站年选集页码或日期发生变化，请重试')
        results.update((p['url'], p) for p in posts)
        if length < 100:
            return list(results.values())
    raise ValueError('原站年度目录超过可核对的范围，请按关键词检索单篇')


def episodes(src, item):
    from . import comic_net_sources as net

    url = item['url']
    book = next((row for row in _collections(src) if row['url'] == url), None)
    if not book and (not DE_POST.fullmatch(url) or url.rstrip('/').rsplit('/', 1)[-1].isdigit()):
        raise ValueError('此地址未收录在作者的公开漫画目录中')
    _license(src)
    if not book:
        post = _german_post(src, url)
        item.update(_single(src, post))
        return [post]
    item.update(book)
    if url == ENGLISH:
        doc = document(net.request(src, ENGLISH))
        entries = {}
        for a in reversed(doc.cssselect('.entry-content li > a[href]')):
            link, title = a.get('href'), a.text_content().strip()
            if EN_POST.fullmatch(link) and title:
                entries[link] = net.entry(title, link, 'islieb-en')
        rows = list(entries.values())
    else:
        rows = _year(src, int(url.rstrip('/').rsplit('/', 1)[-1]))
    if not rows:
        raise ValueError('原站暂未返回这份选集的公开漫画目录')
    return rows


def images(src, episode):
    from . import comic_net_sources as net

    url = episode['url']
    if episode['mode'] == 'islieb-de':
        return _german_post(src, url)['images']
    if episode['mode'] == 'islieb-en' and EN_POST.fullmatch(url):
        links = _images(src, url, document(net.request(src, url)), english=True)
        if links:
            return links
    raise ValueError('原站未返回当前语言的完整漫画页')
