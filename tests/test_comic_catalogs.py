"""用隔离书库和模拟网页核对公开漫画的检索、目录、解码及在线权限。"""
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from PIL import Image

from inkdesk import comic_catalogs, comic_net_sources as net, source_rules
from inkdesk.app import create_app


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.pages = {}

        def request(src, url, *args, **kwargs):
            value = self.pages[urlsplit(url).path]
            return value if isinstance(value, bytes) else value.encode()

        self.fetch = self.enterContext(patch.object(net, 'request', side_effect=request))

    def test_builtin_rules_keep_static_limits_and_imported_search(self):
        self.assertEqual(len(net.BUILTINS), len(net.BUILTIN_MAP))
        # 仅限内置作者在发布页明确许可复制的原版。其他旧目录与导入规则仍按在线权限处理。
        licences = {'turnoff': 'CC BY-NC-SA 4.0', 'ludicrital': 'CC0 1.0', 'nose-ears': 'CC BY-SA 3.0',
                    'greysky': 'CC BY-SA 4.0', 'floraverse': 'CC BY-SA 4.0'}
        self.assertEqual({s['id'] for s in comic_catalogs.CATALOGS if s['allow_download']}, set(licences))
        for src in comic_catalogs.CATALOGS:
            with self.subTest(key=src['id']):
                self.assertIs(src['allow_download'], src['id'] in licences)
                if src['allow_download']:
                    self.assertIn(licences[src['id']], src['note'])
                self.assertNotIn(src['kind'], net.SERIES)
                if src['kind'] == 'legado':
                    cleaned = source_rules.normalize(src['rules'], comic=True)
                    for field in ('url', 'domains', 'rules'):
                        self.assertEqual(cleaned[field], src[field])
        xkcd = net.BUILTIN_MAP['xkcd-en']
        self.assertEqual(net.discover(xkcd, 'RANDALL')[0]['title'], 'XKCD')
        self.assertEqual(net.discover(xkcd, '不存在的作品'), [])
        self.fetch.assert_not_called()
        # 导入的同类型规则仍按自己的搜索地址查询，不能因同名或同类而成为专用适配器。
        raw = dict(xkcd['rules'], searchUrl='/find?q={{key}}',
                   ruleSearch=dict(bookList='a', name='text', bookUrl='href'))
        imported = source_rules.normalize(raw, comic=True)
        self.pages['/find'] = '<a href="/other">命中内容</a>'
        self.assertEqual(net.discover(imported, 'a b')[0]['title'], '命中内容')
        self.assertEqual(self.fetch.call_args.args[1], 'https://xkcd.com/find?q=a%20b')
        self.pages['/other'] = '<div id="comic"><img src="https://imgs.xkcd.com.example.org/p.png"></div>'
        with self.assertRaisesRegex(ValueError, '域名'):
            net.image_urls(xkcd, dict(url='https://xkcd.com/other', mode='legado'))

    def test_import_same_address_never_writes_builtin(self):
        app = create_app(Path(self.enterContext(TemporaryDirectory())) / 'test-library')
        client = TestClient(app)
        generation = app.state.store.generation()
        base = '/api/comics/sources/rules'
        src = net.BUILTIN_MAP['xkcd-en']

        def save(action, name, **binding):
            rule = dict(src['rules'],bookSourceName=name)
            body = dict(generation=generation,items=[dict(rule=rule,action=action,**binding)])
            response = client.post(base+'/import',json=body)
            self.assertEqual(response.status_code,200)
            return response.json()['saved']

        self.assertEqual(save('skip','跳过'),[])
        self.assertEqual(save('update','不能覆盖内置'),[])
        custom = save('copy','自定义')
        self.assertEqual(len(custom),1)
        self.assertNotEqual(custom[0],src['id'])
        rule = dict(src['rules'], bookSourceName='自定义更新')
        preview = client.post(base+'/preview', json=dict(content=json.dumps(rule))).json()[0]
        self.assertEqual([t['id'] for t in preview['targets']], custom)
        for invalid in ({}, dict(target_id=src['id'], target_revision=preview['target_revision'])):
            response = client.post(base+'/import', json=dict(generation=generation,
                items=[dict(rule=rule, action='update', **invalid)]))
            self.assertEqual(response.status_code, 400)
        self.assertEqual(save('update','自定义更新', target_id=custom[0],
                              target_revision=preview['target_revision']), custom)
        rows = {s['id']:s for s in client.get(base).json()}
        self.assertEqual(rows[src['id']]['name'],src['name'])
        self.assertEqual(rows[custom[0]]['name'],'自定义更新')
        self.assertFalse(rows[custom[0]]['enabled'])

    def test_free_chapters_require_both_flags_and_ignore_paid_work(self):
        src = net.BUILTIN_MAP['comicutopia']
        self.pages['/category/lang/zh-CN'] = """
            <a href="/comic/work"><span class="name">漫画样本</span></a>
            <a href="/comic/lenientlymanagedcellxiaohuangmao"><img alt="无公开章节"></a>
            """
        self.pages['/category/lang/en'] = '<a href="/comic/other"><img alt="另外一部"></a>'
        self.assertEqual([i['language'] for i in net.discover(src)], ['简体中文','英文'])
        self.pages['/comic/work'] = """
            <div class="text"><span data-i18n="comic_author">作者</span>：示例作者</div>
            <a class="chapter-item" href="/chapter/1" data-vip="0" data-cion="0" data-name="第一话">1 15P</a>
            <a class="chapter-item" href="/chapter/2" data-vip="1" data-cion="0" data-name="会员"></a>
            <a class="chapter-item" href="/chapter/3" data-vip="0" data-cion="1" data-name="付费"></a>
            <a class="chapter-item" href="/chapter/4" data-vip="0" data-name="未知"></a>
            <a class="chapter-item" href="/chapter/5" data-vip="0" data-cion="0" data-name="第五话"></a>"""
        self.assertEqual([i['title'] for i in net.discover(src)], ['漫画样本', '另外一部'])
        items = net.discover(src, '样本')
        self.assertEqual(len(items), 1)
        chapters = net.episodes(src, items[0])
        self.assertEqual(items[0]['author'], '示例作者')
        self.assertEqual([c['title'] for c in chapters], ['第一话', '第五话'])
        self.pages['/chapter/1'] = '<img src="/ad.png"><img src="/attachment/chapter/001.jpg">'
        self.assertEqual(net.image_urls(src, chapters[0]), [src['url'] + 'attachment/chapter/001.jpg'])

    def test_code2048_reverses_after_pagination_and_skips_about(self):
        src = net.BUILTIN_MAP['code2048']
        self.pages['/'] = '<a class="nav-link" href="/series/demo">系列</a>'
        self.pages['/series/demo'] = """
            <a class="text-dark" href="/post/b">下篇</a>
            <a class="text-dark" href="/post/about">简介</a>
            <a href="/series/demo/page/2/">Next</a>"""
        self.pages['/series/demo/page/2/'] = '<a class="text-dark" href="/post/a">上篇</a>'
        chapters = net.episodes(src, net.discover(src)[0])
        self.assertEqual([c['title'] for c in chapters], ['上篇', '下篇'])

    def test_bh3_only_accepts_matching_official_links(self):
        src = net.BUILTIN_MAP['bh3']
        self.pages['/book/app/'] = """
            <a href="javascript:enterBookApp('主线','/book/app/1001')"></a>
            <a href="javascript:enterBookApp('番外', '/book/app/1004')"></a>
            <a href="javascript:enterBookApp('外站','https://example.org')"></a>
            <a href="javascript:enterBookApp('拼接','/book/app/1001');other()"></a>"""
        self.pages['/book/app/1001'] = """
            <a href="javascript:enterBookRead('开始阅读','/book/app/1001/1')"></a>
            <a href="javascript:enterBookRead('后篇','/book/app/1001/2')"><img src="/chapter_cover/b.png"></a>
            <a href="javascript:enterBookRead('错书','/book/app/1004/1')"><img src="/chapter_cover/c.png"></a>
            <a href="javascript:enterBookRead('前篇','/book/app/1001/1')"><img src="/chapter_cover/a.png"></a>"""
        self.assertEqual([i['title'] for i in net.discover(src)], ['主线', '番外'])
        chapters = net.episodes(src, net.discover(src, '主线')[0])
        self.assertEqual([c['title'] for c in chapters], ['前篇', '后篇'])
        for url in ('https://example.org/book/app/1001', src['url'] + '1001?redirect=1'):
            with self.assertRaises(ValueError):
                net.episodes(src, dict(url=url))
        base = 'https://act-webstatic.mihoyo.com/new_static_v2/comic/book/'
        for path in ('1001/2/0001.jpg', '1001/1/../../other.jpg', '1001/1/0001.jpg?token=test'):
            self.pages['/book/app/1001/1'] = f'<img class="comic_img" src="{base}{path}">'
            with self.assertRaises(ValueError):
                net.image_urls(src, chapters[0])
        valid = base + '1001/1/0001.jpg'
        self.pages['/book/app/1001/1'] = f'<img class="comic_img" data-original="{valid}" src="blank.gif">'
        self.assertEqual(net.image_urls(src, chapters[0]), [valid])

    def test_detector_shelf_and_reader_use_same_pages_without_download_rights(self):
        self.pages['/manga_fgo3/'] = """
            <a href="comic02.html"><img alt="最新話"></a>
            <a href="comic02.html"><img alt="第02話"></a>
            <a href="comic01.html"><img alt="第01話"></a>"""
        self.pages['/manga_fgo3/comic01.html'] = '<p class="comic"><img src="/page.png"></p>'
        self.pages['/page.png'] = b'not an image'
        app = create_app(Path(self.enterContext(TemporaryDirectory())) / 'test-library')
        client = TestClient(app)
        generation = app.state.store.generation()
        source = '/api/comics/sources'
        sid = 'fgo'
        catalog = {s['id']:s for s in client.get(source + '/rules').json()}
        self.assertTrue(catalog[sid]['builtin'])
        self.assertFalse(catalog[sid]['enabled'])

        def test():
            return client.post(source + '/rules/test', json=dict(source=sid)).json()

        self.assertEqual(test()['level'], 'connected')
        data = BytesIO()
        Image.new('RGB', (9, 12)).save(data, 'PNG')
        self.pages['/page.png'] = data.getvalue()
        self.assertEqual(test()['level'], 'readable')
        change = dict(generation=generation, ids=[sid], enabled=True)
        self.assertEqual(client.post(source + '/rules/change', json=change).status_code, 200)
        self.assertEqual(client.post(source + '/rules/change', json=dict(change, allow_download=True)).status_code, 400)
        item = client.post(source + '/search', json=dict(source=sid)).json()['items'][0]
        added = client.post(source + '/add', json=dict(source=sid, item=item)).json()
        self.assertEqual(added['added'], 2)
        key = added['id']
        detail = client.get('/api/comics/detail/' + key).json()
        self.assertTrue(detail['favorite'])
        self.assertEqual([c['title'] for c in detail['chapters']], ['第01話', '第02話'])
        chapter = detail['chapters'][0]['id']
        self.assertEqual(client.get(f'/api/comics/chapters/{chapter}/pages/0').content, data.getvalue())
        self.assertEqual(client.post('/api/comics/downloads', json=dict(id=key)).status_code, 400)
