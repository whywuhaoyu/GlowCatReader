"""原站提供的目录、订阅、图页和文件。按作品保留署名和来源限制。"""
import json
import re
from urllib.parse import unquote, urljoin, urlsplit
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


def commons(src):
    url = src['url']+'w/api.php?action=query&generator=categorymembers&gcmtitle=Category:民國漫畫期刊集粹&gcmtype=file&gcmlimit=40&prop=imageinfo&iiprop=url|size|extmetadata&iiextmetadatafilter=LicenseShortName&format=json&iiurlwidth=960'
    data = json.loads(net.request(src,url))
    result = {}
    for row in data['query']['pages'].values():
        name = re.fullmatch(r'File:SSID-\d+ 民國漫畫期刊集粹 (\d+)\.pdf',row['title'])
        if not name:
            continue
        meta = row['imageinfo'][0]
        if meta['extmetadata'].get('LicenseShortName',{}).get('value')!='Public domain':
            continue
        n = int(name[1])
        count = int(meta['pagecount'])
        if not 0 < count <= 5000:
            continue
        template = image_url(src,src['url'],meta['thumburl'])
        if not re.search(r'/page1-\d+px-',template):
            continue
        result[n] = net.entry(f'第 {n} 卷',image_url(src,src['url'],meta['url']),'commons',
                              count=count,template=template,size=meta['size'])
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


def xkcd_images(src,url):
    root = document(net.request(src,url))
    pattern = r'^/strip/\d+\.' if src['kind']=='xkcd-tw' else r'^(https:)?//imgs\.xkcd\.com\.cn/comics/'
    links = [image_url(src,url,s) for s in root.xpath('//img/@src') if re.match(pattern,s)]
    if not links:
        raise ValueError('这一话没有可供直接阅读的图片')
    return links


def series(src):
    kind, url = src['kind'], src['url']
    if kind == 'commons':
        return commons(src)
    if kind == 'sss':
        return sss(src)
    if kind == 'browserling':
        rows = json.loads(net.request(src,url+'cartoons.json'))
        return [net.entry(str(r['id'])+' · '+r['title'],public_url(r['url'],url),'images',
                          count=1,images=[image_url(src,url,r['cartoon_png'])]) for r in reversed(rows)]
    if kind == 'ndl':
        info = json.loads(net.request(src,url))
        pages = [image_url(src,url,c['images'][0]['resource']['@id']) for c in info['sequences'][0]['canvases']]
        return [net.entry(info['label'],url,'images',images=pages,count=len(pages))]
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
        blob = net.verify_image(net.request(src,links[0],net.MAX_IMAGE))[0]
        with Image.open(BytesIO(blob)) as im:
            im.load()
            size = f'{im.width} × {im.height}'
        return dict(level='readable',stage=stage,sample=f'{len(chapters)} 话 · 首话 {len(links)} 页 · {size}',error='')
    except Exception as e:
        return dict(level='failed' if stage=='连接' else 'connected',stage=stage,error=failure(e))
