"""独立漫画作者公开的多系列目录和已核过刊载顺序的短篇集。"""
import re

GEE = 'https://grisebouille.net/'
PEKOE = 'https://pekoeblaze.wordpress.com/'
STORIES = PEKOE + 'category/stories-comic/'
SERIES = {
    'en/serie/the-meteor-system': ('The Meteor System', 'tms', '史前世界 陨石'),
    'serie/la-chaine-meteore': ('La Chaîne Météore', 'lcm', '史前世界 陨石'),
    'serie/cases-noisette': ('Cases noisette', 'cn', '六格漫画'),
    'en/serie/frying-panels': ('Frying Panels', 'fp', '六格漫画'),
    'serie/comic-trip': ('Comic trip', 'ct', '荒诞短篇'),
    'en/serie/comic-trip-en': ('Comic Trip', 'cten', '荒诞短篇'),
    'serie/superflu': ('Superflu · 第 1 季', 's01', '超级英雄'),
    'en/serie/superfluous': ('Superfluous · 第 1 季', 's01EN', '超级英雄'),
}

# 原作网页明确展示的特殊编号。不可补抓官网没有列出的页，也不能用连载编号代替原图编号。
GEE_SPECIAL = {
    'when-its-ready': ['when-its-ready/ct_007_when_it_s_ready.png'],
    'anti-adblock': ['content/img/safe_ct_015.png'],
    'je-hais-le-telephone': [f'je-hais-le-telephone/ct_011_{n:02d}.png' for n in range(1, 20) if n != 9],
    'etats-dane': [f'etats-dane/ct_057a_{n:02d}.png' for n in range(1, 12)],
    'en/lets-chill-out-about-spoilers': [
        f'en/lets-chill-out-about-spoilers/cten_075_{n:02d}.png' for n in range(2, 15)],
}

# 各篇的授权按原作发布页单独核对。第一卷只收录许可相同、页序连续的前五篇。
VOLUMES = (
    ('Stories · 第 1 卷（前五篇选读）', (
        ('2013/05/12/announcing-stories-my-new-comics-series/', '封面与前言', 2),
        ('2013/05/12/from-stories-libraria-comic/', 'Libraria', 3),
        ('2013/05/14/from-stories-caveat-emptor-comic/', 'Caveat Emptor', 8),
        ('2013/05/18/from-stories-in-the-static-comic/', 'In the Static', 9),
        ('2013/05/21/from-stories-oneiroi-comic/', 'Oneiroi', 8),
        ('2013/05/23/from-stories-all-hallows-comic/', 'All Hallows', 8),
    )),
    ('Stories · 第 2 卷 · Stories and Meanings', (
        ('2013/06/03/introducing-stories-volume-2-stories-and-meanings-comic/', '封面与前言', 2),
        ('2013/06/04/from-stories-terrain-comic/', 'Terrain', 8),
        ('2013/06/05/from-stories-spark-comic/', 'Spark', 8),
        ('2013/06/07/from-stories-archive-comic/', 'Archive', 8),
        ('2013/06/10/from-stories-pilgrim-comic/', 'Pilgrim 与封底', 9),
    )),
)
BROGO = 'https://icculus.org/mwm/brogo/'
MONTHS = ('january', 'february', 'march', 'april', 'may', 'june', 'july', 'august',
          'september', 'october', 'november', 'december')
# 作者把每天的漫画按实际刊载月归档。2005 至 2014 有五个空月，之后改为不定期刊登。
BROGO_MONTHS = {
    2005: (1, 2, 3, 4, 6, 7, 8, 9, 10, 11, 12), 2007: (1, 2, 3, 4, 6, 7, 8, 9, 10, 11, 12),
    2008: (1, 3, 4, 7, 8, 9, 10, 11, 12), 2015: (1, 12), 2016: (12,), 2017: (5,), 2018: (12,),
    2019: (10,), 2020: (11,), 2021: (11,), 2022: (4,), 2023: (12,), 2024: (11,), 2025: (12,),
}
BROGO_ISSUES = {
    f'{BROGO}archives/{year}/{MONTHS[month-1]}.html': (year, month)
    for year in range(2005, 2026) for month in BROGO_MONTHS.get(year, range(1, 13))
}


def _brogo_chapters(src):
    from . import comic_net_sources as net
    from .source_rules import document

    home = document(net.request(src, BROGO + 'home.html'))
    if ('https://creativecommons.org/licenses/by-sa/4.0/' not in home.xpath('//a/@href')
            or 'archives/' not in home.xpath('//a/@href')):
        raise ValueError('Brogo 作者首页的许可或归档入口已变更')
    archive = document(net.request(src, src['url']))
    years = {a.strip('/') for a in archive.xpath('//a/@href') if re.fullmatch(r'\d{4}/?', a)}
    if not all(str(year) in years for year in range(2005, 2026)):
        raise ValueError('Brogo 原站有年份已不在公开目录中')
    return [net.entry(f'{year} 年 {month} 月', link, 'brogo') for link, (year, month) in BROGO_ISSUES.items()]


def _brogo_images(src, url):
    from . import comic_net_sources as net
    from .source_rules import document, image_url

    if url not in BROGO_ISSUES:
        raise ValueError('该月份不在 Brogo 的公开连载目录中')
    year, month = BROGO_ISSUES[url]
    doc = document(net.request(src, url))
    paths = list(dict.fromkeys(p for p in doc.xpath('//img/@src') if p.startswith('../../comics/')))
    # 2019 年 10 月是作者的归档月份，实际五幅原稿的日期是 9 月 22 至 26 日。
    if (year, month) == (2019, 10):
        if paths != [f'../../comics/strip2019-9-{day}.gif' for day in range(22, 27)]:
            raise ValueError('原站 2019 年的归档图页与已核过的版次不符')
    else:
        # 同一天可能连载两篇，原站把第二篇标成 (2)。
        pattern = rf'\.\./\.\./comics/strip{year}-{month}-[0-9]{{1,2}}(?:\(2\))?\.gif'
        if not paths or not all(re.fullmatch(pattern, p) for p in paths):
            raise ValueError('当月漫画的图页编号已变，请到原站核对')
    return [image_url(src, url, path) for path in paths]


SOURCES = [
    dict(id='brogo', kind='artist-series', name='Brogo · Malcolm Wilson', url=BROGO + 'archives/',
         author='Malcolm Wilson', language='英文', allow_download=True,
         note='2005 至 2025 年作者条漫档案 · 每月一章 · CC BY-SA 4.0，保留署名'),
    dict(id='grisebouille', kind='artist-series', name='Grise Bouille · 双语漫画', url=GEE + 'series',
         author='Simon “Gee” Giraudot', language='英文、法文', allow_download=True,
         note='作者原站的法文与英文版 · CC BY-SA · 保留作者署名和各篇许可，译本进度不同'),
    dict(id='pekoeblaze', kind='artist-series', name='PekoeBlaze · 短篇漫画', url=STORIES,
         author='PekoeBlaze', language='英文', allow_download=True,
         note='幻想与悬疑短篇，含惊悚情节 · 第 1 卷前五篇和第 2 卷 · CC BY-NC-ND · 非商业使用，保留原图和署名'),
]


def books(src):
    from . import comic_net_sources as net

    if src['id'] == 'brogo':
        return [net.entry('Brogo · 2005 至 2025 年连载', src['url'], author=src['author'], language='英文',
                          description=src['note'], count=len(BROGO_ISSUES))]
    if src['id'] == 'grisebouille':
        results = []
        for path, (title, _, aliases) in SERIES.items():
            lang = '英文' if path.startswith('en/') else '法文'
            results.append(net.entry(f'{title} · {lang}', GEE + path, author=src['author'], language=lang,
                                     description=src['note'], aliases=aliases))
        return results
    return [net.entry(title, PEKOE + chapters[0][0], author=src['author'], language='英文',
                      count=len(chapters), description=src['note'], aliases=' '.join(name for _, name, _ in chapters))
            for title, chapters in VOLUMES]


def _gee_chapters(src, url):
    from . import comic_net_sources as net
    from .source_rules import document

    series = url.removeprefix(GEE)
    code = SERIES[series][1]
    prefix = GEE + ('en/' if series.startswith('en/') else '')
    doc = document(net.request(src, url))
    result = {}
    for anchor in doc.cssselect('main .episodes a[href]'):
        link = anchor.get('href')
        slug = link.removeprefix(prefix)
        if not re.fullmatch(r'[a-z0-9-]+', slug):
            continue
        number = anchor.xpath('string(./div[@class="episode-nb"])').strip('() ')
        title = anchor.xpath('string(./div[@class="episode-name"])').strip()
        if not number.isdigit() or int(number) < 1 or not title:
            continue
        n = int(number)
        # 排除连载介绍、季间篇、游戏和幕后文章，只收录有正式集号的第一季。
        if code.startswith('s01') and slug != f's01e{n:02d}':
            continue
        if code in ('tms', 'lcm') and not slug.startswith(f'ep{n}-'):
            continue
        if n in result and result[n]['url'] != link:
            raise ValueError('原站连载中出现重复集号')
        result[n] = net.entry(f'{n}. {title}', link, 'grisebouille', series=series)
    if not result:
        raise ValueError('原站没有返回该系列的已发布集数')
    return [result[n] for n in sorted(result)]


def _gee_images(src, episode):
    from . import comic_net_sources as net
    from .source_rules import document, image_url

    series, url = episode.get('series'), episode['url']
    if series not in SERIES:
        raise ValueError('无效的连载系列')
    code = SERIES[series][1]
    prefix = GEE + ('en/' if series.startswith('en/') else '')
    if not re.fullmatch(re.escape(prefix) + '[a-z0-9-]+', url):
        raise ValueError('无效的原作章节地址')
    doc = document(net.request(src, url))
    if (GEE + series not in doc.xpath('//main//a[@class="nav-series"]/@href')
            or not any(link.startswith('https://creativecommons.org/licenses/by-sa/4.0/')
                       for link in doc.xpath('//a/@href'))):
        raise ValueError('作者网站的连载归属或授权信息已发生变化')
    paths = list(dict.fromkeys(doc.xpath('//main//img/@src')))
    special = GEE_SPECIAL.get(url.removeprefix(GEE))
    if special and code in ('ct', 'cten'):
        if paths != [GEE + p for p in special]:
            raise ValueError('短篇分格顺序与已核对的原版不符')
    elif code.startswith('s01'):
        number = re.fullmatch(r's01e([0-9]{2})', url.rsplit('/', 1)[-1])
        if (not number or len(paths) != 1
                or not re.fullmatch(re.escape(url + '/' + code + 'e' + number[1]) + r'[^/?#]+\.png', paths[0])):
            raise ValueError('无法确认第一季原稿')
    else:
        # 译版文件有时沿用原作的内部编号，展示集号仍以对应版本的目录为准。
        pattern = re.escape(url + '/' + code) + r'_([0-9]{3})_([0-9]{2})\.png'
        hits = [re.fullmatch(pattern, path) for path in paths]
        if (not paths or not all(hits) or len({hit[1] for hit in hits}) != 1
                or [int(hit[2]) for hit in hits] != list(range(1, len(paths) + 1))):
            raise ValueError('作者未返回当前版本连续的原稿图页')
    return [image_url(src, url, path) for path in paths]


def _story_files(volume, chapters, index):
    # 第一卷第 2、21 页的实际文件名是 page-21、page-211，不可按文件名排序。
    prefix = PEKOE + f'wp-content/uploads/2013/0{4 + volume}/2013-artwork-stories-volume-{volume}-'
    if index == 0:
        return [prefix + 'cover.jpg', prefix + 'introduction.jpg']
    start = 1 + sum(ch[2] for ch in chapters[1:index])
    cover = volume == 2 and index == len(chapters) - 1
    printed = {2: '21', 21: '211'} if volume == 1 else {}
    paths = [prefix + f'page-{printed.get(n, n)}.jpg' for n in range(start, start + chapters[index][2] - cover)]
    if cover:
        paths.append(prefix + 'back-cover.jpg')
    return paths


def _story_images(src, episode):
    from . import comic_net_sources as net
    from .source_rules import document, image_url

    url = episode['url']
    expected = next((_story_files(volume, chapters, i) for volume, (_, chapters) in enumerate(VOLUMES, 1)
                     for i, (path, _, _) in enumerate(chapters) if url == PEKOE + path), None)
    if not expected:
        raise ValueError('此篇不在核过许可的故事选集中')
    doc = document(net.request(src, url))
    body = doc.cssselect('article .entry-content')
    if len(body) != 1:
        raise ValueError('作者漫画正文格式已变化')
    labels = re.findall(r'Creative Commons\s+([a-z-]+)', body[0].text_content(), re.I)
    if not labels or not all(label.upper() in ('BY-NC-ND', 'BY-ND-NC') for label in labels):
        raise ValueError('作者当前未明确标注本篇的原有非商业许可')
    paths = body[0].xpath('.//img/@data-orig-file')
    if paths != expected:
        raise ValueError('短篇的官网图版与核过的本卷页序不符')
    return [image_url(src, url, path) for path in paths]


def episodes(src, item):
    from . import comic_net_sources as net
    from .source_rules import document

    book = next((b for b in books(src) if b['url'] == item['url']), None)
    if not book:
        raise ValueError('未收录该作者的这部作品')
    item.update(book)
    if src['id'] == 'brogo':
        return _brogo_chapters(src)
    if src['id'] == 'grisebouille':
        return _gee_chapters(src, book['url'])
    chapters = next(chapters for _, chapters in VOLUMES if book['url'] == PEKOE + chapters[0][0])
    wanted = {PEKOE + path for path, _, _ in chapters}
    # 独立作品及手稿也出现在作者博客内，只从原站短篇分类核对已登记的文章。
    for directory in (STORIES, STORIES + 'page/2/'):
        doc = document(net.request(src, directory))
        wanted.difference_update(doc.xpath('//article//h1/a/@href|//article//h2/a/@href'))
        if not wanted:
            return [net.entry(name, PEKOE + path, 'pekoeblaze', count=count) for path, name, count in chapters]
    raise ValueError('原站短篇分类中缺少本卷的部分文章，暂时保留已有目录')


def images(src, episode):
    if src['id'] != episode.get('mode'):
        raise ValueError('短篇与原始发布站点不匹配')
    if src['id'] == 'brogo':
        return _brogo_images(src, episode['url'])
    if src['id'] == 'grisebouille':
        return _gee_images(src, episode)
    return _story_images(src, episode)
