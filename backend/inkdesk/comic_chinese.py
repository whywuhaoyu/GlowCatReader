"""出版方明确允许分享的中文条漫。目录按核实过的专辑和版次收录，逐话复查当页许可。"""
import re

FOOD = 'https://www.foodu14.com/'
ARCHIVE = 'https://web-archive-2025.creativecommons.tw/'
CC_INDEX = ARCHIVE + 'downloads.html'
SOURCES = [
    dict(id='foodu14', kind='zh-strips', name='食品有意思 · 原创科普漫画', url=FOOD + 'photo/',
         domains='file8.foodmate.net', region='国漫', language='简体中文', author='食品有意思',
         note='原站免费单篇选集 · 仅供个人非商业阅读与离线，原图和水印不得修改或删减 · 不含商品手册及样张',
         allow_download=True),
    dict(id='cctw-strips', kind='zh-strips', name='台灣創用 CC · 連環漫畫', url=CC_INDEX,
         region='欧美漫画', language='繁体中文', author='Creative Commons · 台灣創用 CC 計畫譯',
         note='繁中译制连环漫画 · 官方历史封存版 · CC BY-SA 3.0 TW · 旧版条款介绍，非现行授权指南',
         allow_download=True),
]

# 每个专辑只列经核对的免费漫画，保留原站的刊载顺序和各话总图数。
# 同页也会列出付费画册的试阅和资讯长图，不能根据专辑名称或通用页脚认定可读。
ALBUMS = {
    54: ('看清食品谣言', '从盐水洗菜到巧克力，跟着漫画里的线索，看看餐桌上的说法是怎样传开的。',
         '盐水洗菜 农残 肾结石 补钙 草莓 膨大剂 味精 土鸡蛋 反季果蔬 火腿 培根 乙烯利 蜂蜜 巧克力 矿物油', {
        231: 3, 232: 3, 233: 6, 236: 5, 237: 5, 238: 5, 239: 4, 244: 8, 245: 3, 246: 4,
    }),
    62: ('有趣的食品知识', '扇贝有眼睛吗？螃蟹煮熟为什么会变红？这一辑从厨房里的小问题讲起。',
         '巴氏杀菌 啤酒花 豆腐 罐头 沙丁鱼 墨汁 面粉 咖喱 薏米 神户牛肉 蚝油 女儿红 菠萝 大蒜 螃蟹 辣 扇贝 航天员 '
         '皮蛋 西瓜 牛奶 鸡精 花椒 鸡爪 乌鸡 胡萝卜 西红柿 黄瓜 葡萄 娃娃菜 糖心苹果 番木瓜 转基因', {
        376: 1, 377: 1, 379: 1, 380: 1, 381: 1, 382: 1, 383: 1, 384: 1, 385: 1, 386: 1,
        387: 1, 374: 1, 375: 1, 354: 1, 355: 1, 356: 1, 357: 1, 358: 1, 359: 1, 360: 1,
        362: 1, 363: 1, 364: 1, 365: 1, 366: 1, 367: 1, 368: 1, 369: 1, 370: 1, 372: 1,
        373: 1,
    }),
    58: ('食品科普知识 · 健康又好吃', '从一碗冷面、一片海苔到一杯豆浆，聊聊食材的来历和做法。',
         '冷面 海苔 紫菜 地沟油 拉面 猪肉 蛋黄 水果 金针菇 蔬菜 果汁 豆浆 牛奶', {
        318: 1, 319: 1, 320: 1, 321: 1, 322: 1, 323: 1, 324: 1, 325: 1, 326: 1, 327: 1,
        328: 1, 329: 1, 330: 1,
    }),
    44: ('营养小课堂 · 漫画版', '把食物热效应、隐形盐和膳食平衡这些名词，放回日常的一日三餐。',
         '抗营养因子 食物热效应 负热量 血糖 隐形盐 低盐饮食 膳食指南 平衡膳食 吃动平衡 低钠盐', {
        388: 6, 389: 4, 390: 5, 391: 8, 393: 7, 394: 6, 395: 5, 396: 5, 397: 6, 216: 6,
    }),
    49: ('孩子该不该吃零食', '围绕孩子吃零食的选择和吃法，收录三篇家庭饮食漫画。',
         '食育 零食 儿童', {
        252: 1, 253: 1, 254: 4,
    }),
    56: ('看懂食品标签，识破销售套路', '包装上的“大字”和配料表里的“小字”各在说什么？从无糖食品和乳饮料看起。',
         '无糖食品 乳铁蛋白 酸奶 巧克力 肉松 挂面 牛奶 三文鱼 非油炸 水果', {
        302: 1, 309: 1, 310: 1, 311: 1, 312: 1, 313: 1, 314: 1, 315: 1, 301: 1, 300: 1,
    }),
    79: ('安全饮食，健康生活', '几种常见食物的问答，另收录“三减三健”系列漫画。',
         '腌菜 亚硝酸盐 豆腐 补钙 羊奶粉 鸭蛋黄 三减三健 减盐 减油 减糖 口腔 体重', {
        471: 1, 499: 1, 482: 3, 502: 1, 255: 6, 256: 6, 257: 6, 258: 6, 259: 6,
    }),
    53: ('非法添加物', '每篇用两张图介绍一种食品安全问题，辨别食品添加剂与非法添加物。',
         '罂粟壳 硼砂 孔雀石绿 地沟油 富马酸二甲酯 大米 美术绿 磷化铝 喹诺酮 喹乙醇 五氯酚钠 酱油 王金黄 敌敌畏 '
         '食品添加剂 甲醛 苏丹红 瘦肉精 三聚氰胺', {
        261: 2, 262: 2, 263: 2, 264: 2, 265: 2, 266: 2, 267: 2, 268: 2, 269: 2, 270: 2,
        271: 2, 272: 2, 273: 2, 274: 2, 240: 2, 241: 2, 243: 2, 249: 2, 250: 2,
    }),
    59: ('垃圾分类', '通过两个生活场景，讲讲为什么要分类、分类时又该注意什么。',
         '湿垃圾 干垃圾 回收物', {
        332: 1, 333: 1,
    }),
    27: ('食品二三事', '虾线、果汁配料表和葡萄酒储存，串起日常饮食里的十个问题。',
         '虾线 怀孕 儿童牛奶 豆浆 鸡蛋 西瓜 草莓 饮水 葡萄酒 果汁', {
        224: 1, 223: 1, 222: 1, 221: 1, 220: 1, 219: 1, 217: 1, 218: 1, 179: 1, 181: 2,
    }),
    19: ('选购有意思', '跟着漫画逛菜场和超市，从米面杂豆看到葡萄酒和乳酸菌饮料。',
         '食盐 香蕉 白酒 保健食品 大米 豆浆 葡萄酒 乳酸菌 饺子 淡水鱼 杂豆', {
        184: 4, 88: 4, 90: 5, 91: 5, 93: 3, 95: 5, 101: 6, 102: 6, 103: 4, 108: 4,
        109: 4,
    }),
}
ARTICLES = {FOOD + f'photo/show-{key}.html': pages
            for _, _, _, entries in ALBUMS.values() for key, pages in entries.items()}
CC_STRIPS = {
    'downloads/481.html': ('如何應用 Creative Commons', 'cc-how-it-works-584x5677.jpg'),
    'downloads/482.html': ('權利的範圍', 'spectrum_0.jpg'),
    'downloads/483.html': ('取樣授權條款', 'sampling_0.jpg'),
}


def books(src):
    from . import comic_net_sources as net
    if src['id'] == 'foodu14':
        return [net.entry(title, FOOD + f'special/show-{key}.html', author=src['author'],
                          aliases=aliases, count=len(entries), description=intro)
                for key, (title, intro, aliases, entries) in ALBUMS.items()]
    if src['id'] == 'cctw-strips':
        return [net.entry('創用 CC 連環漫畫', CC_INDEX, author=src['author'], count=len(CC_STRIPS),
                          aliases='创用 CC 连环漫画 如何应用 Creative Commons 权利的范围 取样授权条款 '
                                  '如何應用 Creative Commons 權利的範圍 取樣授權條款',
                          description='用三个故事介绍创作分享、授权范围与取样，收录早期的繁体中文译本。')]
    raise ValueError('未收录这个漫画来源')


def _page(src, url):
    from . import comic_net_sources as net
    from .source_rules import document
    page = document(net.request(src, url))
    if not hasattr(page, 'xpath'):
        raise ValueError('原站没有返回漫画页面')
    if src['id'] == 'cctw-strips' and not page.xpath(
            '//div[@class="foot-license"]/a[@href="http://creativecommons.org/licenses/by-sa/3.0/tw/"]'):
        raise ValueError('封存页的授权标识已改变，请到原站核对')
    return page


def episodes(src, item):
    from . import comic_net_sources as net
    book = next((b for b in books(src) if b['url'] == item.get('url')), None)
    if not book:
        raise ValueError('请从本来源已公开的专辑中选择漫画')
    item.update(book)
    url = book['url']
    page = _page(src, url)
    if src['id'] == 'cctw-strips':
        links = {a.get('href'): a.text_content().strip() for a in page.xpath('//a[@href]')}
        if not all(links.get(path, '').startswith(title) for path, (title, _) in CC_STRIPS.items()):
            raise ValueError('未找到完整的创用 CC 连环漫画目录')
        return [net.entry(title, ARCHIVE + path, 'zh-strip', count=1)
                for path, (title, _) in CC_STRIPS.items()]

    selected = next(entries for key, (_, _, _, entries) in ALBUMS.items()
                    if url == FOOD + f'special/show-{key}.html')
    titles = {}
    for link in page.xpath('//a[@href and not(*)]'):
        href = link.get('href')
        title = link.text_content().strip()
        if href in ARTICLES and title:
            titles[href] = title
    chapters = []
    for key, pages in selected.items():
        href = FOOD + f'photo/show-{key}.html'
        if href not in titles:
            raise ValueError('专辑目录已变化，未取得全部已收录的漫画，请到原站核对')
        chapters.append(net.entry(titles[href], href, 'zh-strip', count=pages))
    return chapters


def _food_images(src, url):
    from .source_rules import image_url
    page = _page(src, url)
    notice = ''.join(page.xpath('//div[@class="mhbq"]/div[@class="bq"]/text()'))
    if (not page.findtext('.//title', '').startswith(('科普漫画', '趣味漫画'))
            or not page.xpath('//div[@class="xz"]/a[normalize-space()="免费下载"]')
            or '食品有意思原创作品' not in notice or '不做任何修改（包括水印）' not in notice
            or '欢迎大家下载、分享（商业行为除外）' not in notice):
        raise ValueError('当前漫画的免费标记或非商业使用声明已变化，请到原站核对')
    count = ARTICLES[url]
    rows = page.xpath('//ul[@id="photoinfo"]/li')
    if len(rows) != count:
        raise ValueError('漫画总页数与已核对的版次不符，请到原站核对')
    images = []
    for i, row in enumerate(rows, 1):
        marker = row.xpath('./i[@title="simg"]/span/text()')
        paths = row.xpath('./i[@title="bimg"]/text()')
        if marker != [f'{i}/{count}'] or len(paths) != 1 or not re.fullmatch(
                r'https?://(?:www\.foodu14\.com|file8\.foodmate\.net)/file/upload/\d{6}/\d{2}/\d+\.(?:png|jpg|jpeg)',
                paths[0]):
            raise ValueError('未找到顺序完整的漫画原图，请到原站核对')
        # 旧话仍以 HTTP 标注原图。只接受同一站点、同一路径的 HTTPS 版本，保留水印。
        images.append(image_url(src, url, paths[0].replace('http://', 'https://', 1)))
    if len(set(images)) != count:
        raise ValueError('原站返回了重复图页，请到原站核对')
    return images


def images(src, episode):
    from .source_rules import image_url
    url = episode['url']
    if src['id'] == 'foodu14' and url in ARTICLES:
        return _food_images(src, url)
    if src['id'] == 'cctw-strips' and url.startswith(ARCHIVE) and url[len(ARCHIVE):] in CC_STRIPS:
        title, filename = CC_STRIPS[url[len(ARCHIVE):]]
        page = _page(src, url)
        # 旧网页写的是原发布地址，封存馆保留同一文件路径和完整图版。
        path = 'sites/creativecommons.tw/files/' + filename
        if (not page.xpath('string(//h1[@id="page-title"])').strip().startswith(title)
                or page.xpath('//article//img/@src') != ['http://creativecommons.tw/' + path]):
            raise ValueError('封存页没有返回对应的漫画图版')
        return [image_url(src, url, ARCHIVE + path)]
    raise ValueError('这话不在本来源已核对的图版内')
