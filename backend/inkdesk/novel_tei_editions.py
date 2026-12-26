"""ELTeC、MiMoText、CLiGS 和 DiBiLit 的开放小说。按项目原书目定位，只读逐卷声明开放的 TEI 原文。"""
import csv
from io import StringIO
import re
from urllib.parse import unquote

from lxml import etree

from . import comic_net_sources as net, source_rules as rules
from . import novel_dibilit
from .novel_index import key, page_of, public_index


_ELTEC = 'https://distantreading.github.io/ELTeC/'
_MIMOTEXT = 'https://raw.githubusercontent.com/MiMoText/roman18/master/'
_BY = 'https://creativecommons.org/licenses/by/4.0/'
_ZERO = 'https://creativecommons.org/publicdomain/zero/1.0/deed.en'
_CONHA = 'https://raw.githubusercontent.com/cligs/conha19/main/'
_RIGHTS = 'https://raw.githubusercontent.com/cligs/data-nh/master/corpus/metadata_copyright.csv'
_PD = 'https://creativecommons.org/publicdomain/mark/1.0/deed.de'
COUNTRIES = {'阿根廷': 'Argentina', '古巴': 'Cuba', '墨西哥': 'Mexico'}
_SUBGENRES = {
    'histórica': '历史', 'sentimental': '情感', 'de costumbres': '风俗', 'social': '社会', 'política': '政治',
    'abolicionista': '废奴', 'científica': '科学', 'criminal': '犯罪', 'psicológica': '心理', 'moralista': '伦理',
    'de la ciudad': '都市', 'gauchesca': '高乔文学', 'de viajes': '旅行', 'Künstlerroman': '艺术家小说',
    'indigenista': '原住民文学', 'doméstica': '家庭',
}
SOURCES = [
    novel_dibilit.SOURCE,
    dict(id='eltec', kind='eltec', name='ELTeC · 欧洲小说文库', url=_ELTEC, domains='raw.githubusercontent.com',
         note='欧洲文学史远读计划 · 默认英文，可按语言切换书目 · 仅原站分章且标明 CC BY 4.0 的版本',
         allow_download=True),
    dict(id='conha19', kind='conha19', name='CLiGS · 拉丁美洲小说', url=_CONHA,
         note='阿根廷、古巴、墨西哥 · 西语原著 · 版权表与开放书目的交集 · 仅限逐本注明公有领域的文本',
         allow_download=True),
    dict(id='mimotext', kind='mimotext', name='MiMoText · 十八世纪法国小说', url=_MIMOTEXT,
         note='特里尔大学数字人文中心 · 按原书章节或书信阅读 · 法文精选 · CC0 1.0', allow_download=True),
]
IDS = {s['id'] for s in SOURCES}
LANGUAGES = {
    '英文': 'eng', '法文': 'fra', '德文': 'deu', '西班牙文': 'spa', '意大利文': 'ita', '葡萄牙文': 'por',
    '匈牙利文': 'hun', '波兰文': 'pol', '塞尔维亚文': 'srp', '斯洛文尼亚文': 'slv',
    '挪威文': 'nor', '瑞典文': 'swe', '乌克兰文': 'ukr',
}
# 只为已核对的条目补充中文检索词，正文仍是原文。索引号不是译本或新来源。
_ALIASES = {
    'ENG18471': '呼啸山庄 艾米莉 勃朗特', 'ENG18480': '名利场 萨克雷', 'ENG18482': '玛丽巴顿 盖斯凯尔',
    'ENG18530': '荒凉山庄 狄更斯', 'ENG18540': '艰难时世 狄更斯', 'ENG18570': '教授 夏洛蒂 勃朗特',
    'ENG18652': '爱丽丝梦游仙境 爱丽丝漫游奇境 卡罗尔', 'ENG18721': '米德尔马契 乔治 艾略特',
    'ENG18860': '卡斯特桥市长 哈代', 'ENG18900': '福尔摩斯 四签名 柯南道尔', 'ENG18952': '时间机器 威尔斯',
    'FRA00502': '邦斯舅舅 巴尔扎克', 'FRA01301': '情感教育 福楼拜', 'FRA01302': '包法利夫人 福楼拜',
    'FRA02701': '漂亮朋友 莫泊桑', 'FRA02702': '一生 莫泊桑', 'FRA04001': '十五岁的小船长 凡尔纳',
    'FRA04901': '玛戈王后 大仲马',
}
# 仅收录已由原版 XML 确认有多章或多封书信的作品。校验原始编号，绝不拼接不同版本。
_MIMO_BOOKS = {
    'Voltaire_Micromegas': '伏尔泰 微型巨人', 'Voltaire_Candide': '伏尔泰 老实人 憨第德',
    'Voltaire_Amabed': '伏尔泰', 'Voltaire_Homme': '伏尔泰', 'Voltaire_Ingenu': '伏尔泰 天真汉',
    'Voltaire_Jenni': '伏尔泰', 'Voltaire_Oreilles': '伏尔泰', 'Voltaire_Princesse': '伏尔泰 巴比伦公主',
    'Voltaire_Taureau': '伏尔泰 白公牛', 'Abbes_Voyage': '', 'Arnaud_Epoux': '', 'Arnaud_Matinees': '',
    'Beaumont_Clarice': '博蒙夫人', 'Bernardin_Paul': '保尔和薇吉妮', 'Diderot_Oiseau': '狄德罗',
    'Diderot_Supplement': '狄德罗', 'Florian_Estelle': '', 'Florian_Galatee': '', 'Florian_Numa': '',
    'Fourqueux_Zely': '', 'Genlis_Adele': '', 'Genlis_Chevaliers': '', 'Genlis_Emigres': '', 'Genlis_Meres': '',
    'Marmontel_Belisaire': '', 'Marmontel_Contes': '', 'Marmontel_Dejeunes': '', 'Marmontel_Incas': '',
}
AUTHORS = {'伏尔泰': 'Voltaire', '狄德罗': 'Diderot', '弗洛里昂': 'Florian', '让利斯夫人': 'Genlis',
            '马蒙泰尔': 'Marmontel'}
_NS = {'t': 'http://www.tei-c.org/ns/1.0'}
_ID = '{http://www.w3.org/XML/1998/namespace}id'
# 已复核的单章、无分章文档，以及缺少逐书许可的版本不再出现在书目中。
_EXCLUDED = {'IT18370', 'UKR18411', 'SPA4026', 'POR0100', 'SRP19203', 'NOR0075'}


def _item(url, address, identifier, name, author, language, year, aliases, note):
    return dict(url=url, title=name[:256], author=author[:160], language=language,
                description=' · '.join(x for x in (language, year, note) if x),
                _xml=address, _id=identifier, _match=key(' '.join((identifier, name, author, year, aliases))))


def _eltec_catalog(src):
    code = src['_section']
    language = next(k for k, v in LANGUAGES.items() if v == code)
    base = _ELTEC + code + '/'
    directory = f'https://raw.githubusercontent.com/COST-ELTeC/ELTeC-{code}/master/level1/'
    root = rules.load(src, base + 'index.html')
    for row in root.xpath('//tr[td]'):
        cells = row.xpath('./td')
        if len(cells) < 8:
            continue
        identifier = cells[0].xpath('string(a[1])').strip()
        page = cells[0].xpath('string(a[1]/@href)').strip()
        address = cells[0].xpath('string(a[2]/@href)').strip()
        name, author = (rules._plain(cells[i]) for i in (6, 7))
        year = re.match(r'[12][0-9]{3}', rules._plain(cells[5]))
        death = re.search(r'[-–]\s*([0-9]{4})\s*\)', author)
        # 编码栏偶尔沿用旧版标记，以指向本语种 level1 文件的实际链接为准。
        if (not re.fullmatch(r'[A-Za-z]{2,4}[0-9]{2,12}', identifier) or page != identifier + '.html'
                or not address.startswith(directory) or not name or not death or int(death[1]) > 1955
                or (year and int(year[0]) > 1930) or identifier in _EXCLUDED):
            continue
        filename = unquote(address[len(directory):])
        if not re.fullmatch(re.escape(identifier) + r'(?:_[\w-]+)?\.xml', filename):
            continue
        yield _item(base + page, address, identifier, name, author, language, year[0] if year else '',
                    _ALIASES.get(identifier, ''), src['note'])


def _mimotext_catalog(src):
    raw = net.request(src, _MIMOTEXT + 'metadata.tsv')
    entries = {}
    for row in csv.DictReader(StringIO(raw.decode('utf-8-sig')), delimiter='\t'):
        identifier = row.get('filename')
        if identifier not in _MIMO_BOOKS or row.get('copyright_status') != _ZERO:
            continue
        name = (row.get('title') or '').strip()
        author = (row.get('au-name') or '').strip()
        year = (row.get('firsted-yr') or '').strip()
        if not name or not author or not re.fullmatch(r'17[0-9]{2}|1800', year):
            continue
        url = _MIMOTEXT + 'XML-TEI/files/' + identifier + '.xml'
        entries[identifier] = _item(url, url, identifier, name, author, '法文', year, _MIMO_BOOKS[identifier], src['note'])
    for identifier in _MIMO_BOOKS:
        if identifier in entries:
            yield entries[identifier]


def _conha_catalog(src):
    # metadata_free 与项目版权清单有少数差异，只取两表均明确开放、出版时间相同的版本。
    records = csv.DictReader(StringIO(net.request(src, _RIGHTS).decode('utf-8-sig')))
    cleared = {r['cligs-idno']: r for r in records if r.get('copyright') == 'open domain' and r.get('cligs-idno')}
    records = csv.DictReader(StringIO(net.request(src, _CONHA + 'metadata_free.csv').decode('utf-8-sig')))
    for row in records:
        uid = row.get('idno', '')
        pub = cleared.get(uid)
        year = row.get('year', '')
        if (not pub or not re.fullmatch(r'nh[0-9]{4}', uid) or not re.fullmatch(r'1[89][0-9]{2}', year)
                or year != pub.get('year of first publication') or row.get('country') not in COUNTRIES.values()):
            continue
        title, author = (str(pub.get(field) or '').strip() for field in ('title', 'author'))
        if not title or not author:
            continue
        group = next(name for name, country in COUNTRIES.items() if country == row['country'])
        genre = _SUBGENRES.get(row.get('subgenre-theme', '').removeprefix('novela '), '拉丁美洲文学')
        aliases = ' '.join((group, genre, row.get('author-short', ''), row.get('title-short', '')))
        url = _CONHA + 'tei/' + uid + '.xml'
        item = _item(url, url, uid, title, author, '西班牙文', year, aliases, f'{group} · {genre} · {src["note"]}')
        yield dict(item, genres=[group, genre], _group=group)


def _catalog(src, code=''):
    if src['kind'] == 'dibilit':
        return public_index(src, novel_dibilit.catalog)
    if src['kind'] == 'conha19':
        return public_index(src, _conha_catalog)
    if src['kind'] == 'mimotext':
        return public_index(src, _mimotext_catalog)
    if code not in LANGUAGES.values():
        raise ValueError('该语种不在当前 ELTeC 目录内')
    return public_index(dict(src, _section=code), _eltec_catalog)


def _visible(row):
    return {k: v for k, v in row.items() if not k.startswith('_')}


def search(src, query, page):
    category = src.get('_category', '')
    if src['kind'] == 'eltec':
        code = LANGUAGES.get(category, 'eng')
        # 单本跨语言查找只需读对应的一个书目，不并发请求所有语种。
        if not category and query:
            alias = next((uid for uid, names in _ALIASES.items() if key(query) in key(names)), '')
            if alias.startswith('FRA'):
                code = 'fra'
        author = ''
    else:
        code = ''
        author = AUTHORS.get(category, '')
    term = novel_dibilit.normalize(query) if src['kind'] == 'dibilit' else key(query)
    rows = [_visible(row) for row in _catalog(src, code).values()
            if (not author or row['_id'].startswith(author + '_')) and term in row['_match']
            and (not category or row.get('_group', category) == category)]
    return page_of(rows, page)


def _record(src, url):
    code = ''
    if src['kind'] == 'eltec':
        match = re.fullmatch(re.escape(_ELTEC) + r'([a-z]{3})/[A-Za-z]{2,4}[0-9]{2,12}\.html', url)
        if not match:
            raise ValueError('ELTeC 作品地址无效')
        code = match[1]
    elif src['kind'] == 'conha19':
        if not re.fullmatch(re.escape(_CONHA) + r'tei/nh[0-9]{4}\.xml', url):
            raise ValueError('拉丁美洲小说原站书号无效')
    elif src['kind'] == 'dibilit':
        if not url.startswith(novel_dibilit.BASE):
            raise ValueError('DiBiLit 作品地址无效')
    elif not url.startswith(_MIMOTEXT + 'XML-TEI/files/'):
        raise ValueError('MiMoText 作品地址无效')
    row = _catalog(src, code).get(url)
    if not row:
        raise ValueError('作品不在原站开放分章书目内')
    return row


def book(src, url):
    return _visible(_record(src, url))


def _words(node):
    return ' '.join(''.join(node.itertext()).split())


def _notice(record, header, sid):
    statement = header.find('t:fileDesc/t:publicationStmt', _NS)
    if sid == 'conha19':
        availability = header.find('t:fileDesc/t:publicationStmt/t:availability[@status="free"]', _NS)
        if (availability is None or _PD not in availability.xpath('.//t:ref/@target', namespaces=_NS)
                or 'This work is in the public domain' not in _words(availability)):
            raise ValueError('原版未声明该书为公有领域作品')
        return (f'\n\n{record["title"]} · {record["author"]}\n'
                'CLiGS · conha19 · Ulrike Henny-Krahmer 编 · 原文分章排版，不含校注\n'
                f'{record["_xml"]}\nPublic Domain Mark 1.0 · {_PD}')
    mimo = sid == 'mimotext'
    target = _ZERO if mimo else _BY
    if statement is None or statement.xpath('t:availability/t:licence/@target', namespaces=_NS) != [target]:
        raise ValueError('这份原版 XML 未声明当前允许的开放许可')
    credits = header.xpath('t:fileDesc/t:titleStmt/t:editor|t:fileDesc/t:titleStmt/t:respStmt/t:name', namespaces=_NS)
    names = list(dict.fromkeys(_words(e) for e in credits if _words(e)))
    if mimo:
        project = 'MiMoText · Roman18 · Julia Röttgermann 等编 · 特里尔大学数字人文中心'
        terms = 'CC0 1.0'
    else:
        project = 'ELTeC · COST Action CA16204 · Distant Reading for European Literary History'
        terms = 'CC BY 4.0'
    return (f'\n\n{record["title"]} · {record["author"]}\n{project}\n'
            + ('版本贡献者　' + '、'.join(names) + '\n' if names else '')
            + f'{record["_xml"]}\n依据 TEI 原文章节分段排版，不含校注 · {terms}\n{target}')


def _read_unit(part, number):
    # 只把原版正文中有独立分章或书信标记的结构用作章节。编者说明、页码、校注不进入正文。
    head = part.find('t:head', _NS)
    label = _words(head) if head is not None else ''
    if not label:
        label = f'第 {number} 封信' if part.get('type') == 'letter' else f'第 {number} 章'
    groups = part.xpath('.//t:p|.//t:l|.//t:item|.//t:ab|.//t:dateline|.//t:salute|.//t:signed|.//t:head',
                        namespaces=_NS)
    nodes = set(groups)
    lines = []
    for node in groups:
        if node is head or any(parent in nodes for parent in node.iterancestors()):
            continue
        value = _words(node)
        if value:
            lines.append(value)
    return label[:256], '\n'.join(lines)


def volumes(src, url):
    record = _record(src, url)
    data = net.request(src, record['_xml'])
    try:
        root = etree.fromstring(data, etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True,
                                                      remove_comments=True, remove_pis=True))
    except etree.XMLSyntaxError:
        raise ValueError('原站没有返回完整的 TEI 版本') from None
    header = root.find('t:teiHeader', _NS)
    body = root.find('t:text/t:body', _NS)
    identifier = root.get(_ID)
    if src['kind'] == 'conha19':
        identifier = root.findtext('t:teiHeader/t:fileDesc/t:publicationStmt/t:idno[@type="cligs"]', '', _NS)
    dibilit = src['kind'] == 'dibilit'
    if (root.tag != '{' + _NS['t'] + '}TEI' or root.getroottree().docinfo.doctype
            or (not dibilit and identifier != record['_id'])
            or header is None or body is None):
        raise ValueError('原版 TEI 书号或正文结构与目录不匹配')
    if dibilit:
        record, notice = novel_dibilit.details(record, data, header, _NS)
    else:
        notice = _notice(record, header, src['kind'])
    parts = body.xpath('.//t:div[@type="chapter" or @type="letter"]'
                       '[not(ancestor::t:div[@type="chapter" or @type="letter"])]', namespaces=_NS)
    etree.strip_elements(body, '{' + _NS['t'] + '}note', with_tail=False)
    units = ([(prefix, item) for part in parts for prefix, item in novel_dibilit.units(part, _NS)]
             if dibilit else [('', part) for part in parts])
    if not 2 <= len(units) <= rules.MAX_CHAPTERS:
        raise ValueError('这份原站版本没有可核对的多章或书信分节')
    rows = []
    for prefix, part in units:
        label, text = _read_unit(part, len(rows) + 1)
        # 原站部分书信集和分卷之间有空的 chapter 占位。不把占位显示成空白章节。
        if not text and not _words(part):
            continue
        if not text or len(text) + len(notice) > rules.MAX_TEXT:
            raise ValueError('原站有空章或单章篇幅超出支持范围')
        rows.append(((prefix + label)[:256], text + notice))
    if len(rows) < 2:
        raise ValueError('这份原站版本缺少多个有效章节')
    return _visible(record), rows
