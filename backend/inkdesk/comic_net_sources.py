"""漫画源协议、中文站点和只读提取规则。所有外部请求都在本地服务中完成。"""
import ctypes
from hashlib import sha256
from io import BytesIO
import ipaddress
import json
from pathlib import Path
import re
import socket
import time
from urllib.parse import quote, unquote, urljoin, urlsplit

import httpx
from lxml import etree, html
from PIL import Image

from . import comic_catalogs

PEPPER = 'https://www.peppercarrot.com/'
BUILTINS = [
    dict(id='pepper', name='小辣椒与萝卜头', kind='pepper', url=PEPPER,
         author='David Revoy', note='简体中文 · CC BY 4.0 · www.peppercarrot.com'),
    dict(id='commons', name='维基共享资源', kind='commons', url='https://commons.wikimedia.org/',
         title='民国漫画期刊集粹', region='国漫', language='繁体中文', domains='upload.wikimedia.org,thumb.wikimedia.org',
         author='民国漫画期刊集粹', note='中文历史期刊 · 仅收录文件页标为公有领域的卷册', allow_download=True),
    dict(id='xkcd-cn', name='XKCD 简中译站', kind='xkcd-cn', url='https://xkcd.com.cn/', domains='imgs.xkcd.com.cn',
         author='Randall Munroe', note='xkcd.com.cn · 原作 xkcd.com · CC BY-NC 2.5', allow_download=True),
    dict(id='xkcd-tw', name='XKCD 繁中译站', kind='xkcd-tw', url='https://xkcd.tw/', language='繁体中文',
         author='Randall Munroe · CQD 译', note='xkcd.tw · 原作 xkcd.com · 仅在线阅读', allow_download=False),
    dict(id='xkcd', name='XKCD 中文站', kind='xkcd', url='https://xkcd.in/',
         author='Randall Munroe', note='CC BY-NC 2.5 · xkcd.in · 证书失效时请选简中或繁中译站'),
    dict(id='ndl', name='日本国会图书馆', kind='ndl', url='https://dl.ndl.go.jp/api/iiif/851653/manifest.json',
         title='北斎漫画 · 第八编', author='葛饰北斋', region='日漫', language='日文',
         note='国立国会図書館 · IIIF 公开图页 · 仅在线阅读', allow_download=False),
    dict(id='sss', name='SSS 公开订阅', kind='sss', url='https://taddy.org/feeds/sss/comicseries/ffccf57d-0959-4eef-90dc-a8fe1c402deb',
         title='Infinite Colours', author='Infinite Colours · SSS', language='英文', domains='ay1.taddy.org,ax1.taddy.org',
         note='由 Taddy 分发 · 版权归原作者 · 原图在线阅读，不提供下载',allow_download=False),
    dict(id='browserling', name='Browserling 漫画', kind='browserling', url='https://comic.browserling.com/',
         author='Browserling', language='英文', note='程序员与技术幽默 · comic.browserling.com · 在线阅读',allow_download=False),
    dict(id='densho', name='電書バト', kind='densho', url='https://densho810.com/free/',
         author='佐藤秀峰', language='日文', region='日漫', note='《向黑杰克问好》 · 日文与英文 · ZIP 内含 PDF',allow_download=True),
    dict(id='wolf', name='Von Allan', kind='wolf', url='https://wolfs-head.vonallan.com/p/free-wolfs-head-digital-comics.html',
         author='Von Allan', language='英文', note='Wolf’s Head · 作者公开的 CBZ 整卷漫画', domains='archive.org',allow_download=True),
    *comic_catalogs.CATALOGS,
]
for _source in BUILTINS:
    _source.setdefault('region', '欧美漫画')
    _source.setdefault('language', '简体中文')
    _source.setdefault('allow_download', True)
BUILTIN_MAP = {s['id']: s for s in BUILTINS}
SERIES = {'pepper', 'commons', 'xkcd-cn', 'xkcd-tw', 'xkcd', 'ndl', 'sss', 'browserling'}
ARCHIVES = {'.zip', '.cbz', '.rar', '.cbr', '.7z', '.cb7', '.pdf'}
IMAGES = {'.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp'}
KNOWN_MIME = {'application/zip': '.zip', 'application/pdf': '.pdf', 'application/vnd.comicbook+zip': '.cbz',
              'application/x-cbz': '.cbz', 'application/x-rar-compressed': '.rar', 'application/x-7z-compressed': '.7z'}
MAX_META = 8 * 1024 * 1024
MAX_IMAGE = 64 * 1024 * 1024


def digest(s):
    return sha256(s.encode('utf-8')).hexdigest()


def credential_path(root, source):
    key = digest(source.get('id', '') + '\n' + source['url'])
    return root / 'runtime' / ('comic-' + key + '.bin')


def credential(root, source, new=None):
    """只向同一来源同一地址提供本机用户凭据。凭据不在数据库或备份内。"""
    path = credential_path(root,source)
    if new is None and not path.is_file():
        return {}
    if not hasattr(ctypes, 'windll'):
        raise ValueError('凭据功能需要 Windows 用户安全存储')

    class Blob(ctypes.Structure):
        _fields_ = [('size', ctypes.c_ulong), ('data', ctypes.c_void_p)]
    raw = json.dumps(new).encode() if new is not None else path.read_bytes()
    buf = ctypes.create_string_buffer(raw)
    src, out = Blob(len(raw), ctypes.addressof(buf)), Blob()
    proc = ctypes.windll.crypt32.CryptProtectData if new is not None else ctypes.windll.crypt32.CryptUnprotectData
    if not proc(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(out)):
        raise ValueError('本机凭据不可用，请重新输入')
    try:
        result = ctypes.string_at(out.data, out.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(out.data))
    if new is None:
        return json.loads(result)
    tmp = path.with_suffix('.pending')
    tmp.write_bytes(result)
    tmp.replace(path)
    return new


def origin(url):
    try:
        addr = urlsplit(url)
        if (addr.scheme not in ('http', 'https') or not addr.hostname or addr.username is not None
                or '\\' in url or any(ord(c) < 32 for c in url) or '%' in addr.hostname):
            raise ValueError
        if addr.port == 0:
            raise ValueError
        return addr.scheme, addr.hostname, addr.port or (443 if addr.scheme == 'https' else 80)
    except (TypeError, ValueError, AttributeError):
        raise ValueError('请输入有效的 HTTP 或 HTTPS 地址，不要在地址中填写账号密码') from None


def validate_source(data):
    kind = data.get('kind')
    if kind not in ('site', 'opds', 'webdav', 'direct'):
        raise ValueError('仅支持自定义站点、OPDS、WebDAV 和文件直链')
    url = str(data.get('url', '')).strip()
    base = origin(url)
    if len(url) > 4096 or not str(data.get('name', '')).strip():
        raise ValueError('请填写来源名称和有效的站点地址')
    from .source_rules import check_address, reject_dynamic
    check_address(url,placeholder=True)
    lan = bool(data.get('lan')) and kind in ('opds', 'webdav')
    if base[0] == 'http' and not lan:
        raise ValueError('公网来源必须使用 HTTPS，局域网仅支持手动添加的个人服务器')
    domains = [s.strip().lower() for s in str(data.get('domains', '')).split(',') if s.strip()]
    if len(domains) > 12 or any(not re.fullmatch(r'[a-z0-9.-]+', d) for d in domains):
        raise ValueError('图片域名请填写主机名，多个用英文逗号分隔')
    rules = data.get('rules', {}) if kind == 'site' else {}
    if not isinstance(rules, dict) or len(json.dumps(rules)) > 24000:
        raise ValueError('站点规则需要 JSON 对象，且不能超过 24 KB')
    if kind == 'site':
        reject_dynamic(rules)
        fields = {'format','search','results','resultsTitle','resultsUrl','title','author','description',
                  'chapters','chaptersTitle','chaptersUrl','images','imagesUrl','reverse'}
        rules = {k:v for k,v in rules.items() if k in fields}
        for field in ('search', 'results', 'chapters', 'images'):
            if field not in rules or not isinstance(rules[field], str):
                raise ValueError(f'书源规则缺少 {field}')
        if any(not isinstance(v, (str, bool)) for v in rules.values()):
            raise ValueError('规则仅接受文本提取路径和开关')
        check_address(urljoin(url,rules['search'].replace('{query}','sample')),placeholder=True)
    return dict(kind=kind, name=str(data['name']).strip()[:90], url=url, domains=','.join(domains),
                lan=lan, rules=rules, enabled=bool(data.get('enabled', True)))


def resolve_host(host, port, lan):
    try:
        answers = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        raise ValueError('无法解析来源地址，请检查网络和域名') from None
    for item in sorted(answers, key=lambda a: a[0] != socket.AF_INET):
        ip = ipaddress.ip_address(item[4][0])
        if ip.is_multicast or ip.is_unspecified or ip.is_link_local or ip.is_loopback or ip.is_reserved:
            continue
        local = any(ip in ipaddress.ip_network(s) for s in ('192.168.0.0/16', '10.0.0.0/8', '172.16.0.0/12', 'fc00::/7'))
        if local if lan else ip.is_global:
            return str(ip)
    raise ValueError('地址不符合来源的局域网或公网访问范围')


def request(source, url, limit=MAX_META, *, method='GET', output=None, progress=None):
    """逐跳校验并固定解析地址。重定向到图片域名时不附带主站凭据。"""
    base = origin(source['url'])
    secrets = source.get('_secret', {})
    url = urljoin(source['url'], url)
    token = quote(secrets.get('token', ''), safe='')
    try:
        with httpx.Client(timeout=httpx.Timeout(18, connect=8), trust_env=False) as client:
            for _ in range(5):
                if source.get('_guard'):
                    source['_guard']()
                scheme, host, port = target = origin(url)
                same = target == base
                archive_host = source.get('kind') == 'wolf' and host.endswith('.archive.org')
                if not same and (scheme != 'https' or port != 443 or (not archive_host and host not in source.get('domains', '').split(','))):
                    raise ValueError('该链接不在来源允许的域名内，请检查图片域名设置')
                if not same and token and (token in url or secrets['token'] in unquote(url)):
                    raise ValueError('跨站跳转不能携带来源密钥')
                if '{token}' in url:
                    if not same or not token:
                        raise ValueError('请在来源设置中填写此服务器的密钥')
                    url = url.replace('{token}', token)
                ip = resolve_host(host, port, same and source.get('lan', False))
                headers = {'Host': urlsplit(url).netloc, 'User-Agent': 'GlowCatReader/0.2.3 (https://github.com/whywuhaoyu/GlowCatReader)', 'Accept-Encoding': 'identity'}
                if method == 'PROPFIND':
                    headers['Depth'] = '1'
                auth = None
                if same and secrets.get('user'):
                    auth = httpx.BasicAuth(secrets['user'], secrets.get('password', ''))
                elif same and token and '{token}' not in source['url']:
                    headers['Authorization'] = 'Bearer ' + secrets['token']
                pinned = httpx.URL(url).copy_with(host=ip)
                # 请求使用固定解析地址，同一 IP 可能对应多个域名。域名间不共享 HTTP 会话。
                if not same:
                    client.cookies.clear()
                with client.stream(method, pinned, headers=headers, auth=auth,
                                   extensions={'sni_hostname': host}) as response:
                    if response.is_redirect and response.headers.get('location'):
                        url = urljoin(url, response.headers['location'])
                        continue
                    if not 200 <= response.status_code < 300:
                        raise ValueError(f'来源响应 HTTP {response.status_code}，请检查访问权限或来源地址')
                    length = response.headers.get('content-length','0')
                    if not length.isdigit() or len(length)>16:
                        raise ValueError('来源返回的文件大小无效')
                    total = int(length)
                    if total > limit:
                        raise ValueError('远程内容超过允许大小，请通过本地导入')
                    if method == 'HEAD':
                        return dict(size=total,mime=response.headers.get('content-type','').split(';')[0])
                    sink = output or BytesIO()
                    received, start = 0, time.monotonic()
                    for block in response.iter_bytes(65536):
                        received += len(block)
                        if received > limit or time.monotonic() - start > (3600 if output else 90):
                            raise ValueError('文件过大或传输超时')
                        sink.write(block)
                        if progress:
                            progress(received, total)
                    return sink.getvalue() if not output else response.headers.get('content-type', '').split(';')[0]
    except httpx.TimeoutException:
        raise ValueError('连接或读取来源超时，请稍后重试') from None
    except (httpx.HTTPError, OSError, UnicodeError) as e:
        if 'CERTIFICATE_VERIFY_FAILED' in str(e):
            raise ValueError('站点证书验证失败，请检查证书有效期或在官网核对') from None
        raise ValueError('连接来源失败，请检查地址、网络、证书或磁盘空间') from None
    raise ValueError('来源重定向次数过多')


def verify_image(data):
    try:
        with Image.open(BytesIO(data)) as image:
            if image.width * image.height > 100_000_000 or image.format not in ('JPEG', 'PNG', 'GIF', 'WEBP', 'BMP'):
                raise ValueError('图片过大或格式不受支持')
            mime = Image.MIME[image.format]
            image.verify()
        return data, mime
    except (Image.DecompressionBombError, OSError, KeyError, SyntaxError):
        raise ValueError('漫画源未返回可读取的图片') from None


def suffix(url):
    return Path(unquote(urlsplit(url).path)).suffix.lower()


def entry(title, url, mode='series', **extra):
    return dict(title=title.strip()[:256] or '未命名', url=url, mode=mode, **extra)


def xml_root(raw):
    if b'<!DOCTYPE' in raw.upper():
        raise ValueError('不支持包含外部声明的目录')
    return etree.fromstring(raw, parser=etree.XMLParser(resolve_entities=False, no_network=True))


def catalog(source, url):
    webdav = source['kind'] == 'webdav'
    root = xml_root(request(source, url, method='PROPFIND' if webdav else 'GET'))
    result = []
    if webdav:
        for item in root.findall('{*}response'):
            file = urljoin(url, item.findtext('{*}href') or '')
            if urlsplit(file).path.rstrip('/') == urlsplit(url).path.rstrip('/'):
                continue
            folder = item.find('.//{*}collection') is not None
            title = unquote(urlsplit(file).path.rstrip('/').split('/')[-1])
            if folder or suffix(file) in ARCHIVES | IMAGES:
                result.append(entry(title, file, 'folder' if folder else 'file'))
        images = [i for i in result if suffix(i['url']) in IMAGES]
        if images:
            result = [i for i in result if i not in images]
            result.insert(0, entry('本目录图片合集', url, 'webimages'))
        return result
    for item in root.findall('{*}entry'):
        title = item.findtext('{*}title') or '未命名'
        options = []
        for link in item.findall('{*}link'):
            rel, mime = link.get('rel', ''), link.get('type', '').split(';')[0]
            href = urljoin(url, link.get('href', ''))
            count = next((v for k, v in link.attrib.items() if k.endswith('}count')), '0')
            if 'stream' in rel and '{pageNumber}' in href and count.isdigit() and 0 < int(count) <= 30000:
                options.append((0, entry(title, href, 'stream', count=int(count))))
            elif 'acquisition' in rel and (mime in KNOWN_MIME or suffix(href) in ARCHIVES):
                options.append((1, entry(title, href, 'file', ext=KNOWN_MIME.get(mime, ''))))
            elif mime == 'application/atom+xml' and rel in ('', 'subsection', 'http://opds-spec.org/subsection'):
                options.append((2, entry(title, href, 'folder')))
        if options:
            result.append(min(options, key=lambda i:i[0])[1])
    for link in root.findall('{*}link'):
        if link.get('rel') == 'next':
            result.append(entry('下一页', urljoin(url, link.get('href', '')), 'folder'))
    return result


def lookup(node, path, default=''):
    if not path or path == '.':
        return node
    if isinstance(node, etree._Element):
        if path == 'text':
            return node.text_content().strip()
        if path.startswith('@'):
            return node.get(path[1:], default)
        prefix, _, tail = path.partition('/@')
        found = node.find(prefix)
        if found is None:
            return default
        return found.get(tail, default) if tail else found.text_content().strip()
    for part in path.split('.'):
        if not isinstance(node, dict):
            return default
        node = node.get(part, default)
    return node


def extract(source, url, key):
    rules = source['rules']
    raw = request(source, url)
    try:
        path = rules[key]
        if rules.get('format') == 'json':
            items = lookup(json.loads(raw), path)
        else:
            if not path or len(path) > 256:
                raise ValueError
            items = html.fromstring(raw.decode('utf-8', errors='replace')).findall(path)
        if not isinstance(items, list) or not items or len(items) > 20000:
            raise ValueError
        links = []
        for item in items:
            default = '@src' if key == 'images' else '@href'
            target = lookup(item, rules.get(key + 'Url', default))
            if not isinstance(target, str) or not target:
                continue
            link = urljoin(url, target)
            if key == 'images':
                links.append(link)
            else:
                name = lookup(item, rules.get(key + 'Title', 'text')) or '未命名'
                links.append(entry(str(name), link))
    except (ValueError, TypeError, AttributeError, SyntaxError, etree.LxmlError):
        raise ValueError(f'提取 {key} 失败，请检查规则与页面结构') from None
    if not links:
        raise ValueError('没有找到有效链接，请核对网址字段')
    return links


def discover(source, query='', folder=''):
    kind, base = source['kind'], source['url']
    if kind == 'site':
        url = urljoin(base, source['rules']['search'].replace('{query}', quote(query, safe='')))
        return extract(source, url, 'results')
    if kind == 'direct':
        return [entry(source['name'], base, 'file')]
    if kind == 'weicomic':
        from . import weicomic
        return weicomic.search(source, query)
    if kind == 'bh3':
        rows = comic_catalogs.bh3_entries(source)
    elif kind == 'legado':
        from . import source_rules
        if source.get('id') not in BUILTIN_MAP:
            return source_rules.search(source, query)
        if source.get('id') == 'comicutopia':
            rows = comic_catalogs.utopia_entries(source)
        elif source.get('title'):
            rows = [entry(source['title'], base, author=source['author'])]
        else:
            rows = source_rules.search(source)
            for row in rows:
                row.setdefault('author', source.get('author', ''))
    elif kind in SERIES:
        rows = [entry(source.get('title',source['name']), base, author=source['author'])]
    elif kind in ('wolf','densho'):
        from .comic_open import files
        rows = files(source)
    else:
        rows = catalog(source, folder or base)
    return [i for i in rows if query.casefold() in (i['title'] + i.get('author', '') + source['name']).casefold() or i['mode'] == 'folder']


def episodes(source, item):
    url = item['url']
    if source['kind'] == 'weicomic':
        from . import weicomic
        return weicomic.episodes(source, item)
    if source['kind'] == 'bh3':
        return comic_catalogs.bh3_entries(source, item)
    if source['kind'] == 'legado':
        from . import source_rules
        info,toc,node = source_rules.book_info(source,item)
        if source.get('id') == 'comicutopia' and info.get('author'):
            info['author'] = info['author'].lstrip('：: ')
        item.update({k:v for k,v in info.items() if k in ('author','description','title')})
        return source_rules.chapters(source,toc,node)
    if source['kind'] in SERIES - {'pepper','xkcd'}:
        from .comic_open import series
        return series(source)
    if source['kind'] == 'pepper':
        info = json.loads(request(source, PEPPER + '0_sources/episodes.json'))
        doc = html.fromstring(request(source, PEPPER + 'cn/webcomics/peppercarrot.html').decode('utf-8'))
        covers = doc.xpath('//figure//img/@src')
        if covers:
            source['_cover'] = covers[0]
        titles = {Path(a.get('href')).stem: a.text_content().strip() for a in doc.xpath('//a[@href]')
                  if '/webcomic/ep' in a.get('href') and a.text_content().strip()}
        result = []
        for row in info:
            name = row['name']
            if 'cn' not in row['translated_languages'] or not re.fullmatch(r'ep\d+_[\w-]+', name):
                continue
            result.append(entry(titles.get(name, name), PEPPER + 'cn/webcomic/' + name + '.html',
                                'pepper', count=int(row['total_pages']) + 1))
        return result
    if source['kind'] == 'xkcd':
        doc = html.fromstring(request(source, url).decode('utf-8'))
        covers = doc.xpath('//img[starts-with(@src,"/resources/compiled_cn/")]/@src')
        if covers:
            source['_cover'] = urljoin(url, covers[0])
        rows = {a.get('href'):entry(a.text_content(), urljoin(url, a.get('href')), 'xkcd', count=1)
                for a in doc.xpath('//a[starts-with(@href,"/comic?lg=cn&id=")]') if re.match(r'^\[\d+\]',a.text_content().strip())}
        return list(reversed(rows.values()))
    if source['kind'] == 'site':
        rows = extract(source, url, 'chapters')
        return rows[::-1] if source['rules'].get('reverse') else rows
    if item['mode'] == 'webimages':
        doc = xml_root(request(source, url, method='PROPFIND'))
        links = [urljoin(url, i.text) for i in doc.findall('{*}response/{*}href') if i.text and suffix(i.text) in IMAGES]
        links.sort(key=lambda s: [int(x) if x.isdigit() else x for x in re.split(r'(\d+)', unquote(s).lower())])
        return [entry(item['title'], url, 'images', count=len(links), images=links)]
    if item['mode'] == 'stream':
        return [item]
    raise ValueError('该来源仅支持文件下载，请先下载到本地')


def image_urls(source, episode):
    url = episode['url']
    if source['kind'] == 'bh3':
        return comic_catalogs.bh3_images(source, episode)
    if source['kind'] == 'weicomic' and episode.get('mode') == 'weicomic':
        from . import weicomic
        return weicomic.images(source, episode)
    if episode.get('images'):
        return episode['images']
    mode = episode.get('mode')
    if mode == 'legado':
        from . import source_rules
        return source_rules.body(source,url,comic=True)
    if mode in ('xkcd-cn','xkcd-tw'):
        from .comic_open import xkcd_images
        return xkcd_images(source,url)
    if mode == 'commons':
        from .comic_open import commons_images
        return commons_images(episode)
    if mode == 'stream':
        return [url.replace('{pageNumber}', str(i)).replace('{maxWidth}', '2400').replace('{maxHeight}', '4000')
                for i in range(episode['count'])]
    if mode in ('pepper', 'xkcd'):
        doc = html.fromstring(request(source, url).decode('utf-8'))
        pattern = r'/low-res/cn_.*E\d+P\d+\.(?:jpg|gif)$' if mode == 'pepper' else r'/resources/compiled_cn/'
        links = [urljoin(url, s) for s in doc.xpath('//img/@src') if re.search(pattern, s)]
        if not links:
            raise ValueError('未找到中文图片，请检查来源是否已更新')
        return list(dict.fromkeys(links))
    return extract(source, url, 'images')



def details(source, item):
    rules = source['rules']
    selectors = {k:rules[k] for k in ('title','author','description') if rules.get(k)}
    if not selectors:
        return item
    raw = request(source, item['url'])
    root = json.loads(raw) if rules.get('format')=='json' else html.fromstring(raw.decode('utf-8',errors='replace'))
    for k, path in selectors.items():
        result = lookup(root,path)
        if not isinstance(result,str) or not result.strip():
            raise ValueError('没有提取到指定的作品详情字段，请调整路径')
        item[k] = result.strip()[:2000]
    return item
