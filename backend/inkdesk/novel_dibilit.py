"""DiBiLit 德语文学。按原项目公开文件树检索，打开时核对版本、出版者与逐书许可。"""
import hashlib
import json
import re

from . import comic_net_sources as net
from .novel_index import key


BASE = 'https://raw.githubusercontent.com/deutschestextarchiv/DiBiLit-Korpus/main/data/'
_TREE = 'https://api.github.com/repos/deutschestextarchiv/DiBiLit-Korpus/git/trees/main?recursive=1'
_LICENSE = 'https://creativecommons.org/licenses/by-sa/4.0/deed.de'
SOURCE = dict(id='dibilit', kind='dibilit', name='DiBiLit · 德语文学档案', url=BASE, domains='api.github.com',
              note='德语小说、童话及寓言集 · 书目依原站短名排列，打开后显示原版署名 · CC BY-SA 4.0',
              allow_download=True)
CATEGORIES = {'小说': 'roman', '童话与传说': 'sagen_maerchen', '寓言集': 'fabel'}
# 童话与寓言栏目同时包含未分章的单篇。仅收核对过的多篇合集，分册保留原站的版本区别。
_COLLECTIONS = {
    'andersen_maerchen_1900': ('Märchen', '安徒生童话'),
    'grimm_kinder--und-hausmaerchen-1812-1501_1812': ('Kinder- und Hausmärchen (1812–15) · 1', '格林童话'),
    'grimm_kinder--und-hausmaerchen-1812-1502_1815': ('Kinder- und Hausmärchen (1812–15) · 2', '格林童话'),
    'grimm_kinder--und-hausmaerchen_1977': ('Kinder- und Hausmärchen', '格林童话'),
    'grimm_deutsche-sagen_1965': ('Deutsche Sagen', '格林 德意志传说'),
    'bechstein_deutsches-maerchenbuch_1971': ('Deutsches Märchenbuch', '贝希施泰因 德国童话'),
    'bechstein_neues-deutsches-maerchenbuch_1971': ('Neues deutsches Märchenbuch', '贝希施泰因 德国童话'),
    'wolf_deutsche-hausmaerchen_1851': ('Deutsche Hausmärchen', '沃尔夫 德国家庭童话'),
    'gellert_fabeln-und-erzaehlungen_1979': ('Fabeln und Erzählungen', '盖勒特 寓言与故事'),
    'lessing_fabeln-drei-buecher-ausgabe02-1759_1973': ('Fabeln. Drei Bücher (Ausgabe 1759)', '莱辛 寓言'),
    'lessing_fabeln-nachlese_1970': ('Fabeln (Nachlese)', '莱辛 寓言'),
    'lessing_fabeln-und-erzaehlungen-ausgabe-1771_1970': ('Fabeln und Erzählungen (Ausgabe 1771)', '莱辛 寓言'),
    'luther_etliche-fabeln-aus-esopo-verdeutscht_1924': ('Etliche Fabeln aus Esopo verdeutscht', '路德 伊索寓言'),
    'waldis_esopus01_1882': ('Esopus · 1', '瓦尔迪斯 伊索寓言'),
    'waldis_esopus02_1882': ('Esopus · 2', '瓦尔迪斯 伊索寓言'),
}
_ALIASES = {
    'fontane_effi-briest': '冯塔纳 艾菲布里斯特 艾菲·布里斯特',
    'goethe_die-leiden-des-jungen-werther': '歌德 少年维特的烦恼',
    'kafka_der-prozess': '卡夫卡 审判 诉讼', 'kafka_amerika': '卡夫卡 美国', 'kafka_das-schloss': '卡夫卡 城堡',
    'defoe_robinson-crusoe': '笛福 鲁滨逊漂流记 鲁滨孙漂流记', 'hugo_der-gloeckner-von-notre-dame': '雨果 巴黎圣母院',
    'dickens_oliver-twist-oder-der-weg-eines-fuersorgezoeglings': '狄更斯 雾都孤儿',
    'dostojewski_verbrechen-und-strafe-schuld-und-suehne': '陀思妥耶夫斯基 罪与罚',
}
_PATH = re.compile(r'(roman|sagen_maerchen|fabel)/(([a-z0-9-]+(?:_[a-z0-9-]+)?)_([a-z0-9-]+)_([0-9]{4}))\.txt\.xml')


def normalize(value):
    return key(value).translate(str.maketrans({'ä': 'ae', 'ö': 'oe', 'ü': 'ue', '-': '', '·': ''}))


def catalog(src):
    result = json.loads(net.request(src, _TREE))
    if not isinstance(result, dict) or result.get('truncated') is not False or not isinstance(result.get('tree'), list):
        raise ValueError('未能读到 DiBiLit 原站完整目录')
    for entry in result['tree']:
        if not isinstance(entry, dict) or entry.get('mode') != '100644' or entry.get('type') != 'blob':
            continue
        path = str(entry.get('path', ''))
        size, oid = entry.get('size'), str(entry.get('sha', ''))
        match = _PATH.fullmatch(path[5:]) if path.startswith('data/') else None
        if (not match or not re.fullmatch(r'[0-9a-f]{40}', oid)
                or type(size) is not int or not 0 < size <= net.MAX_META):
            continue
        kind, uid, writer, slug, year = match.groups()
        # Luise 的正文仅 1 章，前言不能算作第二章。
        if uid == 'huber_luise_1796' or (kind != 'roman' and uid not in _COLLECTIONS):
            continue
        group = next(name for name, value in CATEGORIES.items() if value == kind)
        author = writer.replace('_', ' ').title()
        name = re.sub(r'([a-z])0([1-9])$', r'\1 · \2', slug.replace('-', ' ')).title()
        title, alias = _COLLECTIONS.get(uid, (name, _ALIASES.get(writer + '_' + slug.rstrip('0123456789'), '')))
        url = BASE + path[5:]
        yield dict(url=url, title=title[:256], author=author, language='德文', genres=[group],
                   description=f'{group} · 版本年份 {year} · {src["note"]}', _xml=url, _id=oid, _size=size,
                   _group=group, _match=normalize(' '.join((title, author, slug, year, alias, group))))


def details(row, data, header, ns):
    # 原站文档没有根节点书号。用目录中该路径的 Git 对象编号核对版本，避免更新途中串书。
    oid = hashlib.sha1(f'blob {len(data)}\0'.encode() + data, usedforsecurity=False).hexdigest()
    if len(data) != row['_size'] or oid != row['_id']:
        raise ValueError('DiBiLit 文件版本与公开目录不符，请刷新书目后再试')
    publication = header.find('t:fileDesc/t:publicationStmt', ns)
    if (publication is None
            or publication.findtext('t:publisher/t:orgName[@role="project"]', '', ns) != 'Deutsches Textarchiv'
            or publication.xpath('t:availability/t:licence/@target', namespaces=ns) != [_LICENSE]):
        raise ValueError('DiBiLit 原版出版者或开放许可未能确认')
    statement = header.find('t:fileDesc/t:titleStmt', ns)
    if statement is None or statement.find('t:title[@type="main"]', ns) is None:
        raise ValueError('原书缺少书名或署名')

    def labels(path):
        names = (' '.join(' '.join(e.itertext()).split()) for e in statement.xpath(path, namespaces=ns))
        return '、'.join(dict.fromkeys(n for n in names if n))

    name = labels('t:title[@type="main" or @type="volume"]')
    author = labels('t:author/t:persName')
    editors = labels('t:editor/t:persName')
    if not name or not author:
        raise ValueError('原书缺少书名或署名')
    notice = (f'\n\n{name} · {author}\nDiBiLit · Deutsches Textarchiv · BBAW\n'
              + ('版本贡献者　' + editors + '\n' if editors else '')
              + f'{row["_xml"]}\n按原版正文章节排版，略去未分章资料和校注 · CC BY-SA 4.0\n{_LICENSE}')
    return dict(row, title=name[:256], author=author[:160]), notice


def units(part, ns, parent=''):
    """只拆分没有其他正文的分卷，保留卷名，防止重复正文或丢掉分卷引言。"""
    children = part.findall('t:div[@type="chapter"]', ns)
    if (len(children) > 1 and len(children) + len(part.findall('t:head', ns)) == len(part)
            and not (part.text or '').strip() and not any((e.tail or '').strip() for e in part)):
        head = part.find('t:head', ns)
        label = ' '.join(''.join(head.itertext()).split()) if head is not None else ''
        for child in children:
            yield from units(child, ns, parent + (label + ' · ' if label else ''))
    else:
        yield parent, part
