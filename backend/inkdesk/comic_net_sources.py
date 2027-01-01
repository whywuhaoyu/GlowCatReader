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

from . import comic_catalogs, comic_editions

SOURCE_METADATA = comic_editions.SOURCE_METADATA
PEPPER = 'https://www.peppercarrot.com/'
BUILTINS = [
    dict(id='pepper', name='小辣椒与萝卜头', kind='pepper', url=PEPPER,
         author='David Revoy', note='正传多语译本、迷你奇幻剧场与短篇 · 各篇分别采用 CC BY 或 CC BY-SA 4.0'),
    dict(id='commons', name='维基共享资源', kind='commons', url='https://commons.wikimedia.org/',
         title='民国漫画期刊集粹', region='国漫', language='繁体中文', domains='upload.wikimedia.org,thumb.wikimedia.org',
         author='民国漫画期刊集粹', note='中文历史期刊和单刊 · 公有领域图页 · 整卷下载限《民国漫画期刊集粹》PDF', allow_download=True),
    dict(id='xkcd-cn', name='XKCD 简中译站', kind='xkcd-cn', url='https://xkcd.com.cn/', domains='imgs.xkcd.com.cn',
         author='Randall Munroe', note='xkcd.com.cn · 原作 xkcd.com · CC BY-NC 2.5', allow_download=True),
    dict(id='xkcd-tw', name='XKCD 繁中译站', kind='xkcd-tw', url='https://xkcd.tw/', language='繁体中文',
         author='Randall Munroe · CQD 译', note='xkcd.tw · 原作 xkcd.com · 仅在线阅读', allow_download=False),
    dict(id='xkcd', name='XKCD 中文站', kind='xkcd', url='https://xkcd.in/',
         author='Randall Munroe', note='CC BY-NC 2.5 · 最近更新合集及单篇译图 · 支持原站翻页，关键词仅筛选当前页'),
    dict(id='ndl', name='日本国会图书馆', kind='ndl', url='https://dl.ndl.go.jp/api/iiif/851653/manifest.json',
         title='北斎漫画', author='葛饰北斋', region='日漫', language='日文',
         note='国立国会図書館 · 北斎漫画全十五编 · IIIF 原版扫描，在线阅读', allow_download=False),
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
    *comic_editions.SOURCES,
]
for _source in BUILTINS:
    _source.update(comic_editions.SOURCE_METADATA.get(_source['id'], {}))
    _source.setdefault('rating', 'unknown')
    _source.setdefault('region', '欧美漫画')
    _source.setdefault('language', '简体中文')
    _source.setdefault('allow_download', True)
BUILTIN_MAP = {s['id']: s for s in BUILTINS}
SERIES = {'xkcd-cn', 'xkcd-tw', 'sss', 'browserling'}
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


def validate_source(data, *, check_rules=False):
    kind = data.get('kind')
    if kind not in ('site', 'opds', 'webdav', 'direct'):
        raise ValueError('仅支持自定义站点、OPDS、WebDAV 和文件直链')
    url = str(data.get('url', '')).strip()
    base = origin(url)
    if len(url) > 4096 or not str(data.get('name', '')).strip():
        raise ValueError('请填写来源名称和有效的站点地址')
    from .source_rules import check_address, reject_dynamic, classification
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
            if field not in rules or not isinstance(rules[field], str) or check_rules and not rules[field].strip():
                raise ValueError(f'书源规则缺少 {field}')
        if any(not isinstance(v, (str, bool)) for v in rules.values()):
            raise ValueError('规则仅接受文本提取路径和开关')
        if check_rules:
            # 旧库恢复继续保留历史配置，只有新增和修改规则时要求填写完整。
            if rules.get('format', 'html') not in ('html', 'json'):
                raise ValueError('站点规则仅支持 html 或 json 格式')
            if any(not isinstance(value, bool if field == 'reverse' else str) for field, value in rules.items()):
                raise ValueError('倒序开关请用布尔值，其他提取字段请填写文本')
        check_address(urljoin(url,rules['search'].replace('{query}','sample')),placeholder=True)
    return dict(kind=kind, name=str(data['name']).strip()[:90], url=url, domains=','.join(domains),
                lan=lan, rules=rules, enabled=bool(data.get('enabled', True)), **classification(data))


def _builtin_https(source, target):
    """虚拟映射只用于程序随附的固定 HTTPS 站点。导入规则、局域网和有凭据的请求仍走普通校验。"""
    if target[0] != 'https' or target[2] != 443 or source.get('_secret') or source.get('lan'):
        return False
    from . import novel_sources
    key = source.get('id')
    original = BUILTIN_MAP.get(key) or novel_sources.BUILTINS.get(key)
    if not original or any(source.get(k) != original.get(k) for k in ('url', 'kind', 'domains', 'rules')):
        return False
    return target == origin(original['url']) or target[1] in original.get('domains', '').split(',')


def _mapped_route(ip):
    """仅当系统确实从虚拟网段的 .1 接口发往同段时才识别映射。UDP 选路不发送报文。"""
    if ip.version != 4 or ip not in ipaddress.ip_network('198.18.0.0/16') or (int(ip) & 65535) in (0, 1, 2, 65535):
        return False
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect((str(ip), 443))
            return probe.getsockname()[0] == '198.18.0.1'
    except OSError:
        return False


def resolve_host(host, port, lan, *, builtin_https=False):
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
    if not lan and builtin_https and port == 443:
        for item in answers:
            ip = ipaddress.ip_address(item[4][0])
            if _mapped_route(ip):
                return str(ip)
    raise ValueError('当前网络将域名解析到了非允许地址，请核对来源的局域网或公网访问范围')


def _archive_file_redirect(source, original, target):
    """作者目录指向 archive.org，文件服务可以分配不同节点，作品标识与文件名必须保持一致。"""
    if source.get('id') != 'wolf' or not _builtin_https(source, ('https','archive.org',443)):
        return False
    if origin(original) != ('https','archive.org',443):
        return False
    scheme, host, port = origin(target)
    if scheme != 'https' or port != 443 or not re.fullmatch(r'(?:dn|ia)\d{5,7}\.(?:ca|us)\.archive\.org',host):
        return False
    entry, dest = urlsplit(original), urlsplit(target)
    if entry.query or dest.query or entry.fragment or dest.fragment:
        return False
    author = re.fullmatch(r"/download/(wolfs-head-[a-z0-9_-]+)/([^/\\]+\.cbz)",unquote(entry.path),re.I)
    file = re.fullmatch(r"/\d{1,3}/items/([^/]+)/([^/\\]+)",unquote(dest.path))
    return bool(author and file and author.groups() == file.groups())


def request(source, url, limit=MAX_META, *, method='GET', output=None, progress=None):
    # 只对已核验、无凭据、未开始向文件写入的内置读取重连一次。仍逐跳核对最新权限和目标。
    safe = method in ('GET','HEAD') and _builtin_https(source, origin(urljoin(source['url'],url)))
    for attempt in range(2):
        try:
            return _receive(source, url, limit, method, output, progress)
        except httpx.TimeoutException:
            if attempt or not safe:
                raise ValueError('连接或读取来源超时，请稍后重试') from None
            time.sleep(.45)


def _receive(source, url, limit, method, output, progress):
    """逐跳校验并固定解析地址。重定向到图片域名时不附带主站凭据。"""
    base = origin(source['url'])
    secrets = source.get('_secret', {})
    original = url = urljoin(source['url'], url)
    received = 0
    token = quote(secrets.get('token', ''), safe='')
    try:
        with httpx.Client(timeout=httpx.Timeout(18, connect=8), trust_env=False,
                          limits=httpx.Limits(max_keepalive_connections=0)) as client:
            for _ in range(5):
                if source.get('_guard'):
                    source['_guard']()
                scheme, host, port = target = origin(url)
                same = target == base
                archive_host = _archive_file_redirect(source, original, url)
                if not same and (scheme != 'https' or port != 443 or (not archive_host and host not in source.get('domains', '').split(','))):
                    raise ValueError('该链接不在来源允许的域名内，请检查图片域名设置')
                if not same and token and (token in url or secrets['token'] in unquote(url)):
                    raise ValueError('跨站跳转不能携带来源密钥')
                if '{token}' in url:
                    if not same or not token:
                        raise ValueError('请在来源设置中填写此服务器的密钥')
                    url = url.replace('{token}', token)
                ip = resolve_host(host, port, same and source.get('lan', False),
                                  builtin_https=archive_host or _builtin_https(source, target))
                headers = {'Host': urlsplit(url).netloc, 'User-Agent': 'GlowCatReader/0.2.10 (https://github.com/whywuhaoyu/GlowCatReader)', 'Accept-Encoding': 'identity'}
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
        if received and output is not None:
            raise ValueError('文件传输超时，已停止写入。请在下载管理中重试') from None
        raise
    except (httpx.HTTPError, OSError, UnicodeError) as e:
        if 'CERTIFICATE_VERIFY_FAILED' in str(e):
            raise ValueError('站点证书验证失败，请检查证书有效期或在官网核对') from None
        raise ValueError('连接来源失败，请检查地址、网络、证书或磁盘空间') from None
    raise ValueError('来源重定向次数过多')


def verify_image(data, *, page_url=None):
    try:
        with Image.open(BytesIO(data)) as image:
            if image.width * image.height > 100_000_000 or image.format not in ('JPEG', 'PNG', 'GIF', 'WEBP', 'BMP'):
                raise ValueError('图片过大或格式不受支持')
            if page_url:
                file = unquote(urlsplit(page_url).path).rsplit('/', 1)[-1].casefold()
                # 只检查网络图页。正常留白、普通小图以及读者原有的本地文件不按色彩判断。
                if (min(image.size) <= 1 or re.fullmatch(r'(?:loading|logo|placeholder|spacer|ads?|advertisement)\.\w+', file)
                        or min(image.size) < 24 and re.fullmatch(r'blank\.\w+', file)):
                    raise ValueError('图片可能是站点标志、广告或占位图，请检查原站或图片规则')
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
            result.append(entry('下一页', urljoin(url, link.get('href', '')), 'folder', next_page=True))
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
        from .source_rules import catalog_matches
        pattern = source['rules']['search']
        url = urljoin(base, pattern.replace('{query}', quote(query, safe='')))
        rows = extract(source, url, 'results')
        return rows if '{query}' in pattern.partition('#')[0] else catalog_matches(rows, query)
    if kind == 'direct':
        term = comic_editions.search_key(query)
        return [entry(source['name'], base, 'file')] if term in comic_editions.search_key(source['name']) else []
    if kind == 'islieb':
        from . import comic_islieb
        return comic_islieb.search(source, query)
    if kind == 'weicomic':
        from . import weicomic
        return weicomic.search(source, query)
    if kind in comic_editions.KINDS:
        rows = comic_editions.discover(source)
    elif kind == 'commons':
        from .comic_open import commons_books
        rows = commons_books(source)
    elif kind == 'xkcd':
        from .comic_open import xkcd_entries
        rows = xkcd_entries(source)
    elif kind == 'pepper':
        rows = comic_editions.pepper_editions(source)
    elif kind == 'bh3':
        return comic_catalogs.chinese_books(source, comic_catalogs.bh3_entries(source), query)
    elif kind == 'legado':
        from . import source_rules
        if source.get('id') not in BUILTIN_MAP:
            return source_rules.search(source, query, source.get('_page', 1))
        if source.get('id') == 'comicutopia':
            rows = comic_catalogs.utopia_entries(source)
        elif source.get('id') == 'nose-ears':
            rows = comic_editions.nose_editions(source)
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
    term = comic_editions.search_key(query)
    if kind in ('opds', 'webdav'):
        # 个人目录按本页条目名称过滤。翻页属于导航，不作为命中作品。
        return [i for i in rows if i.get('next_page') or term in comic_editions.search_key(i['title'])]
    return [i for i in rows if not term or term in comic_editions.search_key(
            ' '.join((i['title'], i.get('author', ''), source['name'], i.get('language', ''),
                      ' '.join(source.get('genres', [])), i.get('aliases', ''))))]


def episodes(source, item):
    url = item['url']
    if source['kind'] in comic_editions.KINDS:
        return comic_editions.episodes(source, item)
    if source['kind'] == 'islieb':
        from . import comic_islieb
        return comic_islieb.episodes(source, item)
    if source['kind'] == 'weicomic':
        from . import weicomic
        return weicomic.episodes(source, item)
    if source['kind'] == 'bh3':
        return comic_catalogs.bh3_entries(source, item)
    if source['kind'] == 'legado':
        from . import source_rules
        if source.get('id') in BUILTIN_MAP:
            # 前端只传作品地址和标题。固定站、分类站及多译本均以此刻的内置目录为准。
            book = next((row for row in discover(source) if row['url'] == url), None)
            if not book:
                raise ValueError('当前来源未收录这部漫画或该作品已撤下')
            item.update(book)
        info,toc,node = source_rules.book_info(source,item)
        if source.get('id') == 'comicutopia' and info.get('author'):
            info['author'] = info['author'].lstrip('：: ')
        item.update({k:v for k,v in info.items() if k in ('author','description','title','finished')})
        return source_rules.chapters(source,toc,node)
    if source['kind'] == 'commons':
        from .comic_open import commons_episodes
        return commons_episodes(source, item)
    if source['kind'] in SERIES:
        from .comic_open import series
        return series(source)
    if source['kind'] == 'pepper':
        return comic_editions.pepper_episodes(source, item)
    if source['kind'] == 'xkcd':
        from .comic_open import xkcd_episodes
        return xkcd_episodes(source, item)
    if source['kind'] == 'site':
        rows = extract(source, url, 'chapters')
        return rows[::-1] if source['rules'].get('reverse') else rows
    if item['mode'] == 'webimages':
        doc = xml_root(request(source, url, method='PROPFIND'))
        links = [urljoin(url, i.text) for i in doc.findall('{*}response/{*}href') if i.text and suffix(i.text) in IMAGES]
        if not links or len(links)>30000:
            raise ValueError('图片目录为空或超过三万页，已保留之前的目录')
        links = list(dict.fromkeys(links))
        links.sort(key=lambda s: [int(x) if x.isdigit() else x for x in re.split(r'(\d+)', unquote(s).lower())])
        return [entry(item['title'], url, 'images', count=len(links), images=links)]
    if item['mode'] == 'stream':
        return [item]
    raise ValueError('该来源仅支持文件下载，请先下载到本地')


def image_urls(source, episode):
    url = episode['url']
    if source['kind'] == 'bh3':
        return comic_catalogs.bh3_images(source, episode)
    if source['kind'] == 'zh-strips':
        from . import comic_chinese
        return comic_chinese.images(source, episode)
    if source['kind'] == 'weicomic' and episode.get('mode') == 'weicomic':
        from . import weicomic
        return weicomic.images(source, episode)
    if episode.get('images'):
        return episode['images']
    mode = episode.get('mode')
    if source['kind'] == 'artist-series':
        from . import comic_serials
        return comic_serials.images(source, episode)
    if source['kind'] == 'islieb':
        from . import comic_islieb
        return comic_islieb.images(source, episode)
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
    if source['kind'] == 'pepper' and mode in ('pepper-mini', 'pepper-misc'):
        return comic_editions.pepper_collection_images(source, episode)
    if mode == 'pepper':
        return comic_editions.pepper_images(source, url)
    if mode == 'xkcd':
        doc = html.fromstring(request(source, url).decode('utf-8'))
        pattern = r'/resources/compiled_cn/'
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
