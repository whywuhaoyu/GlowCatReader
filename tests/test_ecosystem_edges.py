"""仅用隔离书库和中性规则核对导入、订阅、目录匹配及阅读结果。"""
from contextlib import contextmanager
from io import BytesIO
import json
import unittest
from unittest.mock import patch

from PIL import Image

import test_online as fixture
import test_source_center as center
from inkdesk import comic_net_sources as net, novel_sources, source_feeds, source_rules


SITE = dict(kind='site', name='画刊', url='https://books.example.org/',
            rules=dict(search='/search', results='.//a', chapters='.//a', images='.//img'))
ALBUM = dict(fixture.RULE, bookSourceType=2, ruleContent={'content': '@css:section img'})
COMIC_RULES = '/comics/sources/rules'


class EcosystemTests(unittest.TestCase):
    setUp = fixture.OnlineTests.setUp
    fetch = fixture.OnlineTests.fetch
    save = fixture.OnlineTests.save
    post = fixture.OnlineTests.post
    get = fixture.OnlineTests.get
    denied = center.SourceTests.denied
    preferences = center.SourceTests.preferences
    feeds = center.SourceTests.feeds
    feed = center.SourceTests.feed
    check = center.SourceTests.check
    choose = center.SourceTests.choose

    def enable(self, rule, base=COMIC_RULES):
        key, = self.save(base+'/import', items=[dict(rule=rule, action='copy')])['saved']
        self.save(base+'/change', ids=[key], enabled=True, allow_download=True)
        return key

    def test_keywordless_legado_catalog_matches_only_its_titles_and_authors(self):
        self.site['/search'] += '<div class="result"><a href="/work2">晴日</a><b class="author">乙</b></div>'
        for comic in (False, True):
            base = COMIC_RULES if comic else '/novel-sources/rules'
            rules = ALBUM if comic else fixture.RULE
            fixed = dict(rules, searchUrl='/search?p={{page}}')
            key = self.enable(fixed, base)
            row = self.post(base+'/preview', content=json.dumps(fixed))[0]
            self.assertEqual((row['discovery'], row['paged']), ('catalog', True))
            url = base.removesuffix('/rules')+'/search'
            for term, expected in [('', ['样书', '晴日']), ('晴日', ['晴日']), ('甲', ['样书']), ('不存在', [])]:
                result = self.client.post('/api'+url, json={'source': key, 'query': term, 'page': 2})
                self.assertEqual(result.status_code, 200)
                items = result.json()['items'] if comic else result.json()
                self.assertEqual([item['title'] for item in items], expected)
                self.assertEqual(result.headers.get('X-GlowCat-Continue'), None if expected else '1')
                self.assertTrue(self.requests.call_args.args[1].endswith('/search?p=2'))
            # 原站真实搜索可能命中别名，不能对返回的相关作品再做一次字面量筛选。
            key = self.enable(dict(rules, searchUrl='/search?k={{ key }}'), base)
            result = self.post(url, source=key, query='别名')
            self.assertEqual(len(result['items'] if comic else result), 2)

    def test_native_catalog_follows_existing_html_and_json_extraction(self):
        self.site['/search'] = '<div><a href="/b">夜雨</a><a href="/c">日出</a></div>'
        key = self.enable(SITE)
        route = '/comics/sources/search'
        self.assertEqual([x['title'] for x in self.post(route, source=key, query='夜')['items']], ['夜雨'])
        self.assertEqual(self.post(route, source=key, query='不存在')['items'], [])
        self.site['/search'] = json.dumps({'hits':[{'title':'旅途', 'url':'/b'}]})
        spec = dict(SITE['rules'], format='json', results='hits', resultsTitle='title', resultsUrl='url')
        key = self.enable(dict(SITE, rules=spec))
        self.assertEqual(self.post(route, source=key, query='不存在')['items'], [])
        key = self.enable(dict(SITE, rules=dict(spec, search='/search?term={query}')))
        self.assertEqual(self.post(route, source=key, query='原站别名')['items'][0]['title'], '旅途')

    def test_import_and_feed_classify_invalid_or_ignored_fields_without_network(self):
        invalid = [dict(SITE, rules=dict(SITE['rules'], **change)) for change in (
            {'format':'yaml'}, {'results':' '}, {'chapters':''}, {'images':''}, {'search':''},
            {'reverse':'false'}, {'resultsTitle':True},
        )]
        ignored = dict(SITE, rules=dict(SITE['rules'], extraField='无效项'))
        explore = dict(ALBUM, exploreUrl='图册::/album', ruleExplore=dict(ALBUM['ruleSearch'], ignored='示例'))
        rows = self.post(COMIC_RULES+'/preview', content=json.dumps([*invalid, SITE, ignored, explore]))
        self.assertTrue(all(r.get('error') for r in rows[:-3]))
        self.assertEqual([bool(r.get('warnings')) for r in rows[-3:]], [False, True, True])
        self.assertNotIn('无效项', json.dumps(rows, ensure_ascii=False))
        self.denied(COMIC_RULES+'/import', items=[dict(rule=SITE),dict(rule=invalid[0])])
        self.assertEqual(self.post(COMIC_RULES+'/preview', content=json.dumps(SITE))[0]['duplicate'], False)
        self.denied('/comics/sources/save', **invalid[1])
        self.requests.assert_not_called()
        self.feed()
        report = self.check([*invalid, ignored])
        self.assertTrue(all(row['status']=='rejected' for row in report['items'][:-1]))
        self.assertTrue(report['items'][-1]['changes'])

    def test_feed_declared_id_rejected_then_restored_is_not_removed(self):
        self.feed()
        source = dict(fixture.RULE, glowId='stable')
        initial = self.check([source])
        saved, = self.choose(initial, 0)
        key = initial['items'][0]['key']
        blocked = dict(source, loginUrl='不可用示例')
        report = self.check([blocked])
        self.assertEqual([(r['key'],r['status']) for r in report['items']], [(key,'rejected')])
        self.assertNotIn('不可用示例', json.dumps(report, ensure_ascii=False))
        self.denied(self.feeds+'/apply', id=self.feed_id, keys=[key], revision=report['revision'])
        self.assertEqual(self.check([source])['items'][0]['status'], 'same')
        self.assertEqual(self.check([blocked, source])['items'][1]['status'], 'same')
        self.assertEqual(self.get(self.feeds)[0]['linked'], 1)
        self.preferences(ratings={saved:'adult'})
        self.assertFalse(self.check([blocked])['items'])
        self.preferences()
        removed = self.check([])
        self.assertEqual([(r['key'],r['status']) for r in removed['items']], [(key,'removed')])
        self.assertIn(saved.split(':')[1], {s['id'] for s in self.get('/novel-sources')})

    def test_feed_review_does_not_break_on_old_invalid_site(self):
        self.feed()
        good = source_feeds.snapshot(json.dumps([SITE, fixture.RULE]))
        good[0]['rule']['rules']['images'] = ''
        with self.app.state.store.transaction() as db:
            db.execute('UPDATE source_feeds SET snapshot=? WHERE id=?', (json.dumps(good), self.feed_id))
        report = self.save(self.feeds+'/review', id=self.feed_id)
        self.assertEqual([r['status'] for r in report['items']], ['rejected','new'])
        self.assertEqual(len(self.choose(report, 1)), 1)

    def test_clear_local_account_restores_only_public_rule_status(self):
        self.feed()
        source = dict(kind='opds', name='公共目录', url='https://books.example.org/f', glowId='test')
        key = self.choose(self.check([source]), 0)[0].split(':')[1]

        def visibility():
            row = next(s for s in self.get(COMIC_RULES) if s['id']==key)
            return row['exportable'], self.check([source])['items'][0]['status']

        def mock_save(root, config, new=None):
            net.credential_path(root, config).write_bytes(b'fixture')

        self.assertEqual(visibility(), (True, 'same'))
        with patch.object(net, 'credential', side_effect=mock_save):
            self.save('/comics/sources/save', **source, id=key, user='样本', enabled=False)
            self.assertEqual(visibility(), (False, 'edited'))
            self.save('/comics/sources/save', **source, id=key, clear=True, enabled=False)
            self.assertEqual(visibility(), (True, 'same'))
        self.assertEqual(len(self.post(COMIC_RULES+'/export', ids=[key])), 1)
        private = self.save('/comics/sources/save', name='本机目录', kind='opds',
                            url='https://books.example.org/other', lan=True, clear=True, enabled=False)
        self.assertFalse(self.post(COMIC_RULES+'/export', ids=[private['id']]))

    def test_short_chapter_title_does_not_turn_login_prompts_into_a_chapter(self):
        src = source_rules.normalize(fixture.RULE)
        for text in ('第一章 出海\n请登录后阅读', '第 2 章\n本章为付费章节', 'Chapter 1\nPlease sign in to read'):
            self.site['/a'] = '<article>'+text+'</article>'
            result = novel_sources.test(src, '样书')
            self.assertEqual((result['level'], result['stage']), ('connected','正文'))
        self.site['/a'] = '<article>第一章\n他对店员说，请先登录。\n灯一盏一盏地亮了。</article>'
        self.assertEqual(novel_sources.test(src, '样书')['level'], 'readable')

    def test_next_page_gate_never_becomes_an_offline_chapter(self):
        src = source_rules.normalize(fixture.RULE)
        self.site['/a'] = '<article>'+'行旅故事'*300+'</article><a class="next" href="/more">下页</a>'
        for notice in ('请完成验证码', '第二章\n请登录后阅读', '请先观看广告后解锁本章'):
            self.site['/more'] = '<article>'+notice+'</article>'
            with self.assertRaisesRegex(ValueError, '访问提示'):
                source_rules.body(src, 'https://books.example.org/a')
        self.site['/more'] = '<article>那块广告牌后面是一片海。</article>'
        self.assertTrue(source_rules.body(src, 'https://books.example.org/a').endswith('一片海。'))

    def test_clear_is_reverted_after_failed_store_commit(self):
        rule = dict(kind='opds', name='可公开目录', url='https://books.example.org/clear', enabled=False)
        source = self.save('/comics/sources/save', **rule)
        store = self.app.state.store
        path = net.credential_path(store.root, source)
        path.write_bytes(b'test-fixture')
        original = store.transaction

        @contextmanager
        def fail_commit(generation):
            with original(generation) as db:
                yield db
                self.assertFalse(path.exists())
                raise ValueError('模拟提交未完成')

        with patch.object(store, 'transaction', fail_commit), self.assertRaisesRegex(ValueError, '模拟提交'):
            self.app.state.comic_network.save(dict(rule, generation=self.generation, id=source['id'], clear=True))
        self.assertEqual(path.read_bytes(), b'test-fixture')
        self.assertEqual(self.post(COMIC_RULES+'/export', ids=[source['id']]), [])

    def test_legado_search_status_survives_shelving_until_overridden(self):
        for comic in (False, True):
            rule = ALBUM if comic else fixture.RULE
            base = '/comics/sources' if comic else '/novel-sources'
            add = base+'/add' if comic else '/online-books/add'
            for status, detail, expected in [('完结', '', True), ('連載中', '', False), ('未标注', '', None),
                                              ('连载', '完本', True), ('完结', '连载', False)]:
                self.site['/search'] = fixture.PAGE['/search'].replace('</div>', '<i>'+status+'</i></div>')
                self.site['/work'] = fixture.PAGE['/work']+'<strong>'+detail+'</strong>'
                key = self.enable(dict(rule, ruleSearch=dict(rule['ruleSearch'], bookStatus='i@text'),
                                       ruleBookInfo=dict(rule['ruleBookInfo'], bookStatus='strong@text')), base+'/rules')
                result = self.post(base+'/search', source=key, query='样书')
                item = (result['items'] if comic else result)[0]
                self.assertIs(item.get('finished'), {'完结': True, '连载': False, '連載中': False}.get(status))
                saved = self.save(add, source=key, item=item)['id']
                if comic:
                    self.assertEqual(self.get('/comics/detail/'+saved)['completed'], expected)
                else:
                    self.assertIs(self.get('/online-books/'+saved)['finished'], expected)

    def test_unfollow_while_checking_never_queues_new_episodes(self):
        key = self.enable(ALBUM)
        item = self.post('/comics/sources/search', source=key)['items'][0]
        comic = self.save('/comics/sources/add', source=key, item=item)['id']
        toggle = '/comics/updates/auto'
        self.post(toggle, id=comic, auto=True)
        first = self.get('/comics/detail/'+comic)['chapters'][0]['id']
        self.post('/comics/downloads', id=comic, chapters=[first])
        original = net.episodes

        def cancel_during_fetch(src, work):
            entries = original(src, work)
            self.save('/comics/edit', ids=[comic], favorite=False)
            return entries + [dict(url='https://books.example.org/new', title='第三章')]

        with patch.object(net, 'episodes', cancel_during_fetch):
            result = self.post('/comics/updates/check', id=comic)
        self.assertEqual(result, dict(added=1, errors=[]))
        self.assertIn('仅收藏', self.denied(toggle, id=comic, auto=True))
        self.assertFalse(self.get('/comics/updates')[0]['auto'])
        self.assertEqual([t['chapter_id'] for t in self.get('/comics/downloads')], [first])
        self.save('/comics/edit', ids=[comic], favorite=True)
        self.assertFalse(self.get('/comics/updates')[0]['auto'])

    def test_comic_legado_status_is_taken_from_the_book_only_at_first_add(self):
        for text, expected in [('已完结', 1), ('已完結', 1), ('連載中', 0), ('尚未标注', None)]:
            self.site['/work'] = fixture.PAGE['/work']+'<strong>'+text+'</strong>'
            saved = self.enable(dict(ALBUM, ruleBookInfo=dict(ALBUM['ruleBookInfo'], bookStatus='strong@text')))
            item = self.post('/comics/sources/search', source=saved)['items'][0]
            item['finished'] = True
            comic = self.save('/comics/sources/add', source=saved, item=item)['id']
            self.assertEqual(self.get('/comics/detail/'+comic)['completed'], expected)
            self.save('/comics/edit', ids=[comic], completed=0)
            self.site['/work'] = fixture.PAGE['/work']+'<strong>已完结</strong>'
            self.assertFalse(self.post('/comics/updates/check', id=comic)['errors'])
            self.assertEqual(self.get('/comics/detail/'+comic)['completed'], 0)

    def test_bad_remote_page_is_rejected_in_preview_reader_and_download(self):
        self.site['/a'] = '<section><img src="/real.png"><img src="/logo.png"></section>'
        self.site['/real.png'] = self.site['/logo.png'] = fixture.OnlineTests.png('white')
        key = self.enable(ALBUM)
        item = self.post('/comics/sources/search', source=key)['items'][0]
        self.post('/comics/sources/preview', source=key, item=item, sample=True)
        self.assertIn('占位图', self.denied('/comics/sources/preview', source=key, item=item, sample=True, page=1))
        comic = self.save('/comics/sources/add', source=key, item=item)['id']
        chapter = self.get('/comics/detail/'+comic)['chapters'][0]['id']
        self.post('/comics/network/prepare', chapter_id=chapter)
        route = '/api/comics/chapters/'+chapter+'/pages/'
        self.assertEqual(self.client.get(route+'0').status_code, 200)
        self.assertEqual(self.client.get(route+'1').status_code, 400)
        self.post('/comics/downloads', id=comic, chapters=[chapter])
        network = self.app.state.comic_network
        with self.assertRaisesRegex(ValueError, '占位图'):
            network._download(*network._claim_download())
        self.assertFalse(self.get('/comics/detail/'+comic)['chapters'][0]['downloaded'])
        self.assertEqual(self.get('/comics/downloads')[0]['done'], 1)
        self.assertEqual(self.client.get(route+'0').status_code, 200)

    def test_one_pixel_indicator_and_real_small_image(self):
        self.site['/a'] = '<section><img src="/normal.png"></section>'
        key = self.enable(ALBUM)
        item = self.post('/comics/sources/search', source=key)['items'][0]
        for size, valid in [((1,1),False), ((8,12),True)]:
            buf = BytesIO()
            Image.new('RGB', size, 'white').save(buf, 'PNG')
            self.site['/normal.png'] = buf.getvalue()
            submit = self.post if valid else self.denied
            submit('/comics/sources/preview', source=key,item=item,sample=True)
