"""CBETA 开放 XML P5 中的汉译寓言和本生故事，仅在线按卷阅读。"""
import re
from lxml import etree

from . import source_rules as rules

SOURCE = dict(id='cbeta-fables', kind='cbeta-fables', name='CBETA · 汉译寓言与本生故事',
              url='https://raw.githubusercontent.com/cbeta-org/xml-p5/master/T/',
              note='大正藏第三、四册故事选 · 仅供非营利在线阅读 · CBETA 基金会 · CC BY-NC-SA 4.0',
              allow_download=False)

# 只采用权利声明中 A 类《大正新脩大藏經》内的具名故事集，不开放其它底本。
# 书名、录入本原名、底本署名、卷数来自各自 TEI 头和原文的分卷标识。
_BOOKS = {
    'T04n0209': ('百喻经', '百喻經', '僧伽斯那撰，求那毘地译', 4),
    'T04n0202': ('贤愚经', '賢愚經', '慧觉等译', 13),
    'T04n0203': ('杂宝藏经', '雜寶藏經', '吉迦夜、昙曜译', 10),
    'T03n0152': ('六度集经', '六度集經', '康僧会译', 8),
    'T03n0153': ('菩萨本缘经', '菩薩本緣經', '支谦译', 3),
    'T03n0154': ('生经', '生經', '竺法护译', 5),
    'T03n0160': ('菩萨本生鬘论', '菩薩本生鬘論', '绍德、慧询等译', 16),
    'T03n0161': ('长寿王经', '長壽王經', '失译', 1),
    'T03n0162': ('金色王经', '金色王經', '瞿昙般若流支译', 1),
    'T04n0200': ('撰集百缘经', '撰集百緣經', '支谦译', 10),
    'T04n0201': ('大庄严论经', '大莊嚴論經', '马鸣菩萨造，鸠摩罗什译', 15),
    'T04n0204': ('杂譬喻经 · 后汉译本', '雜譬喻經', '支娄迦谶译', 1),
    'T04n0205': ('杂譬喻经 · 失译本', '雜譬喻經', '失译', 2),
    'T04n0206': ('旧杂譬喻经', '舊雜譬喻經', '康僧会译', 2),
    'T04n0207': ('杂譬喻经 · 道略集', '雜譬喻經', '道略集', 1),
    'T04n0208': ('众经撰杂譬喻', '眾經撰雜譬喻', '道略集，鸠摩罗什译', 2),
    'T04n0211': ('法句譬喻经', '法句譬喻經', '法炬、法立译', 4),
}
BOOKS = {SOURCE['url'] + code[:3] + '/' + code + '.xml': (row[0], row[2], code, row[3])
         for code, row in _BOOKS.items()}
_TEI = '{http://www.tei-c.org/ns/1.0}'


def volumes(raw, url):
    code = BOOKS[url][2]
    _, original, _, count = _BOOKS[code]
    try:
        root = etree.fromstring(raw, parser=etree.XMLParser(no_network=True, resolve_entities=False))
    except etree.XMLSyntaxError:
        raise ValueError('未能读取 CBETA 原版 XML') from None
    header = root.find(_TEI + 'teiHeader')
    body = root.find(_TEI + 'text/' + _TEI + 'body')
    if header is None or body is None or root.getroottree().docinfo.doctype:
        raise ValueError('CBETA 原版文档不完整')
    prefix = './/' + _TEI + 'publicationStmt/'
    stamp = header.findtext(prefix + _TEI + 'date', '')
    terms = header.findtext(prefix + _TEI + 'availability/' + _TEI + 'p', '')
    title = header.findtext('.//' + _TEI + 'titleStmt/' + _TEI + 'title[@level="m"]')
    number = header.findtext(prefix + _TEI + 'idno/' + _TEI + 'idno[@type="no"]')
    if (title != original or number != str(int(code[-4:])) or not re.match(r'^\d{4}-\d\d-\d\d ', stamp)
            or 'Available for non-commercial use' not in terms):
        raise ValueError('CBETA 的版本、书号或非营利使用声明已变化')
    # TEI 正文和校注、索引分开。卷标记可能在小节之内，按文档次序取段，不按换行猜测。
    parts = []
    for node in body.iter(_TEI + 'milestone', _TEI + 'p', _TEI + 'head', _TEI + 'l', _TEI + 'byline'):
        if node.tag == _TEI + 'milestone':
            if node.get('unit') == 'juan':
                if node.get('n') != str(len(parts) + 1):
                    raise ValueError('原书的分卷次序已变化')
                parts.append([])
            continue
        if not parts or any(a.tag in (_TEI + 'p', _TEI + 'note') for a in node.iterancestors()):
            continue
        paragraph = re.sub(r'\s*\n\s*', '', ''.join(node.itertext())).strip()
        if paragraph:
            parts[-1].append(paragraph)
    if len(parts) != count:
        raise ValueError('本次未取得原版全部卷册')
    info = (f'\n\n《大正新脩大藏經》{code} · 大藏出版株式會社 ©\n'
            f'CBETA 基金會 XML P5 · {stamp[:10]} · 纯文字排版 · 非营利使用\n'
            'CC BY-NC-SA 4.0 · 使用说明与版权声明 https://cbeta.org/copyright\n' + url)
    result = []
    for n, paragraphs in enumerate(parts, 1):
        text = '\n'.join(paragraphs)
        if not 100 < len(text) <= rules.MAX_TEXT - len(info):
            raise ValueError('没有取得可阅读的完整分卷正文')
        result.append((f'{original} · 卷{n}', text + info))
    return result
