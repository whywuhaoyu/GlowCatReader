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
    'ruleSearch': ('bookList', 'name', 'bookUrl', 'author', 'intro', 'coverUrl', 'lastChapter', 'updateTime', 'bookStatus'),
    'ruleBookInfo': ('init', 'name', 'author', 'intro', 'coverUrl', 'tocUrl', 'lastChapter', 'updateTime', 'bookStatus'),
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
    legacy = re.fullmatch(r'(?:(class|id|tag)\.([\w-]+)|(children))(?:\.(-?\d+)|\[(-?\d+)\])?', part)
    if legacy:
        part = ':scope > *' if legacy[3] else {'class': '.', 'id': '#', 'tag': ''}[legacy[1]] + legacy[2]
        suffix = legacy[4] or legacy[5]
        index = int(suffix) if suffix else None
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


def _parts(rule, elements):
    path = re.sub(r'^@css:', '', rule, flags=re.I).strip()
    steps = [step.strip() for step in path.split('@')]
    attr = ''
    # 目录和列表需要节点，末尾的 @a、@children 仍是选择器，不是属性名。
    if steps[-1] in ('html', 'all') or not elements and (
            len(steps) > 1 and ATTRIBUTE.fullmatch(steps[-1])
            or path in ('text', 'ownText', 'textNodes', 'href', 'src', 'data-src')):
        attr = steps.pop()
    return [s for s in steps if s and s not in ('.', ':scope')], attr


def check_selector(rule, *, elements=False):
    if not isinstance(rule, str) or not rule or len(rule) > 1024 or DYNAMIC.search(rule):
        raise ValueError('不支持脚本、正则替换或动态提取表达式')
    if rule.startswith('-'):
        rule = rule[1:]
    try:
        if '%%' in rule and (not elements or '||' in rule or '&&' in rule):
            raise ValueError('交错取列仅支持用 %% 连接的独立 CSS 列表')
        for expr in re.split(r'\|\||&&|%%', rule):
            expr = expr.strip()
            if not expr:
                raise ValueError('选择器为空')
            if '%%' in rule and _kind(expr) != 'css':
                raise ValueError('交错取列仅支持静态 CSS 列表')
            if _kind(expr) == 'json':
                _steps(expr)
            elif _kind(expr) == 'xpath':
                _xpath(re.sub(r'^@xpath:', '', expr, flags=re.I))
            else:
                steps, _ = _parts(expr, elements)
                for step in steps:
                    _css(step)
    except (SelectorError, etree.LxmlError, SyntaxError, OverflowError, RecursionError):
        raise ValueError('选择器语法错误或超出当前支持范围') from None


def _discoveries(value, base):
    if isinstance(value, str):
        if value.lstrip().startswith('['):
            try:
                value = json.loads(value)
            except ValueError:
                raise ValueError('分类发现列表应为 JSON 数组或每行一个 分类::地址') from None
        else:
            value = [dict(zip(('name','url'),row.split('::', 1)))
                     for row in re.split(r'\r?\n|&&',value) if row.strip()]
    if not isinstance(value, list) or not 0 < len(value) <= 80:
        raise ValueError('分类发现仅支持 1 至 80 项静态目录')
    rows, names = [], set()
    for item in value:
        if not isinstance(item, dict):
            raise ValueError('发现分类需要名称和路径')
        name, url = item.get('name',item.get('title')), item.get('url')
        if (not isinstance(name, str) or not 0 < len(name.strip()) <= 60 or name.strip() in names or
                not isinstance(url, str) or not 0 < len(url.strip()) <= 2048):
            raise ValueError('分类名称不得重复，分类地址必须是静态路径')
        if re.search(r'[{}<>]|,\s*\[|(?i:\bPOST\b)', substitute(url, '', 1)):
            raise ValueError('分类只支持同站 HTTPS GET 和页码占位符')
        search_address(url, base, '', 1)
        names.add(name.strip())
        rows.append(dict(name=name.strip(),url=url.strip()))
    return rows


def classification(data):
    rule = {}
    if data.get('glowRating'):
        if data['glowRating'] not in ('general', 'teen', 'adult', 'unknown'):
            raise ValueError('内容分级无效，请使用 general、teen、adult 或 unknown')
        rule['glowRating'] = data['glowRating']
    if data.get('glowLanguage'):
        language = data['glowLanguage']
        if not isinstance(language, str) or not 0 < len(language.strip()) <= 36:
            raise ValueError('语言标签需要 1 至 36 个字符')
        rule['glowLanguage'] = language.strip()
    if data.get('glowGenres'):
        tags = data['glowGenres']
        if not isinstance(tags, list) or len(tags) > 32 or not all(isinstance(x,str) and 0 < len(x.strip()) <= 36 for x in tags):
            raise ValueError('最多提供 32 个题材标签，每个不超过 36 个字符')
        rule['glowGenres'] = list(dict.fromkeys(x.strip() for x in tags))
    return rule


def _extensions(data, rule, base):
    rule.update(classification(data))
    sections = data.get('glowExplore') or data.get('exploreUrl')
    if sections:
        rule['glowExplore'] = _discoveries(sections, base)


def normalize(data, comic=False):
    if not isinstance(data, dict) or len(json.dumps(data, ensure_ascii=False)) > 65536:
        raise ValueError('规则须为单个 JSON 对象，且不能超过 64 KB')
    reject_dynamic(data)
    if comic and data.get('kind') in ('direct', 'site', 'webdav', 'opds'):
        if data.get('lan') or '{token}' in str(data):
            raise ValueError('个人服务器或本机凭据请通过手动添加配置')
        src = net.validate_source(dict(data, enabled=False, lan=False), check_rules=True)
        public_url(src['url'])
        if src['kind'] == 'site':
            public_url(src['rules']['search'].replace('{query}', 'test'), src['url'])
        return src
    if not data.get('ruleSearch') and {'ruleSearchUrl', 'ruleSearchList', 'ruleContentUrlContent'} <= data.keys():
        raise ValueError('暂不兼容平铺字段的图源，请提供阅读 3 静态图片规则或光猫公开配置')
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
    _extensions(data, rule, base)
    fields = dict(FIELDS)
    if rule.get('glowExplore') and data.get('ruleExplore'):
        fields['ruleExplore'] = FIELDS['ruleSearch']
    for section, supported in fields.items():
        obj = data.get(section) or {}
        if isinstance(obj, str):
            try:
                obj = json.loads(obj)
            except ValueError:
                raise ValueError(f'{section} 不是有效的静态规则对象') from None
            reject_dynamic(obj)
        if not isinstance(obj, dict):
            raise ValueError(f'{section} 需要 JSON 对象')
        for field in supported[:REQUIRED.get(section, 3 if section == 'ruleExplore' else 0)]:
            if not obj.get(field):
                raise ValueError(f'缺少 {section}.{field}')
        rule[section] = {}
        for field in supported:
            if not obj.get(field):
                continue
            try:
                check_selector(obj[field], elements=field in ('bookList', 'chapterList', 'init'))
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


def _select(node, expr, elements):
    if not isinstance(node, etree._Element):
        return _json(node, expr)
    if _kind(expr) == 'xpath':
        path = re.sub(r'^@xpath:', '', expr, flags=re.I)
        rows = _xpath(path)(node)
        return rows if isinstance(rows, list) else [rows]
    steps, attr = _parts(expr, elements)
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
    if attr == 'ownText':
        return [' '.join(''.join(item.xpath('./text()')).split()) for item in matches]
    if attr == 'textNodes':
        return ['\n'.join(t.strip() for t in item.xpath('./text()') if t.strip()) for item in matches]
    return [item.get(attr) for item in matches if item.get(attr)]


def select(node, rule, *, elements=False):
    if not rule:
        return []
    reverse = rule.startswith('-')
    if reverse:
        rule = rule[1:]
    try:
        if elements and '%%' in rule:
            # 阅读 3 双列目录以第一列的行数为准，末行允许只有左列。
            columns, count = [], 0
            for expr in rule.split('%%'):
                column = _select(node, expr.strip(), True)
                count += len(column)
                if count > MAX_CHAPTERS:
                    raise ValueError('规则返回条目过多')
                columns.append(column)
            rows = [col[i] for i in range(len(columns[0])) for col in columns if i < len(col)]
            return rows[::-1] if reverse else rows
        for fallback in rule.split('||'):
            rows = []
            for expr in fallback.split('&&'):
                rows.extend(x for x in _select(node, expr.strip(), elements) if not isinstance(x, str) or x.strip())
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
    status = field(row, spec.get('bookStatus')).strip().casefold()
    if status in ('完结','已完结','完本','全本','已完本','完結','已完結','完結済','completed','complete','finished'):
        result['finished'] = True
    elif status in ('连载','连载中','連載','連載中','ongoing','serializing'):
        result['finished'] = False
    cover = field(row, spec.get('coverUrl'))
    if cover:
        try:
            result['cover_url'] = image_url(src, base, cover)
        except ValueError:
            result['cover_url'] = ''
    return result


def takes_keyword(pattern):
    return bool(re.search(r'\{\{\s*key\s*\}\}', urldefrag(pattern)[0]))


def takes_page(pattern):
    # URL 片段不会发送到原站，片段里的占位符不能用来续页。
    return bool(re.search(r'\{\{\s*page\s*\}\}', urldefrag(pattern)[0]))


def catalog_matches(rows, query):
    from .novel_index import key

    term = key(query)
    if not term:
        return rows
    return [r for r in rows if term in key(r['title']) or term in key(r.get('author') or '')]


def search(src, query='', page=1):
    rules = src['rules']
    section = src.get('_category', '')
    pattern, spec = rules['searchUrl'], rules['ruleSearch']
    if section:
        pattern = next((row['url'] for row in rules.get('glowExplore', []) if row['name'] == section), '')
        if not pattern:
            raise ValueError('此来源没有所选分类，请重新选择')
        spec = rules.get('ruleExplore', spec)
    if page > 1 and not takes_page(pattern):
        return []
    base = search_address(pattern, src['url'], query.strip(), page)
    root = document(net.request(src, base))
    result = {}
    matches = select(root, spec['bookList'], elements=True)
    if len(matches) > MAX_CHAPTERS:
        raise ValueError('单页结果超过两万条，请缩小关键词或在规则中分批读取')
    for row in matches:
        url = field(row, spec['bookUrl'])
        item = metadata(src, row, spec, base)
        if not url or not item.get('title'):
            continue
        url = public_url(url, base)
        result[url] = dict(item, url=url, mode='series')
    items = list(result.values())
    if takes_keyword(pattern):
        return items
    filtered = catalog_matches(items, query)
    # 静态目录按当前页匹配，本页没命中仍可由读者主动翻页。
    if items and not filtered and takes_page(pattern):
        src['_filtered_page'] = True
    return filtered


def book_info(src, item):
    page = public_url(item.get('url'), src['url'])
    root = load(src, page)
    spec = src['rules']['ruleBookInfo']
    row = root
    if spec.get('init'):
        matches = select(root, spec['init'], elements=True)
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
        for row in select(node, expression.removeprefix('-'), elements=True):
            title, link = field(row, spec['chapterName']), field(row, spec['chapterUrl'])
            if title and link:
                link = public_url(link, url)
                result[link] = net.entry(title, link, 'legado')
            if len(result) > MAX_CHAPTERS:
                raise ValueError('目录超过支持的章节数')
    if not result:
        raise ValueError('没有找到可阅读的章节，请检查目录规则')
    return list(reversed(result.values())) if expression.startswith('-') else list(result.values())


_GATE = re.compile(
    r'^(?:请先登录|请登录后(?:阅读|查看)|登录后(?:阅读|查看)|本章(?:为付费章节|需要订阅)|'
    r'请(?:先)?观看广告后(?:解锁本章|继续阅读)|请(?:先)?订阅本章|請先登入|本章為付費章節|'
    r'请(?:完成|输入)验证码|正在验证你的身份|请先通过人机验证|页面不存在|章节不存在|'
    r'please (?:log|sign) in to (?:read|view)|verify (?:that )?you are human|'
    r'just a moment\W*$|access denied\W*$|this page does not exist|enable javascript to continue)', re.I)

_CHAPTER_HEADING = re.compile(
    r'^(?:第\s*[〇零一二三四五六七八九十百千万两\d]+\s*[章节回卷话]|序章|楔子|尾声|chapter\s+\d+).{0,60}$', re.I)


def check_readable_text(text):
    if len(text) >= 1000:
        return
    first, _, rest = text.strip().partition('\n')
    if _GATE.match(first) or _CHAPTER_HEADING.fullmatch(first) and _GATE.match(rest.lstrip()):
        raise ValueError('原站返回了访问提示，请到原站核对权限或页面状态')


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
        if not comic:
            check_readable_text('\n'.join(output[before:]))
    return list(dict.fromkeys(output)) if comic else '\n'.join(output)
