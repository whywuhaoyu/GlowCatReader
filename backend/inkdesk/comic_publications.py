"""出版社或作者在作品页逐项声明可用方式的图文出版物。"""
import re
from urllib.parse import quote, unquote, urljoin

SCIENCE = 'https://scitechvista.nat.gov.tw/Article/C000003/detail?ID='
SCIENCE_BOOKS = {
    'a8f2821b-af7e-4591-8ab1-30a46bc32b9a': (
        '病毒與人類的軍備競賽：抗病毒藥物與疫苗的作用機轉', '科技大觀園 · HEHO健康',
        '病毒与人类的军备竞赛 抗病毒药物与疫苗的作用机制', 11),
}
NYLNOOK = 'https://nylnook.maour.eu/'
CC_RELEASE = 'https://creativecommons.org/2008/02/26/download-sharing-creative-works/'
CC_PDF = 'https://mirrors.creativecommons.org/comics/sharingcreativeworks/sharingcreativeworks.pdf'
WIPO = 'https://www.wipo.int/publications/zh/details.jsp?id='
HEALTHY_LEAGUE = (
    ('tc', 'ch', '繁体中文', '健康聯盟漫畫', ('第1話：我哋都準備好！', '第2話：癌症要點預防呢?!')),
    ('en', 'en', '英文', 'Healthy League Comic Strips', ('Issue 1: We are ready!', 'Issue 2: Cancers are preventable')),
)
MHLW_TOPICS = {
    '共通教材': '通用篇', '介護業': '护理篇', 'ビルクリーニング業': '楼宇清洁篇',
    '製造業（素形材産業、産業機械製造業、電気・電子情報関連産業）': '制造业篇',
    '自動車整備業': '汽车维修篇', '航空業': '航空篇', '宿泊業': '住宿业篇',
    '飲食料品製造業': '食品饮料制造篇', '外食業': '餐饮篇', '陸上貨物運送事業': '陆路货运篇',
    'フォークリフト': '叉车篇', 'クレーン・玉掛け作業': '起重吊装篇', '小売業': '零售篇',
    '食品加工業': '食品加工篇', '溶接業': '焊接篇', '鋳造業': '铸造篇',
    '化学物質取扱い（基礎）': '化学品基础篇', '化学物質取扱い（管理）': '化学品管理篇',
    '製材業': '木材加工篇', '生コンクリート製造業': '预拌混凝土篇', '鉄工作業': '铁工作业篇',
    '倉庫業': '仓储篇', '塗装': '涂装篇', 'めっき': '电镀篇', '交通労働災害': '交通工伤篇',
    '人や重量物の運搬作業': '人员与重物搬运篇',
}
MHLW_LANGUAGES = {
    '中国語': '简体中文', '日本語': '日文', '韓国語': '韩文', '英語': '英文', 'ベトナム語': '越南文',
    'タガログ語': '他加禄文', 'クメール語': '高棉文', 'インドネシア語': '印度尼西亚文',
    'タイ語': '泰文', 'ミャンマー語': '缅甸文', 'ネパール語': '尼泊尔文', 'モンゴル語': '蒙古文',
    'スペイン語': '西班牙文', 'ポルトガル語': '葡萄牙文',
}
WIPO_TITLES = (
    (65, 483, 'marks', '商标漫画书', 'Trademarks Comic Book 商標'),
    (66, 484, 'copyright', '版权漫画书', 'Copyright Comic Book 版權 著作权'),
    (67, 485, 'patents', '专利漫画书', 'Patents Comic Book 專利'),
)
WIPO_LANGUAGES = {
    'zh': ('简体中文', '中文'), 'en': ('英文', 'English'), 'fr': ('法文', 'Français'),
    'es': ('西班牙文', 'Español'), 'ar': ('阿拉伯文', 'عربي'), 'ru': ('俄文', 'Русский'),
    'pt': ('葡萄牙文', 'Português'),
}
# 各语言版本的原作发布页与出版方列明的成品文件。只取整卷 PDF，不跟随程序或资源包链接。
NYLNOOK_BOOKS = (
    ('en/comics/climate-frogs/', 'Climate Change Explained to Frogs', '英文', '气候变化 青蛙'),
    ('fr/bd/climat-grenouilles/', 'Le changement climatique expliqué aux grenouilles', '法文', '气候变化 青蛙'),
    ('fr/bd/climat-grenouilles-breton/', "Ar cheñchamant hin displeget d'ar gleskered", '布列塔尼文', '气候变化 青蛙'),
    ('en/comics/mokatori-ep1-business-as-usual/', 'Mokatori - Ep. 1 - Business as Usual', '英文', '气候 未来'),
    ('fr/bd/mokatori-ep1-business-as-usual/', 'Mokatori - Ép. 1 - Business as usual', '法文', '气候 未来'),
)
# 只认可刊物页公示的阅读版，不把印刷拼版、预览图或分段附件当作另一部作品。
DISASTER_BOOKS = {
    'jma-manga': {
        'manga_east_01.pdf': ('南海トラフマンガ東側編', '南海海槽 地震 东侧篇'),
        'manga_west_01.pdf': ('南海トラフマンガ西側編', '南海海槽 地震 西侧篇'),
    },
    'yodo-comic': {
        'nb3uba0000001yxy-att/comic.pdf': ('ぼくたちのハザードマップ', '我们的灾害地图 洪水 防灾'),
    },
}
SOURCES = [
    dict(id='healthy-league', name='香港衞生防護中心 · 健康聯盟', kind='open-volumes',
         url='https://www.chp.gov.hk/tc/healthtopics/content/25/47027.html', language='繁体中文、英文',
         author='香港特別行政區政府衞生署', region='国漫', allow_download=True,
         note='香港特別行政區政府衞生署原版漫画 · 仅作个人阅读，整册未删改，保留出处和原始版权，不作商业用途'),
    dict(id='mhlw-manga', name='日本厚生劳动省 · 工作安全与健康漫画', kind='open-volumes',
         url='https://www.mhlw.go.jp/stf/newpage_13668.html', language='、'.join(MHLW_LANGUAGES.values()),
         author='日本厚生劳动省（厚生労働省）', region='日漫', allow_download=True,
         note='日本厚生劳动省原版教育漫画 · 个人阅读 PDF，保留原署名及第三方权利说明 · 题材与语种以官网为准'),
    dict(id='wipo-comics', name='世界知识产权组织 · 漫画书', url=WIPO + '65', kind='open-volumes',
         author='世界知识产权组织（WIPO）', language='简体中文、英文、法文、西班牙文、阿拉伯文、俄文、葡萄牙文',
         note='WIPO · 商标、版权和专利漫画 · 通过原站获取完整 PDF 供个人阅读，保留原署名和权利声明',
         allow_download=True),
    dict(id='jma-manga', name='日本气象厅 · 南海海槽地震漫画',
         url='https://www.jma.go.jp/jma/kishou/books/nteq_manga/index.html',
         kind='open-volumes', author='気象庁', language='日文', region='日漫',
         note='日本气象厅原版整卷 PDF · 东、西两篇，保留出处与第三方权利说明', allow_download=True),
    dict(id='yodo-comic', name='淀川河川事务所 · 防灾漫画',
         url='https://www.kkr.mlit.go.jp/yodogawa/activity/comit/suigai_kyogikai/kyozai/comic.html',
         kind='open-volumes', author='京都精華大学 · 淀川河川事務所', language='日文', region='日漫',
         note='洪水防灾漫画 · 仅供个人获取原站整卷 PDF，不转载、转用或销售', allow_download=True),
    dict(id='scitechvista', name='科技大觀園 · 科普漫畫', url=SCIENCE + next(iter(SCIENCE_BOOKS)),
         kind='science-comics', author='科技大觀園', language='繁体中文', region='国漫',
         note='科普短篇 · 仅限原文明确标注 CC BY-NC-ND 3.0 TW 的作品 · 保留署名和原图，不作商业用途',
         allow_download=True),
    dict(id='nylnook', name='Nylnook · 气候与未来', url=NYLNOOK + 'en/comics/', kind='open-volumes',
         author='Camille Bissuel', language='英文、法文、布列塔尼文',
         note='作者开放整卷 · 两部作品的各语言版 · CC BY-SA 4.0', allow_download=True),
    dict(id='cc-works', name='Creative Commons · 共享创作', url=CC_RELEASE, domains='mirrors.creativecommons.org',
         kind='open-volumes', author='Alex Roberts · Rebecca Rojer · Jon Phillips', language='英文',
         note='公有领域漫画 · 2008 年历史读物，部分许可说明已过时，现行规则请看原站', allow_download=True),
]


SOURCE_IDS = {source['id'] for source in SOURCES}


def _nylnook_pdf(title):
    return NYLNOOK + 'download/' + quote(title + ' - HD ebook.pdf')


def _wipo_editions():
    """同一出版物的各语种由出版社直接列出，葡萄牙文只有版权册且路径不同。"""
    for code, (lang, label) in WIPO_LANGUAGES.items():
        for page, number, topic, title, aliases in WIPO_TITLES:
            if code == 'pt' and number != 484:
                continue
            prefix = '' if code == 'pt' else f'{topic}/{number}/'
            file = f'https://www.wipo.int/edocs/pubdocs/{code}/{prefix}wipo_pub_{number}.pdf'
            yield WIPO + str(page), file, title, lang, label, f'WIPO {number} {aliases} {label}'


def _healthy_league(src):
    """原站繁简界面使用同一份繁体原件。只列原站标明的两话及对应英文版。"""
    from . import comic_net_sources as net
    from .source_rules import document, public_url

    results = []
    for lang, code, language, series, titles in HEALTHY_LEAGUE:
        index = src['url'].replace('/tc/', f'/{lang}/')
        doc = document(net.request(src, index))
        if doc.xpath('normalize-space(//h1)') != series:
            raise ValueError('原站健康联盟漫画的标题已变更，请到发布页核对')
        current = {(a.get('href'), a.get('title')) for a in doc.xpath('//a[@href][@title]')}
        for number, title in enumerate(titles, 1):
            file = f'/files/pdf/comic_strip_issue_{number}_{code}.pdf'
            if (file, title) in current:
                results.append(net.entry(f'{series} · {title}', public_url(file, index), 'file', ext='.pdf',
                                         author=src['author'], language=language,
                                         aliases=f'健康联盟 漫画 健康聯盟 Healthy League 第{number}话',
                                         description=f"出自香港衞生防護中心 {index} · {src['note']}"))
    if not results:
        raise ValueError('原站没有列出已核对过的健康联盟漫画卷册')
    return results


def _mhlw_books(src):
    """只认厚生劳动省教育漫画页中有效的题材、语种及正式 PDF。下载检查会重新读取本目录。"""
    from . import comic_net_sources as net
    from .source_rules import document, public_url

    doc = document(net.request(src, src['url']))
    if doc.xpath('normalize-space(//main//h1)') != 'マンガでわかる働く人の安全と健康（教育用教材）':
        raise ValueError('原站没有返回工作安全与健康漫画目录')
    result = {}
    links = set()
    topic = ''
    for node in doc.xpath('//main//h2|//main//a[@href]'):
        if node.tag == 'h2':
            topic = node.text_content().strip()
            continue
        path = node.get('href')
        if topic not in MHLW_TOPICS or not re.fullmatch(r'/content/11300000/[A-Za-z0-9_-]+\.pdf', path):
            continue
        label = re.split(r'[［\[]', node.text_content().strip(), maxsplit=1)[0].strip()
        lang = MHLW_LANGUAGES.get(label)
        if not lang or path in links:
            continue
        key = (label, topic)
        if key in result:
            raise ValueError('原站同一篇、同一语种出现多份文件，请到原站核对')
        links.add(path)
        result[key] = net.entry(f'工作安全与健康漫画 · {MHLW_TOPICS[topic]} · {lang}', public_url(path, src['url']),
                                'file', author=src['author'], ext='.pdf', language=lang,
                                aliases=f'职业安全 劳动安全 マンガでわかる働く人の安全と健康 {label} {topic}',
                                description=f"出自厚生労働省ホームページ {src['url']} · {src['note']}")
    if not result:
        raise ValueError('原站目录没有列出可核对的整册漫画')
    return [result[label, topic] for label in MHLW_LANGUAGES for topic in MHLW_TOPICS if (label, topic) in result]


def publication_books(src):
    from . import comic_net_sources as net

    if src['id'] == 'healthy-league':
        return _healthy_league(src)
    if src['id'] == 'mhlw-manga':
        return _mhlw_books(src)
    if src['id'] == 'wipo-comics':
        return [net.entry(f'{title} · {lang}', file, 'file', author=src['author'], ext='.pdf',
                          language=lang, aliases=aliases, description=src['note'])
                for _, file, title, lang, _, aliases in _wipo_editions()]
    if src['id'] in DISASTER_BOOKS:
        from .source_rules import document, public_url

        root = document(net.request(src, src['url']))
        links = {urljoin(src['url'], a.get('href')): a.text_content() for a in root.xpath('//a[@href]')}
        books = []
        for filename, (title, aliases) in DISASTER_BOOKS[src['id']].items():
            url = public_url(filename, src['url'])
            label = links.get(url, '')
            if title in label and (src['id'] != 'jma-manga' or '閲覧用' in label):
                books.append(net.entry(title, url, 'file', author=src['author'], ext='.pdf', aliases=aliases))
        if not books:
            raise ValueError('发布机构没有列出对应的整卷阅读版，请到原站核对')
        return books
    if src['id'] == 'scitechvista':
        return [net.entry(title, SCIENCE + key, author=author, aliases=aliases + ' 科技大观园 漫画',
                          description=f'{author} · CC BY-NC-ND 3.0 TW · 原版共 {count} 页，原站保留署名与出处。')
                for key, (title, author, aliases, count) in SCIENCE_BOOKS.items()]
    if src['id'] == 'nylnook':
        return [net.entry(f'{title} · {lang}', _nylnook_pdf(title), 'file', author=src['author'],
                          ext='.pdf', language=lang, aliases=aliases)
                for _, title, lang, aliases in NYLNOOK_BOOKS]
    if src['id'] == 'cc-works':
        return [net.entry('Sharing Creative Works', CC_PDF, 'file', author=src['author'], ext='.pdf')]
    raise ValueError('未识别的出版物来源')


def verify_volume(src, url):
    """下载前复核作品页的许可和文件对应关系。旧发布页的链接统一用同主机的 HTTPS。"""
    from . import comic_net_sources as net
    from .source_rules import document

    if src['id'] == 'wipo-comics':
        edition = next((r for r in _wipo_editions() if r[1] == url), None)
        if not edition:
            raise ValueError('未收录这本漫画的该语言版')
        page, _, title, _, label, _ = edition
        doc = document(net.request(src, page))
        if doc.xpath('normalize-space(//h1)') != title or not any(
                a.get('href') == url and a.text_content().strip() == label for a in doc.xpath('//a[@href]')):
            raise ValueError('出版方没有列出该漫画的对应语种 PDF，请到原站核对')
        return
    if src['id'] == 'nylnook':
        page = next((path for path, title, _, _ in NYLNOOK_BOOKS if _nylnook_pdf(title) == url), None)
        if not page:
            raise ValueError('没有收录这个版本')
        doc = document(net.request(src, NYLNOOK + page))
        if not doc.xpath('//a[contains(@href, "creativecommons.org/licenses/by-sa/4.0/")]'):
            raise ValueError('作者页未提供对应的开放许可声明')
    elif src['id'] == 'cc-works' and url == CC_PDF:
        doc = document(net.request(src, CC_RELEASE))
        if 'public domain' not in doc.text_content().casefold():
            raise ValueError('原站许可说明已变更，请重新核对')
    else:
        raise ValueError('未收录的整卷文件')
    if not any(unquote(href.replace('http://', 'https://', 1)) == unquote(url) for href in doc.xpath('//a/@href')):
        raise ValueError('原站未列出对应的公开卷册')


def science_episodes(src, item):
    from . import comic_net_sources as net
    from .source_rules import document, image_url

    book = next((row for row in publication_books(src) if row['url'] == item.get('url')), None)
    if not book:
        raise ValueError('仅收录具有明确许可的科普漫画')
    url = book['url']
    expected = SCIENCE_BOOKS[url.removeprefix(SCIENCE)][3]
    doc = document(net.request(src, url))
    title = doc.xpath('normalize-space(//h2[contains(@class, "kf-det-title")])')
    if title != '【漫畫】' + book['title'] or 'HEHO健康' not in doc.xpath('string(//div[@class="DetailContent"])'):
        raise ValueError('原站漫画作品已变更，暂时无法核实')
    rights = doc.cssselect('.DetailContent .Stv-CCPL a[href]')
    if not any(re.fullmatch(r'https?://creativecommons\.org/licenses/by-nc-nd/3\.0/tw/?', a.get('href'))
               for a in rights):
        raise ValueError('此作品的署名、非商业、禁止改作许可已无法核实')
    # 依照原站正文顺序保留封面、内页和参考资料。缺页或重复页不能作为完整短篇入架。
    images = doc.cssselect('.DetailContent .kf-det-content img.wcmImageHolder')
    paths = [img.get('src', '') for img in images]
    if len(paths) != expected or len(set(paths)) != expected or not all(
            re.fullmatch(r'/FileDownload/Article/\d+\.jpg', path) for path in paths):
        raise ValueError('原站漫画页数或图片位置有变化，请在官网核对')
    item.update(book)
    links = [image_url(src, url, path) for path in paths]
    return [net.entry(book['title'], url, 'images', count=len(links), images=links)]
