"""阅读 3 的静态提取子集。规则只描述数据，不执行脚本、登录或任意请求选项。"""
import ipaddress
import json
import re
from urllib.parse import parse_qsl, quote, unquote, urljoin, urlsplit, urldefrag

from lxml import etree, html
from lxml.cssselect import CSSSelector
from cssselect import SelectorError

from . import comic_net_sources as net

MAX_RULES = 500
MAX_IMPORT = 4 * 1024 * 1024
MAX_CHAPTERS = 20000
MAX_TEXT = 2_000_000
FIELDS = {
    'ruleSearch': ('bookList', 'name', 'bookUrl', 'author', 'intro', 'coverUrl', 'lastChapter', 'updateTime'),
    'ruleBookInfo': ('init', 'name', 'author', 'intro', 'coverUrl', 'tocUrl', 'lastChapter', 'updateTime'),
    'ruleToc': ('chapterList', 'chapterName', 'chapterUrl', 'nextTocUrl'),
    'ruleContent': ('content', 'nextContentUrl'),
}
REQUIRED = {'ruleSearch': 3, 'ruleToc': 3, 'ruleContent': 1}
SECRET = re.compile(r'(?i)^(?:x-amz-.+|x-goog-.+|.*token|key|apikey|api[_-]key|pass(?:wd|word)?|secret|cookie|'
                    r'auth(?:orization)?|signature|sig|credential|session(?:id)?|access[_-]?key|jwt|bearer|ticket|sid)$')
DYNAMIC = re.compile(r'(?i)(?:<\s*/?js(?:\s|>)|@js:|javascript:|<script\b|@(?:put|get):|##|\{\{|\}\}|'
                     r'@webview|@encode|@decode|@match:|@replace:|^\s*:\S)')
JSON_STEP = re.compile(r'''(?:\.([\w$-]+)|\[(\*|-?\d+)\]|\[['"]([^'"\]]+)['"]\])''')
ATTRIBUTE = re.compile(r'^[\w:-]+$')


def public_url(value, base='', *, images=False, search_term=None):
    if not isinstance(value, str) or not value.strip() or len(value) > 4096:
        raise ValueError('缺少有效的公开链接')
    value = value.strip()
    if '\\' in value or any(ord(c) < 32 for c in value):
        raise ValueError('链接包含非法字符')
    url = urldefrag(urljoin(base, value))[0]
    scheme, host, port = net.origin(url)
    if (scheme != 'https' or port != 443 or '.' not in host or host.endswith('.')
            or host.endswith(('.local', '.lan', '.internal', '.localhost', '.localdomain'))
            or not re.fullmatch(r'[\w.-]+', host) or re.fullmatch(r'[0-9xa-f.]+', host, re.I) and
            re.fullmatch(r'(?:0x[a-f0-9]+|\d+)(?:\.(?:0x[a-f0-9]+|\d+))*', host, re.I)):
        raise ValueError('仅支持公网 HTTPS 域名，不能访问本机、内网或非标准端口')
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError('请使用公开的 HTTPS 域名')
    for key, val in parse_qsl(urlsplit(url).query, keep_blank_values=True):
        if SECRET.fullmatch(key) and not (key.lower() == 'key' and val == search_term):
            raise ValueError('不导入带密钥、登录凭据或签名参数的链接')
    if base and not images and net.origin(base) != (scheme, host, port):
        raise ValueError('页面跳转到了书源以外的域名')
    return url


def image_url(src, base, path):
    url = public_url(path, base, images=True)
    if net.origin(url) != net.origin(src['url']) and net.origin(url)[1] not in src.get('domains', '').split(','):
        raise ValueError('图片域名未获允许，请在规则中指定图片域名')
    return url


def check_address(value, *, placeholder=False):
    """网络规则不能把临时授权地址带入书库、预览或分享文件。"""
    net.origin(value)
    for key,secret in parse_qsl(urlsplit(value).query, keep_blank_values=True):
        if SECRET.fullmatch(key) and not (placeholder and secret=='{token}'):
            raise ValueError('站点返回了临时授权地址，请通过原站获取文件，或手动配置密钥占位符')


def reject_dynamic(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.lower() in ('header','headers') and isinstance(v,str) and v.strip()=='{}':
                continue
            if v and SECRET.fullmatch(k):
                raise ValueError('规则包含凭据字段，请移除后重新导入')
            if v and k.lower() in ('jslib', 'loginurl', 'loginui', 'logincheckjs', 'logincheck', 'webjs',
                                    'webview', 'imageDecode'.lower(), 'decrypt', 'header', 'headers',
                                    'password', 'user', 'token', 'cookie', 'authorization', 'replaceregex'):
                raise ValueError(f'{k} 包含登录、请求头、替换或动态处理，静态规则不支持')
            reject_dynamic(v)
    elif isinstance(obj, list):
        for item in obj:
            reject_dynamic(item)
    elif isinstance(obj, str) and re.search(r'(?i)(<\s*/?js>|@js:|javascript:|<script\b|'
                                           r'(?:[?&]|%26)(?:[^&=]*token|api[_-]?key|sig(?:nature)?|secret|password|sessionid|auth)=)', obj):
        raise ValueError('包含 JavaScript、凭据或动态请求，无法作为静态规则导入')


def _steps(path):
    path = re.sub(r'^@json(?:path)?:', '', path, flags=re.I).strip()
    if not path.startswith('$'):
        path = '$.' + path
    pos, parts = 1, []
    while pos < len(path):
        m = JSON_STEP.match(path, pos)
        if not m or len(parts) > 24:
            raise ValueError('仅支持基础 JSONPath 字段、数组下标和 [*]')
        parts.append((m[1] or m[3], m[2]))
        pos = m.end()
    return parts


def _json(node, path):
    items = [node]
    for field, index in _steps(path):
        found = []
        for item in items:
            if field and isinstance(item, dict) and field in item:
                found.append(item[field])
            elif index and isinstance(item, list):
                if index == '*':
                    found.extend(item)
                elif -len(item) <= int(index) < len(item):
                    found.append(item[int(index)])
        items = found
    return [x for part in items for x in (part if isinstance(part, list) else [part]) if x is not None]


def _css(part):
    index = None
    legacy = re.fullmatch(r'(class|id|tag)\.([\w-]+)(?:\.(-?\d+))?', part)
    if legacy:
        part = {'class': '.', 'id': '#', 'tag': ''}[legacy[1]] + legacy[2]
        index = int(legacy[3]) if legacy[3] else None
    elif part == 'children':
        part = ':scope > *'
    if len(part) > 350 or part.count(' ') > 24 or ':has(' in part.lower():
        raise ValueError('CSS 选择器过于复杂')
    return CSSSelector(part, translator='html'), index


def _xpath(path):
    # 只接受取节点、属性、文本和常用过滤函数。没有扩展函数、变量、文档或文件访问。
    functions = re.findall(r'([a-zA-Z_][\w.:-]*)\s*\(', path)
    if (set(functions) - {'contains','starts-with','normalize-space','concat','text','node','not','last','position','string','string-length'}
            or '$' in path or path.count('//') > 6 or path.count('[') > 14 or len(path) > 500):
        raise ValueError('XPath 超出静态提取范围')
    return etree.XPath(path, regexp=False, smart_strings=False)


def _kind(rule):
    if rule.lower().startswith(('@json:', '@jsonpath:', '$')):
        return 'json'
    if rule.lower().startswith(('@xpath:', '/', './', '(//', '(.//')):
        return 'xpath'
    return 'css'


def _parts(rule):
    path = re.sub(r'^@css:', '', rule, flags=re.I)
    steps = path.split('@')
    attr = ''
    if len(steps) > 1 and ATTRIBUTE.fullmatch(steps[-1]) or path in ('text','ownText','textNodes','html','all','href','src','data-src'):
        attr = steps.pop()
    return [s for s in steps if s and s not in ('.', ':scope')], attr


def check_selector(rule):
    if not isinstance(rule, str) or not rule or len(rule) > 1024 or DYNAMIC.search(rule):
        raise ValueError('不支持脚本、正则替换或动态提取表达式')
    if rule.startswith('-'):
        rule = rule[1:]
    try:
        for expr in re.split(r'\|\||&&', rule):
            expr = expr.strip()
            if not expr:
                raise ValueError('选择器为空')
            if _kind(expr) == 'json':
                _steps(expr)
            elif _kind(expr) == 'xpath':
                _xpath(re.sub(r'^@xpath:', '', expr, flags=re.I))
            else:
                steps, _ = _parts(expr)
                for step in steps:
                    _css(step)
    except (SelectorError, etree.LxmlError, SyntaxError, OverflowError, RecursionError):
        raise ValueError('选择器语法错误或超出当前支持范围') from None


def normalize(data, comic=False):
    if not isinstance(data, dict) or len(json.dumps(data, ensure_ascii=False)) > 65536:
        raise ValueError('规则须为单个 JSON 对象，且不能超过 64 KB')
    reject_dynamic(data)
    if comic and data.get('kind') in ('direct', 'site', 'webdav', 'opds'):
        if data.get('lan') or '{token}' in str(data):
            raise ValueError('个人服务器或本机凭据请通过手动添加配置')
        src = net.validate_source(dict(data, enabled=False, lan=False))
        public_url(src['url'])
        if src['kind'] == 'site':
            public_url(src['rules']['search'].replace('{query}', 'test'), src['url'])
        return src
    typ = str(data.get('bookSourceType', '0'))
    if typ != ('2' if comic else '0'):
        if typ in ('0', '2'):
            raise ValueError('这是小说规则，请在书源管理导入' if comic else '这是图片规则，请在漫画源管理导入')
        raise ValueError('仅支持阅读 3 文本小说或静态图片型漫画')
    name = data.get('bookSourceName')
    if not isinstance(name, str) or not name.strip() or len(name) > 90:
        raise ValueError('缺少书源名称 bookSourceName 或名称过长')
    base = public_url(data.get('bookSourceUrl'))
    search_url = data.get('searchUrl')
    if not isinstance(search_url, str) or not search_url or len(search_url) > 2048:
        raise ValueError('缺少有效的搜索地址 searchUrl')
    example = substitute(search_url, 'test', 1)
    if re.search(r'[\{\}<>]|,\s*\[|(?i:\bPOST\b)', example):
        raise ValueError('搜索只支持 HTTPS GET、{{key}}、{{page}} 和相对路径')
    search_address(search_url, base, 'test', 1)
    domains = data.get('imageDomains') or ''
    if isinstance(domains, list) and all(isinstance(d, str) for d in domains):
        domains = ','.join(domains)
    if not isinstance(domains, str):
        raise ValueError('图片域名格式错误')
    hosts = list(dict.fromkeys(d.strip().lower() for d in domains.split(',') if d.strip()))
    if len(hosts) > 12 or any(not re.fullmatch(r'[a-z0-9.-]+', d) for d in hosts):
        raise ValueError('最多指定 12 个完整的图片域名，不支持通配符')
    for host in hosts:
        public_url('https://' + host)
    rule = dict(bookSourceName=name.strip(), bookSourceUrl=base, bookSourceType=int(typ), searchUrl=search_url)
    if hosts:
        rule['imageDomains'] = hosts
    for section, supported in FIELDS.items():
        obj = data.get(section) or {}
        if isinstance(obj, str):
            try:
                obj = json.loads(obj)
            except ValueError:
                raise ValueError(f'{section} 不是有效的静态规则对象') from None
            reject_dynamic(obj)
        if not isinstance(obj, dict):
            raise ValueError(f'{section} 需要 JSON 对象')
        for field in supported[:REQUIRED.get(section, 0)]:
            if not obj.get(field):
                raise ValueError(f'缺少 {section}.{field}')
        rule[section] = {}
        for field in supported:
            if not obj.get(field):
                continue
            try:
                check_selector(obj[field])
            except ValueError as e:
                raise ValueError(f'{section}.{field} 无法使用，{e}') from None
            rule[section][field] = obj[field].strip()
    return dict(name=name.strip(), kind='legado', url=base, domains=','.join(hosts), enabled=False, rules=rule)


def substitute(pattern, query, page):
    value = re.sub(r'\{\{\s*key\s*\}\}', lambda _: quote(query, safe=''), pattern)
    return re.sub(r'\{\{\s*page\s*\}\}', str(page), value)


def search_address(pattern, base, query, page):
    # 站点常用 key 表示搜索词。仅接受完全由搜索占位符生成的唯一参数，固定值仍按凭据处理。
    params = parse_qsl(urlsplit(pattern).query, keep_blank_values=True)
    values = [v for k,v in params if k.lower() == 'key']
    term = query if len(values) == 1 and re.fullmatch(r'\{\{\s*key\s*\}\}', values[0]) else None
    return public_url(substitute(pattern, query, page), base, search_term=term)


def document(raw):
    if raw.lstrip(b'\xef\xbb\xbf \n\r\t')[:1] in (b'{', b'['):
        try:
            return json.loads(raw)
        except (ValueError, RecursionError):
            raise ValueError('来源返回的 JSON 格式错误') from None
    try:
        encoding = 'gb18030' if re.search(rb'(?i)charset\s*=\s*["\x27]?(gbk|gb2312|gb18030)', raw[:4096]) else 'utf-8-sig'
        doc = html.fromstring(raw.decode(encoding, errors='replace'), parser=html.HTMLParser(no_network=True))
        for tag in doc.xpath('//script|//style|//noscript|//iframe|//template|//object'):
            tag.drop_tree()
        return doc
    except (etree.LxmlError, ValueError):
        raise ValueError('没有可解析的 HTML 或 JSON 内容') from None


def _plain(node):
    if not isinstance(node, etree._Element):
        return str(node).strip() if isinstance(node, (str, int, float)) else ''
    # text_content 会把相邻段落拼在一起。只抽取可见文字，最终由阅读器统一转义。
    result = []
    for action, el in etree.iterwalk(node, events=('start', 'end')):
        if el.tag in ('p', 'div', 'br', 'li', 'section', 'h1', 'h2', 'h3', 'blockquote', 'tr'):
            result.append('\n')
        if action == 'start' and el.text:
            result.append(el.text)
        if action == 'end' and el is not node and el.tail:
            result.append(el.tail)
    return '\n'.join(s.strip() for s in ''.join(result).splitlines() if s.strip())


def _select(node, expr):
    if not isinstance(node, etree._Element):
        return _json(node, expr)
    if _kind(expr) == 'xpath':
        path = re.sub(r'^@xpath:', '', expr, flags=re.I)
        rows = _xpath(path)(node)
        return rows if isinstance(rows, list) else [rows]
    steps, attr = _parts(expr)
    matches = [node]
    for step in steps:
        selector, index = _css(step)
        rows = []
        for parent in matches:
            children = selector(parent)
            if index is None:
                rows.extend(children)
            elif -len(children) <= index < len(children):
                rows.append(children[index])
            if len(rows) > MAX_CHAPTERS:
                raise ValueError('规则匹配结果过多')
        matches = rows
    if not attr or attr in ('html','all'):
        return matches
    if attr == 'text':
        return [_plain(item) for item in matches]
    if attr in ('ownText','textNodes'):
        return ['\n'.join(t.strip() for t in item.xpath('./text()') if t.strip()) for item in matches]
    return [item.get(attr) for item in matches if item.get(attr)]


def select(node, rule):
    if not rule:
        return []
    reverse = rule.startswith('-')
    if reverse:
        rule = rule[1:]
    try:
        for fallback in rule.split('||'):
            rows = []
            for expr in fallback.split('&&'):
                rows.extend(x for x in _select(node, expr.strip()) if not isinstance(x, str) or x.strip())
            if len(rows) > MAX_CHAPTERS:
                raise ValueError('规则返回条目过多')
            if rows:
                return rows[::-1] if reverse else rows
    except (etree.LxmlError, AttributeError, IndexError, TypeError, SelectorError, RecursionError):
        raise ValueError('提取失败，请检查规则与页面结构') from None
    return []


def field(node, rule, default=''):
    rows = select(node, rule)
    return (_plain(rows[0]) if rows else '') or default


def load(src, url):
    url = public_url(url, src['url'])
    return document(net.request(src, url))


def metadata(src, row, spec, base, current=None):
    result = dict(current or {})
    for key, attr, size in [('name','title',256), ('author','author',160), ('intro','description',3000),
                            ('lastChapter','latest',256), ('updateTime','updated',80)]:
        value = field(row, spec.get(key))
        if value:
            result[attr] = value[:size]
    cover = field(row, spec.get('coverUrl'))
    if cover:
        try:
            result['cover_url'] = image_url(src, base, cover)
        except ValueError:
            result['cover_url'] = ''
    return result


def search(src, query='', page=1):
    rules = src['rules']
    base = search_address(rules['searchUrl'], src['url'], query.strip(), page)
    root = document(net.request(src, base))
    spec = rules['ruleSearch']
    result = {}
    for row in select(root, spec['bookList'])[:100]:
        url = field(row, spec['bookUrl'])
        item = metadata(src, row, spec, base)
        if not url or not item.get('title'):
            continue
        url = public_url(url, base)
        result[url] = dict(item, url=url, mode='series')
    return list(result.values())


def book_info(src, item):
    page = public_url(item.get('url'), src['url'])
    root = load(src, page)
    spec = src['rules']['ruleBookInfo']
    row = root
    if spec.get('init'):
        matches = select(root, spec['init'])
        if not matches:
            raise ValueError('详情页没有匹配到内容')
        row = matches[0]
    info = metadata(src, row, spec, page, item)
    toc = public_url(field(row, spec.get('tocUrl'), page), page)
    return info, toc, root if toc == page else None


def _pages(src, url, node, next_rule, maximum):
    seen = set()
    while url:
        if url in seen:
            raise ValueError('检测到重复分页链接，请检查规则')
        if len(seen) >= maximum:
            raise ValueError('分页过多，请检查规则')
        seen.add(url)
        if node is None:
            node = load(src, url)
        yield url, node
        link = field(node, next_rule)
        if not link or link.startswith('#'):
            break
        url, node = public_url(link, url), None


def chapters(src, toc, root=None):
    spec = src['rules']['ruleToc']
    result = {}
    expression = spec['chapterList']
    for url, node in _pages(src, toc, root, spec.get('nextTocUrl'), 50):
        for row in select(node, expression.removeprefix('-')):
            title, link = field(row, spec['chapterName']), field(row, spec['chapterUrl'])
            if title and link:
                link = public_url(link, url)
                result[link] = net.entry(title, link, 'legado')
            if len(result) > MAX_CHAPTERS:
                raise ValueError('目录超过支持的章节数')
    if not result:
        raise ValueError('没有找到可阅读的章节，请检查目录规则')
    return list(reversed(result.values())) if expression.startswith('-') else list(result.values())


def body(src, url, comic=False):
    spec = src['rules']['ruleContent']
    output, length = [], 0
    for base, page in _pages(src, url, None, spec.get('nextContentUrl'), 30):
        rows = select(page, spec['content'])
        if not rows:
            raise ValueError('未匹配到图片' if comic else '未匹配到正文，请检查来源是否支持公开阅读')
        before = len(output)
        for row in rows:
            if comic:
                images = row.xpath('descendant-or-self::img') if isinstance(row, etree._Element) else [row]
                for img in images:
                    path = next((img.get(k) for k in ('data-original','data-src','data-lazy-src','src')
                                 if img.get(k)), '') if isinstance(img, etree._Element) else img
                    if path:
                        output.append(image_url(src, base, path))
                if len(output) > 5000:
                    raise ValueError('单话图片数量过多')
            else:
                text = _plain(row)
                if isinstance(row, str) and re.search(r'(?i)<(?:br|p|div|span|script)(?:[ >/])', text):
                    text = _plain(document(('<div>' + text + '</div>').encode()))
                if text:
                    length += len(text)
                    if length > MAX_TEXT:
                        raise ValueError('单章正文过长')
                    output.append(text)
        if len(output) == before:
            raise ValueError('本页没有可用的图片或文字')
    return list(dict.fromkeys(output)) if comic else '\n'.join(output)
