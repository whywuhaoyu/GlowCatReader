"""按公开版次编排的图页与整卷。只读固定发布者目录，不接收外部拼接的作品地址。"""
import json
import re
from unicodedata import normalize
from urllib.parse import urljoin

from . import comic_chinese, comic_publications, comic_serials

KINDS = {'ndl', 'ubunchu', 'bound-law', 'open-volumes', 'cma-comics', 'science-comics', 'artist-series', 'zh-strips'}
NDL = 'https://dl.ndl.go.jp/api/iiif/'
DUKE = 'https://law.duke.edu/comics/boundbylaw/'
# 以作者和译者公开的发行版图版为准。两种固定版本的页码均为 1 至 11，仓库另附的
# 0 号图片是单独封面，第二话还复用了第一话封面。文件名来自各自的公开目录，不能互换。
UBUNCHU = {
    'https://github.com/notch1p/ubunchu-chinese': (
        '乌班啾！ · Ubunchu! 简中译本', '简体中文', 'notch1p/ubunchu-chinese/main', '瀬尾浩史 · notch1p 译',
        ('ch01/ubunchu01_{page:04}.png',)),
    'https://github.com/ubunchu-translators/ubunchu': (
        'うぶんちゅ！ · Ubunchu! 日文原版', '日文', 'ubunchu-translators/ubunchu/master', '瀬尾浩史',
        ('01/ubunchu01_ja_release/ubunchu01_{page:02}.png',
         '02/ubunchu02_ja_release/ubunchu02_{page:02}.png',
         '03/ubunchu03_ja_release/ubunchu03_{page:04}.png',
         *(f'{i:02}/ubunchu{i:02}_ja-release/ubunchu{i:02}_{{page:04}}.png' for i in range(4, 9)))),
}
SOURCES = [
    *comic_chinese.SOURCES,
    *comic_publications.SOURCES,
    *comic_serials.SOURCES,
    dict(id='islieb', kind='islieb', name='islieb · 德英漫画', url='https://islieb.de/comic-archiv/',
         language='德文、英文', author='islieb', domains='heyokyay.com',
         note='作者公开漫画 · 年选集及英文版，德文单篇可原站搜索 · CC BY-NC-ND 4.0 · 非商业使用，保留原图与署名',
         allow_download=True),
    dict(id='ubunchu', kind='ubunchu', name='Ubunchu! 乌班啾', url=next(iter(UBUNCHU)),
         language='简体中文、日文', region='日漫', author='瀬尾浩史', domains='raw.githubusercontent.com',
         note='校园与 Linux · 简中第 1 话、日文前 8 话固定图版 · 原作 CC BY-NC · 仅在线', allow_download=False),
    dict(id='bound-law', kind='bound-law', name='杜克大学 · 公共领域研究中心', url=DUKE + 'frontcover',
         title='Bound by Law?', author='Keith Aoki · James Boyle · Jennifer Jenkins', language='英文',
         note='纪录片与著作权漫画 · Duke University · CC BY-NC-SA 2.5 · 仅非商业使用', allow_download=True),
    dict(id='cma-daumier', kind='cma-comics', name='克利夫兰艺术博物馆 · 杜米埃漫画',
         url='https://openaccess-api.clevelandart.org/api/artworks/?q=Honore+Daumier&cc0=1&has_image=1&limit=500',
         domains='openaccess-cdn.clevelandart.org', author='Honoré Daumier', language='法文、英文题名',
         note='19 世纪报刊讽刺漫画 · 克利夫兰艺术博物馆 CC0 图版选集 · 非原刊全本', allow_download=True),
    dict(id='nasa-astro', kind='open-volumes', name='NASA 天体生物学图像故事',
         url='https://science.nasa.gov/astrobiology/learning-resources/graphic-histories/',
         domains='assets.science.nasa.gov', author='NASA Astrobiology', language='英文、日文、韩文、西班牙文',
         note='NASA 科普漫画 · 原站整卷 PDF · 教育和资讯用途，保留原署名与各图权利说明',
         allow_download=True),
    dict(id='diesel', kind='open-volumes', name='Diesel Sweeties', url='https://www.dieselsweeties.com/ebooks/',
         author='R. Stevens', language='英文', note='像素漫画 · 作者公开 PDF 合集 · CC BY-NC 2.5 · 非商业使用',
         allow_download=True),
]

# 题材只描述当前接入内容。没有可靠适龄依据时保持未分级。
SOURCE_METADATA = {
    'foodu14': dict(genres=['原创', '科普', '饮食', '条漫']),
    'cctw-strips': dict(genres=['知识', '开放文化', '条漫']),
    'pepper': dict(genres=['奇幻', '冒险', '彩色'], language='简体中文、日文、韩文、英文等'),
    'commons': dict(genres=['历史', '期刊', '讽刺']),
    'ndl': dict(genres=['历史', '绘画', '木刻']),
    'sss': dict(genres=['奇幻', '条漫']),
    'browserling': dict(genres=['编程', '幽默']),
    'densho': dict(genres=['医疗', '社会'], language='日文、英文'),
    'wolf': dict(genres=['科幻', '冒险']),
    'bh3': dict(genres=['科幻', '冒险', '游戏改编', '战斗', '国漫']),
    'comicutopia': dict(genres=['独立漫画', '奇幻']),
    'code2048': dict(genres=['编程', '幽默', '日常']),
    'weicomic': dict(genres=['原创', '连载', '短篇', '四格', '冒险', '动作', '科幻', '国漫']),
    'fgo': dict(genres=['游戏改编', '幽默']),
    'existential': dict(genres=['哲学', '幽默']),
    'sandra': dict(genres=['日常', '动物', '幽默']),
    'gaia': dict(genres=['奇幻', '冒险']),
    'ubunchu': dict(genres=['校园', '计算机', '黑白']),
    'bound-law': dict(genres=['知识', '纪录片']),
    'scitechvista': dict(genres=['科普', '知识', '短篇']),
    'nylnook': dict(genres=['科普', '环保', '科幻']),
    'cc-works': dict(genres=['科普', '知识', '开放文化']),
    'brogo': dict(genres=['独立漫画', '条漫', '幽默']),
    'grisebouille': dict(genres=['独立漫画', '幽默', '冒险', '彩色']),
    'pekoeblaze': dict(genres=['独立漫画', '短篇', '悬疑', '奇幻']),
    'islieb': dict(genres=['独立漫画', '日常', '幽默', '短篇']),
    'healthy-league': dict(genres=['科普', '四格', '彩色']),
    'mhlw-manga': dict(genres=['知识', '职业', '科普', '彩色']),
    'wipo-comics': dict(genres=['知识', '短篇', '知识产权']),
    'jma-manga': dict(genres=['科普', '防灾', '地震']),
    'yodo-comic': dict(genres=['科普', '防灾', '水灾']),
    'cma-daumier': dict(genres=['历史', '讽刺', '黑白', '报刊']),
    'nasa-astro': dict(genres=['科学', '科普', '太空', '彩色']),
    'greysky': dict(genres=['独立漫画', '生活']),
    'diesel': dict(genres=['科幻', '幽默', '像素']),
    'turnoff': dict(genres=['编程', '幽默']),
    'ludicrital': dict(genres=['独立漫画', '冒险']),
    'nose-ears': dict(genres=['幽默', '生活']),
    'floraverse': dict(genres=['奇幻', '冒险']),
    **{key: dict(genres=['科学', '幽默']) for key in ('xkcd', 'xkcd-cn', 'xkcd-tw', 'xkcd-en')},
}

for _key, _meta in SOURCE_METADATA.items():
    _meta['discovery'] = 'catalog' if _key in {
        'bh3', 'comicutopia', 'code2048', 'weicomic', 'wolf', 'densho', 'diesel', 'ndl', 'pepper',
        'grisebouille', 'pekoeblaze', 'mhlw-manga', 'healthy-league', 'foodu14',
        'nose-ears', 'ubunchu', 'nasa-astro', 'cma-daumier', 'commons', 'nylnook', 'jma-manga', 'wipo-comics',
    } else 'fixed'
SOURCE_METADATA['xkcd'].update(discovery='catalog', paged=True)
SOURCE_METADATA['islieb'].update(discovery='search', paged=True)


def search_key(value):
    return re.sub(r'[\s《》〈〉]+', '', normalize('NFKC', value).casefold())


PEPPER_LOCALES = {
    'cn': '简体中文', 'ja': '日文', 'kr': '韩文', 'en': '英文', 'fr': '法文', 'de': '德文',
    'kh': '韩文（汉字混用）', 'es': '西班牙文', 'it': '意大利文', 'pt': '葡萄牙文（巴西）',
    'ru': '俄文', 'vi': '越南文', 'ar': '阿拉伯文',
}


def _pepper_index(src, locale):
    from . import comic_net_sources as net
    from .source_rules import document

    archive = net.PEPPER + locale + '/webcomics/peppercarrot.html'
    doc = document(net.request(src, archive))
    rows = json.loads(net.request(src, net.PEPPER + '0_sources/episodes.json'))
    if not isinstance(rows, list) or not hasattr(doc, 'xpath'):
        raise ValueError('原站漫画目录格式已变化')
    chapters = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('translated_languages'), list):
            continue
        name = row.get('name')
        if not isinstance(name, str) or not re.fullmatch(r'ep\d+_[\w-]+', name):
            continue
        count = int(row['total_pages']) + 1
        if 1 <= count <= 5000:
            chapters[name] = (count, row['translated_languages'])
    if not chapters:
        raise ValueError('原站没有返回漫画话数')
    return doc, chapters


# 官网上未译的格子也会展示英文链接，只解析明确标作 translated 的本语言条目。
PEPPER_MINI = {
    'en': '英文', 'fr': '法文', 'ja': '日文', 'es': '西班牙文', 'de': '德文',
    'ca': '加泰罗尼亚文', 'nn': '新挪威文', 'sl': '斯洛文尼亚文', 'tp': '道本语',
}
PEPPER_STORIES = {
    '2011-08-01_Trophy-Hunting': (1, 'by', ('en',)),
    '2012-05-05_Heritage-en-couleur': (10, 'by', ('en',)),
    '2022-11-09_Pepper-and-Superflu': (13, 'by-sa', ('en', 'fr')),
    '2024-12-24_The-Magic-of-Christmas': (4, 'by', ('en', 'fr')),
    '2025-12-07_From-Per-Content-to-Monthly-Support': (3, 'by-sa', ('en',)),
}


def _pepper_collections(src):
    from . import comic_net_sources as net

    for code, language in PEPPER_MINI.items():
        yield net.entry(f'迷你奇幻剧场 · {language}', f'{net.PEPPER}{code}/webcomics/miniFantasyTheater.html',
                        language=language, author=src['author'], aliases='MiniFantasyTheater Mini Fantasy Theater 四格',
                        description=f'{language} · 仅收录官网已翻译的四格漫画 · David Revoy 与原站译者 · CC BY-SA 4.0')
    for code in ('en', 'fr'):
        language = PEPPER_MINI[code]
        aliases = ' '.join(name.split('_', 1)[1].replace('-', ' ') for name, (_, _, languages)
                           in PEPPER_STORIES.items() if code in languages)
        yield net.entry(f'大卫·勒瓦短篇选集 · {language}', f'{net.PEPPER}{code}/webcomics/misc.html',
                        language=language, author='David Revoy · Gee', aliases=aliases,
                        description=f'{language} · 作者独立短篇和合作作品 · 各篇采用 CC BY 或 CC BY-SA 4.0，详见原页')


def _pepper_collection_chapters(src, item):
    from . import comic_net_sources as net
    from .source_rules import document

    book = next((row for row in _pepper_collections(src) if row['url'] == item['url']), None)
    if not book:
        raise ValueError('官网未收录此系列或语言版本')
    item.update(book)
    lang = book['url'][len(net.PEPPER):].split('/', 1)[0]
    mini = book['url'].endswith('/miniFantasyTheater.html')
    folder = 'miniFantasyTheater' if mini else 'webcomic-misc'
    prefix = f'{net.PEPPER}{lang}/{folder}/'
    doc = document(net.request(src, book['url']))
    rows = {}
    for a in doc.cssselect('figure.translated figcaption a[href]'):
        link = urljoin(book['url'], a.get('href'))
        title = a.text_content().strip()
        if not title or not link.startswith(prefix) or not link.endswith('.html'):
            continue
        key = link[len(prefix):-5]
        if mini and re.fullmatch(r'[0-9]{3}', key):
            rows[key] = net.entry(title, link, 'pepper-mini', count=4)
        elif not mini and key in PEPPER_STORIES and lang in PEPPER_STORIES[key][2]:
            rows[key] = net.entry(title, link, 'pepper-misc', count=PEPPER_STORIES[key][0])
    if not rows:
        raise ValueError('原站暂未提供此语言的已译漫画')
    return [rows[key] for key in sorted(rows)]


def pepper_collection_images(src, chapter):
    """保留四幅原始分格，排除内容相同的合成大图。独立短篇保留每页原图。"""
    from . import comic_net_sources as net
    from .source_rules import document, image_url

    url = chapter['url']
    match = re.fullmatch(re.escape(net.PEPPER) + r'([a-z]{2})/(miniFantasyTheater|webcomic-misc)/([\w-]+)\.html', url)
    if not match:
        raise ValueError('漫画短篇的章节地址无效')
    lang, folder, name = match.groups()
    if (chapter['mode'] == 'pepper-mini' and folder == 'miniFantasyTheater'
            and lang in PEPPER_MINI and re.fullmatch(r'[0-9]{3}', name)):
        prefix = f'{net.PEPPER}0_sources/miniFantasyTheater/low-res/panels/{lang}_{name}'
        pattern = re.escape(prefix) + r'([a-d])_miniFantasyTheater\.jpg'
        keys, license_code = list('abcd'), 'by-sa'
    elif (chapter['mode'] == 'pepper-misc' and folder == 'webcomic-misc'
          and name in PEPPER_STORIES and lang in PEPPER_STORIES[name][2]):
        count, license_code, _ = PEPPER_STORIES[name]
        prefix = f'{net.PEPPER}0_sources/misc/{name}/low-res/{lang}_P'
        pattern = re.escape(prefix) + r'([0-9]{2})_[\w-]+\.jpg'
        keys = [f'{i:02}' for i in range(1, count + 1)]
    else:
        raise ValueError('此话未收录在当前语言的公开短篇目录中')
    doc = document(net.request(src, url))
    license_pattern = rf'https://creativecommons\.org/licenses/{license_code}/4\.0/(?:deed\.[\w-]+)?'
    if not any(re.fullmatch(license_pattern, a) for a in doc.xpath('//a/@href')):
        raise ValueError('当前作品页未标明原有开放许可，请在官网确认')
    pages = {}
    for path in doc.xpath('//img/@src'):
        if hit := re.fullmatch(pattern, urljoin(url, path)):
            image = image_url(src, url, path)
            if pages.setdefault(hit[1], image) != image:
                raise ValueError('同一页出现不同原图，请在官网确认')
    if sorted(pages) != keys:
        raise ValueError('原站未返回完整且连续的本语言图页')
    return [pages[key] for key in keys]


def pepper_editions(src):
    """只列出官网语言菜单与已发布翻译的交集。保留简中版入架时使用的旧地址。"""
    from . import comic_net_sources as net

    doc, chapters = _pepper_index(src, 'cn')
    labels = {'cn': '简体中文'}
    for a in doc.xpath('//a[@href]'):
        link = urljoin(net.PEPPER, a.get('href'))
        m = re.fullmatch(re.escape(net.PEPPER) + r'([a-z]{2})/webcomics/peppercarrot\.html', link)
        label = a.text_content().strip()
        if m and label:
            labels.setdefault(m[1], label.splitlines()[0].strip()[:60])
    result = []
    for lang in dict.fromkeys((*PEPPER_LOCALES, *labels)):
        count = sum(lang in translations for _, translations in chapters.values())
        if lang not in labels or not count:
            continue
        locale = PEPPER_LOCALES.get(lang, labels[lang])
        title = src['name'] if lang == 'cn' else f"{src['name']} · {locale}"
        url = net.PEPPER if lang == 'cn' else f'{net.PEPPER}{lang}/webcomics/peppercarrot.html'
        row = net.entry(title, url, author=src['author'], language=locale, count=count,
                        aliases=f'Pepper&Carrot Pepper and Carrot {labels[lang]}',
                        description=f'{locale} · 已翻译 {count} / {len(chapters)} 话 · David Revoy 与原站译者 · CC BY 4.0')
        if lang == 'cn':
            cover = doc.xpath('//figure//img/@src')
            if cover:
                from .source_rules import image_url
                row['cover_url'] = image_url(src, net.PEPPER, cover[0])
        result.append(row)
    menu = {urljoin(net.PEPPER, href) for href in doc.xpath('//a/@href')}
    for row in _pepper_collections(src):
        if net.PEPPER + 'cn/webcomics/' + row['url'].rsplit('/', 1)[1] in menu:
            result.append(row)
    return result


def pepper_episodes(src, item):
    from . import comic_net_sources as net

    url = item['url']
    if url.endswith(('/webcomics/miniFantasyTheater.html', '/webcomics/misc.html')):
        return _pepper_collection_chapters(src, item)
    m = re.fullmatch(re.escape(net.PEPPER) + r'([a-z]{2})/webcomics/peppercarrot\.html', url)
    if url != net.PEPPER and (not m or m[1] == 'cn'):
        raise ValueError('小辣椒与萝卜头的语言版本地址无效')
    lang = m[1] if m else 'cn'
    doc, chapters = _pepper_index(src, lang)
    prefix = net.PEPPER + lang + '/webcomic/'
    titles = {}
    for a in doc.xpath('//a[@href]'):
        link = urljoin(net.PEPPER, a.get('href'))
        if link.startswith(prefix) and a.text_content().strip():
            titles[link] = a.text_content().strip()
    result = []
    for name, (count, translations) in chapters.items():
        link = prefix + name + '.html'
        if lang in translations and link in titles:
            result.append(net.entry(titles[link], link, 'pepper', count=count))
    if not result:
        raise ValueError('原站暂未提供此语言的漫画话数')
    item['author'] = src['author']
    return result


def pepper_images(src, url):
    from . import comic_net_sources as net
    from .source_rules import document, image_url

    m = re.fullmatch(re.escape(net.PEPPER) + r'([a-z]{2})/webcomic/ep(\d+)_[\w-]+\.html', url)
    if not m:
        raise ValueError('小辣椒与萝卜头的章节地址无效')
    doc = document(net.request(src, url))
    pattern = rf'/low-res/{m[1]}_[\w-]+_E{m[2]}P(\d+)\.(?:jpg|gif)$'
    pages = {}
    for path in doc.xpath('//img/@src'):
        if hit := re.search(pattern, path):
            pages[int(hit[1])] = image_url(src, url, path)
    if not pages or sorted(pages) != list(range(len(pages))):
        raise ValueError('原站未返回连续的本语言图页，请稍后重试或在官网查看')
    return [pages[n] for n in sorted(pages)]


def nose_editions(src):
    from . import comic_net_sources as net

    return [net.entry('Nose Ears · 英文版', src['url'], author=src['author'], language='英文'),
            net.entry('Nose Ears · 德文版', 'https://wuzzy.neocities.org/de/comic/', author=src['author'], language='德文')]


CLEVELAND_SERIES = {
    'Caricaturana': '罗贝尔·马凯尔',
    'News of the Day': '时事漫画',
    'Ancient History': '古代史',
    'The Good Bourgeois': '好市民',
    'The Banqueters': '赴宴者',
    'The Best Days in Life': '人生好时光',
    'The Exhibition of 1859': '1859 年展览',
    'The Representatives Represented': '代表们的肖像',
    'Pastorals': '田园生活',
    'Parisian Emotions': '巴黎情绪',
    'Parisian Types': '巴黎人物',
    'As You Like It': '随心所欲',
    'Parisian Sketches': '巴黎速写',
    'Other': '其他系列单幅选集',
}


def _cleveland(src):
    """只用博物馆开放接口中杜米埃署名、标为 CC0 且有系列名的版画。"""
    from . import comic_net_sources as net
    from .source_rules import image_url

    data = json.loads(net.request(src, src['url']))
    if not isinstance(data, dict) or not isinstance(data.get('data'), list):
        raise ValueError('博物馆没有返回公开的漫画藏品目录')
    sections = {}
    for row in data['data']:
        if not isinstance(row, dict) or row.get('share_license_status') != 'CC0' or row.get('type') != 'Print':
            continue
        if not any(isinstance(x, dict) and x.get('id') == 1638 and x.get('role') == 'artist'
                   for x in row.get('creators') or []):
            continue
        series, title = row.get('series'), row.get('title')
        if not isinstance(series, str) or not series or not isinstance(title, str) or not title:
            continue
        number = re.search(r'Delteil (\d+)', row.get('catalogue_raisonne') or '')
        accession = row.get('accession_number') or ''
        web = (row.get('images') or {}).get('web') or {}
        expected = f'https://openaccess-cdn.clevelandart.org/{accession}/{accession}_web.jpg'
        if not number or not re.fullmatch(r'[\w.-]+', accession) or web.get('url') != expected:
            continue
        group = series if series in CLEVELAND_SERIES else 'Other'
        key = int(number[1])
        label = f'{series} · {title}' if group == 'Other' else title
        chapter = net.entry(f'Delteil {key} · {label}', f"{src['url']}#delteil-{key}", 'images',
                            count=1, images=[image_url(src, src['url'], expected)])
        # 同一作品的不同馆藏印本共享 Delteil 编号，不能重复排作两话。
        sections.setdefault(group, {}).setdefault(key, chapter)
    books = {}
    for series, cn in CLEVELAND_SERIES.items():
        if series not in sections:
            continue
        url = src['url'] + '#series-' + re.sub(r'[^a-z0-9]+', '-', series.lower())
        episodes = [sections[series][n] for n in sorted(sections[series])]
        book = net.entry(f'{cn} · {series}' if series != 'Other' else cn, url, count=len(episodes),
                         author=src['author'], aliases='杜米埃 Daumier 法国 讽刺漫画',
                         description='克利夫兰艺术博物馆 CC0 馆藏选本，按 Delteil 作品编号排列。馆藏有缺号。')
        books[url] = (book, episodes)
    if not books:
        raise ValueError('博物馆没有可核实署名与开放许可的漫画图版')
    return books


def _nasa_volumes(src):
    """按出版方标注取移动版 PDF，只有单一版本的独立特刊取全分辨率版。"""
    from . import comic_net_sources as net
    from .source_rules import document, public_url

    doc = document(net.request(src, src['url']))
    catalog = {}
    labels = {'Japanese': '日文', 'Korean': '韩文', 'Spanish': '西班牙文'}
    base = 'https://assets.science.nasa.gov/content/dam/science/psd/astrobiology/graphic-histories/'
    for anchor in doc.xpath('//a[@href]'):
        path = anchor.get('href')
        if not path.startswith(base) or not re.fullmatch(r'[A-Za-z0-9_() %-]+\.pdf', path[len(base):]):
            continue
        edition = anchor.xpath('normalize-space(preceding::h3[1])')
        issue = re.fullmatch(r'(AstrobioBot )?Issue #(\d+)(?: \((?:(Japanese|Korean|Spanish)|\d+(?:st|nd|rd|th)) Edition\))?', edition)
        if not issue:
            continue
        resolution = 'Full Resolution PDF' if issue[1] else 'Mobile PDF'
        if not anchor.text_content().strip().startswith(resolution):
            continue
        title = 'AstrobioBot' if issue[1] else 'Astrobiology'
        lang = labels.get(issue[3], '英文')
        n = int(issue[2])
        catalog[(bool(issue[1]), n, lang != '英文', lang)] = net.entry(
            f'{title} · 第 {n} 期 · {lang}', public_url(path), 'file', ext='.pdf', language=lang,
            author=src['author'], aliases='太空 科普 天体生物学')
    if not catalog:
        raise ValueError('NASA 的下载目录暂未提供可用的图像故事 PDF')
    return [catalog[key] for key in sorted(catalog)]


def discover(src):
    from . import comic_net_sources as net
    from .source_rules import document, public_url

    if src['kind'] == 'zh-strips':
        return comic_chinese.books(src)
    if src['kind'] == 'artist-series':
        return comic_serials.books(src)
    if src['id'] in comic_publications.SOURCE_IDS:
        return comic_publications.publication_books(src)
    if src['kind'] == 'cma-comics':
        return [book for book, _ in _cleveland(src).values()]
    if src['kind'] == 'ndl':
        # 卷册各自入架。第八编沿用旧 URL，保证已存书架、页签与位置不变。
        nums = '一 二 三 四 五 六 七 八 九 十 十一 十二 十三 十四 十五'.split()
        return [net.entry(f'北斎漫画 · 第{cn}编', f'{NDL}{851645+n}/manifest.json',
                          author=src['author'], aliases=f'北斋漫画 第{n}编 {n}巻 葛飾北斎')
                for n, cn in enumerate(nums, 1)]
    if src['kind'] == 'ubunchu':
        return [net.entry(title, url, author=author, language=lang, count=len(layouts),
                          aliases='乌邦啾 烏邦啾 Ubuntu Linux')
                for url, (title, lang, _, author, layouts) in UBUNCHU.items()]
    if src['kind'] == 'bound-law':
        return [net.entry(src['title'], src['url'], author=src['author'])]
    if src['id'] == 'nasa-astro':
        return _nasa_volumes(src)
    if src['id'] == 'diesel':
        root = document(net.request(src, src['url']))
        volumes = {}
        for href in root.xpath('//a/@href'):
            match = re.fullmatch(r'dieselsweeties_volume(\d{2})_webcomic_ebook\.pdf', href)
            if match:
                n = int(match[1])
                volumes[n] = net.entry(f'Diesel Sweeties · 第 {n} 卷', public_url(href, src['url']),
                                       'file', author=src['author'], ext='.pdf')
        if not volumes:
            raise ValueError('未找到作者公开的 PDF 卷册，请在原站确认')
        return [volumes[n] for n in sorted(volumes)]
    raise ValueError('未识别的漫画目录')


def _ubunchu(src, url):
    from . import comic_net_sources as net
    from .source_rules import image_url

    _, _, repo, _, layouts = UBUNCHU[url]
    base = f'https://raw.githubusercontent.com/{repo}/chapters/'
    result = []
    for index, layout in enumerate(layouts, 1):
        pages = [image_url(src, src['url'], base + layout.format(page=n)) for n in range(1, 12)]
        result.append(net.entry(f'第 {index} 话', f'{url}#ch{index:02d}', 'images',
                                count=len(pages), images=pages))
    return result


def episodes(src, item):
    from . import comic_net_sources as net
    from .source_rules import document, image_url

    if src['kind'] == 'zh-strips':
        return comic_chinese.episodes(src, item)
    if src['kind'] == 'artist-series':
        return comic_serials.episodes(src, item)
    if src['kind'] == 'science-comics':
        return comic_publications.science_episodes(src, item)
    if src['kind'] == 'cma-comics':
        selected = _cleveland(src).get(item.get('url'))
        if not selected:
            raise ValueError('博物馆开放目录中未找到此选集')
        book, chapters = selected
        item.update(book)
        return chapters
    if src['kind'] == 'open-volumes':
        raise ValueError('请先选择并校验整卷文件')
    book = next((b for b in discover(src) if b['url'] == item.get('url')), None)
    if not book:
        raise ValueError('该漫画不在此来源的公开目录中')
    item.update(book)
    url = book['url']
    if src['kind'] == 'ubunchu':
        return _ubunchu(src, url)
    if src['kind'] == 'ndl':
        info = json.loads(net.request(src, url))
        try:
            metadata = {r['label']: r['value'] for r in info['metadata']}
            canvases = info['sequences'][0]['canvases']
            paths = [c['images'][0]['resource']['@id'] for c in canvases]
        except (KeyError, IndexError, TypeError):
            raise ValueError('图书馆没有返回完整的 IIIF 目录') from None
        if metadata.get('Access Restrictions') != 'PDM':
            raise ValueError('此卷当前未标注为公有领域，暂不提供直读')
        prefix = url.removesuffix('manifest.json')
        if (not 0 < len(paths) <= 5000 or len(paths) != len(set(paths)) or '北斎漫画' not in info.get('label', '')
                or not all(re.fullmatch(re.escape(prefix) + r'R\d+/full/full/0/default\.jpg', path) for path in paths)):
            raise ValueError('馆藏未返回对应卷册图页，请到原站核对')
        pages = [image_url(src, url, path) for path in paths]
        return [net.entry(info['label'], url, 'images', images=pages, count=len(pages))]
    # 杜克大学阅读页以封面、000 至 074、封底排印。核对出版方阅读页的图版路径和末页。
    first = document(net.request(src, url))
    last = document(net.request(src, DUKE + 'backcover'))
    base = 'https://law.duke.edu/centers/cspd/comics/2006/medium/BbL_'
    if (base + 'frontcover.jpg' not in first.xpath('//img/@src')
            or base + 'backcover.jpg' not in last.xpath('//img/@src')
            or not any(urljoin(DUKE, path) == DUKE + '74' for path in last.xpath('//a/@href'))):
        raise ValueError('出版方已更改图版目录，请到原站核对')
    names = ['frontcover', *(f'{n:03d}' for n in range(75)), 'backcover']
    pages = [image_url(src, url, base + name + '.jpg') for name in names]
    return [net.entry(book['title'], url, 'images', images=pages, count=len(pages))]
