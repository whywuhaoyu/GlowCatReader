"""作者与翻译项目正式发布的纯文字版本。以原书章、部为单位导航，保留原有版权说明。"""
import re
import threading
import time

from . import comic_net_sources as net, source_rules as rules
from . import novel_cbeta, novel_sangeng, novel_tei_editions
from .novel_index import key

_GENPAKU = 'https://genpaku.org/'
_DOCTOROW = 'https://craphound.com/'
SOURCES = [
    novel_cbeta.SOURCE,
    novel_sangeng.SOURCE,
    *novel_tei_editions.SOURCES,
    dict(id='genpaku', kind='genpaku', name='杉田玄白计划', url=_GENPAKU,
         note='日文翻译 · 按原著章节拆分正式参加作品 · 保留译者版权声明', allow_download=True),
    dict(id='doctorow', kind='doctorow', name='科利·多克托罗 · 作者书库', url=_DOCTOROW,
         note='作者发布的英文科幻原著 · 仅限非商业用途 · 按原书分章 · CC BY-NC-SA 3.0', allow_download=True),
]
# 标题、原作者、原站文件、编码、章节标题格式。只收录作者明示许可的指定版本。
_EDITS = {
    'genpaku': [
        ('时间机器 · タイムマシン', 'H. G. Wells', 'timemachine/timemachineu8j.txt', 'utf-8-sig',
         r'(?:[ ]+[0-9]{1,2}\.|[ \t]*エピローグ)'),
        ('爱丽丝梦游仙境 · 不思議の国のアリス', 'Lewis Carroll', 'alice01/alice01j.txt', 'cp932',
         r'[0-9]{1,2}\. [^\n]{1,72}'),
        ('爱丽丝镜中奇遇 · 鏡の国のアリス', 'Lewis Carroll', 'alice02/alice02j.txt', 'cp932',
         r'第 [0-9]{1,2} 章　[^\n]{1,72}'),
        ('绿野仙踪 · オズの魔法使い', 'L. Frank Baum', 'oz/wizoz.txt', 'cp932',
         r'[ ]+[0-9]{1,2}　[^\n]{1,72}'),
    ],
    'doctorow': [
        ('小兄弟 · Little Brother', 'Cory Doctorow', 'littlebrother/Cory_Doctorow_-_Little_Brother.txt',
         'utf-8-sig', r'(?:Chapter [0-9]{1,2}|Epilogue)'),
        ('创客 · Makers', 'Cory Doctorow', 'makers/Cory_Doctorow_-_Makers.txt',
         'utf-8-sig', r'(?:PART I{1,3}|Epilogue)'),
        ('为了胜利 · For the Win', 'Cory Doctorow', 'ftw/Cory_Doctorow_-_For_the_Win.txt',
         'utf-8-sig', r'Part I{1,3}: [^\n]{1,160}'),
    ],
}


def _books(src):
    if src['kind'] == 'sangeng':
        return novel_sangeng.BOOKS
    if src['kind'] == 'cbeta-fables':
        return novel_cbeta.BOOKS
    base = _GENPAKU if src['kind'] == 'genpaku' else _DOCTOROW
    return {base + path: (name, author, encoding, pattern)
            for name, author, path, encoding, pattern in _EDITS[src['kind']]}


def search(src, query='', page=1):
    if src['kind'] in novel_tei_editions.IDS:
        return novel_tei_editions.search(src, query, page)
    if src['kind'] == 'sangeng':
        return novel_sangeng.search(src, query, page)
    if page != 1:
        return []
    term = key(query)
    return [dict(title=title, author=author, url=url, description=src['note'])
            for url, (title, author, _, _) in _books(src).items() if term in key(title + author + src['name'])]


def _segments(src, url):
    entry = _books(src).get(url)
    if not entry:
        raise ValueError('此版本不在原站授权书目中')
    if src['kind'] == 'cbeta-fables':
        return novel_cbeta.volumes(net.request(src, url), url)
    if src['kind'] == 'sangeng':
        return novel_sangeng.volumes(src, url)
    title, author, encoding, pattern = entry
    text = net.request(src, url).decode(encoding).replace('\r\n', '\n').replace('\r', '\n')
    titles = list(re.finditer('^' + pattern + r'[ \t]*$', text, re.M))
    if src['kind'] == 'genpaku':
        # 《镜中奇遇》把目录中的章名原样重复印在正文，前半组是目录行。
        if url.endswith('/alice02j.txt') and len(titles) == 24:
            titles = titles[12:]
        copyright_line = re.search(r'(?im)^(?:\(c\)|©)[^\n]+(?:\n[^\n]+)*', text[:3000])
        if not copyright_line or '版権表示' not in copyright_line[0]:
            raise ValueError('未能确认该日译本的版权说明')
        credit = copyright_line[0]
    else:
        if ('creativecommons.org/licenses/by-nc-sa/3.0/' not in text or
                not text.startswith(title.split(' · ')[-1] + '\n\n' + author)):
            raise ValueError('作者、书名或非商业许可已变化')
        credit = 'CC BY-NC-SA 3.0\nhttps://creativecommons.org/licenses/by-nc-sa/3.0/'
    if len(titles) < 2 or len(titles) >= rules.MAX_CHAPTERS or len(text) > rules.MAX_TEXT:
        raise ValueError('该版的章节标题或篇幅已变化，请核对原站')
    # 前言与随书说明独立保留，每章另附原文的许可或署名，确保离线单章也包含出处。
    notice = f'\n\n{title} · {author}\n{credit}\n{url}'
    rows = [('前言与版本说明', text[:titles[0].start()].strip())]
    for i, match in enumerate(titles):
        name = match[0].strip()
        if re.fullmatch(r'[0-9]+\.', name):
            name = '第 ' + name[:-1] + ' 章'
        end = titles[i + 1].start() if i + 1 < len(titles) else len(text)
        body = text[match.end():end].strip()
        if not body or len(body) + len(notice) > rules.MAX_TEXT:
            raise ValueError('未能取得该版完整的分章正文')
        rows.append((name, body + notice))
    return rows


# 同一卷的目录与正文共用一份原文件。每个固定来源只临时复用最近一卷，不落盘。
_recent = {}
_locks = {s['id']: threading.Lock() for s in SOURCES}


def _load(src, url, *, refresh=False):
    sid = src['kind']
    with _locks[sid]:
        if src.get('_guard'):
            src['_guard']()
        cached = _recent.get(sid)
        if not refresh and cached and cached[0] == url and cached[1] > time.monotonic():
            return cached[2]
        entry = novel_tei_editions.volumes(src, url) if sid in novel_tei_editions.IDS else (None, _segments(src, url))
        _recent[sid] = (url, time.monotonic() + 180, entry)
        return entry


def book_info(src, item):
    url = rules.public_url(item['url'], src['url'])
    if src['kind'] in novel_tei_editions.IDS:
        info, rows = _load(src, url, refresh=True)
        return info, url, rows
    info = next((row for row in search(src) if row['url'] == url), None)
    if not info:
        raise ValueError('此版本不在原站授权书目中')
    return info, url, _load(src, url, refresh=True)[1]


def chapters(src, toc, root):
    if src['kind'] in novel_tei_editions.IDS:
        novel_tei_editions.book(src, toc)
    elif toc not in _books(src):
        raise ValueError('没有对应的原版目录')
    # part 仅供本机定位。访问原站一律使用上面核对过的原始文件地址。
    return [dict(title=title, url=f'{toc}?part={i}') for i, (title, _) in enumerate(root)]


def content(src, url):
    address, _, number = rules.public_url(url, src['url']).partition('?part=')
    # _load 在读取前按来源、原站目录和精确书号再次校验地址。
    if not re.fullmatch(r'0|[1-9][0-9]{0,4}', number):
        raise ValueError('无效的原版章节地址')
    _, rows = _load(src, address)
    if int(number) >= len(rows):
        raise ValueError('此章已不在当前版本中')
    return rows[int(number)][1]
