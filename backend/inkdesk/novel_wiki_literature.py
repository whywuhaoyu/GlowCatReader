"""中文维基文库近现代本、译本与原站单篇内的分节。"""
from threading import Lock
from time import monotonic
from urllib.parse import quote

from . import source_rules as rules


# 每项对应一份核验过作者和权利说明的原站版本。单页作品不能拼接其它同名页面。
_CATALOG = {
    '近现代小说': [
        ('呼兰河传', '呼蘭河傳', '萧红'), ('生死场', '生死場', '萧红'),
        ('断鸿零雁记', '斷鴻零雁記', '苏曼殊'), ('幸福的家庭', '幸福的家庭', '鲁迅'),
        ('银灰色的死', '銀灰色的死_(郁達夫)', '郁达夫'), ('沉沦', '沉淪_(郁達夫)', '郁达夫'),
        ('胃病', '胃病_(郁達夫)', '郁达夫'), ('薄奠', '薄奠_(郁達夫)', '郁达夫'),
        ('采石矶', '采石磯_(郁達夫)', '郁达夫'), ('过去', '過去_(郁達夫)', '郁达夫'),
    ],
    '台湾早期文学': [
        ('僧寮闲话', '僧寮閒話', '赖和'), ('不幸之卖油炸桧的', '不幸之賣油炸檜的', '赖和'),
        ('斗闹热', '鬥鬧熱', '赖和'), ('新时代青年的一面', '新時代青年的一面', '赖和'),
        ('不投机的对话', '不投機的對話', '赖和'), ('赴会', '赴會', '赖和'),
        ('补大人', '補大人_(小說)', '赖和'), ('不如意的过年', '不如意的過年', '赖和'),
        ('蛇先生', '蛇先生', '赖和'), ('惹事', '惹事', '赖和'),
        ('善讼的人的故事', '善訟的人的故事', '赖和'), ('我们计划的旅行', '我們計畫的旅行', '赖和'),
        ('前进', '前進', '赖和'), ('忘不了的过年', '忘不了的過年', '赖和'),
    ],
    '现代散文': [
        ('回忆鲁迅先生', '回憶魯迅先生', '萧红'), ('异国秋思', '異國秋思', '庐隐'),
        ('落花生', '落花生_(許地山)', '许地山'), ('背影', '背影', '朱自清'),
        ('荷塘月色', '荷塘月色', '朱自清'), ('温州的踪迹', '溫州的蹤跡', '朱自清'),
        ('匆匆', '匆匆', '朱自清'), ('桨声灯影里的秦淮河', '槳聲燈影裏的秦淮河', '朱自清'),
    ],
    '寓言与童话': [
        ('伊索寓言 · 林纾译本', '伊索寓言_(林紓)', '伊索著，林纾等译'),
        ('伊娑菩喻言', '伊娑菩喻言', '伊索'), ('俄罗斯的童话', '俄羅斯的童話', '高尔基著，鲁迅译'),
    ],
}
WORKS = tuple(book for group in _CATALOG.values() for book in group)
CATEGORIES = {name: [title for title, _, _ in group] for name, group in _CATALOG.items()}
EXTRAS = {'呼蘭河傳': {'尾聲': 8}, '生死場': {'序': 0}, '俄羅斯的童話': {'小引': 0}, '斷鴻零雁記': {}}
ARTICLES = {slug: (title, author) for title, slug, author in WORKS if slug not in EXTRAS}
_SECTIONS = {'銀灰色的死_(郁達夫)', '沉淪_(郁達夫)', '溫州的蹤跡', '伊索寓言_(林紓)', '伊娑菩喻言'}
_lock = Lock()
_recent = {}


def _parts(url, root):
    slug = url.rsplit('/', 1)[-1]
    if not root.cssselect('#mw-content-text .licenseContainer'):
        raise ValueError('原站当前未显示该版本的权利说明')
    box = root.cssselect('#mw-content-text > .mw-parser-output')
    if not box:
        raise ValueError('未找到维基文库原版文章')
    sections = []
    # 只接受原站直接给出分节锚点的版本。其他单页作品按原站整篇读取。
    parts = []
    for node in box[0]:
        if slug in _SECTIONS and node.tag == 'div' and 'mw-heading' in node.classes:
            heading = node.xpath('./h2[@id]|./h3[@id]')
            if heading:
                if heading[0].get('id') == '校註':
                    break
                identity = url + '?section=' + quote(heading[0].get('id'), safe='')
                parts = []
                sections.append((identity, rules._plain(heading[0]), parts))
            continue
        if node.tag not in ('p', 'pre', 'dl', 'blockquote') and not (
                node.tag == 'div' and any(name in node.classes for name in ('prp-pages-output', 'text', 'poem', 'prose', 'wst-right'))):
            continue
        text = rules._plain(node)
        if text:
            parts.append(text)
    if slug not in _SECTIONS:
        sections = [(url, '正文 · 原站单篇', parts)]
    work, author = ARTICLES[slug]
    notice = f'\n\n《{work}》 · {author}\n维基文库贡献者 · CC BY-SA 4.0\n{url}'
    entries = {}
    for address, name, paragraphs in sections:
        text = '\n'.join(paragraphs)
        if not name or not text or len(text) + len(notice) > rules.MAX_TEXT or address in entries:
            raise ValueError('原站分节或正文与该版本不符')
        entries[address] = (name[:256], text + notice)
    if not 0 < len(entries) <= rules.MAX_CHAPTERS:
        raise ValueError('没有找到原站文章分节')
    return entries


def _read(src, url, *, root=None, fetch=None):
    # 单页可能包含数十则短篇，阅读下一则不应重复下载整页。只保留最近访问的一篇。
    with _lock:
        if src.get('_guard'):
            src['_guard']()
        if root is None and _recent.get('url') == url and _recent['expires'] > monotonic():
            return _recent['entries']
        entries = _parts(url, root if root is not None else fetch(src, url))
        _recent.update(url=url, expires=monotonic() + 180, entries=entries)
        return entries


def chapters(src, url, root):
    data = _read(src, url, root=root)
    return [dict(url=link, title=entry[0]) for link, entry in data.items()]


def content(src, url, fetch):
    base = url.partition('?')[0]
    data = _read(src, base, fetch=fetch)
    if url not in data:
        raise ValueError('该分节不在当前文章内')
    return data[url][1]
