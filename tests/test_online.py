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
        updated = self.save('/novel-sources/rules/import',items=[dict(rule=RULE,action='update')])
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
        self.assertFalse(item['source_enabled'] or item['follow'] or self.get('/online-books')['scheduled'])
        self.assertEqual(self.get('/books/settings?book_id='+key)['book_settings']['fontSize'],24)
        self.assertEqual(self.get(self.path+'/chapters/1')['text'],'第二章内容')
        self.requests.assert_not_called()

    def test_cover_rule_update_does_not_invalidate_backup(self):
        self.site['/work'] += '<img src="https://img.example.org/cover.png">'
        rule = dict(RULE,imageDomains=['img.example.org'],ruleBookInfo=dict(RULE['ruleBookInfo'],coverUrl='img@src'))
        key = self.add(rule)
        self.assertTrue(self.get(self.path)['cover_url'])
        self.save('/online-books/downloads/queue',book_id=key,scope='current')
        self.library.run_one()
        self.save(self.path+'/state',chapter=0,offset=2,anchor=dict(before='😀',after='测试'))
        self.save('/novel-sources/rules/import',items=[dict(rule=RULE,action='update')])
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
        self.assertFalse(self.get(self.path)['follow'])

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
        copy = self.post('/comics/sources/save',**rule,enabled=True)
        self.assertFalse(copy['allow_download'])
        changed = self.post('/comics/sources/save',**dict(rule,url='https://other.example.org'),enabled=True,id=ids[0])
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
        sid = self.post('/comics/sources/save',kind='direct',url=url,name=name,enabled=True)['id']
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
                sid = self.post('/comics/sources/save',kind='direct',url=url,name=filename,enabled=True)['id']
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
