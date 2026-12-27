"""本地中性样本覆盖来源范围、静态发现、订阅及恢复后明确授权。"""
import ipaddress
import json
import socket
import unittest
from unittest.mock import patch

import test_online as fixtures
from inkdesk import comic_net_sources as net, source_rules, source_policy, novel_sources


class SourceTests(unittest.TestCase):
    setUp = fixtures.OnlineTests.setUp
    fetch = fixtures.OnlineTests.fetch
    add = fixtures.OnlineTests.add
    get = fixtures.OnlineTests.get
    post = fixtures.OnlineTests.post
    save = fixtures.OnlineTests.save
    rules = '/novel-sources/rules'
    feeds = '/source-feeds'

    def denied(self, path, **data):
        response = self.client.post('/api'+path, json=dict(generation=self.generation, **data))
        self.assertEqual(response.status_code,400,response.text[:120])
        return response.json()['detail']

    def preferences(self, **data):
        self.save('/preferences', items={'inkdesk.privacy':data})

    def test_different_sections_same_domain_and_real_category_page(self):
        rule = dict(fixtures.RULE, glowRating='teen',glowLanguage='中文',glowGenres=['寓言','古典'],
                    exploreUrl='作品::/fiction?p={{page}}\n随笔::/essay',ruleExplore=fixtures.RULE['ruleSearch'])
        package = [rule,fixtures.RULE,dict(fixtures.RULE, searchUrl='/other?q={{key}}'),fixtures.RULE]
        rows = self.post(self.rules+'/preview',content=json.dumps(dict(sources=package)))
        self.assertEqual([r['duplicate'] for r in rows],[False,False,False,True])
        self.assertEqual(rows[0]['categories'],['作品','随笔'])
        saved = self.save(self.rules+'/import',items=[dict(rule=r['rule']) for r in rows])
        self.assertEqual(len(saved['saved']),3)
        key = saved['saved'][0]
        self.save(self.rules+'/change',ids=[key],enabled=True)
        self.site['/fiction'] = self.site['/search']
        results = self.post('/novel-sources/search',source=key,page=3,category='作品')
        self.assertEqual(results[0]['genres'],['寓言','古典'])
        self.assertEqual(results[0]['rating'],'teen')
        self.assertTrue(self.requests.call_args.args[1].endswith('/fiction?p=3'))
        self.denied('/novel-sources/search',source=key,category='不存在')
        for value in ['目录::https://else.example.org/', '目录::/bad?token=test', '项::@js:bad', '项::/a\n项::/b']:
            with self.assertRaises(ValueError):
                source_rules.normalize(dict(rule,exploreUrl=value))

    def test_purpose_confirmed_enable_and_mixed_bulk_are_distinct(self):
        sources = self.save(self.rules+'/import',items=[
            dict(rule=dict(fixtures.RULE,glowRating='adult')),dict(rule=dict(fixtures.RULE,searchUrl='/normal'))
        ])['saved']
        key = sources[0]
        self.denied(self.rules+'/change', ids=[key],enabled=True,adult_confirmed=True)
        self.preferences(showAdult=True, ratings={'novel:'+key:'general'})
        self.denied(self.rules+'/change',ids=sources,enabled=True,adult_confirmed=True)
        self.denied(self.rules+'/change',ids=[key],enabled=True)
        self.assertFalse(any(s['enabled'] for s in self.get('/novel-sources') if s['id'] in sources))
        self.save(self.rules+'/change',ids=[key],enabled=True,adult_confirmed=True)
        for purpose in ['search','discovery','random']:
            self.denied('/novel-sources/search', source=key,purpose=purpose)
        self.requests.assert_not_called()
        private = self.post('/novel-sources/search',source=key,purpose='private')
        self.assertEqual(private[0]['rating'],'adult')
        self.preferences(showAdult=True,search=True)
        self.assertTrue(self.post('/novel-sources/search',source=key,query='样书'))
        self.preferences(showAdult=False)
        self.requests.reset_mock()
        self.denied('/novel-sources/search',source=key,purpose='private')
        self.requests.assert_not_called()
        self.save(self.rules+'/change',ids=[key],enabled=False)
        self.preferences(showAdult=True)
        self.denied(self.rules+'/change',ids=[key],enabled=True)

    def test_local_only_blocks_trials_import_urls_downloads_and_automatic_checks(self):
        self.add()
        self.save(self.path+'/follow',enabled=True)
        self.preferences(localOnly=True)
        self.requests.reset_mock()
        self.denied(self.rules+'/preview',url='https://catalog.example.org/rules')
        self.denied(self.rules+'/test',source=self.src)
        self.denied(self.rules+'/try',rule=fixtures.RULE)
        self.denied('/online-books/downloads/queue',book_id=self.book['id'],scope='all')
        self.assertEqual(self.library.check(),{'added':0,'errors':[]})
        self.requests.assert_not_called()
        self.assertTrue(self.get(self.path)['follow'])

    def test_private_work_filtered_in_normal_search_and_mixed_result_rating(self):
        key=self.add()
        self.preferences(works={key:{'private':True,'hideCover':True}})
        response = self.client.post('/api/novel-sources/search', json=dict(source=self.src,query='样书'))
        self.assertEqual(response.json(), [])
        self.assertEqual(response.headers.get('X-GlowCat-History'), 'omit')
        self.assertEqual(response.headers.get('X-GlowCat-Continue'), '1')
        self.assertTrue(self.post('/novel-sources/search',source=self.src,query='样书',purpose='private'))
        self.assertFalse(source_policy.visible_result({'rating':'adult'},
                        dict(rating='unknown',language='未知',genres=[]),{},'search'))
        result=dict(rating='adult',cover_url='not-loaded')
        self.assertTrue(source_policy.visible_result(result,dict(rating='unknown',language='未知',genres=[]),
                        {'showAdult':True,'search':True},'search'))
        self.assertNotIn('cover_url',result)

    def standby(self):
        key = self.save(self.rules+'/import', items=[{'rule':fixtures.RULE}])['saved'][0]
        self.save(self.rules+'/change', ids=[key], enabled=True, allow_download=True)
        item = self.post('/novel-sources/search', source=key, query='样书')[0]
        return dict(source=key,item=item)

    def test_trial_is_transient_and_transfers_only_the_verified_chapter(self):
        data = self.standby()
        info = self.save('/novel-sources/detail', **data)
        first, last = info['chapters']
        self.denied('/novel-sources/trial', **data,chapter_id='0'*64)
        self.requests.reset_mock()
        trial = self.save('/novel-sources/trial', **data,chapter_id=first['id'])
        self.assertIn('下一页内容',trial['text'])
        self.assertEqual(len(self.requests.call_args_list),2)
        self.assertEqual(self.get('/online-books')['items'],[])
        self.assertEqual(self.get('/online-books/downloads'),[])
        book = self.save('/online-books/add', **data)
        self.requests.reset_mock()
        path='/online-books/'+book['id']+'/chapters/'
        self.assertEqual(self.get(path+'0')['text'],trial['text'])
        self.requests.assert_not_called()
        self.assertEqual(self.get(path+'1')['text'],'第二章内容')
        self.assertTrue(self.requests.called)
        self.assertFalse(any(row['downloaded'] for row in book['chapters']))
        self.assertNotEqual(first['id'],last['id'])

    def test_trial_rejects_changed_source_on_hide_and_wrong_book(self):
        data = self.standby()
        first = self.save('/novel-sources/detail', **data)['chapters'][0]['id']
        self.preferences(localOnly=True)
        self.requests.reset_mock()
        self.denied('/novel-sources/trial', **data,chapter_id=first)
        self.requests.assert_not_called()
        self.preferences(localOnly=False)
        self.site['/work2'] = '<h1>另一作品</h1><a href="/toc2">目录</a>'
        self.denied('/novel-sources/trial',source=data['source'],item=dict(data['item'],url='https://books.example.org/work2'),chapter_id=first)
        self.assertEqual(self.get('/online-books')['items'],[])

    def test_mixed_source_rating_survives_add_and_blocks_external_access(self):
        data = self.standby()
        data['item']['rating']='adult'
        self.denied('/novel-sources/detail',**data)
        self.preferences(showAdult=True)
        book = self.save('/online-books/add',**data)
        self.assertEqual(book['rating'],'adult')
        path='/online-books/'+book['id']
        self.save(path+'/follow', enabled=True)
        self.preferences(showAdult=False, works={book['id']:{'rating':'general'}})
        self.assertEqual(self.get(path)['rating'],'adult')
        self.assertEqual(self.post('/novel-sources/search',source=data['source'],query='样书'),[])
        self.requests.reset_mock()
        self.assertEqual(self.client.get('/api'+path+'/chapters/0').status_code,400)
        self.denied('/online-books/downloads/queue',book_id=book['id'],scope='all')
        self.assertEqual(self.library.check(),{'added':0,'errors':[]})
        self.requests.assert_not_called()

    def test_personal_rating_checked_on_each_network_operation(self):
        key=self.add()
        self.preferences(works={key:{'rating':'adult'}})
        self.requests.reset_mock()
        self.assertEqual(self.client.get('/api'+self.path+'/chapters/0').status_code,400)
        self.denied('/online-books/downloads/queue',book_id=key,scope='all')
        self.assertEqual(self.library.check(),{'added':0,'errors':[]})
        self.requests.assert_not_called()
        self.preferences(showAdult=True,works={key:{'rating':'adult'}})
        self.assertIn('分段',self.get(self.path+'/chapters/0')['text'])

    def test_comic_work_rating_on_results_shelf_updates_queue_and_pages(self):
        self.site['/a'] = '<section><img data-src="/p.png"></section>'
        self.site['/p.png'] = fixtures.OnlineTests.png('blue')
        rule = dict(fixtures.RULE,bookSourceType=2,ruleContent={'content':'@css:section img@data-src'})
        source = self.save('/comics/sources/rules/import',items=[dict(rule=rule)])['saved'][0]
        self.save('/comics/sources/rules/change',ids=[source],enabled=True,allow_download=True)
        item = self.post('/comics/sources/search',source=source)['items'][0]
        item['rating']='adult'
        self.denied('/comics/sources/add',source=source,item=item)
        self.preferences(showAdult=True)
        target = self.save('/comics/sources/add',source=source,item=item)['id']
        chapter = self.get('/comics/detail/'+target)['chapters'][0]['id']
        self.assertEqual(self.get('/comics')['items'][0]['rating'],'adult')
        self.assertEqual(self.get('/comics/updates')[0]['rating'],'adult')
        response = self.client.post('/api/comics/sources/search', json=dict(source=source,query='样书'))
        self.assertEqual(response.json()['items'], [])
        self.assertEqual(response.headers.get('X-GlowCat-History'), 'restricted')
        self.assertEqual(response.headers.get('X-GlowCat-Continue'), '1')
        self.requests.reset_mock()
        self.assertEqual(self.client.get('/api/comics/cover/'+target).status_code,400)
        self.requests.assert_not_called()
        self.preferences()
        self.denied('/comics/downloads',id=target,chapters=[chapter])
        self.assertEqual(self.client.get('/api/comics/chapters/'+chapter+'/pages/0').status_code,400)
        self.assertEqual(self.app.state.comic_network.check(),{'added':0,'errors':[]})
        self.requests.assert_not_called()
        self.preferences(showAdult=True)
        self.assertEqual(self.client.get('/api/comics/chapters/'+chapter+'/pages/0').content,self.site['/p.png'])
        self.assertEqual(self.post('/comics/downloads',id=target,chapters=[chapter])['count'],1)
        self.assertEqual(self.get('/comics/downloads')[0]['rating'],'adult')

    def test_native_comic_metadata_survives_preview_share_update_and_subscription(self):
        from inkdesk import source_feeds
        route = '/comics/sources/rules'
        row = dict(name='分级示例',kind='opds',url='https://catalog.example.org/books',
                   glowRating='adult',glowLanguage='中文',glowGenres=['旅行', '短篇','旅行'])
        preview = self.post(route+'/preview',content=json.dumps(row))[0]
        self.assertEqual(preview['rating'],'adult')
        self.assertEqual(preview['genres'],['旅行','短篇'])
        self.assertTrue(self.post(route+'/preview',content=json.dumps(dict(row,glowRating='无效')))[0]['error'])
        sid = self.save(route+'/import',items=[dict(rule=preview['rule'])])['saved'][0]
        self.denied(route+'/change',ids=[sid],enabled=True)
        exported = self.post(route+'/export',ids=[sid])[0]
        self.assertEqual(exported['glowRating'],'adult')
        remote = source_feeds.snapshot(json.dumps([exported]))[0]
        self.assertEqual((remote['rating'],remote['rule']['glowLanguage']),('adult','中文'))
        self.save('/comics/sources/save',id=sid,kind='opds',name='重命名',enabled=False,url=row['url'])
        self.denied(route+'/change',ids=[sid],enabled=True)
        self.assertEqual(self.post(route+'/export',ids=[sid])[0]['glowRating'],'adult')
        self.requests.assert_not_called()

    def test_preview_rechecks_detail_rating_before_and_after_transfer(self):
        data = self.standby()
        self.preferences(showAdult=True)
        original = novel_sources.book_info
        def marked(src,item):
            info,toc,root=original(src,item)
            return dict(info, rating='adult'),toc,root
        with patch.object(novel_sources,'book_info',side_effect=marked):
            details = self.save('/novel-sources/detail',**data)
            chapter = details['chapters'][0]['id']
            self.assertEqual(details['rating'],'adult')
            self.preferences(showAdult=False)
            self.requests.reset_mock()
            self.denied('/novel-sources/trial',chapter_id=chapter,**data)
            self.requests.assert_not_called()
            self.preferences(showAdult=True)
            def hide(*_):
                self.preferences(showAdult=False)
                return '样本段落'
            with patch.object(novel_sources,'content',side_effect=hide):
                self.denied('/novel-sources/trial',chapter_id=chapter,**data)
            self.assertIsNone(self.library.preview_chapter)

    def test_updates_preserve_last_success_and_redact_hidden_titles(self):
        key = self.add()
        self.save(self.path+'/follow',enabled=True)
        self.preferences(works={key:{'private':True}})
        first = self.get(self.path)['checked']
        with patch.object(novel_sources,'chapters',side_effect=ValueError('暂时无法读取目录')):
            errors = self.library.check()['errors']
        self.assertTrue(errors)
        self.assertNotIn(self.book['title'],str(errors))
        self.assertEqual(self.get(self.path)['last_success'],first)
        original = novel_sources.book_info
        def changed(src,item):
            info,toc,root=original(src,item)
            return dict(info,rating='adult',finished=True),toc,root
        with patch.object(novel_sources,'book_info',side_effect=changed):
            self.library.check()
        self.assertEqual(self.get(self.path)['rating'],'adult')
        self.requests.reset_mock()
        self.assertEqual(self.library.check(),{'added':0,'errors':[]})
        self.requests.assert_not_called()

    def test_stale_and_empty_generation_rejected_and_feed_form_redacted(self):
        marker='测试内容不可回显'
        invalid = self.client.post('/api/source-feeds/save',json=dict(generation=self.generation,
                  name='中性订阅',url=[marker]))
        self.assertEqual(invalid.status_code,422)
        self.assertNotIn(marker,invalid.text)
        ids = [r['id'] for r in self.get('/novel-sources')]
        for path,body in [(self.rules+'/order',dict(ids=ids)),(self.rules+'/change',dict(ids=ids[:1],enabled=False)),
                          (self.rules+'/import',dict(items=[dict(rule=fixtures.RULE)])),
                          (self.feeds+'/save',dict(name='示例',url='https://catalog.example.org/items')),
                          ('/comics/sources/save',dict(kind='opds',name='示例',url='https://catalog.example.org/books'))]:
            for generation in ('','old-generation'):
                with self.subTest(path=path,generation=generation):
                    response = self.client.post('/api'+path,json=dict(generation=generation,**body))
                    self.assertIn(response.status_code,(400,409,422))
        self.assertEqual(self.get(self.feeds),[])
        self.requests.assert_not_called()

    def test_long_static_catalog_preserves_rows_after_100(self):
        self.site['/search'] = ''.join('<div class="result"><a href="/w%d">作品 %d</a></div>' % (i,i) for i in range(131))
        rule = fixtures.RULE
        key = self.save(self.rules+'/import', items=[{'rule':rule}])['saved'][0]
        self.save(self.rules+'/change', ids=[key],enabled=True)
        rows = self.post('/novel-sources/search', source=key,query='样书')
        self.assertEqual(len(rows),131)
        self.assertEqual(rows[100]['title'],'作品 100')
        self.assertEqual(rows[-1]['title'],'作品 130')

    def test_denied_edit_does_not_write_private_configuration(self):
        row = dict(kind='opds',url='https://catalog.example.org/books',name='样例',enabled=False,glowRating='adult')
        saved = self.save('/comics/sources/save',**row)
        with patch.object(net,'credential') as write:
            self.denied('/comics/sources/save',**dict(row,id=saved['id'],enabled=True,clear=True))
            write.assert_not_called()
        self.assertFalse(next(src for src in self.get('/comics/sources/rules') if src['id']==saved['id'])['enabled'])

    def test_only_shareable_sources_are_exported_in_batches(self):
        ids = [self.save('/comics/sources/save',kind='opds',url=url,name='样例',enabled=False)['id']
               for url in ('https://catalog.example.org/books','https://catalog.example.org:8090/books')]
        rows = [row for row in self.get('/comics/sources/rules') if row['id'] in ids]
        self.assertEqual([row['exportable'] for row in rows],[True,False])
        self.assertEqual(len(self.post('/comics/sources/rules/export',ids=ids)),1)

    def test_trial_and_link_preview_stop_network_on_changed_preferences(self):
        sent = []
        def interrupted(src, url, *args, **kwargs):
            src['_guard']()
            sent.append(url)
            self.preferences(localOnly=True)
            with self.assertRaisesRegex(ValueError, '仅本地'):
                src['_guard']()
            if url.endswith('/public'):
                return json.dumps(fixtures.RULE).encode()
            return b'<html></html>'
        self.requests.side_effect = interrupted
        for path, body in (
            (self.rules+'/try', dict(rule=fixtures.RULE)),
            ('/comics/sources/rules/try', dict(rule=dict(fixtures.RULE,bookSourceType=2))),
            (self.rules+'/preview',dict(url='https://catalog.example.org/public')),
            ('/comics/sources/load',dict(url='https://catalog.example.org/public')),
        ):
            with self.subTest(path=path):
                self.preferences()
                sent.clear()
                self.assertIn('仅本地',self.denied(path,**body))
                self.assertEqual(len(sent), 1)

    def test_health_rejects_replaced_rule_and_preserves_last_check(self):
        self.add()
        def replaced(src, query):
            src['_guard']()
            self.save(self.rules+'/change',ids=[self.src],enabled=False)
            with self.assertRaisesRegex(ValueError, '来源已更改'):
                src['_guard']()
            return dict(level='readable',stage='正文',error='',sample='旧目录')
        with patch.object(novel_sources, 'test', side_effect=replaced):
            self.assertIn('更新',self.denied(self.rules+'/test',source=self.src,query='样书'))
        with self.app.state.store.read() as db:
            self.assertIsNone(db.execute('SELECT 1 FROM source_tests WHERE id=?',(self.src,)).fetchone())

    def test_outstanding_search_and_update_do_not_outlive_source(self):
        key = self.add()
        def replace(*args, **kwargs):
            self.save(self.rules+'/change',ids=[self.src],enabled=False)
            return [dict(url='https://example.org/stale',title='失效结果')]
        with patch.object(novel_sources,'search',side_effect=replace):
            self.denied('/novel-sources/search',source=self.src,query='样书')
        self.save(self.rules+'/change',ids=[self.src],enabled=True)
        with self.app.state.store.transaction() as db:
            db.execute("UPDATE online_books SET checked='',error='' WHERE id=?",(key,))
        def obsolete(*args):
            replace()
            raise ValueError('旧配置的失败')
        with patch.object(novel_sources,'book_info',side_effect=obsolete):
            self.library.check(key)
        with self.app.state.store.read() as db:
            self.assertEqual(tuple(db.execute('SELECT checked,error FROM online_books WHERE id=?',(key,)).fetchone()), ('',''))

    def test_unaccepted_feed_comparison_and_direct_retarget_never_destroy_old_binding(self):
        self.feed()
        source = dict(glowId='original',name='春天',kind='direct',url='https://catalog.example.org/spring.pdf')
        self.check([source])
        revision = dict(source,name='春季画册')
        change = self.check([revision])
        pending = change['items'][0]
        self.assertEqual(pending['status'], 'new')
        self.assertIn('上次未采用', pending['changes'])
        self.assertEqual(pending['comparison'],[dict(label='名称',before='春天',after='春季画册')])
        initial, = self.choose(change,0)
        key = initial.split(':')[1]
        with self.app.state.store.transaction() as db:
            db.execute("""INSERT INTO comic_volumes(id,source_id,item,status,updated)
                          VALUES('pending',?,?,'paused','')""", (key,json.dumps({'title':'春天'})))
        changed = dict(revision,url='https://catalog.example.org/summer.pdf')
        self.assertIn('另建',self.denied('/comics/sources/save',id=key,**changed))
        diff = self.check([changed])
        self.assertEqual(diff['items'][0]['status'],'copy')
        fresh, = self.choose(diff,0)
        self.assertNotEqual(initial,fresh)
        sources = {s['id']:s for s in self.get('/comics/sources')}
        self.assertEqual(sources[key]['url'], revision['url'])
        self.assertEqual(sources[fresh.split(':')[1]]['url'], changed['url'])

    def test_account_change_pauses_and_revokes_download_and_stales_previous_access(self):
        src = dict(kind='opds',name='自有目录',url='https://catalog.example.org/reading',enabled=True)
        key = self.save('/comics/sources/save',**src)['id']
        route = '/comics/sources/rules/change'
        self.save(route,ids=[key],allow_download=True)
        renamed = self.save('/comics/sources/save',**dict(src,id=key,name='我的目录'))
        self.assertTrue(renamed['allow_download'])
        netlib = self.app.state.comic_network
        with patch.object(net,'credential',return_value={}):
            for edits in ({'user':'样本甲'}, {'clear':True}):
                previous = netlib.source(key)
                with self.app.state.store.transaction() as db:
                    db.execute("""INSERT OR REPLACE INTO comic_volumes(id,source_id,item,status,updated)
                                  VALUES('pending',?,'{}','running','')""",(key,))
                saved = self.save('/comics/sources/save',**src,id=key,**edits)
                self.assertFalse(saved['allow_download'])
                self.assertNotIn('user', saved)
                with self.assertRaisesRegex(ValueError,'更改'):
                    previous['_guard']()
                with self.app.state.store.read() as db:
                    self.assertEqual(db.execute("SELECT status FROM comic_volumes WHERE id='pending'").fetchone()[0],'paused')

    def test_fragment_only_page_variable_cannot_repeat_the_first_page(self):
        src = source_rules.normalize(dict(fixtures.RULE, searchUrl='/search#p={{page}}',
                                          exploreUrl='文学::/fiction#p={{page}}'))
        self.assertFalse(source_policy.metadata(src, 'novel')['paged'])
        self.assertFalse(source_policy.metadata(src, 'comic')['paged'])
        for section in ('', '文学'):
            self.assertEqual(source_rules.search(dict(src, _category=section), page=2), [])
        self.requests.assert_not_called()

    def test_novel_end_marker_is_respected_even_if_results_are_all_hidden(self):
        self.save(self.rules+'/change', ids=['wikisource', 'gutenberg-zh'], enabled=True)
        path = '/novel-sources/search'
        self.assertGreater(len(self.post(path, source='wikisource')), 24)
        self.assertEqual(self.post(path, source='wikisource', page=2), [])
        first = self.post(path, source='gutenberg-zh')
        self.assertTrue(first[0]['has_next'])
        last = self.post(path, source='gutenberg-zh', query='23850')
        self.assertFalse(last[0]['has_next'])
        with patch.object(source_policy, 'visible_result', return_value=False):
            for term, hint in [('', '1'), ('23850', None)]:
                response = self.client.post('/api'+path, json=dict(source='gutenberg-zh', query=term))
                self.assertEqual(response.json(), [])
                self.assertEqual(response.headers.get('X-GlowCat-Continue'), hint)
        self.requests.assert_not_called()

    def test_comic_next_page_keeps_filtered_search_and_stops_at_the_last_page(self):
        from inkdesk import comic_islieb

        self.save('/comics/sources/rules/change', ids=['xkcd', 'islieb'], enabled=True)
        def search(source, term, page, hint):
            response = self.client.post('/api/comics/sources/search', json=dict(source=source, query=term, page=page))
            self.assertEqual(response.json()['error'], '')
            self.assertEqual(response.headers.get('X-GlowCat-Continue'), hint)
            return response.json()['items']

        base = net.BUILTIN_MAP['xkcd']['url']
        sample = {base: '<a href="/comic?lg=cn&id=13">[13] 茶</a><a href="?lg=cn&page=2">末页</a>',
                  base+'?lg=cn&page=2': '<a href="/comic?lg=cn&id=11">[11] 山</a>'}
        self.requests.side_effect = lambda src, url: sample[url].encode()
        self.assertFalse(search('xkcd', '山', 1, '1'))
        hit, = search('xkcd', '山', 2, '0')
        self.assertIn('山', hit['title'])
        self.assertFalse(search('xkcd', '茶', 2, '0'))
        self.assertTrue(search('islieb', '2026 年选集', 1, '0'))
        with patch.object(comic_islieb, '_posts', side_effect=[([], 20), ([], 2)]) as posts:
            self.assertFalse(search('islieb', 'comic', 1, '1'))
            self.assertFalse(search('islieb', 'comic', 2, '0'))
            self.assertEqual([call.kwargs['offset'] for call in posts.call_args_list], [0, 20])

    def test_single_gutenberg_chapter_keeps_its_complete_license_when_disabled(self):
        from inkdesk import novel_gutenberg
        sid = 'gutenberg-zh'
        self.save(self.rules+'/change',ids=[sid],enabled=True)
        item = self.post('/novel-sources/search',source=sid,query='23850')[0]
        base = item['url']
        rows = {base+'?part=1':('第一回','第一回正文'), base+'?part=2':('第二回','第二回正文'),
                novel_gutenberg.license_url(base):('原版完整许可','中性样本 · 原版署名和完整许可')}
        with patch.object(novel_gutenberg,'_load',return_value=rows):
            book = self.save('/online-books/add',source=sid,item=item)
            cid = book['chapters'][0]['id']
            key = book['id']
            self.save('/online-books/downloads/queue',book_id=key,scope='selected',ids=[cid])
            self.assertTrue(self.library.run_one())
            self.assertFalse(self.library.run_one())
        self.save(self.rules+'/change',ids=[sid],enabled=False)
        self.requests.reset_mock()
        path = '/online-books/'+key+'/chapters/'
        self.assertEqual(self.get(path+'0')['text'],'第一回正文')
        self.assertEqual(self.get(path+'2')['text'],'中性样本 · 原版署名和完整许可')
        self.assertEqual(self.client.get('/api'+path+'1').status_code,400)
        self.requests.assert_not_called()

    def test_personal_catalog_filters_names_and_separates_opds_navigation(self):
        base = 'https://reader.example.org/catalog'
        direct = dict(kind='direct', url=base+'/one.pdf', name='群岛图集')
        self.assertFalse(net.discover(direct, '空白'))
        self.assertEqual(len(net.discover(direct,'群岛')),1)
        self.assertEqual(len(net.discover(direct,'')),1)
        self.site['/catalog'] = """<feed>
        <entry><title>雾港</title><link type="application/atom+xml" href="/f1"/></entry>
        <entry><title>兰花</title><link type="application/pdf" href="/a.pdf" rel="acquisition"/></entry>
        <link rel="next" href="/page2"/></feed>"""
        opds = dict(kind='opds', url=base, name='我的目录')
        self.assertEqual(len(net.discover(opds)), 3)
        self.assertEqual([i['title'] for i in net.discover(opds,'兰花')], ['兰花','下一页'])
        self.assertEqual([i['title'] for i in net.discover(opds,'雾港')], ['雾港','下一页'])
        self.assertTrue(all(i.get('next_page') for i in net.discover(opds,'我的目录')))
        self.site['/catalog'] = """<multistatus>
        <response><href>/冷杉</href><collection/></response>
        <response><href>/渡口.cbz</href></response></multistatus>"""
        dav = dict(kind='webdav', url=base, name='自有文件')
        self.assertEqual(len(net.discover(dav)), 2)
        self.assertEqual(net.discover(dav,'兰花'), [])
        self.assertEqual([i['title'] for i in net.discover(dav,'渡')],['渡口.cbz'])

    def feed(self):
        self.url = 'https://catalog.example.org/public'
        self.feed_id = self.save(self.feeds+'/save',name='测试目录',url=self.url,frequency='weekly')['id']
        self.assertTrue(self.get(self.feeds)[0]['due'])
        self.requests.assert_not_called()

    def check(self, rows):
        self.site['/public']=json.dumps(rows)
        self.save(self.feeds+'/check',id=self.feed_id)
        return self.save(self.feeds+'/review',id=self.feed_id)

    def choose(self, diff, *indexes):
        return self.save(self.feeds+'/apply',id=self.feed_id,revision=diff['revision'],
                         keys=[diff['items'][i]['key'] for i in indexes])['saved']

    def test_mixed_feed_selective_revision_stable_identity_and_remote_removal(self):
        self.feed()
        rule = dict(fixtures.RULE,glowId='book')
        comic = dict(fixtures.RULE,bookSourceType=2,glowId='image')
        diff = self.check([rule,comic,dict(rule,loginUrl='unsafe')])
        self.assertEqual([r['status'] for r in diff['items']],['new','new','rejected'])
        first,second = self.choose(diff,0,1)
        self.assertTrue(first.startswith('novel:') and second.startswith('comic:'))
        key = first.split(':')[1]
        self.assertFalse(next(s for s in self.get('/novel-sources') if s['id']==key)['enabled'])
        self.save(self.rules+'/change',ids=[key],enabled=True,allow_download=True)
        changed = dict(rule,bookSourceName='目录甲',glowRating='teen',imageDomains=['img.example.org'])
        diff = self.check([changed])
        self.assertEqual([r['status'] for r in diff['items']],['changed','removed'])
        self.assertTrue({'图片域名','内容分级','将暂停访问','将撤回离线授权'} <= set(diff['items'][0]['changes']))
        changes = {d['label']:d for d in diff['items'][0]['comparison']}
        self.assertEqual(changes['内容分级']['after'], '青少年')
        self.assertEqual(changes['图片域名']['after'], 'img.example.org')
        self.assertNotIn('rule', diff['items'][0])
        self.assertEqual(self.choose(diff,0),[first])
        self.denied(self.feeds+'/apply',id=self.feed_id,revision=diff['revision'],keys=[diff['items'][0]['key']])
        self.assertEqual(self.check([changed])['items'][0]['status'],'same')
        other = self.check([dict(changed,bookSourceUrl='https://other.example.org/')])
        self.assertEqual(other['items'][0]['status'],'copy')
        self.assertNotEqual(self.choose(other,0),[first])
        self.save(self.feeds+'/unlink',id=self.feed_id)
        self.assertFalse(self.get(self.feeds))
        self.assertTrue(any(s['id']==key for s in self.get('/novel-sources')))
        self.assertTrue(any(s['id']==second.split(':')[1] for s in self.get('/comics/sources/rules')))

    def test_feed_review_respects_previous_and_personal_rating(self):
        self.feed()
        regular = dict(fixtures.RULE, glowId='a')
        restricted = dict(regular, glowRating='adult')
        self.assertFalse(self.check([restricted])['items'])
        self.preferences(showAdult=True)
        first = self.choose(self.check([restricted]),0)[0]
        diff = self.check([regular])
        self.assertEqual(diff['items'][0]['rating'], 'adult')
        self.preferences(showAdult=False)
        self.assertFalse(self.save(self.feeds+'/review', id=self.feed_id)['items'])
        self.denied(self.feeds+'/apply', id=self.feed_id, revision=diff['revision'], keys=[diff['items'][0]['key']])
        self.preferences(showAdult=True)
        self.assertEqual(self.choose(self.check([regular]),0), [first])
        self.preferences(showAdult=False,ratings={first:'adult'})
        self.assertFalse(self.check([regular])['items'])
        removed = self.check([dict(regular, bookSourceName='新目录', glowId='b', searchUrl='/new')])
        self.assertEqual([r['status'] for r in removed['items']], ['new'])

    def test_manual_edits_and_failure_do_not_overwrite_data(self):
        self.feed()
        first=self.check([fixtures.RULE])
        key=self.choose(first,0)[0].split(':')[1]
        change=fixtures.OnlineTests.update_rule(self,dict(fixtures.RULE,bookSourceName='手动甲'),key)
        self.save(self.rules+'/import',items=[change])
        diff=self.check([dict(fixtures.RULE,bookSourceName='目录乙')])
        self.assertEqual(diff['items'][0]['status'],'edited')
        self.denied(self.feeds+'/apply',id=self.feed_id,revision=diff['revision'],keys=[diff['items'][0]['key']])
        self.site['/public']='not json'
        self.denied(self.feeds+'/check',id=self.feed_id)
        self.assertTrue(self.get(self.feeds)[0]['error'])
        self.assertEqual(self.get(self.feeds)[0]['count'],1)
        self.save(self.feeds+'/save',id=self.feed_id,name='暂停',url=self.url,paused=True)
        self.requests.reset_mock()
        self.denied(self.feeds+'/check',id=self.feed_id)
        self.denied(self.feeds+'/save',name='拒绝未授权',url=self.url+'?token=example')
        self.requests.assert_not_called()
        self.assertTrue(any(s['name']=='手动甲' for s in self.get('/novel-sources')))


class NetworkBoundary(unittest.TestCase):
    def test_archive_redirect_is_limited_to_same_author_file(self):
        wolf = net.BUILTIN_MAP['wolf']
        name = 'wolfs-head-issue-001-by-von-allan_202411/Wolf%27s%20Head%20001%20by%20Von%20Allan.cbz'
        original = 'https://archive.org/download/'+name
        edge = 'https://dn710106.ca.archive.org/0/items/'+name
        self.assertTrue(net._archive_file_redirect(wolf,original,edge))
        self.assertTrue(net._archive_file_redirect(wolf,original,edge.replace('dn710106.ca','ia803206.us')))
        for next_url in [edge.replace('archive.org','example.org'),edge.replace('https:','http:'),
                         edge.replace('001','002'),edge.replace('cbz','zip'),edge+'?temporary=1',
                         edge.replace('dn710106.ca','files'),edge.replace('items/','items/other/')]:
            self.assertFalse(net._archive_file_redirect(wolf,original,next_url))
        for source in [dict(wolf,id='other'),dict(wolf,url='https://test.example.org'),dict(wolf,lan=True)]:
            self.assertFalse(net._archive_file_redirect(source,original,edge))

    def test_only_trusted_timeout_before_delivery_has_one_retry(self):
        src = net.BUILTIN_MAP['wolf']
        with patch.object(net.time,'sleep'), patch.object(net,'_receive',side_effect=net.httpx.ConnectTimeout('test')) as get:
            for current, attempts in [(src,2),(dict(src,id='unknown'),1),(dict(src,_secret={'user':'test'}),1)]:
                get.reset_mock()
                with self.assertRaisesRegex(ValueError,'超时'):
                    net.request(current,current['url'])
                self.assertEqual(get.call_count,attempts)
        with patch.object(net,'_receive',side_effect=ValueError('来源响应 HTTP 403')) as get:
            with self.assertRaisesRegex(ValueError,'403'):
                net.request(src,src['url'])
            get.assert_called_once()

    def test_virtual_addresses_require_bundled_https_and_matching_system_route(self):
        record=next(iter(novel_sources.BUILTINS.values()))
        target=net.origin(record['url'])
        self.assertTrue(net._builtin_https(record,target))
        for data in [dict(record,lan=True),dict(record,_secret={'user':'test'}),dict(record,id='untrusted'),
                     dict(record,rules={'new':True}),dict(record,url='https://else.example.org/')]:
            self.assertFalse(net._builtin_https(data,target))
        for host in [('http',target[1],443),('https',target[1],8443),('https','else.example.org',443)]:
            self.assertFalse(net._builtin_https(record,host))
        addr='198.18.0.7'
        with patch.object(socket,'getaddrinfo',return_value=[(socket.AF_INET,0,0,'',(addr,443))]), \
             patch.object(socket,'socket') as sock:
            route = sock.return_value.__enter__.return_value
            route.getsockname.return_value=('198.18.0.1',0)
            self.assertEqual(net.resolve_host(target[1],443,False,builtin_https=True),addr)
            for lan, built in [(True,True),(False,False)]:
                with self.assertRaises(ValueError):
                    net.resolve_host(target[1],443,lan,builtin_https=built)
            route.getsockname.return_value=('192.168.1.2',0)
            with self.assertRaises(ValueError):
                net.resolve_host(target[1],443,False,builtin_https=True)
            for value in ('198.18.0.1','198.18.0.2','198.19.0.7','198.18.255.255','127.0.0.1','::1'):
                self.assertFalse(net._mapped_route(ipaddress.ip_address(value)))
            route.send.assert_not_called()
