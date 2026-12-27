"""网络小说的公开目录与静态规则入口。官网账户不接入此服务。"""
import re
import threading
import time
from urllib.parse import unquote, urljoin

from .novel_index import key
from . import novel_wiki_literature as literature
from . import comic_net_sources as net, source_rules as rules
from . import classic_catalogs, story_catalogs, novel_chinese_editions, novel_authors, novel_storybooks
from . import novel_african_stories, novel_standard_ebooks, novel_wolne_lektury, novel_text_editions
from . import novel_cn_originals, novel_dibilit, novel_gutenberg, novel_jiansiyue
from . import novel_readao, novel_sangeng, novel_tei_editions

WIKI = dict(id='wikisource', name='中文维基文库', url='https://zh.wikisource.org/', kind='wikisource',
            note='公有领域原著 · 维基文库贡献者校对 · CC BY-SA 4.0', allow_download=True)
WORKS = [
    ('西游记', '西遊記', '吴承恩'), ('三国演义', '三國演義', '罗贯中'),
    ('红楼梦', '紅樓夢', '曹雪芹、高鹗'), ('儒林外史', '儒林外史', '吴敬梓'),
    ('水浒传', '水滸傳_(120回本)', '施耐庵'), ('镜花缘', '鏡花緣', '李汝珍'),
    ('三侠五义', '三俠五義', '石玉昆'), ('小五义', '小五義', '石玉昆'),
    ('续小五义', '續小五義', '石玉昆'), ('济公全传', '濟公全傳', '郭小亭'),
    ('东周列国志', '東周列國志', '冯梦龙、蔡元放'), ('隋唐演义', '隋唐演義', '褚人获'),
    ('说唐', '說唐', '鸳湖渔叟'), ('说岳全传', '說岳全傳', '钱彩'),
    ('杨家将演义', '楊家將演義', '佚名'), ('飞龙全传', '飛龍全傳', '吴璿'),
    ('初刻拍案惊奇', '初刻拍案驚奇', '凌濛初'), ('二刻拍案惊奇', '二刻拍案驚奇', '凌濛初'),
    ('喻世明言', '喻世明言', '冯梦龙'), ('警世通言', '警世通言', '冯梦龙'),
    ('醒世恒言', '醒世恆言', '冯梦龙'), ('西游补', '西遊補', '董说'),
    ('绿野仙踪', '綠野仙蹤', '李百川'), ('歧路灯', '歧路燈', '李绿园'),
    ('醒世姻缘传', '醒世姻緣傳', '西周生'), ('老残游记', '老殘遊記', '刘鹗'),
    ('孽海花', '孽海花', '曾朴'), ('文明小史', '文明小史', '李宝嘉'),
    ('二十年目睹之怪现状', '二十年目睹之怪現狀', '吴趼人'),
    ('海上花列传', '海上花列傳', '韩邦庆'), ('花月痕', '花月痕', '魏秀仁'),
    ('黄绣球', '黃繡球', '颐琐'),
    # 按维基文库「小说」专题收录有独立分卷目录的作品。站内地址用原名，简繁书名均可检索。
    ('封神演义', '封神演義', '陈仲琳'), ('搜神记', '搜神記', '干宝'),
    ('异苑', '異苑', '刘敬叔'), ('云仙杂记', '雲仙雜記', '冯贽'),
    ('稽神录', '稽神錄', '徐铉'), ('续夷坚志', '續夷堅志', '元好问'),
    ('子不语', '子不語', '袁枚'), ('宣室志', '宣室志', '张读'),
    ('玄怪录', '玄怪錄', '牛僧孺'), ('益智录', '益智錄', '解鉴'),
    ('剪灯新话', '剪燈新話', '瞿佑'), ('剪灯余话', '剪燈餘話', '李祯'),
    ('大明奇侠传', '大明奇俠傳', '珠湖渔隐'), ('新编五代史平话', '新編五代史平話', '佚名'),
    ('南游记', '南遊記', '余象斗'), ('后西游记', '後西遊記', '佚名'),
    ('东游记', '東遊記', '吴元泰'), ('续西游记', '續西遊記', '佚名'),
    ('三宝太监西洋记', '三寶太監西洋記', '罗懋登'), ('三遂平妖传', '三遂平妖傳', '罗贯中'),
    ('雷峰塔奇传', '雷峰塔奇傳', '玉花堂主人'), ('韩湘子全传', '韓湘子全傳', '雉衡山人'),
    ('斩鬼传', '斬鬼傳', '刘璋'), ('草木春秋演义', '草木春秋演義', '佚名'),
    ('走马春秋', '走馬春秋', '佚名'), ('锋剑春秋', '鋒劍春秋', '黄淦'),
    ('飞剑记', '飛劍記', '邓志谟'), ('周朝秘史', '周朝秘史', '余邵鱼'),
    ('女仙外史', '女仙外史', '吕熊'), ('东汉演义', '東漢演義', '清远道人'),
    ('热血痕', '熱血痕', '李亮丞'), ('西汉演义', '西漢演義', '甄伟'),
    ('反三国演义', '反三國演義', '周大荒'), ('东西晋演义', '東西晉演義', '杨尔曾'),
    ('英烈传', '英烈傳', '佚名'), ('隋史遗文', '隋史遺文', '袁于令'),
    ('隋唐两朝志传', '隋唐兩朝志傳', '罗贯中、林瀚'),
    ('前汉演义', '前漢演義', '蔡东藩'), ('后汉演义', '後漢演義', '蔡东藩'),
    ('洪秀全演义', '洪秀全演義', '黄世仲'), ('王阳明靖乱录', '王陽明靖亂錄', '冯梦龙'),
    ('续英烈传', '續英烈傳', '佚名'), ('五代史演义', '五代史演義', '蔡东藩'),
    ('两晋演义', '兩晉演義', '蔡东藩'), ('南北史演义', '南北史演義', '蔡东藩'),
    ('唐史演义', '唐史演義', '蔡东藩'), ('宋史演义', '宋史演義', '蔡东藩'),
    ('元史演义', '元史演義', '蔡东藩'), ('明史演义', '明史演義', '蔡东藩'),
    ('民国演义', '民國演義', '蔡东藩、许廑父'), ('水浒后传', '水滸後傳', '陈忱'),
    ('清史演义', '清史演義', '蔡东藩'), ('大八义', '大八義', '杨德茂'),
    ('小八义', '小八義', '半闲居士'), ('木兰奇女传', '木蘭奇女傳', '佚名'),
    ('薛丁山征西', '薛丁山征西', '如莲居士'), ('薛仁贵征东', '薛仁貴征東', '如莲居士'),
    ('儿女英雄传', '兒女英雄傳', '文康'), ('包公案', '包公案', '佚名'),
    ('海公案', '海公案', '佚名'), ('百家公案', '百家公案', '安遇时'),
    ('薛刚反唐', '薛剛反唐', '如莲居士'), ('施公案', '施公案', '佚名'),
    ('何典', '何典', '张南庄'), ('痴人说梦记', '癡人說夢記', '旅生'),
    ('虞初新志', '虞初新志', '张潮'), ('西湖二集', '西湖二集', '周清原'),
    ('豆棚闲话', '豆棚閒話', '艾衲居士'), ('官场现形记', '官場現形記', '李宝嘉'),
    ('廿载繁华梦', '廿載繁華夢', '黄世仲'), ('老残游记续集', '老殘遊記續集', '刘鹗'),
    ('负曝闲谈', '負曝閒談', '欧阳巨源'),
    *literature.WORKS,
]
# 这是光猫的题材书单，作品可同时属于多个题材，保留原站书号和署名。
_WIKI_CATEGORIES = {
    '四大名著': '西游记 三国演义 水浒传 红楼梦'.split(),
    **literature.CATEGORIES,
    '神魔传奇': '西游记 镜花缘 济公全传 西游补 绿野仙踪 封神演义 南游记 后西游记 东游记 续西游记 三宝太监西洋记 三遂平妖传 雷峰塔奇传 韩湘子全传 斩鬼传 草木春秋演义 飞剑记 女仙外史 何典'.split(),
    '侠义公案': '水浒传 三侠五义 小五义 续小五义 大明奇侠传 水浒后传 大八义 小八义 儿女英雄传 包公案 海公案 百家公案 施公案'.split(),
    '文言志怪': '搜神记 异苑 云仙杂记 稽神录 续夷坚志 子不语 宣室志 玄怪录 益智录 剪灯新话 剪灯余话 虞初新志'.split(),
    '世情与讽刺': '红楼梦 儒林外史 歧路灯 醒世姻缘传 老残游记 孽海花 文明小史 二十年目睹之怪现状 海上花列传 花月痕 黄绣球 痴人说梦记 官场现形记 廿载繁华梦 老残游记续集 负曝闲谈'.split(),
    '话本与短篇': '初刻拍案惊奇 二刻拍案惊奇 喻世明言 警世通言 醒世恒言 西湖二集 豆棚闲话'.split(),
    '历史演义': '三国演义 东周列国志 隋唐演义 说唐 说岳全传 杨家将演义 飞龙全传 新编五代史平话 走马春秋 锋剑春秋 周朝秘史 东汉演义 热血痕 西汉演义 反三国演义 东西晋演义 英烈传 隋史遗文 隋唐两朝志传 前汉演义 后汉演义 洪秀全演义 王阳明靖乱录 续英烈传 五代史演义 两晋演义 南北史演义 唐史演义 宋史演义 元史演义 明史演义 民国演义 清史演义 木兰奇女传 薛丁山征西 薛仁贵征东 薛刚反唐'.split(),
}

_ADAPTERS = (story_catalogs, classic_catalogs, novel_chinese_editions,
             novel_african_stories, novel_standard_ebooks, novel_wolne_lektury, novel_text_editions, novel_authors,
             novel_storybooks, novel_readao, novel_gutenberg, novel_cn_originals, novel_jiansiyue)
_CATALOGS = {s['kind']: module for module in _ADAPTERS for s in module.SOURCES}
BUILTINS = {WIKI['id']: WIKI, **{s['id']: s for module in _ADAPTERS for s in module.SOURCES}}

# 展示与检索元数据不写回旧版书源 JSON。旧备份按内置地址、权限和规则逐项核对。
def _meta(language, genres, discovery='catalog', *, paged=False, rating='unknown', categories=()):
    return dict(language=language, genres=genres.split('、'), rating=rating, discovery=discovery,
                paged=paged, categories=list(categories))


SOURCE_METADATA = {
    'wikisource': _meta('繁体中文', '古典、章回、历史、神魔、武侠、公案、近现代小说、散文、寓言', 'fixed', categories=_WIKI_CATEGORIES),
    'libershelf': _meta('简体中文', '古典、民国、小说、散文、史学', 'search', paged=True,
                         categories=(*dict(classic_catalogs.TOPICS), *classic_catalogs.ERAS)),
    'luxun': _meta('简体中文', '现代文学、短篇、散文、杂文', 'fixed', categories=classic_catalogs.LUXUN_CATEGORIES),
    'aozora': _meta('日文', '日本文学、小说、短篇、推理', paged=True, categories=classic_catalogs.AOZORA_CATEGORIES),
    'scp-cn': _meta('简体中文', '奇幻、科幻、怪谈'),
    'backrooms-cn': _meta('简体中文', '科幻、都市传说、悬疑'),
    'liminal-cn': _meta('简体中文', '奇幻、超现实'),
    'rule-cn': _meta('简体中文', '怪谈、悬疑、短篇'),
    'wanderers': _meta('英文', '奇幻、旅行、短篇'),
    'scp-jp': _meta('日文', '科幻、奇幻、怪谈'),
    'scp-ko': _meta('韩文', '科幻、奇幻、怪谈', paged=True),
    'scp-en': _meta('英文', '科幻、奇幻、怪谈', paged=True),
    'scp-vn': _meta('越南文', '科幻、奇幻、怪谈', paged=True),
    'scp-es': _meta('西班牙文', '科幻、奇幻、怪谈', paged=True),
    'scp-fr': _meta('法文', '科幻、奇幻、怪谈'),
    'scp-de': _meta('德文', '科幻、奇幻、怪谈'),
    'scp-th': _meta('泰文', '科幻、奇幻、怪谈'),
    'scp-pt': _meta('葡萄牙文', '科幻、奇幻、怪谈'),
    'scp-pl': _meta('波兰文', '科幻、奇幻、怪谈'),
    'backrooms-en': _meta('英文', '科幻、奇幻、怪谈', paged=True),
    'hambaanglaang': _meta('粤语', '儿童、分级阅读、短篇、语言学习', rating='general'),
    'little-cree': _meta('简体中文', '儿童、动物、自然、短篇', 'fixed', rating='general'),
    'pratham': _meta('多语言', '儿童、启蒙、故事、语言学习', rating='general', categories=novel_storybooks.LANGUAGES),
    'goldman': _meta('英文', '独立作者、短篇、科幻'),
    'rhapsodist': _meta('英文', '独立作者、奇幻、微型小说、科幻'),
    'cbeta-fables': _meta('繁体中文', '寓言、故事、古籍、宗教文学', 'fixed'),
    'genpaku': _meta('日文', '经典、幻想、翻译、科幻', 'fixed'),
    'doctorow': _meta('英文', '科幻、独立作者、青春', 'fixed'),
    'wolne-lektury': _meta('波兰文', '经典、小说、短篇、童话、传记', paged=True,
                           categories=novel_wolne_lektury.GENRES),
    'standard-ebooks': _meta('英文', '经典、科幻、奇幻、推理、冒险、爱情', 'fixed', paged=True,
                             categories=novel_standard_ebooks.AUTHORS),
    'global-asp': _meta('多语言', '儿童、寓言、短篇、语言学习', rating='general',
                        categories=novel_african_stories.LANGUAGES),
    'kanripo': _meta('繁体中文', '古典、笔记、志怪、诗文、史传', paged=True,
                     categories=novel_chinese_editions.KANRIPO_SECTIONS),
    'openguji': _meta('繁体中文', '古典、历史、游记、章回', 'fixed'),
    'sangeng': _meta('繁体中文', '轻小说、科幻、奇幻、青春、历史', 'fixed',
                     categories=novel_sangeng.CATEGORIES),
    'readao': _meta('简体中文', '原创、历史、科幻、奇幻、随笔、悬疑、都市、冒险', paged=True, categories=novel_readao.CATEGORIES),
    'eltec': _meta('多语言', '欧洲文学、经典、长篇、历史、冒险', paged=True,
                   categories=novel_tei_editions.LANGUAGES),
    'mimotext': _meta('法文', '欧洲文学、经典、启蒙文学、书信体', 'fixed',
                      categories=novel_tei_editions.AUTHORS),
    'conha19': _meta('西班牙文', '拉丁美洲文学、长篇、历史、社会、情感', paged=True,
                     categories=novel_tei_editions.COUNTRIES),
    'dibilit': _meta('德文', '欧洲文学、经典、长篇、童话、传说、寓言', paged=True,
                     categories=novel_dibilit.CATEGORIES),
    'gutenberg-zh': _meta('中文', '古典、章回、历史演义、神魔、世情、侠义、笔记小说', 'fixed', paged=True,
                          categories=novel_gutenberg.CATEGORIES),
    'jiansiyue': _meta('简体中文', '古典、章回小说、蒙学、诸子', 'fixed', categories=novel_jiansiyue.CATEGORIES),
    'cn-originals': _meta('简体中文', '独立作者、' + '、'.join(novel_cn_originals.CATEGORIES), 'fixed',
                          categories=novel_cn_originals.CATEGORIES),
}

_WIKI_NUMBER = re.compile(r'(?:第|卷)?([0-9]{1,4}|[一二三四五六七八九十百零〇]{1,7})(?:回|卷|則|章)?')
_wiki_request = threading.Lock()
_last_request = 0.0


def search(src, query='', page=1):
    meta = SOURCE_METADATA.get(src['kind'])
    category = src.get('_category')
    if meta and category and category not in meta['categories']:
        raise ValueError('该分类不在当前来源的可用目录中')
    if src['kind'] == 'wikisource':
        if page != 1:
            return []
        term = key(query)
        rows = [dict(title=title, author=author, url=urljoin(WIKI['url'], 'wiki/' + slug), description=WIKI['note'],
                     genres=[name for name, works in _WIKI_CATEGORIES.items() if title in works])
                for title, slug, author in WORKS if (not category or title in _WIKI_CATEGORIES[category])
                and term in key(title + slug + author + WIKI['name'])]
    else:
        rows = _CATALOGS.get(src['kind'], rules).search(src, query, page)
    if not meta:
        return rows
    return [dict({'language': meta['language'], 'rating': meta['rating'], 'genres': meta['genres']}, **row)
            for row in rows]


def _wiki(src, url):
    global _last_request
    with _wiki_request:
        # 交互阅读、检测和离线任务共用同一个请求间隔。
        delay = _last_request + 1.1 - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        _last_request = time.monotonic()
        return rules.load(src, url)


def book_info(src, item):
    if src['kind'] != 'wikisource':
        return _CATALOGS.get(src['kind'], rules).book_info(src, item)
    record = next((r for r in search(src) if r['url'] == item['url']), None)
    if not record:
        raise ValueError('这部作品不在当前公版目录中')
    return record, record['url'], _wiki(src, record['url'])


def _ordinal(suffix):
    # 部分目录先列出推荐章节，或用「卷一」「第01卷」以及纯数字作为地址。
    match = _WIKI_NUMBER.fullmatch(suffix)
    if not match:
        return None
    value = match[1]
    if value.isascii():
        return int(value)
    digits = '零一二三四五六七八九'
    value = value.replace('〇','零')
    if '十' not in value and '百' not in value:
        return int(''.join(str(digits.index(ch)) for ch in value))
    total = digit = 0
    for ch in value:
        if ch in '十百':
            total += (digit or 1) * (10 if ch == '十' else 100)
            digit = 0
        else:
            digit = digits.index(ch)
    return total + digit


def chapters(src, toc, root):
    if src['kind'] != 'wikisource':
        return _CATALOGS.get(src['kind'], rules).chapters(src, toc, root)
    slug = toc.rsplit('/', 1)[-1]
    if slug in literature.ARTICLES:
        return literature.chapters(src, toc, root)
    extras = literature.EXTRAS.get(slug, {})
    records = {}
    for link in root.xpath('//*[@id="mw-content-text"]//a[@href and not(contains(@class,"new"))]'):
        url = unquote(urljoin(toc, link.get('href')))
        if not url.startswith(toc+'/'):
            continue
        suffix = url[len(toc)+1:]
        index = extras.get(suffix, _ordinal(suffix))
        if index is None:
            continue
        label = ' '.join(link.text_content().split())[:256] or suffix
        if suffix.isascii() and label.isdigit():
            label = '序' if index==0 else f'第 {index} 回'
        if index not in records or len(label)>len(records[index]['title']):
            records[index] = {'title': label, 'url': url}
    if not records:
        raise ValueError('未读到维基文库目录，请稍后重试')
    return [records[k] for k in sorted(records)]


def content(src, url):
    if src['kind'] != 'wikisource':
        module = _CATALOGS.get(src['kind'])
        if module is None:
            return rules.body(src, url)
        text = module.content(src, url)
        rules.check_readable_text(text)
        return text
    wiki_base = WIKI['url'] + 'wiki/'
    article = url.partition('?')[0]
    if article.startswith(wiki_base) and article[len(wiki_base):] in literature.ARTICLES:
        return literature.content(src, url, _wiki)
    base, _, suffix = url.rpartition('/')
    extras = literature.EXTRAS.get(base.rsplit('/', 1)[-1], {})
    if (suffix not in extras and _ordinal(suffix) is None) or not any(
            wiki_base + slug == base and slug not in literature.ARTICLES for _, slug, _ in WORKS):
        raise ValueError('章节不属于当前公版目录')
    root = _wiki(src, url)
    rows = root.xpath('//*[@id="mw-content-text"]/*[contains(@class,"mw-parser-output")]/*['
                      'self::p or self::pre or self::dl or self::blockquote or contains(@class,"poem") or '
                      'self::div[@class="text" or @class="prose"]]')
    text = '\n'.join(t for row in rows if (t := rules._plain(row)))
    if len(text) < 100 or len(text) > rules.MAX_TEXT:
        raise ValueError('当前页面没有可阅读的章节正文')
    return text


def test(src, query):
    stage = '连接'
    try:
        if src['kind'] == 'legado':
            net.request(src, src['url'])
        stage = '搜索'
        items = search(src, query)
        if not items:
            raise ValueError('没有结果，换一个站内确实收录的关键词再检测')
        stage = '详情'
        src = dict(src, _health_check=True)
        item, toc, node = book_info(src, items[0])
        stage = '目录'
        rows = chapters(src, toc, node)
        stage = '正文'
        # 整书文本的第 0 项是版权前言，健康检测应读取实际第一章。
        first = 1 if src['kind'] in {'genpaku', 'doctorow'} else 0
        text = content(src, rows[first]['url'])
        return dict(level='readable', stage=stage, error='', sample=f'{len(rows)} 章 · 首章 {len(text)} 字')
    except Exception as e:
        message = str(e)[:160] if type(e) is ValueError else '站点响应无法解析，请核对规则与网络'
        # 内置精选本身不联网，命中书名不能说明站点已经连通。
        unreachable = any(word in message for word in ('超时', '无法解析来源地址', '访问范围', '证书', '连接来源失败'))
        connected = not unreachable and (stage in ('目录', '正文') or src['kind'] == 'legado' and stage != '连接')
        return dict(level='connected' if connected else 'failed', stage=stage, error=message)
