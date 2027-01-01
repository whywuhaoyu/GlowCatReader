"""用户单次核对内置官网入口。与桌面网页登录、书源取书及其历史记录隔离。"""
from functools import cache
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
import threading
import time
import unicodedata
import zlib
from urllib.parse import urljoin, urlsplit

from fastapi import Request, Response
import httpx
from pydantic import BaseModel, ConfigDict, Field

from . import comic_net_sources as net, source_policy as policy
from .store import now


class PlatformCheck(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    generation: str = Field(min_length=1, max_length=96)
    id: str = Field(pattern=r'^[a-z0-9][a-z0-9_-]{0,79}$')


@cache
def _catalog():
    path = (Path(__file__).with_name('platforms.json') if getattr(sys,'frozen',False)
            else Path(__file__).resolve().parents[2] / 'desktop' / 'platforms.json')
    try:
        sites = json.loads(path.read_text(encoding='utf-8'))
        index = {row['id']:row for row in sites}
        if len(index) == len(sites):
            return index
    except (OSError, KeyError, TypeError, ValueError):
        pass
    raise ValueError('内置官网目录不可用，请检查程序文件')


def _permission(store, site, generation):
    with store.read() as db:
        if store.meta(db,'generation') != generation:
            raise ValueError('书库已切换，请刷新后重新核对')
        prefs = policy.require_network(db)
        key = site['id']
        ratings = prefs.get('ratings',{})
        if (not isinstance(ratings,dict) or site.get('rating','unknown') not in policy.RATINGS
                or ratings.get('platform:'+key,'unknown') not in policy.RATINGS):
            raise ValueError('请先核对官网分级设置')
        if site.get('rating') != 'adult' and ratings.get('platform:'+key) != 'adult':
            return 'GET'
        raw = db.execute("SELECT value FROM user_preferences WHERE key='inkdesk.platforms'").fetchone()
        try:
            data = json.loads(raw[0]) if raw else {}
        except (ValueError, TypeError, RecursionError):
            data = {}
        if (prefs.get('showAdult') is True and isinstance(data,dict)
                and isinstance(data.get('allowed'),list) and key in data['allowed']
                and isinstance(data.get('confirmed'),list) and key in data['confirmed']
                and isinstance(data.get('hidden',[]),list) and key not in data.get('hidden',[])):
            return 'HEAD'
        raise ValueError('该官网需要允许相应分级并单独启用后才能核对')


_MESSAGES = {
    'redirect':'官网要求跳转，请手动核对目标地址',
    'login':'官网要求登录，请在官方页面操作',
    'verify':'官网要求访问验证，请在官方页面操作',
    'limited':'当前访问受限，请在官网核对',
    'unknown':'未识别到官网页面标识，请手动核对',
    'timeout':'连接或读取超时，请稍后手动核对',
    'unavailable':'官网入口未能正常响应，请核对网络和官网地址',
}


def _result(state, code=0, *, sample='', error=''):
    return dict(level='connected' if sample else 'failed', stage='官网入口', checked=now(),
                sample=sample, error='' if sample else error or _MESSAGES[state], code=code, state=state)


def _address(site, url):
    # 只允许目录登记的精确主机。浏览器中的通行域、账户回调及带参地址不参与核对。
    try:
        scheme, host, port = net.origin(url)
        path = urlsplit(url).path or '/'
        if (scheme == 'https' and port == 443 and host in (site['host'], *site.get('roots',[]))
                and re.fullmatch(r'(?:[a-z0-9-]{1,63}\.)+[a-z][a-z0-9-]{1,62}',host)
                and not host.endswith(('.localhost','.local','.internal','.lan','.home.arpa'))
                and not any(c in url for c in '?#') and re.fullmatch(r'/(?!/)[a-zA-Z0-9_./~-]{0,384}',path)
                and not {'.','..'}.intersection(path.split('/'))):
            return host, path
    except (TypeError, ValueError):
        pass
    return None


class _PageHead(HTMLParser):
    """仅识别页头中的标题和站点标识。网页文字只存在于本次调用中。"""
    def __init__(self):
        super().__init__()
        self.title = False
        self.names = []
        self.refresh = False
        self.parked = False

    def handle_starttag(self, tag, attrs):
        if tag == 'title':
            self.title = True
        if tag == 'meta':
            meta = {k:(v or '') for k,v in attrs}
            if meta.get('http-equiv','').lower() == 'refresh':
                self.refresh = True
            field = (meta.get('property') or meta.get('name','')).lower()
            content = meta.get('content','')[:512]
            if field in ('og:title','og:site_name','application-name'):
                self.names.append(content)
            if field in ('description','og:description') and re.search(
                    r'domain.{0,80}(?:sale|parked|expired)|buy this domain|域名.{0,12}(?:出售|停放|转让|过期)',content,re.I):
                self.parked = True

    def handle_endtag(self, tag):
        if tag == 'title':
            self.title = False

    def handle_data(self, data):
        if self.title:
            self.names.append(data[:512])


_HEAD_LIMIT = 65536
_HEAD_END = re.compile(br'</head\b|<body\b|<main\b|<article\b', re.I)


def _read_head(response, deadline):
    # 部分官网不遵从 identity，压缩输入与展开后的页头分别限量。
    encoding = response.headers.get('content-encoding','identity').strip().lower()
    if (response.headers.get('content-type','').split(';')[0].strip().lower() not in ('text/html','application/xhtml+xml')
            or encoding not in ('identity','gzip')):
        return None
    decoder = zlib.decompressobj(16+zlib.MAX_WBITS) if encoding == 'gzip' else None
    remaining = _HEAD_LIMIT
    prefix = bytearray()
    for chunk in response.iter_raw():
        if time.monotonic() >= deadline:
            raise TimeoutError
        # 使用实际收到的分片，遇到短页头也不为凑满缓冲区额外读取下一片。
        start = max(0,len(prefix)-12)
        part = chunk[:remaining]
        remaining -= len(part)
        try:
            prefix.extend(decoder.decompress(part,_HEAD_LIMIT-len(prefix)) if decoder else part)
        except zlib.error:
            return None
        end = _HEAD_END.search(prefix,start)
        if end or not remaining or len(prefix) >= _HEAD_LIMIT:
            if end:
                del prefix[end.start():]
            break
    match = re.search(br"""charset\s*=\s*["']?([\w-]+)""", response.headers.get('content-type','').encode()+prefix[:2048], re.I)
    charset = match[1].lower().decode() if match else 'utf-8'
    if charset == 'ks_c_5601-1987':
        charset = 'euc-kr'
    if charset not in ('utf-8','gb18030','gbk','gb2312','big5','shift_jis','euc-kr'):
        charset = 'utf-8'
    head = _PageHead()
    try:
        head.feed(prefix.decode(charset,errors='replace'))
        head.close()
    except (ValueError,AssertionError):
        return None
    return head


# 目录展示名可能是译名。各站的本地品牌只对对应的内置 ID 生效。
_BRANDS = {
    'alphapolis': 'アルファポリス', 'booklive': 'ブックライブ', 'british-lib': 'British Library', 'cbeta': 'CBETA',
    'cervantes': 'Biblioteca Virtual Miguel de Cervantes', 'changdu': '暢讀書城',
    'cite': '城邦讀書花園', 'cloud-hk': '香港公共圖書館', 'cmoa-light': 'コミックシーモア', 'creaders': '九歌文學',
    'crown': '皇冠讀樂網', 'ctext': '中國哲學書電子化計劃', 'doab': 'Directory of Open Access Books',
    'duread': '首页读者', 'everystar': 'エブリスタ', 'gangan': 'ガンガンONLINE', 'ganganmanga': 'マンガUP', 'gongu': '공유마당',
    'han-aladin': '알라딘', 'han-britg': '브릿G', 'han-brunch': '브런치', 'han-buks': '한국의 지식콘텐츠',
    'han-kl': '한국고전종합DB', 'han-naver': '네이버웹소설', 'han-yes24': '예스24', 'handian': '漢典古籍', 'heiyan': '黑岩网',
    'hongxiu': '红袖读书', 'joara': '조아라', 'jp-dokusyo': '日本近代文学館', 'jp-kadobun': 'カドブン',
    'jp-kimi': 'ポプラキミノベル', 'jp-ndl': '国立国会図書館デジタルコレクション', 'jp-tugikuru': 'ツギクル',
    'jump': '少年ジャンプ＋', 'kadokawa': '台灣角川', 'kakao': '카카오페이지', 'kakuyomu': 'カクヨム',
    'kmas': '만화규장각', 'korea-cartoon': '대한민국정책브리핑', 'korean-archives': '국립중앙도서관',
    'macaudata': '澳門虛擬圖書館', 'mrblue': '미스터블루', 'mrblue-comic': '미스터블루', 'munpia': '문피아',
    'naver-series': '네이버시리즈', 'naver-series-comic': '네이버시리즈', 'naver-webtoon': '네이버웹툰',
    'ntpc-river': '新北市政府高灘地', 'sf': 'SF轻小说', 'shuqi': '书旗网', 'siyuetian': '四月天小说',
    'tadu': '塔读小说', 'taiwan-literature': '國立臺灣文學館', 'taiwan-ncl': '臺灣華文電子書庫',
    'tokyo-sogensha': 'Web東京創元社', 'twedition': '台灣雲端書庫', 'udn-story': '琅琅原創',
    'walker': 'コミックウォーカー', 'young-han': '문학광장', 'zhulang': '逐浪网',
}


def _fold(name):
    return re.sub(r'[\W_]+','',unicodedata.normalize('NFKC',name).casefold())


def _identify(site, head, code):
    if not head:
        return _result('unknown',code)
    if head.refresh:
        return _result('redirect',code)
    if head.parked:
        return _result('unavailable',code)
    names = ' '.join(head.names).casefold()
    if re.search(r'captcha|just a moment|checking your browser|security check|verify you are|安全验证|人机验证|访问验证|安全检查',names):
        return _result('verify',code)
    if re.search(r'\b(?:log[ -]?in|sign[ -]?in)\b|登录|登入|登錄|ログイン|로그인',names):
        return _result('login',code)
    if re.search(r'access denied|forbidden|访问受限|拒绝访问|too many requests',names):
        return _result('limited',code)
    if re.search(r'\bfor sale\b|domain.{0,80}(?:sale|parked|expired)|buy this domain|domain parking|域名.{0,12}(?:出售|停放|转让|过期)|'
                 r'\b(?:404|not found|bad gateway|service unavailable)\b|网站维护|暂停访问|找不到页面',names):
        return _result('unavailable',code)
    if all(re.fullmatch(r'(?:https?://)?(?:[\w-]+\.)+[\w-]+/?',name.strip(),re.I) for name in head.names):
        return _result('unknown',code)
    folded = [_fold(name) for name in head.names]
    labels = [_fold(site['name']),_fold(_BRANDS.get(site['id'],''))]
    labels.extend(s.replace('-','') for s in site['host'].split('.')[:-1] if len(s)>=4 and
                  s not in ('book','books','comic','comics','read','reader','novel','manga','library','online'))
    if any(label and label in title for title in folded for label in labels):
        return _result('page',code,sample='官网页头含平台标识，未核对登录或阅读能力')
    return _result('unknown',code)


def _probe(site, method, guard):
    url = 'https://'+site['host']+site.get('path','/')
    headers = {'User-Agent':'GlowCatReader/0.2.10', 'Accept':'text/html,application/xhtml+xml',
               'Accept-Encoding':'identity'}
    deadline = time.monotonic()+10
    seen = set()
    code = 0
    try:
        with httpx.Client(trust_env=False, verify=True, follow_redirects=False,
                          limits=httpx.Limits(max_connections=1,max_keepalive_connections=0)) as client:
            for _ in range(3):
                target = _address(site,url)
                if not target or target in seen:
                    return _result('redirect' if seen else 'unavailable',code)
                host, path = target
                if seen:
                    if re.search(r'/(?:login|signin|sign-in|passport)(?:[/.]|$)',path,re.I):
                        return _result('login',code)
                    if re.search(r'/(?:verify|captcha|challenge)(?:[/.]|$)',path,re.I):
                        return _result('verify',code)
                seen.add(target)
                guard()
                try:
                    ip = net.resolve_host(host,443,False,builtin_https=True)
                except ValueError:
                    return _result('unavailable',error='官网域名解析失败或网络地址不在允许的范围内')
                guard()
                remaining = deadline-time.monotonic()
                if remaining <= 0:
                    return _result('timeout')
                # 每次跳转都重新固定 IP 和 TLS 主机名，绝不转发响应下发的会话。
                client.cookies.clear()
                pinned = httpx.URL('https://'+host+path).copy_with(host=ip)
                with client.stream(method,pinned,headers=dict(headers,Host=host),
                                   timeout=min(remaining,5),extensions={'sni_hostname':host}) as response:
                    guard()
                    code = response.status_code
                    if code in (408,504) or time.monotonic()>=deadline:
                        return _result('timeout',code)
                    if response.headers.get('cf-mitigated','').lower()=='challenge':
                        return _result('verify',code)
                    if 300 <= code < 400:
                        location = response.headers.get('location','')
                        if method=='HEAD' or code not in (301,302,303,307,308) or not location:
                            return _result('redirect',code)
                        try:
                            url = urljoin(url,location)
                        except ValueError:
                            return _result('redirect',code)
                        continue
                    if code in (401,407):
                        return _result('login',code)
                    if code in (403,429,451):
                        return _result('limited',code)
                    if not 200 <= code < 300:
                        return _result('unavailable',code)
                    if method=='HEAD':
                        return _result('unknown',code,sample='仅收到官网响应头，未读取或核对页面')
                    return _identify(site,_read_head(response,deadline),code)
            return _result('redirect',code)
    except (httpx.TimeoutException,TimeoutError):
        return _result('timeout',code)
    except (httpx.HTTPError,httpx.InvalidURL,OSError,UnicodeError):
        return _result('unavailable')


def register(app, store):
    slots = threading.BoundedSemaphore(3)

    @app.post('/api/platforms/check')
    def check(data: PlatformCheck, request: Request, response: Response):
        response.headers['Cache-Control'] = 'private, no-store'
        site = _catalog().get(data.id)
        if not site or request.query_params:
            raise ValueError('请从内置平台目录选择一个官网入口')
        method = _permission(store,site,data.generation)

        def guard():
            if _permission(store,site,data.generation) != method:
                raise ValueError('分级选项已变化，请重新核对')

        if not slots.acquire(blocking=False):
            return _result('limited',error='已有多个入口正在核对，请稍后再试')
        try:
            result = _probe(site,method,guard)
            guard()
            return result
        finally:
            slots.release()
