"""公开漫画目录。内置来源只读，使用与导入规则相同的站点及图片域名校验。"""
import re

BH3 = 'https://comic.bh3.com/book/app/'
BH3_IMAGES = 'act-webstatic.mihoyo.com'


def _catalog(key, name, url, chapters, images, *, region='欧美漫画', language='英文',
             title='', author='', note='', domains=(), search=None, search_url='/', info=None,
             chapter_name='text', next_page='', allow_download=False):
    # 单作品站直接用公开的目录地址标识作品，不为检索每次加载上千话的归档页。
    if not search:
        search = dict(bookList='head', name=f"@xpath:'{title}'", bookUrl=f"@xpath:'{url}'")
        search_url = url
    toc = dict(chapterList=chapters, chapterName=chapter_name, chapterUrl='href')
    if next_page:
        toc['nextTocUrl'] = next_page
    rules = dict(bookSourceName=name, bookSourceUrl=url, bookSourceType=2, searchUrl=search_url,
                 ruleSearch=search, ruleBookInfo=info or {}, ruleToc=toc, ruleContent=dict(content=images))
    if domains:
        rules['imageDomains'] = list(domains)
    return dict(id=key, name=name, kind='legado', url=url, title=title, author=author,
                note=note or f'{author} · 仅在线阅读', region=region, language=language,
                rules=rules, domains=','.join(domains), allow_download=allow_download)


CATALOGS = [
    dict(id='bh3', name='崩坏3 官方漫画', kind='bh3', url=BH3, domains=BH3_IMAGES,
         region='国漫', language='简体中文', author='米哈游', note='米哈游 · 公开主线与番外 · 仅在线阅读',
         allow_download=False),
    _catalog('comicutopia', 'Comic Utopia', 'https://www.comicutopia.com/',
             "a.chapter-item[data-vip='0'][data-cion='0'][href^='/chapter/']",
             "img[src*='/attachment/chapter/']@src",
             region='国漫', language='简体中文、英文', note='中英文独立作品 · 仅在线阅读公开免费章节',
             search_url='/category/lang/zh-CN', chapter_name='@data-name',
             # 目录页没有权限标记，排除已核实的纯付费作品。每话还必须同时满足非 VIP 和零金币。
             search=dict(bookList="a[href^='/comic/']:not([href='/comic/lenientlymanagedcellxiaohuangmao'])",
                         name='.name@text || img@alt', bookUrl='href', intro='.text@text', coverUrl='img@src'),
             info=dict(author="@xpath:normalize-space(//div[@class='text'][span[@data-i18n='comic_author']]/text()[last()])",
                       intro="meta[name='description']@content")),
    _catalog('code2048', '神秘的程序员们', 'https://code2048.com/',
             "-a.text-dark[href^='/post/']:not([href*='about'])", '.article-post img',
             region='国漫', language='简体中文', author='神秘的程序员们', note='编程与日常 · 仅限个人非商业在线阅读',
             search=dict(bookList="a.nav-link[href^='/series/']", name='text', bookUrl='href'),
             next_page='@xpath://a[contains(text(),"Next")]/@href'),
    dict(id='weicomic', name='創意漫畫大亂鬥', kind='weicomic', url='https://www.weicomic.com/',
         region='国漫', language='繁体中文', author='創意漫畫大亂鬥 · 各作品作者',
         note='繁体中文 · 连载、短篇和四格 · 原站有年龄或风险提示的作品请在原站查看，部分短篇未分级', allow_download=False),
    _catalog('fgo', 'Fate/Grand Order 官方漫画', 'https://www.fate-go.jp/manga_fgo3/',
             "-a[href^='comic'][href$='.html']", 'p.comic img@src', chapter_name='img@alt',
             region='日漫', language='日文', title='ますますマンガで分かる！Fate/Grand Order', author='リヨ'),
    _catalog('xkcd-en', 'XKCD 英文原站', 'https://xkcd.com/archive',
             "-#middleContainer a[href^='/']", '#comic img@src',
             title='XKCD', author='Randall Munroe', domains=('imgs.xkcd.com',)),
    _catalog('existential', 'Existential Comics', 'https://existentialcomics.com/archive/byDate',
             "a[href^='https://existentialcomics.com/comic/']", 'img.comicImg',
             title='Existential Comics', author='Corey Mohler', domains=('static.existentialcomics.com',)),
    _catalog('sandra', 'Sandra and Woo', 'https://www.sandraandwoo.com/archive/',
             "-a[rel='bookmark'][href^='https://www.sandraandwoo.com/2'][title*='[']", "img[src^='/comics/']",
             title='Sandra and Woo', author='Oliver Knörzer · Powree'),
    _catalog('greysky', 'GreySky', 'https://greysky.helioho.st/?show=archive',
             "a[href^='?show=20']", "img[src^='comics/']",
             chapter_name="@xpath:concat(../../preceding-sibling::h2[1], ' · ', normalize-space(.))",
             title='GreySky', author='Yabo Vinkindo',
             note='Yabo “Yalyn” Vinkindo · 原站日期目录 · CC BY-SA 4.0', allow_download=True),
    _catalog('turnoff', 'turnoff.us 程序员漫画', 'https://turnoff.us/all',
             "-a.post-link[href^='/geek/']", "img[src^='/image/en/']",
             title='turnoff.us', author='Daniel Stori', note='编程与系统幽默 · CC BY-NC-SA 4.0 · 仅非商业使用',
             allow_download=True),
    _catalog('ludicrital', 'LUDICRITAL', 'https://ludicrital.neocities.org/booklist.html',
             "a[href^='pages/'][href$='.html']:not([href='pages/WIP.html'])", "img[src$='.png']:not([src^='../'])",
             title='LUDICRITAL', author='UptownRascal', note='作者公开的漫画页 · CC0 1.0', allow_download=True),
    _catalog('nose-ears', 'Nose Ears', 'https://wuzzy.neocities.org/comic/',
             "@xpath://td/a[(starts-with(@href,'/comic/') or starts-with(@href,'/de/comic/')) "
             "and not(normalize-space(.)='de') and not(normalize-space(.)='en')]", 'img.comic',
             title='Nose Ears', author='Wuzzy', language='英文、德文',
             note='英语、德语独立目录 · Wuzzy · CC BY-SA 3.0', allow_download=True),
    _catalog('floraverse', 'Floraverse', 'https://floraverse.com/comic/seeds/seeds-a-mini-story/',
             "li a[href^='https://floraverse.com/comic/seeds-a-mini-story/seeds/']",
             "img.comic-page-image[src^='https://floraverse.com/filestore/']",
             title='Seeds: A Mini Story', author='Glip', note='奇幻漫画 · Seeds 短篇 · CC BY-SA 4.0',
             allow_download=True),
    _catalog('gaia', 'Gaia', 'https://www.sandraandwoo.com/gaia/archive/',
             "-a[rel='bookmark'][href^='https://www.sandraandwoo.com/gaia/2']", "img[src^='/gaia/comics/']",
             title='Gaia', author='Oliver Knörzer · Powree'),
]


def utopia_entries(src):
    """以站点对作品的实际语言分类为准，优先展示简体中文。"""
    from . import source_rules

    result = {}
    error = None
    for slug, language in [('zh-CN', '简体中文'), ('en', '英文')]:
        # 不改写内置规则，两个分类页仍受同一来源的域名与访问条件约束。
        page = src['url'].rstrip('/') + '/category/lang/' + slug
        spec = src['rules']['ruleSearch']
        try:
            root = source_rules.load(src, page)
            rows = []
            for card in source_rules.select(root, spec['bookList']):
                link = source_rules.field(card, spec['bookUrl'])
                row = source_rules.metadata(src, card, spec, page)
                if link and row.get('title'):
                    rows.append(dict(row, url=source_rules.public_url(link, page), mode='series'))
        except ValueError as exc:
            if src.get('_guard'):
                src['_guard']()
            error = exc
            continue
        for row in rows:
            result.setdefault(row['url'], dict(row, language=language))
    if not result and error:
        raise error
    return list(result.values())


# 仅按《崩坏3》官方目录中已核对的简介标注。主线、番外和日常篇不能共用整站题材。
_BH3_GENRES = {
    ('1001', '逃离长空篇'): '科幻、冒险',
    ('1002', '樱花追忆篇'): '校园',
    ('1006', '逆熵入侵篇'): '科幻、战斗',
    ('1009', '紫鸢篇'): '战争、战斗',
    ('1010', '神之键秘话'): '科幻、战斗',
    ('1012', '第二次崩坏'): '科幻、战斗',
    ('1013', '女武神的餐桌'): '日常、美食',
    ('1015', '双子：起源'): '冒险',
    ('1016', '双子：入侵'): '冒险',
    ('1018', '雾都假日'): '战斗',
    ('1020', '武装人偶'): '科幻',
    ('1022', '云墨剑心'): '武侠',
    ('1023', '异乡'): '科幻、太空',
    ('1024', '新春旅行'): '旅行',
}


def chinese_books(src, rows, query):
    """只匹配作品自己的题材，保留原站标题、顺序和分级。"""
    from .novel_index import key

    term = key(query)
    results = {}
    for row in rows:
        genres = row['genres']
        # 热血是检索近义词，不将原站的少年、搞笑或日常作品一概标成热血。
        action = term in ('热血', '熱血') and (
            '战斗' in genres or '格斗' in genres
            or '动作' in genres and ('少年' in genres or '冒险' in genres))
        if not term or action or term in key(' '.join((row['title'], row['author'], src.get('name', ''),
                                                      src.get('region', ''), src.get('language', ''), *genres))):
            results.setdefault(row['url'], row)
    return list(results.values())


def bh3_entries(src, book=None):
    """仅从官网静态链接取标题和数字路径。公开的移动版目录包含全章，桌面目录只列最近几话。"""
    from . import comic_net_sources as net, source_rules as rules

    url = BH3 if book is None else book['url']
    if book is None:
        pattern = r"javascript:enterBookApp\('([^'\r\n]{1,256})',\s*'/book/app/([0-9]+)'\)"
        selector = '//a/@href'
    else:
        match = re.fullmatch(re.escape(BH3) + r'([0-9]+)', url)
        if not match:
            raise ValueError('崩坏3 作品地址无效')
        pattern = r"javascript:enterBookRead\('([^'\r\n]{1,256})',\s*'/book/app/(" + match[1] + r"/[0-9]+)'\)"
        selector = "//a[.//img[contains(@src,'/chapter_cover/')]]/@href"
    rows = {}
    for link in rules.select(rules.load(src, url), selector):
        match = re.fullmatch(pattern, link)
        if match:
            path = BH3 + match[2]
            rows[path] = net.entry(match[1], path, 'series' if book is None else 'bh3', author=src['author'])
            if book is None:
                tags = _BH3_GENRES.get((match[2], match[1]), '')
                rows[path]['genres'] = [*filter(None, tags.split('、')), '游戏改编']
    if not rows:
        raise ValueError('崩坏3 官网未返回公开目录')
    return list(rows.values()) if book is None else list(reversed(rows.values()))


def bh3_images(src, episode):
    from . import source_rules as rules

    url = episode['url']
    match = re.fullmatch(re.escape(BH3) + r'([0-9]+/[0-9]+)', url)
    if not match:
        raise ValueError('崩坏3 章节地址无效')
    directory = f'https://{BH3_IMAGES}/new_static_v2/comic/book/{match[1]}/'
    images = []
    for img in rules.select(rules.load(src, url), 'img.comic_img'):
        path = rules.image_url(src, url, img.get('data-original') or img.get('src'))
        if not re.fullmatch(re.escape(directory) + r'[0-9]+\.(?:jpg|jpeg|png|webp)', path):
            raise ValueError('崩坏3 图片与章节不匹配')
        images.append(path)
    if not 0 < len(images) <= 5000:
        raise ValueError('崩坏3 章节没有有效的公开图页')
    return list(dict.fromkeys(images))
