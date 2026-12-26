"""香港、加拿大及印度的开放分级读物。按原出版项目核对篇目、署名和许可。"""
import json
import re

from . import comic_net_sources as net, source_rules as rules
from .novel_index import key, public_index

_HBL = 'https://global-asp.github.io/storybooks-hbl/stories/yue/'
_LCB = 'https://raw.githubusercontent.com/global-asp/global-lcb/master/'
_PB = 'https://raw.githubusercontent.com/global-asp/pb-source/master/'
_PB_API = 'https://api.github.com/repos/global-asp/pb-source/contents/'
SOURCES = [
    dict(id='hambaanglaang', kind='hambaanglaang', name='冚唪唥 · 粤文读本', url=_HBL, allow_download=True,
         note='香港粤语分级故事 · 本地原创与 StoryWeaver 粤语译本 · 仅纯文字 · CC BY 4.0'),
    dict(id='little-cree', kind='little-cree', name='Little Cree Books · 中文故事', url=_LCB, allow_download=True,
         note='加拿大克里语儿童读物的中文译本 · 仅限非商业用途 · CC BY-NC-SA 3.0'),
    dict(id='pratham', kind='pratham', name='Pratham Books · 印度童书', url=_PB, domains='api.github.com',
         allow_download=True, note='印度与英语儿童故事 · 按语言浏览纯文字版本 · 仅收录 CC BY 4.0 篇目'),
]
# 逐篇核对版权页，排除来自 African Storybook 的三份重复或不同许可译本。
_HBL_ORIGINALS = {'00001', '00006', '00007', '00008', '00011', '00012', '00019'}
_HBL_TRANSLATIONS = {'00102p', '00103p', '00104p', '00105p', 'p00006', 'p00008', 'p00009', 'p00012',
                     'p00015', 'p00017', 'p00018', 'p00019', 'p00020'}
_CREE = {
    '0002_小熊的一天': '小熊的一天', '0003_小熊新来城市': '小熊新来城市', '0004_季節': '季节',
    '0005_外婆狐狸': '外婆狐狸', '0006_小狐狸': '小狐狸',
}
_LANGUAGES = {
    'en': '英文', 'hi': '印地文', 'bn': '孟加拉文', 'as': '阿萨姆文', 'gu': '古吉拉特文', 'kn': '卡纳达文',
    'kok': '孔卡尼文', 'kru': '库鲁克文', 'ml': '马拉雅拉姆文', 'mqu': '蒙达里文', 'mr': '马拉地文',
    'or': '奥里亚文', 'pa': '旁遮普文', 'sa': '梵文', 'sck': '萨德里文', 'ta': '泰米尔文', 'te': '泰卢固文',
}
LANGUAGES = tuple(_LANGUAGES.values())
_STORY = re.compile(r'([0-9]{4})_[^/\\%?#:\x00-\x1f]{1,240}\.md')
_BY4 = 'https://creativecommons.org/licenses/by/4.0/'


def _books(src):
    if src['kind'] == 'hambaanglaang':
        yield dict(title='冚唪唥 · 粤语分级故事', author='HamBaangLaang', url=_HBL, description=src['note'])
    elif src['kind'] == 'little-cree':
        yield dict(title='小熊与小狐狸 · 中文故事集', author='Caylie Gnyra、Matthew Kleywegt',
                   url=_LCB + 'README.md', description=src['note'])
    else:
        for lang, name in _LANGUAGES.items():
            yield dict(title='印度童书 · ' + name, author='Pratham Books', language=name,
                       url=_PB + lang + '/README.md', description=src['note'])


def search(src, query='', page=1):
    if page != 1:
        return []
    term = key(src.get('_category') or query)
    if src['kind'] == 'little-cree' and any(term in key(title) for title in _CREE.values()):
        term = ''
    result = [r for r in _books(src) if term in key(r['title'] + r['author'] + src['name'])]
    if src['kind'] == 'hambaanglaang' and not result:
        # 只搜索所选的原版目录，不向原站发送用户的查询词。
        if any(term in key(row['title']) for row in _hbl_catalog(rules.load(src, _HBL))):
            return list(_books(src))
    return result


def _hbl_catalog(doc):
    if not hasattr(doc, 'cssselect'):
        raise ValueError('未读到粤文故事目录')
    entries = {}
    for link in doc.cssselect('a[href^="/storybooks-hbl/stories/yue/"]'):
        title = rules._plain(link)
        if not title:
            continue
        url = rules.public_url(link.get('href'), _HBL)
        code = url.removeprefix(_HBL).removesuffix('/')
        if code in _HBL_ORIGINALS or code in _HBL_TRANSLATIONS:
            entries[code] = dict(title=title[:256], url=_HBL + code + '/')
    if not entries:
        raise ValueError('粤文读本原站书目已变化')
    return list(entries.values())


def _pb_files(src):
    # 项目的 README 标题和作者修订后的文件名并不一一对应。按官方书号关联公开文件目录，
    # 不猜测文件名，也不跟随清单中的任意下载地址。此清单在内存中按语言缓存。
    lang = src['_section']
    data = net.request(src, _PB_API + lang + '?ref=master')
    try:
        listing = json.loads(data)
    except (ValueError, RecursionError):
        raise ValueError('未能取得印度童书的公开文件清单') from None
    if not isinstance(listing, list):
        raise ValueError('原站未提供当前语种的文件目录')
    for row in listing:
        if not isinstance(row, dict) or row.get('type') != 'file':
            continue
        name = row.get('name')
        match = _STORY.fullmatch(name) if isinstance(name, str) else None
        if match and row.get('path') == lang + '/' + name:
            yield dict(code=match[1], url=_PB + lang + '/' + name)


def _pb_catalog(src, lang, index):
    files = {r['code']: r['url'] for r in public_index(dict(src, _section=lang), _pb_files).values()}
    entries = {}
    for line in index.splitlines():
        cells = [part.strip() for part in line.split('|')]
        if len(cells) != 3 or cells[0] not in files:
            continue
        code, link, license_tag = cells
        title = re.fullmatch(r'\[([^\]]+)\]\(https://storyweaver\.org\.in/stories/[^)]+\)', link)
        if title and license_tag in ('[CC-BY](' + _BY4 + ')', '[CC-BY](' + _BY4.rstrip('/') + ')'):
            entries[code] = dict(title=title[1][:256], url=files[code])
    if not entries:
        raise ValueError('未能匹配原站故事编号和许可')
    return list(entries.values())


def book_info(src, item):
    url = rules.public_url(item['url'], src['url'])
    book = next((r for r in _books(src) if r['url'] == url), None)
    if not book:
        raise ValueError('该合集不在本项目的开放目录内')
    if src['kind'] == 'hambaanglaang':
        rows = _hbl_catalog(rules.load(src, url))
    else:
        index = net.request(src, url).decode('utf-8-sig')
        if src['kind'] == 'little-cree':
            if 'creativecommons.org/licenses/by-nc-sa/3.0/' not in index or 'Little Cree Books' not in index:
                raise ValueError('中文译本的项目许可已变化')
            rows = [dict(title=title, url=_LCB + 'zh/' + file + '.md') for file, title in _CREE.items()]
        else:
            rows = _pb_catalog(src, url.split('/')[-2], index)
    return book, url, rows


def chapters(src, toc, root):
    return root


def _cantonese(src, url):
    code = url.removeprefix(_HBL).removesuffix('/')
    if (code not in _HBL_ORIGINALS and code not in _HBL_TRANSLATIONS) or url != _HBL + code + '/':
        raise ValueError('该地址不在已核实的粤文读本中')
    page = rules.load(src, url)
    credits = page.cssselect('#colophon') if hasattr(page, 'cssselect') else []
    if not credits or not credits[0].cssselect(f'a[rel="license"][href="{_BY4}"]'):
        raise ValueError('未读到粤文故事的 CC BY 4.0 声明')
    source = rules.field(credits[0], 'h5 a[target="_blank"]@href')
    if (code in _HBL_ORIGINALS and source not in ('http://hambaanglaang.hk/', 'https://hambaanglaang.hk/') or
            code in _HBL_TRANSLATIONS and not re.fullmatch(r'https://storyweaver\.org\.in/stories/[a-z0-9-]+', source)):
        raise ValueError('故事的原始出版项目已变化')
    parts = [rules._plain(node) for node in page.cssselect('div[id^="text"] .def h3')]
    names = [rules._plain(row) for row in credits[0].cssselect('h5') if row.cssselect('.colophon-heading')]
    if len(parts) < 2 or not all(parts) or not any(line.startswith('Written by:') for line in names):
        raise ValueError('粤文故事缺少正文或作者')
    return '\n\n'.join(parts) + '\n\n' + '\n'.join(names + ['纯文字排版 · CC BY 4.0', _BY4, source, url])


def markdown_story(raw, url, lang, project, required_license, license_name, license_url):
    parts = re.split(r'(?m)^##[ \t\r]*$', raw.strip())
    credits = dict(re.findall(r'(?m)^\* ([A-Za-z]+):[ \t]*([^\n\r]+)', parts[-1]))
    if (credits.get('License', '').strip() != required_license or credits.get('Language', '').strip() != lang or
            not credits.get('Text', '').strip()):
        raise ValueError('本篇的许可、语言或原作者与公开目录不符')
    text = '\n\n'.join(p.strip() for p in parts[1:-1] if p.strip())
    attribution = [project, '原著　' + credits['Text'].strip()]
    for field, label in [('Translation', '翻译'), ('Illustration', '原版插图')]:
        if credits.get(field):
            attribution.append(label + '　' + credits[field].strip())
    attribution.extend(['纯文字排版 · ' + license_name, license_url, url])
    output = text + '\n\n' + '\n'.join(attribution)
    if not text or len(output) > rules.MAX_TEXT:
        raise ValueError('该故事正文为空或过长')
    return output


def content(src, url):
    url = rules.public_url(url, src['url'])
    if src['kind'] == 'hambaanglaang':
        output = _cantonese(src, url)
        if len(output) > rules.MAX_TEXT:
            raise ValueError('粤文故事篇幅过长')
        return output
    if src['kind'] == 'little-cree':
        if not any(url == _LCB + 'zh/' + name + '.md' for name in _CREE):
            raise ValueError('未收录这个克里语童书译本')
        return markdown_story(net.request(src, url).decode('utf-8-sig'), url, 'zh', 'Little Cree Books · Global LCB',
                              '[CC BY-NC-SA]', 'CC BY-NC-SA 3.0', 'https://creativecommons.org/licenses/by-nc-sa/3.0/')
    lang, _, file = url.removeprefix(_PB).partition('/')
    if lang not in _LANGUAGES or not _STORY.fullmatch(file):
        raise ValueError('未收录这篇印度童书')
    return markdown_story(net.request(src, url).decode('utf-8-sig'), url, lang, 'Pratham Books · StoryWeaver',
                          '[CC-BY]', 'CC BY 4.0', _BY4)
