"""作者在 Hugging Face 正式发布的繁体中文小说。只读作者条目，不向用户开放任意数据集。"""
import re

from . import comic_net_sources as net, source_rules as rules
from .novel_index import key


_COLLECTION = 'asd567557275/Traditional_Chinese_noval_authors_upload'
_HOME = 'https://huggingface.co/datasets/' + _COLLECTION
_AUTHOR = '睡半夜怎麼三更'
SOURCE = dict(id='sangeng', kind='sangeng', name=_AUTHOR + ' · 繁体小说',
              url=_HOME, domains='datasets-server.huggingface.co',
              note='作者发布的繁体中文原作 · 仅选保留原章名的版本 · 部分未完或中断 · CC BY 4.0',
              allow_download=True)
# 行号只用于向公开 /rows 取一本。再次核对书名、作者、年份和许可，防止库更新时串书。
# 原版共 24 部，未将无可靠章节标记的长文本按字数切分。
_EDITIONS = (
    (8, '希臘公主的羅馬再造記', 2024, '未完', '架空历史、穿越'),
    (11, '末日收尾人', 2022, '完稿', '科幻、末日'),
    (20, '資本主義永不滅亡', 2022, '完稿', '科幻、赛博朋克'),
    (16, '空間魔導書與少年魔法師', 2026, '完稿', '奇幻、魔法'),
    (3, '台中偶像在逢甲', 2022, '完稿', '青春、成长'),
    (14, '機甲復仇記', 2024, '完稿', '机甲、太空歌剧'),
    (15, '異世界冒險談', 2022, '未完', '奇幻、冒险'),
    (19, '腐朽之都', 2018, '中断', '奇幻、悬疑'),
    (12, '末日遊戲，當世界毀滅後我竟重生，這一次一定要拯救世界', 2022, '中断', '科幻、末日'),
)
BOOKS = {f'{_HOME}/viewer/default/train/{row[0]}': row for row in _EDITIONS}
CATEGORIES = ('完稿', '未完', '中断')
_HEADING = re.compile(
    r'^[ \t　]*(?:第[一二三四五六七八九零〇十百千兩0-9０-９]{1,8}章|(?:序|終)章)(?:之[一二三四五六七八九十百]+)?'
    r'(?:[ \t　﹔。:：·．、，－—\-]{1,4}[^\n]{0,48})?[ \t　]*$', re.M)


def search(src, query, page):
    if page != 1:
        return []
    term = key(query)
    result = []
    for url, (_, title, year, state, genre) in BOOKS.items():
        if src.get('_category') and src['_category'] != state:
            continue
        if term in key(title + src['name'] + str(year) + state + genre):
            # 未完和中断只说明原著状态，不能据此断定仍在连载。
            result.append(dict(title=title, author=_AUTHOR, url=url, genres=genre.split('、'),
                               finished=True if state == '完稿' else None,
                               description=f'{year} · {state} · {genre}。{src["note"]}。原文可能存在跳号或多卷重号。'))
    return result


def _text(src, index, title, year, state):
    info = rules.load(src, 'https://huggingface.co/api/datasets/' + _COLLECTION)
    if (not isinstance(info, dict) or info.get('id') != _COLLECTION or info.get('gated') is not False
            or info.get('private') is not False or not isinstance(info.get('cardData'), dict)
            or info['cardData'].get('license') != 'cc-by-4.0'):
        raise ValueError('未能确认作者公开版本的访问条件和 CC BY 4.0 许可')
    address = ('https://datasets-server.huggingface.co/rows?dataset=' + _COLLECTION.replace('/', '%2F')
               + f'&config=default&split=train&offset={index}&length=1')
    page = rules.document(net.request(src, address))
    rows = page.get('rows') if isinstance(page, dict) else None
    if (not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict)
            or rows[0].get('row_idx') != index or rows[0].get('truncated_cells') != []):
        raise ValueError('原站未提供完整的单书文本')
    item = rows[0].get('row')
    if (not isinstance(item, dict) or item.get('author') != _AUTHOR or item.get('title') != title
            or item.get('year') != year or not isinstance(item.get('text'), str) or len(item['text']) > rules.MAX_TEXT):
        raise ValueError('当前版本的书名、作者或文本已变化')
    status = item.get('status')
    if not isinstance(status, str) or not status.startswith('斷尾' if state == '中断' else state):
        raise ValueError('作者更新了完稿状态，请核对原站版本')
    return item['text'].replace('\r\n', '\n').replace('\r', '\n')


def volumes(src, url):
    index, title, year, state, _ = BOOKS[url]
    text = _text(src, index, title, year, state)
    heads = list(_HEADING.finditer(text))
    if not 2 <= len(heads) < rules.MAX_CHAPTERS:
        raise ValueError('作者版本没有可确认的多章标题')
    credit = (f'\n\n《{title}》 · {_AUTHOR} · {year}\n{url}\n'
              '依据原文分章排版 · CC BY 4.0 · https://creativecommons.org/licenses/by/4.0/')
    rows = []
    intro = text[:heads[0].start()].strip()
    # 有些卷从第二章开始标号，首个标题前的原文必须保留，不补写章名。
    if len(intro) > 32:
        rows.append(('卷首正文', intro + credit))
        intro = ''
    for i, head in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        body = text[head.end():end].strip()
        if not body:
            raise ValueError('作者版本出现了空章，请核对原站')
        if not i and intro:
            body = intro + '\n\n' + body
        rows.append((head[0].strip(), body + credit))
    return rows
