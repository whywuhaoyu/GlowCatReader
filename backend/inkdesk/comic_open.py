"""原站提供的目录、订阅、图页和文件。按作品保留署名和来源限制。"""
import json
import re
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit
from . import comic_net_sources as net
from .source_rules import document, public_url, image_url


def files(src):
    base = src['url']
    root = document(net.request(src,base))
    records = {}
    for href in root.xpath('//a[@href]/@href'):
        url = urljoin(base,href)
        path = unquote(urlsplit(url).path)
        if src['kind']=='wolf':
            if net.origin(url) != ('https','archive.org',443) or not path.startswith('/download/'):
                continue
            number = re.search(r'(?i)/[^/]*?head\s+(\d+)[^/]*\.cbz$', path)
            if not number:
                continue
            n, lang = int(number[1]), '英文'
            title = f'Wolf’s Head · 第 {n} 期'
        else:
            number = re.fullmatch(r'/free/dl/(?:(\d{3})bj|enbj(\d{3}))\.zip',path,re.I)
            if net.origin(url) != net.origin(base) or not number:
                continue
            n,lang = int(number[1] or number[2]), '日文' if number[1] else '英文'
            title = f'向黑杰克问好 · 第 {n} 卷 · {lang}'
        records[(lang=='英文',n)] = net.entry(title,public_url(url),'file',author=src['author'],language=lang,
                                              ext=net.suffix(url))
    if not records:
        raise ValueError('未在原站找到受支持的公开文件')
    return [records[k] for k in sorted(records)]


# 目录标识沿用原有合订本地址。单刊采用原站分类地址与图书馆卷册标识，避免将各期计作独立来源。
COMMONS_TITLES = {
    '中國漫畫': ('中国漫画', '《中國漫畫》各期作者', {
        'CADAL03013224 中國漫畫.djvu': 3, 'CADAL03013225 中國漫畫.djvu': 4, 'CADAL03013226 中國漫畫.djvu': 5,
    }),
    'Modern Sketch': ('时代漫画', '《時代漫畫》各期作者', {
        ('Modernsketch30issue.pdf' if n == 30 else f'Modern-Sketch {n:02d}.pdf'): n for n in range(1, 40)
    }),
    '抗戰漫畫': ('抗战漫画', '《抗戰漫畫》各期作者', {
        f'WZLib-DB-{code} 抗戰漫畫 {label}.pdf': number for code, label, number in (
            (126306, '創刊號', 1), (126292, '2', 2), (126294, '3', 3), (126296, '4', 4), (126298, '5', 5),
            (126300, '6', 6), (126302, '8', 8), (126304, '9', 9), (126290, '10', 10))
    }),
    '漫畫選集': ('漫画选集', '朱丹', {'CADAL03010987 漫畫選集.djvu': 1}),
    # 国家图书馆馆藏。每部只取一个版次，保留原刊期号和合刊，图页照原版顺序展示。
    '漫畫阿Q正傳': ('漫画阿Q正传', '鲁迅原著 · 丰子恺绘', {'NLC416-09jh002319-23314 漫畫阿Q正傳.pdf': 1}),
    '學生漫畫': ('学生漫画', '丰子恺', {'NLC416-09jh002495-23647 學生漫畫.pdf': 1}),
    '兒童漫畫': ('儿童漫画', '丰子恺', {'NLC416-09jh003408-41055 兒童漫畫.pdf': 1}),
    '兒童生活漫畫': ('儿童生活漫画', '丰子恺', {'NLC416-09jh002363-23030 兒童生活漫畫.pdf': 1}),
    '人生漫畫': ('人生漫画', '丰子恺', {'NLC416-09jh002365-23134 人生漫畫.pdf': 1}),
    '子愷漫畫': ('子恺漫画', '丰子恺', {'NLC416-13jh000329-58897 子愷漫畫.pdf': 1}),
    '子愷畫集': ('子恺画集', '丰子恺', {'NLC416-16jh002061-80351 子愷畫集.pdf': 1}),
    '子愷近作漫畫集': ('子恺近作漫画集', '丰子恺', {'NLC416-14jh005330-72209 子愷近作漫畫集.pdf': 1}),
    '子愷漫畫選': ('子恺漫画选（彩色版）', '丰子恺', {'NLC511-027032013016281-15237 子愷漫畫選.pdf': 1}),
    '漫文漫畫': ('漫文漫画', '丰子恺', {'NLC511-027032013012227-19137 漫文漫畫.pdf': 1}),
    '刧餘漫畫': ('劫余漫画', '丰子恺', {'NLC511-027032013011735-19320 刧餘漫畫.pdf': 1}),
    '護生畫集': ('护生画集', '丰子恺绘 · 弘一题字', {'NLC416-08jh010364-9342 護生畫集.pdf': 1}),
    '續護生畫集': ('续护生画集', '丰子恺绘 · 弘一题词', {'NLC511-027032013014725-16633 續護生畫集.pdf': 1}),
    '文農諷刺畫集': ('文农讽刺画集', '黄文农', {'NLC416-16jh002004-90050 文農諷刺畫集.pdf': 1}),
    '新新漫畫集': ('新新漫画集', '谢趣生', {'NLC416-08jh005761-7055 新新漫畫集.pdf': 1}),
    '新時代漫畫': ('新时代漫画', '上海春社出版', {'NLC404-01JF2815-1785 新時代漫畫 1935年第一期.pdf': 1}),
    '時事漫畫類編': ('时事漫画类编', '西安西北文化服务社', {'NLC404-01JF1847-22083 時事漫畫類編 1941年第一期.pdf': 1}),
    '現象漫畫': ('现象漫画', '现象图书刊行社', {
        'NLC404-01JF1969-2773 現象漫畫 1935年第一期.pdf': 1,
        'NLC404-01JF1969-2774 現象漫畫 1935年第二期.pdf': 2,
    }),
    '建國漫畫旬刊': ('建国漫画旬刊', '《建國漫畫旬刊》各期作者', {
        'NLC404-01JF0055-3139 建國漫畫旬刊 1947年第一期.pdf': 1,
        'NLC404-01JF0055-68240 建國漫畫旬刊 1947年第二期.pdf': 2,
        'NLC404-01JF0055-3160 建國漫畫旬刊 1947年第三期.pdf': 3,
        'NLC404-01JF0055-3161 建國漫畫旬刊 1947年第四期.pdf': 4,
        'NLC404-01JF0055-3162 建國漫畫旬刊 1947年第一卷第五期.pdf': 5,
        'NLC404-01JF0055-3163 建國漫畫旬刊 1947年第一卷第六期.pdf': 6,
        'NLC404-01JF0055-3164 建國漫畫旬刊 1947年第一卷第七期.pdf': 7,
    }),
    '抗敵漫畫': ('抗敌漫画', '福建省抗敌后援会', {
        'NLC404-01JF3186-22915 抗敵漫畫 1937年第一期.pdf': '1',
        'NLC404-01JF3186-4204 抗敵漫畫 1938年第二期.pdf': '2',
        'NLC404-01JF3186-4205 抗敵漫畫 1938年第二十九期.pdf': '29',
        'NLC404-01JF3186-22919 抗敵漫畫 1939年第三十、三十一期.pdf': '30、31',
        'NLC404-01JF3186-4206 抗敵漫畫 1939年第三十二期.pdf': '32',
        'NLC404-01JF3186-4207 抗敵漫畫 1939年第三十三期.pdf': '33',
        'NLC404-01JF3186-4208 抗敵漫畫 1939年第三十四期.pdf': '34',
        'NLC404-01JF3186-4209 抗敵漫畫 1939年第三十五期.pdf': '35',
        'NLC404-01JF3186-4210 抗敵漫畫 1939年第三十六期.pdf': '36',
    }),
}


def commons_books(src):
    result = [net.entry(src['title'], src['url'], author=src['author'], aliases='民國漫畫期刊集粹')]
    for label, (title, author, _) in COMMONS_TITLES.items():
        url = src['url'] + 'wiki/Category:' + quote(label.replace(' ', '_'))
        result.append(net.entry(title, url, author=author, aliases=label + (' 時代漫畫' if label == 'Modern Sketch' else ''),
                                description='维基共享资源 · 按文件再次核对公有领域标记，馆藏有缺期。'))
    return result


def _commons_scan(src, row, label):
    meta = (row.get('imageinfo') or [{}])[0]
    status = meta.get('extmetadata', {}).get('LicenseShortName', {}).get('value')
    count = meta.get('pagecount')
    if status != 'Public domain' or type(count) is not int or not 0 < count <= 5000:
        return None
    template = image_url(src, src['url'], meta.get('thumburl'))
    if not re.search(r'/page1-\d+px-', template):
        return None
    return net.entry(label, image_url(src, src['url'], meta.get('url')), 'commons',
                     count=count, template=template, size=meta.get('size', 0))


def commons_episodes(src, item):
    selected = next((book for book in commons_books(src) if book['url'] == item.get('url')), None)
    if not selected:
        raise ValueError('当前目录没有收录此漫画期刊')
    item.update(selected)
    if item['url'] == src['url']:
        return commons(src)
    names = next(names for title, _, names in COMMONS_TITLES.values() if title == selected['title'])
    titles = '|'.join('File:' + name for name in names)
    params = dict(action='query', titles=titles, prop='imageinfo', iiprop='url|size|extmetadata',
                  iiextmetadatafilter='LicenseShortName', format='json', iiurlwidth=960)
    data = json.loads(net.request(src, src['url'] + 'w/api.php?' + urlencode(params)))
    result = {}
    for row in data.get('query', {}).get('pages', {}).values():
        name = row.get('title', '').removeprefix('File:')
        if name not in names:
            continue
        n = names[name]
        entry = _commons_scan(src, row, f'第 {n} 期' if len(names) > 1 else selected['title'])
        if entry:
            result[n] = entry
    if not result:
        raise ValueError('原站未返回可核实公有领域标记的漫画图页')
    return [result[n] for n in sorted(result)]


def commons(src):
    url = src['url']+'w/api.php?action=query&generator=categorymembers&gcmtitle=Category:民國漫畫期刊集粹&gcmtype=file&gcmlimit=40&prop=imageinfo&iiprop=url|size|extmetadata&iiextmetadatafilter=LicenseShortName&format=json&iiurlwidth=960'
    data = json.loads(net.request(src,url))
    result = {}
    for row in data['query']['pages'].values():
        name = re.fullmatch(r'File:SSID-\d+ 民國漫畫期刊集粹 (\d+)\.pdf',row['title'])
        if not name:
            continue
        n = int(name[1])
        entry = _commons_scan(src, row, f'第 {n} 卷')
        if entry:
            result[n] = entry
    return [result[n] for n in sorted(result)]


def commons_images(episode):
    return [re.sub(r'/page1-\d+px-', f'/page{n}-960px-',episode['template'])
            for n in range(1,episode['count']+1)]


def sss(src):
    doc = json.loads(net.request(src,src['url']))
    if doc.get('@type') != 'ComicSeries' or '3s-docs.org/creator-friendly-copyright-notice' not in doc.get('copyrightNotice',''):
        raise ValueError('当前订阅未声明支持 SSS 公共展示条款，请前往发布站点核对')
    result = []
    for issue in doc.get('issues',[]):
        if issue.get('isRestricted') or issue.get('isExplicit') or issue.get('isPaid'):
            continue
        pages = []
        for story in issue.get('stories',[]):
            image = story.get('storyImage') or {}
            if not image.get('base_url') or not image.get('story') or image.get('requiresPayment'):
                pages = []
                break
            pages.append(image_url(src,image['base_url'].rstrip('/')+'/', image['story']))
        if pages:
            result.append(net.entry(issue['name'],src['url']+'#'+issue['identifier'],'images',images=pages,count=len(pages)))
    return result


def _xkcd_rows(src, doc):
    """原站同一图有导航、随机和目录链接。只采纳带匹配编号的目录标题。"""
    items = {}
    for anchor in doc.xpath('//a[@href]'):
        slug = anchor.get('href')
        found = re.fullmatch(r'/comic\?lg=cn&id=([1-9]\d{0,6})', slug)
        title = anchor.text_content().strip()
        if found and title.startswith('[' + found[1] + ']'):
            link = public_url(slug, src['url'])
            items[link] = net.entry(title, link, 'xkcd', count=1)
    if not items:
        raise ValueError('未找到中文站当前页的漫画编号')
    return list(items.values())


def xkcd_entries(src):
    """保留旧的最近更新合订条目。单篇用漫画编号做标识，翻页变动不影响原书架。"""
    page = src.get('_page', 1)
    if type(page) is not int or not 1 <= page <= 1000:
        raise ValueError('漫画目录页码应在 1 到 1000 之间')
    base = src['url']
    doc = document(net.request(src, base))
    result = []
    last = max((int(m[1]) for link in doc.xpath('//a/@href')
                if (m := re.fullmatch(r'\?lg=cn&page=([1-9]\d{0,3})', link))), default=1)
    if '_page' in src:
        # 检索只筛当前页。这里记录原目录是否还有下一页，避免首屏零命中就截断。
        src['_has_next'] = page < last
    if page > last:
        return []
    if page > 1:
        doc = document(net.request(src, base + f'?lg=cn&page={page}'))
    rows = _xkcd_rows(src, doc)
    if page == 1:
        result.append(net.entry(src['name'] + ' · 最近更新合集', base, author=src['author'],
                                latest=rows[0]['title'], count=len(rows)))
    for row in rows:
        result.append(net.entry('XKCD 单篇 · ' + row['title'], row['url'], author=src['author'], count=1))
    return result


def xkcd_episodes(src, item):
    url = item['url']
    if url == src['url']:
        return list(reversed(_xkcd_rows(src, document(net.request(src, url)))))
    match = re.fullmatch(re.escape(src['url']) + r'comic\?lg=cn&id=([1-9]\d{0,6})', url)
    if not match:
        raise ValueError('XKCD 单篇地址无效')
    doc = document(net.request(src, url))
    # 已撤下的编号可能跳回站点首页。核对原作链接，避免把其他作品误存为此篇。
    original = 'https://xkcd.com/' + match[1]
    if not any(link.rstrip('/') == original for link in doc.xpath('//a/@href')):
        raise ValueError('此编号没有可核实的中文译图，请前往原站查看')
    images = doc.xpath('//img[starts-with(@src, "/resources/compiled_cn/")]')
    if not images:
        raise ValueError('此编号没有可用的中文译图')
    title = '[' + match[1] + '] ' + (images[0].get('alt') or '中文译图').strip()
    item.update(title='XKCD 单篇 · ' + title, author=src['author'])
    links = list(dict.fromkeys(image_url(src, url, i.get('src')) for i in images))
    return [net.entry(title, url, 'images', count=len(links), images=links)]


def xkcd_images(src,url):
    root = document(net.request(src,url))
    pattern = r'^/strip/\d+\.' if src['kind']=='xkcd-tw' else r'^(https:)?//imgs\.xkcd\.com\.cn/comics/'
    links = [image_url(src,url,s) for s in root.xpath('//img/@src') if re.match(pattern,s)]
    if not links:
        raise ValueError('这一话没有可供直接阅读的图片')
    return links


def series(src):
    kind, url = src['kind'], src['url']
    if kind == 'sss':
        return sss(src)
    if kind == 'browserling':
        rows = json.loads(net.request(src,url+'cartoons.json'))
        return [net.entry(str(r['id'])+' · '+r['title'],public_url(r['url'],url),'images',
                          count=1,images=[image_url(src,url,r['cartoon_png'])]) for r in reversed(rows)]
    if kind in ('xkcd-tw','xkcd-cn'):
        root = document(net.request(src,url+('archive' if kind=='xkcd-cn' else '')))
        found = {}
        for a in root.xpath('//a[@href]'):
            match = re.fullmatch(r'/(\d+)/?',a.get('href'))
            if not match or not a.text_content().strip():
                continue
            n = int(match[1])
            title = re.sub(r'^\d+\s*','',a.text_content().strip()) or '漫画'
            found[n] = net.entry(f'{n} · {title}',url+str(n)+('/' if kind=='xkcd-cn' else ''),kind,count=1)
        return [found[n] for n in sorted(found)]
    raise ValueError('未找到该漫画目录')


def test(src, query=''):
    """只在解码实图后报告可阅读。文件源先报告连接与格式，不为检测而下载整卷。"""
    from io import BytesIO
    from PIL import Image
    from .comic_network import failure
    stage = '连接'
    try:
        if src['kind'] in ('site','legado'):
            net.request(src,src['url'])
        stage = '搜索' if src['kind'] in ('site','legado') else '连接'
        rows = net.discover(src,query)
        if not rows:
            stage = '搜索'
            raise ValueError('没有结果，请换用这个来源收录的关键词')
        item = rows[0]
        if item['mode']=='folder':
            return dict(level='connected',stage='目录',sample='已连接目录，请打开子目录选择漫画',error='')
        if item['mode']=='file':
            stage = '整卷文件'
            if src['kind'] == 'open-volumes':
                from .comic_volumes import inspect
                inspect(src, item)
            else:
                info = net.request(src,item['url'],4*1024**3,method='HEAD')
                if info['mime'].startswith('text/'):
                    raise ValueError('文件链接返回网页，请前往原站获取')
            return dict(level='connected',stage='整卷文件',sample=f'{len(rows)} 个条目 · 下载校验后可读',error='')
        stage = '详情'
        if src['kind']=='legado':
            from . import source_rules
            item,toc,root = source_rules.book_info(src,item)
            stage = '目录'
            chapters = source_rules.chapters(src,toc,root)
        else:
            if src['kind']=='site':
                item = net.details(src,item)
            stage = '目录'
            chapters = net.episodes(src,item)
        if not chapters:
            raise ValueError('没有找到章节')
        stage = '图片列表'
        links = net.image_urls(src,chapters[0])
        if not links:
            raise ValueError('首话没有找到可用图片')
        stage = '图片解码'
        blob = net.verify_image(net.request(src,links[0],net.MAX_IMAGE), page_url=links[0])[0]
        with Image.open(BytesIO(blob)) as im:
            im.load()
            size = f'{im.width} × {im.height}'
        return dict(level='readable',stage=stage,sample=f'{len(chapters)} 话 · 首话 {len(links)} 页 · {size}',error='')
    except Exception as e:
        return dict(level='failed' if stage=='连接' else 'connected',stage=stage,error=failure(e))
