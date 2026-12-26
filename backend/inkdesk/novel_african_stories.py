"""Global African Storybook 提供的儿童故事译本。每种语言一个合集，按原文编号核对许可。"""
import re
from urllib.parse import unquote

from . import comic_net_sources as net, source_rules as rules
from .novel_index import key
from .novel_storybooks import markdown_story

_BASE = 'https://raw.githubusercontent.com/global-asp/global-asp/master/'
SOURCES = [
    dict(id='global-asp', kind='global-asp', name='非洲故事 · Global ASP', url=_BASE,
         note='儿童故事与分级阅读 · 按语言浏览纯文字译本 · 仅收录 CC BY 3.0 篇目', allow_download=True)
]
_LANGUAGES = {
    'zh': '简体中文', 'yue': '粤语', 'ja': '日文', 'ko': '韩文',
    'es': '西班牙文', 'de': '德文', 'it': '意大利文', 'ru': '俄文',
    'fa': '波斯文', 'tr': '土耳其文', 'ar': '阿拉伯文', 'pl': '波兰文',
    'bn': '孟加拉文', 'pa': '旁遮普文', 'sv': '瑞典文', 'nl': '荷兰文',
    'nb': '挪威书面语', 'da': '丹麦文', 'vi': '越南文', 'id': '印尼文',
    'ca': '加泰罗尼亚文', 'eo': '世界语', 'uk': '乌克兰文', 'km': '高棉文',
    'tl': '菲律宾文', 'aeb': '突尼斯阿拉伯文', 'ckb': '中库尔德文', 'gu': '古吉拉特文',
    'hi': '印地文', 'hu': '匈牙利文', 'jam': '牙买加克里奥尔文', 'ms': '马来文',
    'ne': '尼泊尔文', 'nn': '新挪威文', 'or': '奥里亚文', 'ro': '罗马尼亚文',
    'se': '北萨米文', 'sr': '塞尔维亚文', 'ur': '乌尔都文',
}
LANGUAGES = tuple(_LANGUAGES.values())
# 翻译者在原文库修订了文件名，部分语言的网页版索引仍用旧标题。按语言和作品号匹配。
_FILES = {
    'ckb/0066': '0066_نوزیبێله-و-سێ-تاڵە-موو',
    'ckb/0072': '0072_تۆڵەستاندنەوەی-رێنیشانده\u200cری-هه\u200cنگوین',
    'ckb/0089': '0089_خاڵای-لەگەڵ-ڕووەكەكان-قسە-دەكات',
    'ckb/0111': '0111_بۆچی-ئەسپی-ئاوی-موی-نیه',
    'ckb/0243': '0243_كاتی-پشوو-لە-لای-نه\u200cنکی',
    'ckb/0262': '0262_ماگۆزوه',
    'ckb/0291': '0291_خوشكەكەی-ڤوزی-گوتی',
    'ckb/0294': '0294_مۆزەكانی-نه\u200cنک',
    'ckb/0315': '0315_گۆرانیه\u200cکانی-ساكیما',
    'ckb/0324': '0324_ئەو-رۆژەی-ماڵەوەم-به\u200c-جێهێشت-بۆ-مەبەستی-چوونه-شار',
    'ckb/0337': '0337_منداڵانی-مۆمی',
    'eo/0006': '0006_anansi-kaj-saĝeco',
    'es/0006': '0006_anansi-y-la-sabiduría',
    'hi/0001': '0001_एक-बहुत-लंबा-आदमी',
    'hi/0072': '0072_शहदखोज-चिड़िया-का-बदला',
    'hi/0087': '0087_मुझे-पढ़ना-पसंद-है',
    'hi/0089': '0089_खलाई-पौधों-से-बात-करती-है।',
    'hi/0110': '0110_एक-छोटा-बीज-वंगारी-मथाई-की-कहानी',
    'hi/0294': '0294_दादी-माँ-के-केले',
    'hi/0327': '0327_जानवरों-की-गिनती',
    'ja/0001': '0001_とても背の高い男がいた',
    'ja/0262': '0262_マゴズウェ',
    'ne/0253': '0253_मेरो-तस्विर-किताब',
    'nn/0007': '0007_å-leite-etter-vatn',
    'sv/0089': '0089_khalai-pratar-med-växter',
    'sv/0291': '0291_vad-vusis-syster-sa',
    'sv/0296': '0296_bananförsäljaren-tom',
    'ur/0001': '0001_ایک-بہت-لمبا-آدمی',
    'vi/0158': '0158_gà-mái-và-đại-bàng',
}
_STEM = re.compile(r'[0-9]{4}_[^/\\%?#:\x00-\x1f]{1,240}')


def _books(src):
    for lang, label in _LANGUAGES.items():
        yield dict(title='非洲故事 · ' + label, author='African Storybook Project', language=label,
                   url=_BASE + lang + '/README.md', description=src['note'])


def search(src, query='', page=1):
    if page != 1:
        return []
    term = key(query)
    return [b for b in _books(src) if (not src.get('_category') or b['language'] == src['_category'])
            and term in key(b['title'] + b['author'] + src['name'])]


def book_info(src, item):
    url = rules.public_url(item['url'], src['url'])
    info = next((row for row in _books(src) if row['url'] == url), None)
    if not info:
        raise ValueError('未收录该语言的故事合集')
    return info, url, net.request(src, url).decode('utf-8-sig')


def chapters(src, toc, root):
    lang = toc.split('/')[-2]
    if lang not in _LANGUAGES or toc != _BASE + lang + '/README.md':
        raise ValueError('无法确认故事合集的语言')
    prefix = '[Plain HTML](https://global-asp.github.io/stories/' + lang + '/'
    license_tag = '[CC-BY](https://creativecommons.org/licenses/by/3.0/)'
    result = {}
    for line in root.splitlines():
        cells = [v.strip() for v in line.split('|')]
        if len(cells) != 4 or cells[3] != license_tag or not cells[1]:
            continue
        code, title, links, _ = cells
        _, found, path = links.partition(prefix)
        if not found or not path.endswith('.html)'):
            continue
        stem = _FILES.get(lang + '/' + code, unquote(path[:-6]))
        if _STEM.fullmatch(stem) and stem[:4] == code:
            result[code] = dict(title=title[:256], url=_BASE + lang + '/' + stem + '.md')
    if not result:
        raise ValueError('没有读到可确认 CC BY 3.0 许可的故事')
    return list(result.values())


def content(src, url):
    url = rules.public_url(url, src['url'])
    path, _, filename = url.rpartition('/')
    lang = path.rsplit('/', 1)[-1]
    if (lang not in _LANGUAGES or path != _BASE + lang or not filename.endswith('.md') or
            not _STEM.fullmatch(filename[:-3])):
        raise ValueError('此链接不是故事库的公开篇目')
    raw = net.request(src, url).decode('utf-8-sig')
    return markdown_story(raw, url, lang, 'African Storybook Project · Global ASP', '[CC-BY]', 'CC BY 3.0',
                          'https://creativecommons.org/licenses/by/3.0/')
