"""受控站点样本覆盖静态规则、网络书架、追更和断网恢复。测试不依赖公网或用户书库。"""
import json
from contextlib import closing
from io import BytesIO
from zipfile import ZipFile
from PIL import Image
import pypdfium2 as pdfium
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi.testclient import TestClient
from inkdesk.app import create_app
from inkdesk import source_rules as rules

RULE = dict(bookSourceName='测试公版书库', bookSourceType=0, bookSourceUrl='https://books.example.org/',
            searchUrl='/search?k={{key}}&p={{page}}',
            ruleSearch=dict(bookList='@css:.result',name='a@text',author='class.author@text',bookUrl='a@href'),
            ruleBookInfo=dict(name='@XPath://h1/text()',intro='.intro@text',tocUrl='a@href'),
            ruleToc=dict(chapterList='@json:$.list[*]',chapterName='$.title',chapterUrl='$.url',nextTocUrl='$.next'),
            ruleContent=dict(content='@css:article',nextContentUrl='a.next@href'))
PAGE = {
    '/': b'<title>test</title>',
    '/search': '<div class="result"><a href="/work">样书</a><b class="author">甲</b></div>',
    '/work': '<h1>样书</h1><div class="intro">简介</div><a href="/toc">目录</a>',
    '/toc': '{"list":[{"title":"第一章","url":"/a"}],"next":"/toc2"}',
    '/toc2': '{"list":[{"title":"第二章","url":"/b"}]}',
    '/a': '<article><p>😀测试</p><p>分段</p><script>ignored()</script></article><a class="next" href="/more">下一页</a>',
    '/b': '<article>第二章内容</article>',
    '/more': '<article>下一页内容</article>',
    '/new': '<article>新章节</article>',
}


class OnlineTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.site = dict(PAGE)
        self.requests = self.enterContext(patch('inkdesk.comic_net_sources.request',side_effect=self.fetch))
        self.app = create_app(Path(tmp)/'data')
        # 不启动后台线程，逐个调度任务，稳定复现暂停和重试。
        self.client = TestClient(self.app)
        self.generation = self.app.state.store.generation()
        self.library = self.app.state.online_books

    def fetch(self, src, url, *args, **kwargs):
        value = self.site[urlsplit(url).path]
        blob = value if isinstance(value,bytes) else value.encode()
        if kwargs.get('method')=='HEAD':
            return dict(size=len(blob),mime='application/octet-stream')
        if kwargs.get('output'):
            kwargs['output'].write(blob)
            kwargs['progress'](len(blob),len(blob))
            return 'application/octet-stream'
        return blob

    def get(self, path):
        result = self.client.get('/api'+path)
        self.assertTrue(result.is_success,result.text[:250])
        return result.json()

    def post(self, route, **body):
        result = self.client.post('/api'+route,json=body)
        self.assertTrue(result.is_success,result.text[:250])
        return result.json()

    def save(self, route, **body):
        return self.post(route,generation=self.generation,**body)

    def add(self, rule=RULE, authorize=True):
        self.src = self.save('/novel-sources/rules/import',items=[{'rule':rule}])['saved'][0]
        self.save('/novel-sources/rules/change',ids=[self.src],enabled=True,allow_download=authorize)
        result = self.post('/novel-sources/search',source=self.src,query='样书')
        self.assertEqual(result[0]['author'],'甲')
        self.item = result[0]
        self.book = self.save('/online-books/add',source=self.src,item=self.item)
        self.path = '/online-books/'+self.book['id']
        return self.book['id']

    def update_rule(self, rule, target, base='/novel-sources/rules'):
        row = self.post(base+'/preview', content=json.dumps(rule))[0]
        self.assertIn(target, [item['id'] for item in row['targets']])
        return dict(rule=rule, action='update', target_id=target, target_revision=row['target_revision'])

    def test_update_copy_by_id_after_reordering_keeps_other_permissions_and_history(self):
        self.add()
        self.post('/novel-sources/rules/test', source=self.src, query='样书')
        self.save(self.path+'/follow', enabled=True)
        for comic in (False, True):
            with self.subTest(comic=comic):
                base = '/comics/sources/rules' if comic else '/novel-sources/rules'
                listing = base if comic else '/novel-sources'
                rule = dict(RULE, bookSourceType=2, ruleContent={'content': '@css:section img@data-src'}) if comic else RULE
                first = self.save(base+'/import', items=[dict(rule=rule)])['saved'][0] if comic else self.src
                second = self.save(base+'/import', items=[dict(rule=rule, action='copy')])['saved'][0]
                self.save(base+'/change', ids=[second], enabled=True, allow_download=True)
                before = {s['id']: s for s in self.get(listing)}
                changed = dict(rule, bookSourceName='只更新乙')
                selection = self.update_rule(changed, second, base)
                self.save(base+'/order', ids=[second, first, *(k for k in before if k not in (first, second))])
                # 故意再把甲放到前面，不能按优先级猜测覆盖对象。
                self.save(base+'/order', ids=[first, *(k for k in before if k != first)])
                self.assertEqual(self.save(base+'/import', items=[selection])['saved'], [second])
                after = {s['id']: s for s in self.get(listing)}
                self.assertEqual(before[first], after[first])
                self.assertEqual(after[second]['name'], '只更新乙')
                self.assertFalse(after[second]['enabled'] or after[second]['allow_download'])
                if not comic:
                    self.assertTrue(self.get(self.path)['follow'])
                    self.assertTrue(after[first]['test'])

    def test_rule_update_refuses_ambiguous_invalid_or_stale_targets_atomically(self):
        base = '/novel-sources/rules'
        keys = self.save(base+'/import', items=[dict(rule=RULE), dict(rule=RULE, action='copy')])['saved']
        changed = dict(RULE, bookSourceName='待确认')
        def refuse(items):
            before = self.get('/novel-sources')
            result = self.client.post('/api'+base+'/import', json=dict(generation=self.generation, items=items))
            self.assertEqual(result.status_code, 400)
            self.assertIn('目标', result.json()['detail'])
            self.assertEqual(before, self.get('/novel-sources'))
        refuse([dict(rule=changed, action='update')])
        chosen = self.update_rule(changed, keys[-1])
        builtin = next(r['id'] for r in self.get('/novel-sources') if r['builtin'])
        for target in (builtin, 'no-longer-present'):
            refuse([dict(chosen, target_id=target)])
        refuse([dict(chosen, rule=dict(changed, bookSourceUrl='https://else.example.org/'))])
        refuse([chosen, chosen])
        self.save(base+'/import', items=[dict(rule=RULE, action='copy')])
        refuse([chosen])
        current = self.update_rule(changed, keys[-1])
        self.save(base+'/change', ids=[keys[-1]], enabled=True)
        refuse([current])
        a, b = [self.update_rule(dict(RULE, bookSourceName=name), key) for name, key in zip(('甲', '乙'), keys)]
        self.assertEqual(self.save(base+'/import', items=[a, b])['saved'], keys)
        refuse([a])

    def test_same_batch_duplicates_have_no_implicit_update_target(self):
        base = '/novel-sources/rules'
        rows = self.post(base+'/preview', content=json.dumps([RULE, RULE]))
        self.assertFalse(rows[0]['duplicate'])
        self.assertTrue(rows[1]['duplicate'])
        self.assertEqual(rows[1]['targets'], [])
        before = self.get('/novel-sources')
        result = self.client.post('/api'+base+'/import', json=dict(generation=self.generation, items=[
            dict(rule=RULE), dict(rule=RULE, action='update')]))
        self.assertEqual(result.status_code, 400)
        self.assertEqual(before, self.get('/novel-sources'))

    def test_rule_preview_import_and_export(self):
        self.site['/rules'] = json.dumps([RULE,RULE,{},dict(RULE,loginUrl='https://books.example.org'),
            dict(RULE,searchUrl='@js:throw 1'),dict(RULE,bookSourceType=2),dict(RULE,bookSourceUrl='https://127.0.0.1')])
        result = self.post('/novel-sources/rules/preview',url='https://source.example.org/rules')
        self.assertEqual(len([r for r in result if r['error']]),5)
        self.assertTrue(result[1]['duplicate'])
        self.assertEqual(self.requests.call_count,1)
        payload = [dict(rule=r['rule']) for r in result[:2]]
        saved = self.save('/novel-sources/rules/import',items=payload)
        self.assertEqual(saved['skipped'],1)
        self.assertFalse(self.get('/novel-sources')[-1]['enabled'])
        updated = self.save('/novel-sources/rules/import',items=[self.update_rule(RULE, saved['saved'][0])])
        self.assertEqual(saved['saved'],updated['saved'])
        copied = self.save('/novel-sources/rules/import',items=[dict(rule=RULE,action='copy')])
        self.assertNotEqual(copied['saved'],saved['saved'])
        self.assertEqual(self.post('/novel-sources/rules/export',ids=saved['saved']),[RULE])
        tested = self.post('/novel-sources/rules/test',source=saved['saved'][0],query='样书')
        self.assertEqual(tested['level'],'readable',tested)
        self.assertFalse(self.get('/novel-sources')[1]['enabled'])

    def test_key_search_placeholder_is_not_a_fixed_credential(self):
        src = rules.normalize(dict(RULE, searchUrl='/search?key={{key}}&page={{page}}'))
        self.assertEqual(rules.search(src,'A & B',3)[0]['title'],'样书')
        self.assertEqual(self.requests.call_args.args[1],'https://books.example.org/search?key=A%20%26%20B&page=3')
        for value in ('fixed','{{key}}&key=fixed','{{key}}&token=fixed','prefix-{{key}}'):
            with self.assertRaises(ValueError):
                rules.normalize(dict(RULE,searchUrl='/search?key='+value))
        with self.assertRaises(ValueError):
            rules.public_url('https://books.example.org/work?key=fixed')

    def test_static_rules_do_not_execute_or_reach_other_origins(self):
        for url in ['http://books.example.org','https://localhost','https://127.0.0.1/',
                    'https://user:pw@books.example.org','https://books.example.org/?access_token=redacted']:
            with self.assertRaises(ValueError):
                rules.normalize(dict(RULE,bookSourceUrl=url))
        for value in ['@js:1','<js>1</js>','{{someFunction()}}','@XPath:document("x")','p##x##y','@json:$.list[?(@.x)]']:
            with self.assertRaises(ValueError,msg=value):
                rules.normalize(dict(RULE,ruleContent={'content':value}))
        self.requests.assert_not_called()
        with self.assertRaises(ValueError):
            rules.load(rules.normalize(RULE),'https://elsewhere.example.org/')
        self.requests.assert_not_called()
        self.assertEqual(self.client.get('/api/online-books',headers={'Sec-Fetch-Site':'same-site'}).status_code,403)

    def test_withdrawn_chapters_keep_identity_but_do_not_block_completion(self):
        self.add()
        a, b = self.book['chapters']
        self.save(self.path+'/annotations', chapter=1, chapter_id=b['id'], offset=1, quote='二', body='保留')
        self.save(self.path+'/state', chapter=0, chapter_id=a['id'], offset=4, chapter_length=4)
        self.site['/toc'] = '{"list":[{"title":"第一章","url":"/a"}]}'
        self.assertEqual(self.save('/online-books/updates/check', book_id=self.book['id'])['errors'], [])
        result = self.get(self.path)
        self.assertEqual((result['chapter_count'], result['progress']), (1, 100))
        self.assertTrue(result['chapters'][1]['missing'])
        self.assertEqual(result['annotations'][0]['chapter_id'], b['id'])
        self.assertEqual(self.client.get('/api'+self.path+'/chapters/1').status_code, 400)
        self.save(self.path+'/finish', catalog_id=result['catalog_id'])
        self.site['/toc'] = PAGE['/toc']
        self.save('/online-books/updates/check', book_id=self.book['id'])
        result = self.get(self.path)
        self.assertEqual(result['chapter_count'], 2)
        self.assertEqual(result['chapters'][1]['id'], b['id'])
        self.assertEqual(result['status'], 'reading')
        self.assertEqual(result['progress'], 50)
        self.assertEqual(result['annotations'][0]['body'], '保留')

    def test_archived_middle_chapter_can_be_read_offline_without_finishing_book(self):
        key = self.add()
        self.site['/toc2'] = '{"list":[{"title":"第二章","url":"/b"},{"title":"第三章","url":"/new"}]}'
        self.save('/online-books/updates/check', book_id=key)
        cid = self.book['chapters'][1]['id']
        self.save('/online-books/downloads/queue', book_id=key, scope='selected', ids=[cid])
        self.assertTrue(self.library.run_one())
        self.save(self.path+'/state', chapter=1, chapter_id=cid, offset=2, chapter_length=5)
        self.save(self.path+'/bookmarks', chapter=1, chapter_id=cid, offset=2, title='仍在原章')
        self.site['/toc2'] = '{"list":[{"title":"第三章","url":"/new"}]}'
        self.save('/online-books/updates/check', book_id=key)
        detail = self.get(self.path)
        self.assertEqual([r['title'] for r in detail['chapters'] if not r['missing']], ['第一章', '第三章'])
        self.assertEqual(detail['chapter_count'], 2)
        self.assertEqual(detail['state']['chapter'], 2)
        self.assertEqual(detail['bookmarks'][0]['chapter'], 2)
        self.assertEqual(detail['chapters'][2]['id'], cid)
        self.assertLess(detail['progress'], 100)
        self.assertEqual(self.get(self.path+'/chapters/2?chapter_id='+cid)['text'], '第二章内容')
        self.save(self.path+'/state', chapter=2, chapter_id=cid, offset=5, chapter_length=5)
        self.assertLess(self.get(self.path)['progress'], 100)
        self.site['/toc2'] = '{"list":[{"title":"第二章","url":"/b"},{"title":"第三章","url":"/new"}]}'
        self.save('/online-books/updates/check', book_id=key)
        detail = self.get(self.path)
        self.assertEqual((detail['state']['chapter'], detail['state']['offset']), (1, 5))
        self.assertEqual(detail['bookmarks'][0]['chapter'], 1)

    def test_reading_a_historical_copy_does_not_replace_the_active_position(self):
        key = self.add()
        first, last = self.book['chapters']
        self.save('/online-books/downloads/queue', book_id=key, scope='all')
        self.library.run_one()
        self.library.run_one()
        self.save(self.path+'/state', chapter=0, chapter_id=first['id'], offset=2, chapter_length=4)
        self.site['/toc'] = '{"list":[{"title":"第一章","url":"/a"}]}'
        self.save('/online-books/updates/check', book_id=key)
        before = self.get(self.path)
        self.save(self.path+'/state', chapter=1, chapter_id=last['id'], offset=5, chapter_length=5, duration_seconds=4)
        after = self.get(self.path)
        self.assertEqual((after['state'], after['progress'], after['duration_seconds']), (before['state'], 50, 4))
        self.assertTrue(after['chapters'][1]['downloaded'])

    def test_finish_only_accepts_the_observed_active_catalog(self):
        key = self.add()
        b = self.book['chapters'][1]
        self.save(self.path+'/state', chapter=1, chapter_id=b['id'], offset=5, chapter_length=5, duration_seconds=2)
        finish = dict(generation=self.generation, catalog_id=self.book['catalog_id'])
        endpoint = '/api'+self.path+'/finish'
        self.assertEqual(self.client.post(endpoint,json={'generation':self.generation}).status_code,422)
        self.site['/toc2'] = '{"list":[{"title":"校订章","url":"/b"}]}'
        self.save('/online-books/updates/check', book_id=key)
        self.assertEqual(self.client.post(endpoint,json=finish).status_code,200)
        before = self.get(self.path)
        self.assertEqual(self.client.post(endpoint,json=finish).status_code,200)
        self.assertEqual(self.get(self.path),before)
        self.site['/toc2'] = '{"list":[{"title":"校订章","url":"/b"},{"title":"第三章","url":"/new"}]}'
        self.save('/online-books/updates/check',book_id=key)
        result = self.client.post(endpoint, json=finish)
        self.assertEqual((result.status_code,result.json()['detail']['code']), (409,'catalog_changed'))
        after = self.get(self.path)
        self.assertEqual((after['status'],after['fresh'],after['duration_seconds']),('reading',1,2))
        self.assertLess(after['progress'],100)
        self.assertEqual(before['state'],after['state'])
        self.site['/toc'] = '{"list":[{"title":"校订章","url":"/b"},{"title":"第一章","url":"/a"}]}'
        self.save('/online-books/updates/check',book_id=key)
        self.assertEqual(self.client.post(endpoint,json=finish).status_code,409)
        current = self.get(self.path)
        self.save(self.path+'/visibility',enabled=False)
        self.assertEqual(self.client.post(endpoint,json=dict(finish,catalog_id=current['catalog_id'])).status_code,400)

    def test_middle_insertion_with_unchanged_last_chapter_requires_a_fresh_confirmation(self):
        key = self.add()
        old = self.book
        self.site['/toc2'] = '{"list":[{"title":"番外","url":"/new"},{"title":"第二章","url":"/b"}]}'
        self.save('/online-books/updates/check', book_id=key)
        fresh = self.get(self.path)
        self.assertEqual(fresh['chapters'][-1]['id'], old['chapters'][-1]['id'])
        self.assertNotEqual(fresh['catalog_id'], old['catalog_id'])
        result = self.client.post('/api'+self.path+'/finish',
                                  json=dict(generation=self.generation, catalog_id=old['catalog_id']))
        self.assertEqual((result.status_code,result.json()['detail']['code']), (409, 'catalog_changed'))
        self.assertEqual(self.get(self.path),fresh)
        self.save(self.path+'/finish', catalog_id=fresh['catalog_id'])
        self.assertEqual(self.get(self.path)['status'], 'read')

    def test_unread_includes_insertions_and_tail_only_once(self):
        key = self.add()
        a, b = self.book['chapters']
        self.save(self.path+'/state',chapter=1,chapter_id=b['id'],offset=5,chapter_length=5)
        self.site['/toc'] = json.dumps(dict(list=[
            dict(title='前插',url='/new'),dict(title='第一章',url='/a'),dict(title='第二章',url='/b'),
            dict(title='补发',url='/extra'),dict(title='末章',url='/last')]))
        self.save('/online-books/updates/check',book_id=key)
        queue = '/online-books/downloads/queue'
        self.assertEqual(self.save(queue,book_id=key,scope='unread')['queued'],3)
        self.assertEqual(self.save(queue,book_id=key,scope='unread')['queued'],0)
        self.assertEqual([r['chapter'] for r in self.get('/online-books/downloads')],['前插','补发','末章'])
        self.save('/online-books/downloads/action',book_id=key,action='pause')
        self.save(self.path+'/state',chapter=0,offset=1)
        self.save(self.path+'/state',chapter=2,chapter_id=b['id'],offset=5,chapter_length=5)
        self.assertEqual(self.save(queue,book_id=key,scope='unread')['queued'],2)
        self.assertEqual(self.get('/online-books/downloads')[0]['status'],'paused')

    def test_damaged_cache_retries_once_and_preserves_other_chapters(self):
        key = self.add()
        first = self.book['chapters'][0]['id']
        queue, action = '/online-books/downloads/queue', '/online-books/downloads/action'
        self.save(queue,book_id=key,scope='all')
        self.library.run_one()
        self.library.run_one()
        self.save(self.path+'/state',chapter=0,chapter_id=first,offset=2,chapter_length=4)
        self.save(self.path+'/bookmarks',chapter=0,chapter_id=first,offset=2,title='原书签')
        before = self.get(self.path)
        with self.app.state.store.transaction() as db:
            db.execute('UPDATE online_chapters SET content=? WHERE book_id=? AND id=?',('损坏',key,first))
        self.requests.reset_mock()
        self.assertEqual(self.client.get('/api'+self.path+'/chapters/0').status_code,400)
        self.assertEqual(self.get(self.path+'/search?q=损坏')['items'],[])
        current = self.get(self.path)
        self.assertEqual((current['downloaded'],current['damaged']),(1,1))
        self.assertFalse(current['chapters'][0]['downloaded'])
        self.assertTrue(current['chapters'][0]['damaged'])
        self.assertEqual([r['status'] for r in self.get('/online-books/downloads')],['failed','done'])
        self.assertFalse(self.library.run_one())
        self.save('/novel-sources/rules/change',ids=[self.src],enabled=False)
        self.assertEqual(self.client.post('/api'+action,json=dict(generation=self.generation,book_id=key,action='retry')).status_code,400)
        self.assertFalse(self.get('/online-books/downloads')[0]['can_retry'])
        self.requests.assert_not_called()
        self.save('/novel-sources/rules/change',ids=[self.src],enabled=True)
        self.assertEqual(self.save(action,book_id=key,action='retry')['changed'],1)
        self.assertEqual(self.save(action,book_id=key,action='retry')['changed'],0)
        self.assertEqual(self.save(queue,book_id=key,scope='all')['queued'],0)
        self.assertEqual(self.client.get('/api'+self.path+'/chapters/0').status_code,400)
        self.assertEqual(self.get('/online-books/downloads')[0]['status'],'waiting')
        self.site['/a'] = '<main>missing</main>'
        self.library.run_one()
        self.assertEqual(self.get(self.path)['damaged'],1)
        with self.app.state.store.read() as db:
            self.assertEqual(db.execute('SELECT content FROM online_chapters WHERE id=?',(first,)).fetchone()[0],'损坏')
        self.site['/a'] = PAGE['/a']
        self.assertEqual(self.save(queue,book_id=key,scope='current')['queued'],1)
        self.assertTrue(self.library.run_one())
        self.assertEqual(self.save(queue,book_id=key,scope='all')['queued'],0)
        self.assertTrue(self.get(self.path+'/chapters/0')['text'].startswith('😀'))
        self.assertEqual(self.get(self.path+'/chapters/1')['text'],'第二章内容')
        after = self.get(self.path)
        self.assertEqual((after['downloaded'],after['damaged']),(2,0))
        for field in ('state','bookmarks'):
            self.assertEqual(after[field],before[field])

    def test_cache_repaired_during_verification_is_not_marked_bad(self):
        from inkdesk.comic_net_sources import digest
        key = self.add()
        self.save('/online-books/downloads/queue',book_id=key,scope='current')
        self.library.run_one()
        with self.app.state.store.transaction() as db:
            db.execute("UPDATE online_chapters SET content='损坏' WHERE ordinal=0")
        def repair(text):
            with self.app.state.store.transaction() as db:
                db.execute("UPDATE online_chapters SET content='新正文',checksum=? WHERE ordinal=0",(digest('新正文'),))
            return digest(text)
        with patch('inkdesk.online_books.digest',side_effect=repair):
            self.assertEqual(self.client.get('/api'+self.path+'/chapters/0').status_code,400)
        self.assertEqual(self.get(self.path+'/chapters/0')['text'],'新正文')
        self.assertEqual(self.get('/online-books/downloads')[0]['status'],'done')

    def test_removed_search_result_keeps_identity_and_restores_existing_position(self):
        key = self.add()
        def search():
            return self.post('/novel-sources/search',source=self.src,query='样书')[0]
        self.assertEqual((self.item['book_id'],self.item['removed']),(None,False))
        self.assertEqual((search()['book_id'],search()['removed']),(key,False))
        self.save(self.path+'/state',chapter=1,offset=3)
        self.save(self.path+'/visibility',enabled=False)
        self.assertEqual((search()['book_id'],search()['removed']),(key,True))
        self.save(self.path+'/visibility',enabled=True)
        self.assertFalse(search()['removed'])
        self.assertEqual(self.get(self.path)['state']['offset'],3)
        self.assertEqual(len(self.get('/online-books')['items']),1)

    def test_stable_identity_bookmarks_updates_and_state(self):
        key = self.add()
        self.assertEqual(self.save('/online-books/add',source=self.src,item=self.item)['id'],key)
        self.assertEqual(self.get(self.path+'/chapters/0')['text'],'😀测试\n分段\n下一页内容')
        cid = self.book['chapters'][1]['id']
        anchor = dict(before='第二',after='章内容')
        payload = dict(chapter=1,chapter_id=cid,offset=2,chapter_length=5,request_id=str(uuid4()),duration_seconds=9,anchor=anchor)
        for _ in range(2):
            self.save(self.path+'/state',**payload)
        self.save(self.path+'/bookmarks',chapter=1,offset=2,title='记号')
        mark = self.save(self.path+'/annotations',chapter=1,offset=0,quote='第二',body='批注',request_id=str(uuid4()))
        self.save(self.path+'/annotations/'+mark['id']+'/edit',body='新批注')
        self.save(self.path+'/follow',enabled=True)
        self.site['/toc'] = '{"list":[{"title":"序","url":"/new"},{"title":"第一章","url":"/a"}],"next":"/toc2"}'
        self.assertEqual(self.save('/online-books/updates/check')['added'],1)
        self.assertEqual(self.save('/online-books/updates/check')['added'],0)
        item = self.get(self.path)
        self.assertEqual(item['duration_seconds'],9)
        self.assertEqual(item['state']['chapter'],2)
        self.assertEqual(item['state']['anchor'],anchor)
        self.assertEqual(item['bookmarks'][0]['chapter'],2)
        self.assertEqual(item['annotations'][0]['body'],'新批注')
        edited = self.save(self.path+'/annotations/'+mark['id']+'/edit',body='插章后再编辑')
        self.assertEqual((edited['chapter_id'],edited['chapter']),(cid,2))
        self.assertEqual(item['fresh'],1)
        self.assertEqual(self.get(self.path+'/chapters/1?chapter_id='+cid)['text'],'第二章内容')
        self.assertNotEqual(self.add(dict(RULE,bookSourceUrl='https://mirror.example.org/')),key)
        self.assertEqual(len(self.get('/online-books')['items']),2)

    def test_download_retry_pause_disabled_offline_and_restore(self):
        key = self.add(authorize=False)
        self.assertEqual(self.client.post('/api/online-books/downloads/queue',
            json=dict(generation=self.generation,book_id=key,scope='all')).status_code,400)
        self.save('/novel-sources/rules/change',ids=[self.src],allow_download=True)
        self.assertEqual(self.save('/online-books/downloads/queue',book_id=key,scope='current')['queued'],1)
        self.assertEqual(self.save('/online-books/downloads/queue',book_id=key,scope='all')['queued'],1)
        self.assertEqual(self.save('/online-books/downloads/queue',book_id=key,scope='all')['queued'],0)
        self.assertTrue(self.get(self.path)['downloading'])
        self.save('/online-books/downloads/action',book_id=key,action='pause')
        self.assertFalse(self.get(self.path)['downloading'])
        self.assertFalse(self.library.run_one())
        self.save('/online-books/downloads/action',book_id=key,action='resume')
        self.library.run_one()
        self.site['/b'] = '<main>missing</main>'
        self.library.run_one()
        self.assertEqual(self.get('/online-books/downloads')[-1]['status'],'failed')
        self.site['/b'] = PAGE['/b']
        self.save('/online-books/downloads/action',book_id=key,action='retry')
        self.library.run_one()
        self.assertEqual(self.get(self.path)['downloaded'],2)
        self.assertFalse(self.get(self.path)['downloading'])
        self.assertEqual(self.get(self.path+'/search?q=测试')['items'][0]['offset'],2)
        self.save('/online-books/updates/schedule',enabled=True)
        self.save(self.path+'/follow',enabled=True)
        self.save('/books/settings',book_id=key,settings={'fontSize':24})
        archive = self.post('/backups')
        preview = self.post('/restore/preview',path=archive['path'])
        self.save('/restore/commit',path=archive['path'],fingerprint=preview['fingerprint'])
        self.requests.reset_mock()
        item = self.get(self.path)
        self.assertFalse(item['source_enabled'] or self.get('/online-books')['scheduled'])
        self.assertTrue(item['follow'])
        self.assertEqual(self.get('/books/settings?book_id='+key)['book_settings']['fontSize'],24)
        self.assertEqual(self.get(self.path+'/chapters/1')['text'],'第二章内容')
        self.requests.assert_not_called()

    def damaged_library(self):
        key = self.add()
        self.save('/online-books/downloads/queue', book_id=key, scope='all')
        self.assertTrue(self.library.run_one() and self.library.run_one())
        self.save('/novel-sources/rules/change', ids=[self.src], enabled=False)
        self.texts = [self.get(self.path + '/chapters/' + str(i))['text'] for i in range(2)]
        archive = self.post('/backups')
        preview = self.post('/restore/preview', path=archive['path'])
        self.store = self.app.state.store
        with self.store.transaction(self.generation) as db:
            db.execute('UPDATE online_chapters SET content=? WHERE book_id=? AND ordinal=0', ('校验异常样本', key))
        self.original = self.store.directory
        return dict(path=archive['path'], fingerprint=preview['fingerprint'], generation=self.generation)

    def check_original(self):
        self.assertEqual(self.store.generation(), self.generation)
        self.assertEqual(self.store.directory, self.original)
        pointer = json.loads((self.store.root / 'current.json').read_text(encoding='utf-8'))
        self.assertEqual(pointer['generation'], self.generation)
        with self.store.read() as db:
            self.assertEqual(db.execute('SELECT content FROM online_chapters WHERE ordinal=0').fetchone()[0], '校验异常样本')

    def test_preserve_changed_chapter_before_confirming_restore(self):
        req = self.damaged_library()
        self.assertEqual(self.client.post('/api/backups', json={}).status_code, 400)
        response = self.client.post('/api/restore/commit', json=req)
        self.assertEqual(response.status_code, 409)
        detail = response.json()['detail']
        self.assertEqual(detail['code'], 'preservation_required')
        self.assertIn('1 章', detail['message'])
        self.check_original()
        path, = (self.store.root / 'backups').glob('InkDesk-preservation-*.zip')
        with ZipFile(path) as archive:
            marker = json.loads(archive.read('manifest.json'))['preservation']
            self.assertIs(marker['restorable'], False)
            self.assertEqual(marker['source_generation'], self.generation)
            self.assertEqual(marker['online_chapters'], 1)
            self.assertEqual(marker['issues'][0]['book_id'], self.book['id'])
            self.assertIn('校验异常样本'.encode(), archive.read('inkdesk.sqlite3'))
        self.assertEqual(self.client.post('/api/restore/preview', json={'path': str(path)}).status_code, 400)
        result = self.post('/restore/commit', **req, confirmation=detail['confirmation'])
        self.assertNotEqual(result['generation'], self.generation)
        self.assertEqual(result['rollback']['path'], str(path))
        self.assertEqual([self.get(self.path + '/chapters/' + str(i))['text'] for i in range(2)], self.texts)
        self.assertFalse(self.client.post('/api/restore/commit', json=req).is_success)

    def test_preservation_cannot_be_reused_after_change(self):
        req = self.damaged_library()
        response = self.client.post('/api/restore/commit', json=req)
        self.assertEqual(response.status_code, 409)
        req['confirmation'] = response.json()['detail']['confirmation']
        self.save('/preferences', items={'inkdesk.shelf.markers': {'A': ['favorite']}})
        self.assertFalse(self.client.post('/api/restore/commit', json=req).is_success)
        self.check_original()
        self.assertIn('A', self.get('/preferences')['items']['inkdesk.shelf.markers'])

    def test_preservation_confirmation_is_single_use_and_bound_to_verified_archive(self):
        req = self.damaged_library()
        endpoint = '/api/restore/commit'

        def prepare():
            response = self.client.post(endpoint, json=req)
            self.assertEqual(response.status_code, 409)
            return response.json()['detail']['confirmation']

        correct = prepare()
        wrong = self.client.post(endpoint, json=dict(req, confirmation='different'))
        self.assertEqual(wrong.status_code, 400)
        self.assertIn('确认内容不一致', wrong.json()['detail'])
        self.assertEqual(self.client.post(endpoint, json=dict(req, confirmation=correct)).status_code, 400)
        self.check_original()

        confirmed = prepare()
        # 让本次核对指向结构仍然有效但字节已经变化的测试副本，原保全包不动。
        rollback = self.app.state.backups.pending_preservation[2]
        changed = self.store.root / 'changed.zip'
        changed.write_bytes(Path(rollback['path']).read_bytes() + b'changed')
        rollback['path'] = str(changed)
        response = self.client.post(endpoint, json=dict(req, confirmation=confirmed))
        self.assertEqual(response.status_code, 400)
        self.assertIn('保全包已变化', response.json()['detail'])
        self.check_original()

    def test_unreadable_chapter_is_not_treated_as_copyable_damage(self):
        req = self.damaged_library()
        for text, checksum in [(None, 'a' * 64), ('正文', None), ('正文', 'invalid'), ('', 'b' * 64)]:
            with self.subTest(text=text, checksum=checksum):
                with self.store.transaction(self.generation) as db:
                    db.execute('UPDATE online_chapters SET content=?,checksum=? WHERE ordinal=1', (text, checksum))
                response = self.client.post('/api/restore/commit', json=req)
                self.assertEqual(response.status_code, 400)
                self.assertIn('保全失败', response.json()['detail'])
                self.assertIsNone(self.app.state.backups.pending_preservation)
                self.check_original()
                with self.store.read() as db:
                    row = db.execute('SELECT content,checksum FROM online_chapters WHERE ordinal=1').fetchone()
                    self.assertEqual(tuple(row), (text, checksum))

    def test_restore_failure_stages_leave_original_intact(self):
        req = self.damaged_library()
        with patch.object(self.app.state.backups, '_create', side_effect=OSError(28, 'no space')):
            error = self.client.post('/api/restore/commit', json=req)
        self.assertEqual(error.status_code, 400)
        self.assertIn('保全', error.json()['detail'])
        self.check_original()
        # 合成一份文件哈希都正确、正文校验失败的目标包。模拟旧版未检查正文的归档。
        with patch('inkdesk.online_schema.validate', return_value=[]):
            bad = self.post('/backups')
        self.assertFalse(self.client.post('/api/restore/preview', json={'path': bad['path']}).is_success)
        error = self.client.post('/api/restore/commit', json=dict(req, path=bad['path'], fingerprint=bad['sha256']))
        self.assertEqual(error.status_code, 400)
        self.assertIn('待恢复', error.json()['detail'])
        self.check_original()

    def test_cover_rule_update_does_not_invalidate_backup(self):
        self.site['/work'] += '<img src="https://img.example.org/cover.png">'
        rule = dict(RULE,imageDomains=['img.example.org'],ruleBookInfo=dict(RULE['ruleBookInfo'],coverUrl='img@src'))
        key = self.add(rule)
        self.assertTrue(self.get(self.path)['cover_url'])
        self.save('/online-books/downloads/queue',book_id=key,scope='current')
        self.library.run_one()
        self.save(self.path+'/state',chapter=0,offset=2,anchor=dict(before='😀',after='测试'))
        self.save('/novel-sources/rules/import',items=[self.update_rule(RULE, self.src)])
        archive = self.post('/backups')
        preview = self.post('/restore/preview',path=archive['path'])
        self.save('/restore/commit',path=archive['path'],fingerprint=preview['fingerprint'])
        book = self.get(self.path)
        self.assertIsNone(book['cover_url'])
        self.assertEqual(book['state']['anchor'],dict(before='😀',after='测试'))
        self.assertTrue(self.get(self.path+'/chapters/0')['text'].startswith('😀'))
        self.assertFalse(book['source_enabled'])

    def test_only_revoking_download_keeps_follow_and_stops_queue(self):
        key = self.add()
        self.save(self.path+'/follow',enabled=True)
        self.save('/online-books/downloads/queue',book_id=key,scope='all')
        self.save('/novel-sources/rules/change',ids=[self.src],allow_download=False)
        self.assertTrue(self.get(self.path)['follow'])
        self.assertFalse(self.library.run_one())
        self.assertEqual({row['status'] for row in self.get('/online-books/downloads')},{'paused'})
        self.save('/novel-sources/rules/change',ids=[self.src],enabled=False)
        self.assertTrue(self.get(self.path)['follow'])
        self.requests.reset_mock()
        self.assertEqual(self.library.check(), {'added':0,'errors':[]})
        self.requests.assert_not_called()
        self.save('/novel-sources/rules/change', ids=[self.src], enabled=True)
        self.assertEqual(self.library.check()['errors'], [])
        self.assertTrue(self.requests.called)

    def test_scheduled_refresh_respects_follow_switch_interval_and_shutdown(self):
        key = self.add()
        def due():
            with self.app.state.store.transaction() as db:
                db.execute("UPDATE online_books SET checked='2001-02-03T12:00:00+00:00' WHERE id=?", (key,))

        due()
        self.requests.reset_mock()
        self.library.check(scheduled=True)
        self.save('/online-books/updates/schedule',enabled=True)
        self.library.check(scheduled=True)
        self.requests.assert_not_called()
        self.save(self.path+'/follow',enabled=True)
        self.site['/toc2'] = '{"list":[{"title":"第二章","url":"/b"},{"title":"第三章","url":"/new"}]}'
        self.assertEqual(self.library.check(scheduled=True)['added'],1)
        self.requests.reset_mock()
        self.assertEqual(self.library.check(scheduled=True)['added'],0)
        due()
        self.save('/online-books/updates/schedule',enabled=False)
        self.library.check(scheduled=True)
        self.save('/online-books/updates/schedule',enabled=True)
        self.library.stop.set()
        self.library.check(scheduled=True)
        self.requests.assert_not_called()

    def test_revoked_permission_cannot_finish_inflight_download(self):
        key = self.add()
        self.save('/online-books/downloads/queue',book_id=key,scope='current')

        def revoke(_src, _url):
            self.save('/novel-sources/rules/change',ids=[self.src],allow_download=False)
            return '撤销前已发出请求的正文'

        with patch('inkdesk.novel_sources.content',side_effect=revoke) as fetch:
            self.library.run_one()
            fetch.assert_called_once()
        self.assertEqual(self.get(self.path)['downloaded'],0)
        self.assertEqual(self.get('/online-books/downloads')[0]['status'],'paused')

    def test_invalid_online_requests_do_not_echo_input(self):
        marker = 'not-a-valid-request'
        for endpoint, request in [
            ('/novel-sources/rules/import',dict(items=[dict(rule=marker)],generation=self.generation)),
            ('/comics/sources/rules/preview',dict(url=[marker])),
            ('/online-books/downloads/queue',dict(scope=marker)),
            ('/comics/downloads/volumes/inspect',dict(source='a',item={'url': [marker]})),
            ('/comics/downloads/volumes/action',dict(id='a',action=marker,generation=self.generation))
        ]:
            with self.subTest(endpoint=endpoint):
                result = self.client.post('/api'+endpoint,json=request)
                self.assertEqual(result.status_code,422)
                self.assertNotIn(marker,result.text)
                self.assertIn('网络阅读参数无效',result.json()['detail'])
        self.requests.assert_not_called()

    def test_static_comic_configuration_excludes_private_and_unused_data(self):
        fields = dict(search='/search?q={query}',results='.//a',chapters='.//a',images='.//img')
        rule = dict(name='公开漫画',kind='site',url='https://comic.example.org',rules=fields)
        endpoint = '/comics/sources/rules'
        batch = [dict(rule,rules=dict(fields,apiKey='test-marker')),dict(rule,rules=dict(fields,unused='test-marker'))]
        result = self.post(endpoint+'/preview',content=json.dumps(batch))
        self.assertTrue(result[0]['error'])
        self.assertFalse(result[1]['error'])
        self.assertNotIn('test-marker',json.dumps(result))
        ids = self.save(endpoint+'/import',items=[dict(rule=batch[1])])['saved']
        self.assertEqual(self.post(endpoint+'/export',ids=ids)[0]['rules'],fields)
        self.save(endpoint+'/change',ids=ids,enabled=True,allow_download=True)
        copy = self.save('/comics/sources/save',**rule,enabled=True)
        self.assertFalse(copy['allow_download'])
        changed = self.save('/comics/sources/save',**dict(rule,url='https://other.example.org'),enabled=True,id=ids[0])
        self.assertFalse(changed['allow_download'])
        self.site['/search'] = '<a href="/work?signature=test-marker">测试</a>'
        out = self.post('/comics/sources/search',source=ids[0])
        self.assertTrue(out['error'])
        self.assertNotIn('test-marker',json.dumps(out))

    @staticmethod
    def png(color):
        out = BytesIO()
        Image.new('RGB',(12,16),color).save(out,'PNG')
        return out.getvalue()

    @staticmethod
    def bundle(files):
        out = BytesIO()
        with ZipFile(out,'w') as archive:
            for name,blob in files.items():
                archive.writestr(name,blob)
        return out.getvalue()

    def test_comic_rule_decodes_the_image_not_just_html(self):
        self.site['/a'] = '<section><img data-src="/p.png" src="placeholder.gif"></section>'
        self.site['/p.png'] = self.png('green')
        rule = dict(RULE,bookSourceType=2,ruleContent={'content':'@css:section img@data-src'})
        saved = self.save('/comics/sources/rules/import',items=[dict(rule=rule)])['saved'][0]
        test = self.post('/comics/sources/rules/test',source=saved)
        self.assertEqual(test['level'],'readable',test)
        self.site['/p.png'] = b'not a picture'
        test = self.post('/comics/sources/rules/test',source=saved)
        self.assertEqual((test['stage'],test['level']),('图片解码','connected'))
        self.site['/p.png'] = self.png('green')
        self.save('/comics/sources/rules/change',ids=[saved],enabled=True)
        row = self.post('/comics/sources/search',source=saved)['items'][0]
        key = self.post('/comics/sources/add',source=saved,item=row)['id']
        detail = self.get('/comics/detail/'+key)
        cid = detail['chapters'][0]['id']
        page = self.client.get('/api/comics/chapters/'+cid+'/pages/0')
        self.assertEqual(page.content,self.site['/p.png'])
        self.assertEqual(self.client.post('/api/comics/downloads',json={'id':key}).status_code,400)
        self.save('/comics/sources/rules/change',ids=[saved],allow_download=True)
        self.assertEqual(self.post('/comics/downloads',id=key,chapters=[cid])['count'],1)
        self.save('/comics/sources/rules/change',ids=[saved],enabled=False)
        self.assertEqual(self.get('/comics/downloads')[0]['status'],'paused')
        rule2 = dict(name='手工规则',kind='site',url='https://comic.example.org',rules=dict(
            search='/search?q={query}',results='.//a',chapters='.//a',images='.//img'))
        result = self.post('/comics/sources/rules/preview',content=json.dumps([rule2,rule,RULE,dict(rule2,lan=True)]))
        self.assertEqual([bool(x['error']) for x in result],[False,False,True,True])

    volumes = '/comics/downloads/volumes'

    def queued_file(self, name):
        url = 'https://comic.example.org/'+name
        self.site['/'+name] = self.bundle({'01.png':self.png('red')})
        sid = self.save('/comics/sources/save',kind='direct',url=url,name=name,enabled=True)['id']
        self.save('/comics/sources/rules/change',ids=[sid],allow_download=True)
        item = dict(title=name,mode='file',url=url)
        task = self.save(self.volumes+'/start',source=sid,item=item)['task']
        return task, sid

    def volume(self, task):
        return next(r for r in self.get(self.volumes) if r['id']==task)

    def test_global_pause_requeues_running_volumes_but_respects_individual_pause(self):
        worker = self.app.state.comic_network.volumes
        task, _ = self.queued_file('running.cbz')
        manual, _ = self.queued_file('manual.cbz')
        self.save(self.volumes+'/action',id=manual,action='pause')

        def during_transfer(src,url,*args,**kwargs):
            if kwargs.get('output'):
                self.save('/comics/activity',paused=True)
            return self.fetch(src,url,*args,**kwargs)

        self.requests.side_effect = during_transfer
        worker.run_one()
        self.assertTrue(self.get('/comics/activity')['paused'])
        self.assertEqual(self.volume(task)['status'],'waiting')
        self.requests.side_effect = self.fetch
        self.requests.reset_mock()
        worker.run_one()
        self.requests.assert_not_called()
        self.save('/comics/activity',paused=False)
        worker.run_one()
        self.assertEqual(self.volume(task)['status'],'ready')
        self.assertEqual(self.volume(manual)['status'],'paused')

    def test_changed_volume_can_retry_without_replacing_chapters(self):
        worker = self.app.state.comic_network.volumes
        task, sid = self.queued_file('book.cbz')
        worker.run_one()
        key = self.save(self.volumes+'/action',id=task,action='add')['id']
        cid = self.get('/comics/detail/'+key)['chapters'][0]['id']
        # 模拟原有离线卷册不可用，保留旧记录和原件。
        with self.app.state.store.transaction() as db:
            db.execute('UPDATE comic_chapters SET downloaded=0 WHERE id=?',(cid,))
        original = self.site['/book.cbz']
        self.site['/book.cbz'] = self.bundle({'01.png':self.png('green')})
        item = dict(title='book.cbz',mode='file',url='https://comic.example.org/book.cbz')
        self.assertEqual(task,self.save(self.volumes+'/start',source=sid,item=item)['task'])
        worker.run_one()
        self.assertEqual(self.volume(task)['status'],'failed')
        self.assertIn('原站文件或章节已变化',self.volume(task)['error'])
        self.assertFalse(list(self.app.state.store.directory.glob('comic-downloads/*/preview.*')))
        self.site['/book.cbz'] = original
        self.save(self.volumes+'/action',id=task,action='retry')
        worker.run_one()
        self.assertEqual(self.volume(task)['status'],'ready')
        self.assertEqual(key,self.save(self.volumes+'/action',id=task,action='add')['id'])
        self.assertEqual(cid,self.get('/comics/detail/'+key)['chapters'][0]['id'])

    def test_volume_permission_rechecked_after_scan(self):
        from inkdesk.comic_volumes import scan_download
        worker = self.app.state.comic_network.volumes
        task, sid = self.queued_file('granted.cbz')
        worker.run_one()

        def revoke(*args):
            chapters = scan_download(*args)
            self.save('/comics/sources/rules/change',ids=[sid],allow_download=False)
            return chapters

        with patch('inkdesk.comic_volumes.scan_download',side_effect=revoke) as check:
            response = self.client.post('/api'+self.volumes+'/action',
                json=dict(id=task,action='add',generation=self.generation))
            check.assert_called_once()
        self.assertEqual(response.status_code,400)
        self.assertFalse(self.get('/comics')['items'])
        self.assertEqual(self.volume(task)['status'],'ready')
        self.save('/comics/sources/rules/change',ids=[sid],allow_download=True)
        self.assertTrue(self.save(self.volumes+'/action',id=task,action='add')['id'])

    def test_file_acquisition_checks_previews_and_deduplicates(self):
        pdf = BytesIO()
        with closing(pdfium.PdfDocument.new()) as doc:
            doc.new_page(220,330).close()
            doc.new_page(180,300).close()
            doc.save(pdf)
        files = {
            'one.cbz':self.bundle({'10.png':self.png('red'),'2.png':self.png('green')}),
            'two.zip':self.bundle({'2.png':self.png('blue'),'1.png':self.png('yellow')}),
            'book.pdf':pdf.getvalue(),
            'volume.zip':self.bundle({'volume.pdf':pdf.getvalue()}),
            'bad.zip':self.bundle({'../a.png':self.png('red')}),
        }
        base = '/comics/downloads/volumes'
        for filename,blob in files.items():
            with self.subTest(filename=filename):
                url = 'https://comic.example.org/'+filename
                self.site['/'+filename]=blob
                sid = self.save('/comics/sources/save',kind='direct',url=url,name=filename,enabled=True)['id']
                self.save('/comics/sources/rules/change',ids=[sid],allow_download=True)
                item = dict(mode='file',title=filename,url=url)
                meta = self.post(base+'/inspect',source=sid,item=item)
                self.assertEqual(meta['size'],len(blob))
                task = self.save(base+'/start',source=sid,item=item)['task']
                self.assertEqual(task,self.save(base+'/start',source=sid,item=item)['task'])
                self.app.state.comic_network.volumes.run_one()
                ready = next(r for r in self.get(base) if r['id']==task)
                if filename=='bad.zip':
                    self.assertEqual(ready['status'],'failed')
                    continue
                if filename=='volume.zip':
                    self.assertEqual(ready['status'],'done')
                    self.assertEqual(ready['comic_id'],self.save(base+'/start',source=sid,item=item)['id'])
                    self.assertFalse(list(self.app.state.store.directory.glob('comic-downloads/*/preview.*')))
                    continue
                self.assertEqual(ready['status'],'ready',ready)
                self.assertEqual(ready['chapters'][0]['pages'],2)
                for n in (0,1):
                    image = self.client.get('/api'+base+'/'+task+'/preview/0/'+str(n))
                    self.assertEqual(image.status_code,200)
                    with Image.open(BytesIO(image.content)) as decoded:
                        decoded.load()
                if filename=='one.cbz':
                    with patch('inkdesk.comic_storage.record_download', side_effect=ValueError('记录不可写')):
                        self.assertEqual(self.client.post('/api'+base+'/action',
                            json=dict(id=task,action='add',generation=self.generation)).status_code,400)
                    self.assertEqual(self.client.get('/api'+base+'/'+task+'/preview/0/0').status_code,200)
                    self.assertFalse(self.get('/comics')['items'])
                key = self.save(base+'/action',id=task,action='add')['id']
                cid = self.get('/comics/detail/'+key)['chapters'][0]['id']
                page = self.client.get('/api/comics/chapters/'+cid+'/pages/0')
                self.assertEqual(page.status_code,200)
                if filename=='one.cbz':
                    self.assertEqual(page.content,self.png('green'))
                self.assertEqual(key,self.save(base+'/start',source=sid,item=item)['id'])
        self.assertEqual(len(self.get('/comics')['items']),3)

    def test_protected_comic_target_never_falls_through_to_another_copy(self):
        base = '/comics/sources/rules'
        rule = dict(RULE, bookSourceType=2, ruleContent={'content': '@css:section img@data-src'})
        ids = self.save(base+'/import', items=[dict(rule=rule), dict(rule=rule, action='copy')])['saved']
        update = self.update_rule(rule, ids[1], base)
        from inkdesk.comic_net_sources import credential_path
        root = self.app.state.store.root
        before = self.get(base)
        target = next(row for row in before if row['id'] == ids[1])
        # 仅模拟保护标志已存在，不创建或读取任何实际授权内容。
        flag = credential_path(root, target)
        flag.parent.mkdir(parents=True, exist_ok=True)
        flag.touch(exist_ok=False)
        self.assertTrue(target['exportable'])
        target['exportable'] = False
        self.assertEqual(before, self.get(base))
        self.assertEqual(self.post(base+'/export', ids=[ids[1]]), [])
        row = self.post(base+'/preview', content=json.dumps(rule))[0]
        self.assertEqual([t['id'] for t in row['targets']], ids[:1])
        result = self.client.post('/api'+base+'/import', json=dict(generation=self.generation, items=[update]))
        self.assertEqual(result.status_code, 400)
        self.assertEqual(before, self.get(base))
