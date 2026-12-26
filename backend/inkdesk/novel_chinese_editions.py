"""两个独立的古籍整理项目。只读取各自书目列出的公开文本，保留版本与署名。"""
import re
from urllib.parse import urljoin

from . import comic_net_sources as net, source_rules as rules
from .novel_index import indexed_book, indexed_search, key

_KAN = 'https://raw.githubusercontent.com/kanripo/'
_GUJI = 'https://raw.githubusercontent.com/open-guji/book-text/main/Book/'
SOURCES = [
    dict(id='kanripo', kind='kanripo', name='汉籍库 · 小说与文学', url=_KAN,
         note='漢籍リポジトリ · 默认检索小说家类，可分类浏览诗文与史传 · 原版未标点 · CC BY-SA 4.0', allow_download=True),
    dict(id='openguji', kind='openguji', name='开源古籍', url=_GUJI,
         note='开源古籍 · 按现有册卷阅读，部分为未校勘识别稿 · CC BY-SA 4.0', allow_download=True),
]
# 卷册次序采用编辑项目的 index.json。识别稿按原书栏、页分段，不猜测缺字、标点或缺卷。
_EDITIONS = {
    '988g3f0wsu': ('史记 · 文渊阁本', '司马迁'),
    '988g89tszv': ('汉书 · 文渊阁本', '班固'),
    '988g25ri0x': ('后汉书 · 文渊阁本', '范晔'),
    '988g44mdch': ('三国志 · 文渊阁本', '陈寿'),
    '988g7gsqhd': ('北行日录 · 知不足斋丛书本', '范成大'),
    '96mid1ogzk': ('四库全书总目 · 武英殿本', '永瑢、纪昀等'),
    '995ejelvk0': ('钦定全唐文 · 嘉庆内府本', '董诰等'),
    '96kzkdm8e8': ('红楼梦 · 程甲本', '曹雪芹、高鹗'),
    '96kzii6z28': ('石头记 · 甲戌本（存十六回）', '曹雪芹、脂砚斋'),
}
_TRANSCRIPTS = {'96kzkdm8e8', '96kzii6z28'}


def _volumes(book_id):
    return _GUJI + '/'.join(book_id[-3:]) + '/' + book_id + '/default/'


def _editions(src):
    for code, (title, author) in _EDITIONS.items():
        credit = '维基文库贡献者校对 · ' if code in _TRANSCRIPTS else ''
        yield dict(title=title, author=author, url=_volumes(code) + 'index.json',
                   description=credit + src['note'])


KANRIPO_SECTIONS = {
    '小说家类': 'KR3l', '传记': 'KR2g', '杂史': 'KR2e', '纪事本末': 'KR2c',
    '楚辞': 'KR4a', '汉至六朝别集': 'KR4b', '唐代别集': 'KR4c', '宋代别集': 'KR4d',
    '明代别集': 'KR4e', '清代别集': 'KR4f', '诗文总集': 'KR4h', '诗文评': 'KR4i', '词曲': 'KR4j',
}
_KAN_ID = r'((?:' + '|'.join(KANRIPO_SECTIONS.values()) + r')[0-9]{4})'


def _kanripo_book(src, url):
    match = re.fullmatch(re.escape(_KAN) + _KAN_ID + r'/master/Readme\.org', url)
    if not match:
        raise ValueError('需要汉籍库收录的文学或史传目录地址')
    # 重新开书及检查更新时没有发现页的分类上下文，按书号回到同一部类核对。
    return indexed_book(dict(src, _section=match[1][:4]), _kanripo, url)


def _kanripo(src):
    section = src['_section']
    raw = net.request(src, _KAN + 'KR-Catalog/master/KR/' + section + '.txt').decode('utf-8-sig')
    for code, name in re.findall(r'^\*\*\* (' + section + r'[0-9]{4}) ([^\r\n]+)', raw, re.M):
        parts = name.split('-')
        if len(parts) != 3 or not parts[0].strip():
            continue
        title, era, author = [s.strip() for s in parts]
        yield dict(title=title[:256], author=author[:160] or '佚名',
                   description=(era + ' · ' if era else '') + src['note'],
                   url=_KAN + code + '/master/Readme.org', _match=key(name + code))


def search(src, query='', page=1):
    if src['kind'] == 'kanripo':
        label = src.get('_category') or (query if query in KANRIPO_SECTIONS else '小说家类')
        if label not in KANRIPO_SECTIONS:
            raise ValueError('汉籍库没有该分类')
        section = KANRIPO_SECTIONS[label]
        return indexed_search(dict(src, _section=section), _kanripo, '' if query == label else query, page)
    term = key(query)
    return [r for r in _editions(src) if term in key(r['title'] + r['author'] + src['name'])] if page == 1 else []


def book_info(src, item):
    url = rules.public_url(item['url'], src['url'])
    if src['kind'] == 'kanripo':
        info = _kanripo_book(src, url)
        return info, url, net.request(src, url).decode('utf-8-sig')
    info = next((row for row in _editions(src) if row['url'] == url), None)
    if not info:
        raise ValueError('这部作品不在当前开放古籍书目中')
    return info, url, rules.load(src, url)


def _guji_chapters(toc, root):
    try:
        code = root['book_id']
        if code not in _EDITIONS or toc != _volumes(code) + 'index.json' or root['source']['license'] != 'CC BY-SA 4.0':
            raise ValueError('古籍版本或授权信息与当前书目不符')
        entries = root['chapters']
        if len(entries) != root['total_chapters']:
            raise ValueError('原站册卷索引不完整，请稍后重新获取')
        for entry in entries:
            number = entry['file']
            name = entry['title'].strip()
            filename = number + '.md' if code in _TRANSCRIPTS else entry['char_file']
            if (not re.fullmatch(r'[0-9]{1,4}', number) or not name or
                    code not in _TRANSCRIPTS and filename != number + '.char.json'):
                raise ValueError('原站古籍册卷的地址或格式已变化')
            yield _volumes(code) + filename, name
    except (KeyError, TypeError, AttributeError):
        raise ValueError('无法识别原站古籍的册卷信息') from None


def chapters(src, toc, root):
    if src['kind'] == 'kanripo':
        entry = re.fullmatch(re.escape(_KAN) + _KAN_ID + r'/master/Readme\.org', toc)
        if not entry:
            raise ValueError('需要汉籍库收录的原书目录地址')
        # ::000-1a 等为原文首叶的页码标记，不能当作文件名的一部分。
        pattern = r'\[\[file:(' + entry[1] + r'_[0-9]{3,4}\.txt)(?:::[^\]\r\n]*)?\]\[([^\]\r\n]+)\]\]'
        rows = ((urljoin(toc, file), title.strip()) for file, title in re.findall(pattern, root))
    else:
        rows = _guji_chapters(toc, root)
    items = {url: dict(title=title[:256], url=url) for url, title in rows if title}
    if not 0 < len(items) <= rules.MAX_CHAPTERS:
        raise ValueError('未能识别这部古籍的分卷目录')
    return list(items.values())


def _kanripo_text(src, url):
    entry = re.fullmatch(re.escape(_KAN) + _KAN_ID + r'/master/\1_[0-9]{3,4}\.txt', url)
    if not entry:
        raise ValueError('无效的汉籍库卷册地址')
    _kanripo_book(src, urljoin(url, 'Readme.org'))
    raw = net.request(src, url).decode('utf-8-sig')
    if not re.search(r'(?m)^#\+PROPERTY: ID ' + entry[1] + r'[ \t\r]*$', raw):
        raise ValueError('卷册与汉籍库的书号不符')
    # 原书一栏一行，形如 <pb:KR3l...> 的版心标记用作分段。
    pages = re.split(r'<pb:[^<>\n]+>', raw)
    return '\n\n'.join(''.join(s.removesuffix('¶') for s in part.splitlines() if not s.startswith('#')).strip()
                       for part in pages).strip()


def _guji_text(src, url):
    code = next((book for book in _EDITIONS if url.startswith(_volumes(book))), None)
    if not code:
        raise ValueError('古籍章节不在当前开放版本中')
    name = url[len(_volumes(code)):]
    if code in _TRANSCRIPTS:
        if not re.fullmatch(r'[0-9]{1,4}\.md', name):
            raise ValueError('无效的古籍校对本章节地址')
        text = net.request(src, url).decode('utf-8-sig').strip()
        if not text.startswith('## '):
            raise ValueError('缺少古籍校对本正文')
        return text.partition('\n')[2].strip(), '维基文库贡献者、开源古籍'
    if not re.fullmatch(r'[0-9]{1,4}\.char\.json', name):
        raise ValueError('无效的古籍识别稿册卷地址')
    data = rules.load(src, url)
    try:
        if data['book_id'] != code or int(data['volume']) != int(name.split('.')[0]):
            raise ValueError('原站返回的古籍版本或册号不符')
        pages = [''.join(cell['c'] for col in page['columns'] for cell in col['cells']).strip()
                 for page in data['pages']]
    except (KeyError, TypeError, AttributeError):
        raise ValueError('未能取得古籍识别稿正文') from None
    return '\n\n'.join(p for p in pages if p), '开源古籍 · 原版识别稿'


def content(src, url):
    url = rules.public_url(url, src['url'])
    if src['kind'] == 'kanripo':
        text, credit = _kanripo_text(src, url), '漢籍リポジトリ'
    else:
        text, credit = _guji_text(src, url)
    notice = f'\n\n{credit} · 纯文本排版 · CC BY-SA 4.0\nhttps://creativecommons.org/licenses/by-sa/4.0/\n{url}'
    if not text or len(text) + len(notice) > rules.MAX_TEXT:
        raise ValueError('原站古籍正文为空或过长')
    return text + notice
