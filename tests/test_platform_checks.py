"""官网入口核对的本机样例。域名解析和传输均替代，不接触浏览器、用户库或真实网站。"""
from datetime import datetime
import gzip
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx

from inkdesk.app import create_app
from inkdesk import platform_checks as checks


def answers(ip):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (ip,443))]


class Sample(httpx.SyncByteStream):
    def __init__(self, body):
        self.body = body
        self.read = False

    def __iter__(self):
        self.read = True
        if self.body is None:
            raise AssertionError('不应读取该响应的数据')
        yield self.body if isinstance(self.body,bytes) else self.body.encode()


class PlatformChecks(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.dns = self.enterContext(patch.object(socket,'getaddrinfo',return_value=answers('93.184.216.34')))
        self.transport = self.enterContext(patch.object(httpx.HTTPTransport,'handle_request',autospec=True))
        self.app = create_app(root/'library')
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.key = 'qidian'
        self.adult = next(s['id'] for s in checks._catalog().values() if s['rating']=='adult')
        self.generation = self.app.state.store.generation()
        self.path = '/api/platforms/check'

    def check(self, key=None, **extra):
        data = {'generation':self.generation,'id':key or self.key,**extra}
        return self.client.post(self.path,json=data)

    def prefs(self, settings=None, platforms=None):
        values = {'inkdesk.privacy':settings or {},'inkdesk.platforms':platforms or {}}
        result = self.client.post('/api/preferences',json={'items':values,'generation':self.generation})
        self.assertTrue(result.is_success)

    def reply(self, code=200, body=None, **headers):
        return httpx.Response(code,headers={'content-type':'text/html',**headers},stream=Sample(body))

    def expect(self, state, code, key=None, *, connected=False):
        response = self.check(key)
        self.assertEqual(response.status_code,200)
        self.assertIn('no-store',response.headers['cache-control'])
        data = response.json()
        self.assertEqual(set(data),{'level','state','stage','checked','code','sample','error'})
        self.assertEqual((data['level'],data['state'],data['code'],data['stage']),
                         ('connected' if connected else 'failed',state,code,'官网入口'))
        self.assertTrue(datetime.fromisoformat(data['checked']).tzinfo)
        self.assertEqual(bool(data['sample']),connected)
        self.assertEqual(bool(data['error']),not connected)
        for marker in ('https:', 'SAMPLE_EXTERNAL', 'qidian.com', '93.184.216.34'):
            self.assertNotIn(marker,response.text)
        return data

    def test_idle_catalog_and_preferences_never_issue_requests_or_enable_an_entry(self):
        catalog = checks._catalog()
        self.assertGreaterEqual(len(catalog),200)
        for item in catalog.values():
            path = item.get('path','/')
            self.assertEqual(checks._address(item,'https://'+item['host']+path),(item['host'],path))
        self.assertEqual(self.client.get(self.path).status_code,405)
        before = self.client.get('/api/preferences').json()
        self.dns.assert_not_called()
        self.transport.assert_not_called()
        self.transport.return_value = self.reply(body='<title>起点中文网 · SAMPLE_EXTERNAL</title>')
        self.expect('page',200,connected=True)
        self.assertEqual(self.client.get('/api/preferences').json(),before)

    def test_frozen_app_reads_only_the_packaged_catalog(self):
        root = self.app.state.store.root
        (root/'platforms.json').write_text('[{"id":"sample"}]',encoding='utf-8')
        checks._catalog.cache_clear()
        self.addCleanup(checks._catalog.cache_clear)
        with patch.object(sys,'frozen',True,create=True), patch.object(checks,'__file__',str(root/'platform_checks.py')):
            self.assertEqual(checks._catalog(),{'sample':{'id':'sample'}})

    def test_invalid_foreign_inputs_and_generation_cannot_touch_network(self):
        for args in ({'id':'custom-sample'},{'id':'https://SAMPLE_EXTERNAL.test'},
                     {'url':'SAMPLE_EXTERNAL'},{'query':'SAMPLE_EXTERNAL'},{'id':['SAMPLE_EXTERNAL']},
                     {'id':'qidian,fanqie'},{'generation':'other'}):
            response = self.check(**args)
            self.assertIn(response.status_code,(400,422))
            self.assertNotIn('SAMPLE_EXTERNAL',response.text)
        self.assertEqual(self.client.post(self.path+'?other=yes',json={'id':self.key,'generation':self.generation}).status_code,400)
        self.prefs({'localOnly':True})
        self.assertEqual(self.check().status_code,400)
        self.dns.assert_not_called()
        self.transport.assert_not_called()

    def test_unreadable_privacy_blocks_platform_checks_before_dns(self):
        self.prefs({'localOnly': True})
        for raw in ('{"localOnly":', '[]', '{"localOnly":"false"}', '{"works":{"sample":{"hideCover":1}}}',
                    '{"ratings":{"platform:qidian":null}}', b'\xff\x80'):
            with self.subTest(raw=raw):
                with self.app.state.store.transaction(self.generation) as db:
                    db.execute("UPDATE user_preferences SET value=? WHERE key='inkdesk.privacy'", (raw,))
                body = self.client.get('/api/preferences').json()
                self.assertEqual(body['invalid'], ['inkdesk.privacy'])
                self.assertNotIn('inkdesk.privacy', body['items'])
                self.assertEqual(self.check().status_code, 400)
        self.dns.assert_not_called()
        self.transport.assert_not_called()

    def test_restricted_sites_require_all_permissions_and_only_use_head(self):
        key = self.adult
        for privacy, platforms in (
            ({},{}), ({'showAdult':True},{}), ({'ratings':{'platform:'+key:'general'}},{'allowed':[key]}),
            ({'showAdult':True},{'allowed':[key]}),
            ({'showAdult':True},{'allowed':[key],'confirmed':[key],'hidden':[key]}),
            ({'showAdult':True,'ratings':{'platform:'+self.key:'adult'}},{'allowed':[self.key]}),
            ({'showAdult':True},{'allowed':[key],'hidden':'bad'}),
            ({'showAdult':True,'localOnly':True},{'allowed':[key]}),
        ):
            self.prefs(privacy,platforms)
            self.assertEqual(self.check(key).status_code,400)
        settings = {'ratings':{'platform:'+self.key:'adult'},'showAdult':True}
        self.prefs(settings)
        self.assertEqual(self.check().status_code,400)
        self.transport.assert_not_called()
        self.dns.assert_not_called()
        for id_ in (self.key,key):
            self.prefs(settings,{'allowed':[id_],'confirmed':[id_],'hidden':[]})
            self.transport.return_value = self.reply()
            result = self.expect('unknown',200,id_,connected=True)
            self.assertIn('仅收到官网响应头',result['sample'])
            self.assertEqual(self.transport.call_args.args[1].method,'HEAD')

    def test_network_uses_pinned_ip_with_host_sni_and_exact_catalog_path(self):
        key = next(k for k,v in checks._catalog().items() if v.get('path') and v['rating']!='adult')
        site = checks._catalog()[key]
        self.transport.return_value = self.reply(body='<meta property="og:site_name" content="'+site['name']+'">')
        self.expect('page',200,key,connected=True)
        self.dns.assert_called_once_with(site['host'],443,type=socket.SOCK_STREAM)
        transport,req = self.transport.call_args.args
        self.assertEqual((req.method,req.url.scheme,req.url.host,req.url.path,req.url.query),
                         ('GET','https','93.184.216.34',site['path'],b''))
        self.assertEqual(req.headers['host'],site['host'])
        self.assertEqual(req.extensions['sni_hostname'],site['host'])
        self.assertTrue(transport._pool._ssl_context.check_hostname)
        self.assertTrue(all(0 < time <= 5 for time in req.extensions['timeout'].values()))
        for h in ('cookie','authorization','referer','proxy-authorization'):
            self.assertNotIn(h,req.headers)

    def test_local_addresses_fail_and_verified_builtin_mapping_is_permitted(self):
        for ip in ('127.0.0.1','192.168.1.1','169.254.169.254','198.18.0.9'):
            self.dns.return_value = answers(ip)
            with patch.object(checks.net,'_mapped_route',return_value=False):
                self.expect('unavailable',0)
        self.transport.assert_not_called()
        with patch.object(checks.net,'_mapped_route',return_value=True):
            self.transport.return_value = self.reply(body='<title>起点中文网</title>')
            self.expect('page',200,connected=True)
            self.assertEqual(self.transport.call_args.args[1].url.host,'198.18.0.9')

    def test_only_exact_catalog_redirects_are_followed_without_cookies(self):
        for location in ('http://www.qidian.com/home','https://www.qidian.com:8443/home',
                         'https://outside.example.org/','//qidian.com.other.example.org/',
                         'https://a.qidian.com/','https://127.0.0.1/','/home?q=SAMPLE_EXTERNAL',
                         'https://SAMPLE_EXTERNAL@www.qidian.com/','/home#SAMPLE_EXTERNAL'):
            self.transport.return_value = self.reply(302,location=location)
            self.expect('redirect',302)
        self.assertEqual(self.transport.call_count,9)
        self.assertEqual(self.dns.call_count,9)
        self.transport.reset_mock()
        self.transport.side_effect = [
            self.reply(302,location='/home',**{'set-cookie':'demo=SAMPLE_EXTERNAL; Path=/'}),
            self.reply(301,location='https://qidian.com/portal'),
            self.reply(200,'<title>起点中文网</title>')]
        self.expect('page',200,connected=True)
        calls = [c.args[1] for c in self.transport.call_args_list]
        self.assertEqual([req.url.path for req in calls],['/','/home','/portal'])
        self.assertEqual(calls[-1].extensions['sni_hostname'],'qidian.com')
        self.assertTrue(all('cookie' not in req.headers for req in calls))

    def test_each_redirect_rechecks_resolution_and_preference_changes(self):
        self.dns.side_effect = [answers('93.184.216.34'),answers('10.0.0.5')]
        self.transport.return_value = self.reply(302,location='/next')
        self.expect('unavailable',0)
        self.transport.assert_called_once()
        self.dns.side_effect = None
        def revoke(_, request):
            self.prefs({'localOnly':True})
            return self.reply(302,location='/no')
        self.transport.side_effect = revoke
        self.assertEqual(self.check().status_code,400)
        self.assertEqual(self.transport.call_count,2)

    def test_login_challenge_and_blank_or_parked_pages_never_claim_a_usable_home_page(self):
        cases = (
            (200,'<title>登录 · 起点中文网</title>',{},'login'),
            (200,'<title>Just a moment...</title>',{},'verify'),
            (200,'<title>qidian.com is for sale</title>',{},'unavailable'),
            (200,'<title>域名已停放 起点中文网</title>',{},'unavailable'),
            (200,'<meta http-equiv="Refresh" content="0;url=other"><title>起点中文网</title>',{},'redirect'),
            (200,'<title>Welcome</title><body>起点中文网</body>',{},'unknown'),
            (200,'',{},'unknown'),
            (200,None,{'content-type':'image/png'},'unknown'),
            (200,None,{'content-encoding':'br'},'unknown'),
            (200,b'bad gzip',{'content-encoding':'gzip'},'unknown'),
            (200,None,{'cf-mitigated':'challenge'},'verify'),
            (301,None,{'location':'/login'},'login'),
            (302,None,{'location':'/captcha'},'verify'),
            (401,None,{},'login'),(403,None,{},'limited'),(429,None,{},'limited'),
            (504,None,{},'timeout'),(404,None,{},'unavailable'),
        )
        for code,body,headers,state in cases:
            with self.subTest(code=code, expected=state):
                self.transport.return_value = self.reply(code,body,**headers)
                self.expect(state,code)

    def test_body_and_excess_data_are_not_consumed_or_echoed(self):
        class HeaderOnly(httpx.SyncByteStream):
            def __iter__(self):
                yield '<head><title>起点中文网 · SAMPLE_EXTERNAL</title></head>'.encode()
                raise AssertionError('没有在页头结束处停止')
        class HugeHead(httpx.SyncByteStream):
            def __iter__(self):
                yield b' ' * checks._HEAD_LIMIT
                raise AssertionError('没有在读取上限处停止')
        self.transport.return_value = httpx.Response(200,headers={'content-type':'text/html'},stream=HeaderOnly())
        self.expect('page',200,connected=True)
        self.transport.return_value = httpx.Response(200,headers={'content-type':'text/html'},stream=HugeHead())
        self.expect('unknown',200)
        self.transport.return_value = self.reply(200,'<title>起点中文网</title>'.encode('gbk'),
                                                 **{'content-type':'text/html; charset=gbk'})
        self.expect('page',200,connected=True)

    def test_failures_do_not_expose_details_or_retry_and_redirects_have_a_limit(self):
        self.transport.side_effect = httpx.ReadTimeout('SAMPLE_EXTERNAL')
        self.expect('timeout',0)
        self.transport.assert_called_once()
        self.transport.side_effect = httpx.ConnectError('SAMPLE_EXTERNAL')
        self.expect('unavailable',0)
        self.assertEqual(self.transport.call_count,2)
        self.transport.side_effect = [self.reply(302,location='/p'+str(i)) for i in range(3)]
        self.expect('redirect',302)
        self.assertEqual(self.transport.call_count,5)

    def test_inflight_rating_change_blocks_any_page_data_before_it_is_read(self):
        def restrict(_, request):
            self.prefs({'ratings':{'platform:'+self.key:'adult'},'showAdult':True},{'allowed':[self.key]})
            return self.reply(200)
        self.transport.side_effect = restrict
        self.assertEqual(self.check().status_code,400)
        self.transport.assert_called_once()

    def test_bounded_parallel_checks_do_not_start_extra_dns_or_wait_in_queue(self):
        import threading
        from concurrent.futures import ThreadPoolExecutor
        started = threading.Barrier(4,timeout=10)
        release = threading.Event()

        def hold(_, request):
            started.wait()
            if not release.wait(10):
                raise AssertionError('检查未按时退出')
            return self.reply(200,'<title>起点中文网</title>')

        self.transport.side_effect = hold
        with ThreadPoolExecutor(max_workers=3) as pool:
            calls = [pool.submit(self.check) for _ in range(3)]
            try:
                started.wait()
                self.expect('limited',0)
                self.assertEqual((self.dns.call_count,self.transport.call_count),(3,3))
            finally:
                release.set()
            for future in calls:
                self.assertEqual(future.result().json()['state'],'page')
        self.transport.side_effect = None
        self.transport.return_value = self.reply(200,'<title>起点中文网</title>')
        self.expect('page',200,connected=True)

    def test_deadline_applies_to_redirects_and_responding_servers(self):
        current = [0]
        def slow_redirect(_, request):
            current[0] += 12
            return self.reply(302,location='/new')
        self.transport.side_effect = slow_redirect
        with patch.object(checks,'time') as clock:
            clock.monotonic.side_effect = lambda: current[0]
            self.expect('timeout',302)
        self.assertEqual((self.dns.call_count,self.transport.call_count),(1,1))

    def test_bare_domain_and_parking_metadata_are_not_accepted_as_a_home_page(self):
        self.transport.return_value = self.reply(200,'<title>www.qidian.com</title>')
        self.expect('unknown',200)
        self.transport.return_value = self.reply(200,'<title>起点中文网</title><meta name="description" content="This domain is for sale">')
        self.expect('unavailable',200)

    def test_localized_brand_matches_only_its_own_site_and_never_overrides_a_gate(self):
        for key, brand in (('sf','ＳＦ轻小说'),('ctext','中國哲學書電子化計劃'),
                           ('naver-series','네이버 시리즈'),('kakuyomu','カクヨム'),
                           ('british-lib','British Library'),('walker','コミックウォーカー')):
            with self.subTest(id=key):
                self.transport.return_value = self.reply(200,'<title>'+brand+'</title>')
                self.expect('page',200,key,connected=True)
                self.transport.return_value = self.reply(200,'<title>'+brand+'</title>')
                self.expect('unknown',200)
        self.transport.return_value = self.reply(200,'<title>カクヨム ログイン</title>')
        self.expect('login',200,'kakuyomu')
        self.transport.return_value = self.reply(200,'<title>네이버 시리즈</title>',**{'cf-mitigated':'challenge'})
        self.expect('verify',200,'naver-series')
        for key, name in (('bookshelf','All Books'),('nlc','首页'),('kakuyomu','カク</title><title>ヨム')):
            self.transport.return_value = self.reply(200,'<title>'+name+'</title>')
            self.expect('unknown',200,key)

    def test_large_style_block_before_the_brand_still_stops_at_body(self):
        prefix = b'<head><style>'+b' '*32768+b'</style>'
        self.transport.return_value = self.reply(200,prefix+b'<title>WebComics</title></head>')
        self.expect('page',200,'webcomics',connected=True)
        self.transport.return_value = self.reply(200,prefix+b'<body><title>WebComics</title>')
        self.expect('unknown',200,'webcomics')

    def test_streaming_gzip_enforces_compressed_and_expanded_limits(self):
        brand = '<title>晋江文学城</title>'.encode()
        headers = {'content-type':'text/html','content-encoding':'gzip'}

        class SplitGzip(httpx.SyncByteStream):
            def __iter__(self):
                content = gzip.compress(brand+b'</head>')
                yield content[:6]
                yield content[6:]
                raise AssertionError('已读到页头末尾，不应再读取第二部分')

        self.transport.return_value = httpx.Response(200,headers=headers,stream=SplitGzip())
        self.expect('page',200,'jjwxc',connected=True)
        oversize = gzip.compress(b' '*checks._HEAD_LIMIT+brand)
        self.transport.return_value = self.reply(200,oversize,**headers)
        self.expect('unknown',200,'jjwxc')
        # 一段很长的 gzip 文件注释不产生输出，也必须受原始字节上限约束。
        raw = bytearray(gzip.compress(brand))
        raw[3] |= 16
        raw[10:10] = b'x'*checks._HEAD_LIMIT+b'\0'
        self.transport.return_value = self.reply(200,bytes(raw),**headers)
        self.expect('unknown',200,'jjwxc')

    def test_legacy_korean_charset_and_localized_titles(self):
        # 服务端可能同时给出旧版 HTTP 字符集和若干互相冲突的页面声明。
        page = '<meta charset="euc-kr"><meta charset="utf-8"><title>예스24</title>'
        self.transport.return_value = self.reply(200,page.encode('euc-kr'),
                                                 **{'content-type':'text/html; charset=ks_c_5601-1987'})
        self.expect('page',200,'han-yes24',connected=True)
        self.transport.return_value = self.reply(200,'<title>首页 - 《读者》</title>')
        self.expect('page',200,'duread',connected=True)
        self.transport.return_value = self.reply(200,'<title>读者登录</title>')
        self.expect('login',200,'duread')
        self.transport.return_value = self.reply(200,'<title>ブックライブ</title>')
        self.expect('page',200,'booklive',connected=True)
        self.transport.return_value = self.reply(200,'<title>读者</title>')
        self.expect('unknown',200,'duread')
