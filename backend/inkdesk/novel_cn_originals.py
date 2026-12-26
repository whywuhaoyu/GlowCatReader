"""中文作者自行发布的固定版本。同一托管目录只登记一次，正文、署名及许可按作品核对。"""
from dataclasses import dataclass
from hashlib import sha256
import json
import re
import threading
import time
from urllib.parse import quote

from . import comic_net_sources as net, source_rules as rules
from . import novel_cn_contents as contents
from .novel_index import key


_HOME = 'https://github.com/'
SOURCES = [dict(id='cn-originals', kind='cn-originals', name='开放中文原创 · 作者自刊', url=_HOME,
                domains='raw.githubusercontent.com', allow_download=True,
                note='作者自刊的固定书目，按书名、作者或题材筛选。含 AI 协作作品。按各书许可供个人非商业阅读，不自动跟随其他版本。')]
_SA = 'CC BY-NC-SA 4.0'
_ND = 'CC BY-NC-ND 4.0'
_ZERO = 'CC0 1.0'
_TERMS = {
    _SA: '署名、非商业性使用、相同方式共享 · https://creativecommons.org/licenses/by-nc-sa/4.0/',
    _ND: '署名、非商业性使用、禁止演绎 · https://creativecommons.org/licenses/by-nc-nd/4.0/',
    _ZERO: 'https://creativecommons.org/publicdomain/zero/1.0/',
}


@dataclass(frozen=True)
class Publication:
    repo: str
    version: str
    author: str
    license: str
    declaration: str
    fingerprint: str


# 固定到原作和授权声明共同存在的版本。部分仓库还为工具代码另发了不同许可。
_CC0_FILE = 'a2010f343487d3f7618affe54f789f5487602331c0a8d03f49e9a7c547cf0499'
_PRESSES = {
    'guo': Publication('raphiphopgreen/novels', '60d8c9794151825d6b07f5bd32b2a51e6bcbef27',
                       '郭锐灵', _ND, 'README.md',
                       '4ab6c2aebf695ab55777351348a21b774e5cd1a6119509bf9ab93dc71c41ef28'),
    'dao': Publication('kevinten-ai/Compiling-the-Dao', 'd93b7018215f0b75bad683655dc1e520a5d1c42a',
                       'kevinten-ai', _SA, 'README.md',
                       'b0270748c38a69826d17da924eda439199ff983681d1112fde60b14671b8543e'),
    'portal': Publication('ubbcc/beyond-the-portal', 'e41f47b0cb659b3a89863ac0768a72f9c35b068e',
                          'ubbcc 与 Gemini 4 Neon', _ZERO, 'manuscript/book.json',
                          'ef82b955f7062bdd10d36f3d5d1dfe25e09ca5bd81969b11227e85a2ef5dcbe1'),
    'silent': Publication('gkd2323c/silent-tongue', '52dc2e6b20b0447a0317c71f5e3cf108efa8e12d',
                          'gkd2323c 与 Hanako', _SA, 'README.md',
                          '7bc613759eb7a88f03c5ce8ca990412ac151f1591366f594c43344753f47dec0'),
    'federation': Publication('lanmeigezi/dismissible-federation', '713fa0be0382ea097724b3d6472fa0141fc8d850',
                              'lanmeigezi 与共创社区', _SA, 'README.md',
                              '5eba32f34b7e0cbbfe400dea117faacec7c4195a3b928a46c88fd7790efd09da'),
    'bubu': Publication('QianyangPeng/claude-code-generated-novel', 'a83e44a257453f8ff84d73eb08c8887ea7b3fb59',
                        'QianyangPeng', _SA, 'LICENSE',
                        'fb89f033043e05ef1a2be806641b4ba50c0117738fb07c632179841e323f7bdc'),
    'joy': Publication('HyacinthusWriting/L-isle-Joyeuse', 'a4f5a18de45ae939d6946662f1d32de964acbecf',
                       'HyacinthusWriting', _ZERO, 'LICENSE', _CC0_FILE),
    'crown': Publication('goldengrape/Cracked_Crown', 'b1a21e196059e2151b0019220398bbbb7bef4bb9',
                         'goldengrape', _ZERO, 'LICENSE', _CC0_FILE),
    'song': Publication('sepwolves/FanYuanFuSong', 'a178b3b2042a0ccb9742134fd4b87a1d16da60f4',
                        'sepwolves', _ZERO, 'LICENSE', _CC0_FILE),
    'elegy': Publication('20000419/blood-elegy-', 'b9852326b8615abf33da5332b85399f588710d98',
                         '20000419', _ZERO, 'README.md',
                         '12a2895cae69880bcf1abcd3c7d68e74f8d63afa69c57b2d72c31771532d6f3e'),
    'mist': Publication('490003183-glitch/wuxia-guicheng', '0707b683c6355746eebdbca1240079d539a54b5b',
                        'mtgh', _SA, '授权与署名.md',
                        '9c3e2169f870bfe91eb5ff1856f98632d7180533f07f9e2343ea232fcea4ca70'),
    'fengtian': Publication('JohnSmithfan/-1928', 'f1bdf7dde80f584d187311a6bd80501275f87eae',
                            '奉天1928 创作组', _SA, 'README.md',
                            '7dcfd98e477010c33ba036c54a22b7ab9cb8da7cf90c08134c9de3e3a7fba490'),
}


@dataclass(frozen=True)
class Edition:
    press: str
    title: str
    genres: str
    count: int
    note: str
    files: tuple[str, ...] = ()
    finished: bool | None = None

    @property
    def url(self):
        p = _PRESSES[self.press]
        if len(self.files) == 1:
            return f'{_HOME}{p.repo}/blob/{p.version}/{quote(self.files[0])}'
        return f'{_HOME}{p.repo}/tree/{p.version}'


# 单一作品只取一个已核实版本。已写完某卷、作者暂停及没有状态的作品不推定为全本或连载。
_EDITIONS = (
    Edition('guo', '丝路秘旅·壹·金蝉篇', '历史、冒险、悬疑', 83, '八卷定稿，卷首保留原版简介和楔子。',
            ('novels/丝路秘旅/丝路秘旅_壹_金蝉篇_最终定稿_20261215.txt',), True),
    Edition('dao', '编神纪', '玄幻、修仙、仙侠、编程', 18, '第一卷 Hello World 已完卷，后续规划未收录。'),
    Edition('joy', '欢乐岛', '现代文学、校园、情感', 14, '十三章，附作者后记。', ('欢乐岛.md', '后记.md'), True),
    Edition('guo', '夜行档案', '悬疑、都市、怪谈', 52, '十三篇合订本。', ('novels/夜行档案/夜行档案.txt',), True),
    Edition('fengtian', '奉天1928', '架空历史、穿越、战争', 288, '多人共创，收录已公开的前两卷。'),
    Edition('guo', '周宛萍：全球倒退两千年', '都市、职场', 22, '第二十二章后暂停，未完结。', ('novels/周宛萍/周宛萍.txt',)),
    Edition('portal', '门扉之外', '科幻、反乌托邦', 14, '作者署名含 AI。中文三卷十三章，含前言和虚构声明。', finished=True),
    Edition('guo', '铜匣记', '民俗、冒险、悬疑', 27, '原名《玄穹笔灵》。', ('novels/铜匣记/铜匣记_最终定稿_20261213.txt',), True),
    Edition('crown', '裂冕', '历史、宫廷', 34, '按三卷原书顺序阅读，未收录音乐剧。',
            ('Book_One.md', 'Book_Two.md', 'Book_Three.md')),
    Edition('guo', '关键一票', '科幻、太空', 20, '原名《深空漂流》。', ('novels/关键一票/关键一票_最终定稿_20261213.txt',), True),
    Edition('mist', '雾峡轨城', '科幻、冒险', 40, '普通版三十七章，含序章及两篇间章。有战斗和变异描写，部分章节待复核。'),
    Edition('guo', '丝路秘旅·贰·镜城篇', '历史、冒险、悬疑', 65, '九卷定稿，接续金蝉篇。',
            ('novels/丝路秘旅/丝路秘旅_贰_镜城篇_最终定稿_20261215.txt',), True),
    Edition('song', '反元复宋', '架空历史、穿越', 100, '收录至第一百章卷终。'),
    Edition('silent', '静默文', '科幻、人工智能', 13, '作者公开的第四稿。', ('work/drafts/静默文-v4.md',)),
    Edition('guo', '深渊回声', '刑侦、悬疑', 56, '五部合订本。', ('novels/深渊回声/深渊回声.txt',), True),
    Edition('elegy', '血之挽歌', '奇幻、冒险', 146, '三部原文，有战斗及血腥描写。',
            ('chapter-01-prologue.txt', 'part-02-final.txt', 'part-03-final.txt')),
    Edition('federation', '可解雇的丰裕联邦', '科幻、人工智能', 8, '社区共创，初稿由人类大纲与 AI 协作完成。',
            ('可解雇的丰裕联邦-全稿.md',)),
    Edition('bubu', '布布·2200', '科幻、人工智能', 8, '作者标注由 AI 生成，书中人物及事件按虚构故事阅读。', finished=True),
)
_BOOKS = {book.url: book for book in _EDITIONS}
CATEGORIES = tuple(dict.fromkeys(g for book in _EDITIONS for g in book.genres.split('、')))


def _info(book):
    p = _PRESSES[book.press]
    return dict(title=book.title, author=p.author, url=book.url, genres=book.genres.split('、'),
                finished=book.finished, chapters=book.count,
                description=f'{book.note} 固定原版 · {p.license}。{_HOME}{p.repo}')


def search(src, query='', page=1):
    if page != 1:
        return []
    term = key(query)
    return [_info(b) for b in _EDITIONS
            if (not src.get('_category') or src['_category'] in b.genres.split('、'))
            and term in key(' '.join((b.title, _PRESSES[b.press].author, b.genres, b.note, src['name'])))]


# 逐章发布的版本按作者目录顺序取名。只允许这批版本中复核过的完整文件清单，
# 不把 Markdown 中的任意链接、议题、素材、重制版或其他文件交给网络层。
_FILE_DIGESTS = {
    'dao': '2675a293c9908116dac8977de306bc14e06f13d5df80e52c8cc346118421349e',
    'portal': '813b62631a145fbfe7d559fea8ca2a405a30cad66293bdcea4fe05178c4b3b3f',
    'bubu': 'd089e670589765c3b22bfca1e9c6dc81fb99d177b996fef33e967f0bf7d005dc',
    'mist': '898385044309b9facdafef8a27265dac0adfca36e29d9f4082d3ea34a34181b4',
    'song': '30ff1c20a3487aaee37b9427d5960816e4a961c0fba16df51be44f35190f8f0a',
    'fengtian': '3d5216e147d6851ae2f13e0344d91be4df731e633648974f52b902cc2a8687b6',
}


def _raw(src, publication, path):
    url = f'https://raw.githubusercontent.com/{publication.repo}/{publication.version}/{quote(path)}'
    return net.request(src, url, 1_500_000)


def _by_file(src, book, p, declaration):
    if book.press == 'dao':
        matches = re.findall(r'^\| (\d+) \| \[([^\]\n]+)\]\((novel/[^\n]+?\.md)\)', declaration, re.M)
        rows = [(f'第{int(n)}章 {name}', path) for n, name, path in matches]
    elif book.press == 'portal':
        home = json.loads(declaration)['zh']
        rows = [(home['preface']['title'], home['preface']['source'])]
        for volume in home['volumes']:
            rows.extend((volume['title'] + ' · ' + c['title'], c['source']) for c in volume['chapters'])
    elif book.press == 'bubu':
        table = _raw(src, p, 'README.md').decode('utf-8-sig')
        matches = re.findall(r'^\| (第.{1,4}章) \| \[([^\]\n]+)\]\(\./(chapters/\d+\.md)\)', table, re.M)
        rows = [(n + ' ' + name, path) for n, name, path in matches]
    elif book.press == 'mist':
        table = _raw(src, p, '小说/README.md').decode('utf-8-sig')
        rows = [(name, '小说/' + path) for name, path in
                re.findall(r'^- \[([^\]\n]+)\]\((\d{3}_[^\n]+?\.md)\)', table, re.M)]
    else:
        # 两部作品没有作者编排的总目。固定版本随附已核对的文件名，避免额外依赖匿名目录接口。
        if book.press == 'song':
            rows = [(f'第{int(file[:3])}章 {file[4:-3]}', file) for _, files in contents.SONG for file in files]
        else:
            rows = [(file[:-3], folder + '/' + file) for folder, files in contents.FENGTIAN for file in files]
    names = '\n'.join(path for _, path in rows)
    if sha256(names.encode()).hexdigest() != _FILE_DIGESTS[book.press]:
        raise ValueError('原作章节目录、版本或顺序与授权书目不符')
    return rows


_CHAPTER = re.compile(r'^第[一二三四五六七八九十零百]+[章回][： 　][^\n]{1,96}$', re.M)
_HEADS = {
    'silent': re.compile(r'^## [一二三四五六七八九十]+、[^\n]+$', re.M),
    'federation': re.compile(r'^#{1,2} (?:第.章|序章|尾声) [^\n]+$', re.M),
    'joy': re.compile(r'^##[ \t]+(?:\d+|后记)[ \t]*$', re.M),
    'crown': re.compile(r'^### (?:\*\*)?第[一二三四五六七八九十]+章：[^\n]+$', re.M),
}
_GROUP = re.compile(r'^(?:第[一二三四五六七八九十]+[卷部][：· ]|卷[一二三四五六七八九十]+ |'
                    r'[①-⑳] |夜行档案·第)[^\n]{0,36}$', re.M)


def _segments(book, text, volume):
    # 作者合订版的卷、部、案件先于本组首章；保留题记、楔子、案件背景，不让这些内容落到上一章末。
    heads = list(_HEADS.get(book.press, _CHAPTER).finditer(text))
    if not heads:
        raise ValueError('未找到原书的分章标记')
    cuts, titles = [], []
    group = f'第{volume}卷' if book.press == 'crown' else f'第{volume}部' if book.press == 'elegy' else ''
    previous = 0
    for i, head in enumerate(heads):
        start = head.start()
        if book.press == 'guo':
            groups = [m for m in _GROUP.finditer(text, previous, start) if not m[0].endswith(' · 完')]
            if groups:
                group = groups[-1][0]
                start = groups[0].start()
        previous = head.end()
        cuts.append(start if i else 0)
        name = head[0].lstrip('# ').strip('* \t')
        if name.isdecimal():
            name = '第' + name + '章'
        titles.append((group + ' · ' if group else '') + name)
    cuts.append(len(text))
    for i, head in enumerate(heads):
        before = text[cuts[i]:head.start()].strip()
        # 原章题列入目录和阅读器标题；有卷首说明时还须保持说明、章题与原文的先后关系。
        body = text[head.end():cuts[i + 1]].strip()
        if not body:
            raise ValueError('原版中有缺失正文的篇章')
        yield titles[i], text[cuts[i]:cuts[i + 1]].strip() if before else body


def _decode(raw):
    text = raw.decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n')
    if (not 100 < len(text) <= rules.MAX_TEXT or '\0' in text or
            text.lstrip().lower().startswith(('<!doctype', '<html', '<?xml', '{"message"'))):
        raise ValueError('没有取得完整的原版文本，请核对访问条件')
    return text


def _read_index(src, book, declaration):
    p = _PRESSES[book.press]
    if book.files:
        rows = []
        for volume, path in enumerate(book.files, 1):
            rows.extend(_segments(book, _decode(_raw(src, p, path)), volume))
    else:
        rows = _by_file(src, book, p, _decode(declaration))
    if len(rows) != book.count or any(not title.strip() or len(title) > 180 for title, _ in rows):
        raise ValueError('篇章数或标题与核实过的版本不符')
    return rows


# 试读、入架和检查固定版本时仍逐次访问作者声明。仅在声明一致时短暂复用同版分章或文件表。
# 健康检测重新核对声明和目录，读取原版正文，任一步失败都不允许用旧缓存补齐。
_recent = {}
_locks = {url: threading.Lock() for url in _BOOKS}


def _load(src, url, verify=False):
    if url not in _BOOKS:
        raise ValueError('这部作品不在已核实的作者书目中')
    with _locks[url]:
        if src.get('_guard'):
            src['_guard']()
        now = time.monotonic()
        cached = _recent.get(url)
        current = cached and cached[0] > now
        if current and not verify:
            return cached[1]
        _recent.pop(url, None)
        p = _PRESSES[_BOOKS[url].press]
        declaration = _raw(src, p, p.declaration)
        if sha256(declaration).hexdigest() != p.fingerprint:
            raise ValueError('未能确认作者声明的授权与发布版本，请核对原站')
        if current and not src.get('_health_check'):
            _recent[url] = cached
            return cached[1]
        rows = _read_index(src, _BOOKS[url], declaration)
        _recent[url] = (now + 180, rows)
        return rows


def book_info(src, item):
    url = rules.public_url(item['url'], src['url'])
    rows = _load(src, url, verify=True)
    return _info(_BOOKS[url]), url, rows


def chapters(src, toc, root):
    if toc not in _BOOKS:
        raise ValueError('没有对应的作者目录')
    return [dict(title=title, url=f'{toc}?part={i}') for i, (title, _) in enumerate(root)]


def _plain(text):
    # 只排版文字。代码块中的标点保留，图片、脚本和链接均不请求。
    lines, fence = [], False
    for line in text.splitlines():
        if re.fullmatch(r'(?:~~~|```)[\w+-]*[ \t]*', line):
            fence = not fence
        elif fence:
            lines.append(line)
        elif line.strip() in ('***', '---'):
            lines.append('＊　＊　＊')
        else:
            line = re.sub(r'^(?:#{1,6} |> |(?:&nbsp;)+)', '', line)
            line = re.sub(r'!?\[([^\]]{1,192})\]\([^)]{1,800}\)', r'\1', line)
            line = re.sub(r'`([^`\n]+)`', r'\1', line)
            lines.append(line.replace('**', ''))
    return '\n'.join(lines).strip()


def content(src, url):
    address, _, part = rules.public_url(url, src['url']).partition('?part=')
    book = _BOOKS.get(address)
    if not book or not re.fullmatch(r'0|[1-9][0-9]{0,3}', part) or int(part) >= book.count:
        raise ValueError('没有对应的原版章节')
    p = _PRESSES[book.press]
    _, value = _load(src, address)[int(part)]
    if not book.files:
        text = _decode(_raw(src, p, value))
        if text.startswith('---\n'):
            text = text.partition('\n---\n')[2].lstrip()
        heading, _, value = text.lstrip().partition('\n')
        if not re.fullmatch(r'#{1,2} .{1,120}', heading.strip()):
            raise ValueError('没有读到原刊章题，请核对原站版本')
    text = value.strip() if p.license == _ND or book.press == 'elegy' else _plain(value)
    if len(text) < 100:
        raise ValueError('原作章节缺失或不完整')
    credit = {'silent': 'Copyright © 2026 gkd2323c + Hanako', 'bubu': 'Copyright (c) 2026 QianyangPeng',
              'mist': 'Copyright © 2026 mtgh'}.get(book.press, p.author)
    return (f'{text}\n\n《{book.title}》 · {credit}\n{_HOME}{p.repo} · 固定版本 {p.version[:8]}\n'
            f'原文分章排版 · {p.license} · {_TERMS[p.license]}')
