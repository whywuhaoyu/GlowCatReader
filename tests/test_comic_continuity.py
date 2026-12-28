"""漫画真实图片目录、补页、进度回执和分类整理，全部在合成库运行。"""
from base64 import b64encode
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image
from inkdesk import comics
from inkdesk.app import create_app
import test_online


class ComicContinuityTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = create_app(root / 'data')
        self.store = app.state.store
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.generation = self.store.generation()
        self.root = root / '渡口'
        self.folder = self.root / '第1话'
        self.folder.mkdir(parents=True)
        self.add_page('001', 'red')
        self.add_page('002', 'green')

    def add_page(self, name, color):
        Image.new('RGB', (24, 32), color).save(self.folder / (name + '.png'))

    def post(self, url, **body):
        return self.client.post('/api/comics/' + url, json={'generation': self.generation, **body})

    def send(self, url, **body):
        response = self.post(url, **body)
        self.assertTrue(response.is_success, response.text[:150])
        return response.json()

    def confirm(self, preview, mode='link'):
        return self.send('import/confirm', token=preview['token'], mode=mode, items=preview['items'])

    def load(self, mode='link'):
        info = self.send('import/preview', paths=[str(self.root)])
        self.key = self.confirm(info, mode)['ids'][0]
        return self.detail()['chapters'][0]['id']

    def detail(self):
        return self.client.get('/api/comics/detail/' + self.key).json()

    def test_switching_to_an_inner_page_preserves_the_uploaded_cover_and_position(self):
        chapter = self.load()
        original = self.detail()
        image = b64encode((self.folder / '001.png').read_bytes()).decode()
        url = '/api/comics/cover/' + self.key
        self.send('edit', ids=[self.key], custom_cover=image)
        uploaded = self.client.get(url).content
        stamp = self.detail()['cover_revision']
        self.send('edit', ids=[self.key], cover_chapter=chapter, cover_page=1,
                  expected_cover_revision=stamp)
        page = self.client.get(url).content
        self.assertNotEqual(uploaded, page)
        self.assertTrue(self.detail()['has_custom'])
        self.assertFalse(self.post('edit', ids=[self.key], cover_action='restore',
                                   expected_cover_revision=stamp).is_success)
        self.assertFalse(self.post('edit', ids=[self.key], cover_action='restore',
                                   generation='old').is_success)
        self.assertEqual(self.detail()['cover_source'], 'page')
        revision = self.detail()['cover_revision']
        self.send('edit', ids=[self.key], cover_chapter=chapter, cover_page=1)
        self.assertEqual(self.detail()['cover_revision'], revision)
        self.send('edit', ids=[self.key], cover_action='restore')
        self.assertEqual(self.client.get(url).content, uploaded)
        self.send('edit', ids=[self.key], cover_action='restore')
        self.assertEqual(self.client.get(url).content, page)
        self.send('edit', ids=[self.key], cover_action='custom')
        self.assertEqual(self.client.get(url).content, uploaded)
        self.assertTrue(self.detail()['has_cover_page'])
        self.assertEqual(self.detail()['progress'], original['progress'])
        self.assertEqual(self.detail()['history'], original['history'])

    def test_failed_cover_restore_keeps_upload_when_old_page_is_missing(self):
        chapter = self.load()
        self.send('edit', ids=[self.key], cover_chapter=chapter, cover_page=1)
        self.send('edit', ids=[self.key], custom_cover=b64encode((self.folder / '001.png').read_bytes()).decode())
        stamp = self.detail()['cover_revision']
        with self.store.transaction() as db:
            db.execute('UPDATE comic_chapters SET missing=1 WHERE id=?', (chapter,))
        self.assertFalse(self.post('edit', ids=[self.key], cover_action='restore').is_success)
        self.assertEqual(self.detail()['cover_source'], 'custom')
        self.assertEqual(self.detail()['cover_revision'], stamp)

    def test_same_progress_receipt_does_not_duplicate_time_or_rewind(self):
        first = self.load()
        self.folder = self.root / '第2话'
        self.folder.mkdir()
        self.add_page('001', 'blue')
        self.confirm(self.send('import/rescan', id=self.key))
        second = self.detail()['chapters'][1]['id']
        old = dict(id=self.key, chapter_id=first, page=1, offset=.3, finished=True,
                   request_id=str(uuid4()), seconds=15, settings={'fit': 'width'})
        self.assertEqual(self.send('progress', **old), self.send('progress', **old))
        self.assertEqual(self.detail()['seconds'], 15)
        self.send('progress', **dict(old, request_id=str(uuid4()), finished=False))
        self.assertEqual(self.detail()['seconds'], 30)
        self.send('progress', id=self.key, chapter_id=second, page=0, seconds=3,
                  request_id=str(uuid4()), settings={'fit': 'height'})
        self.send('progress', **old)
        state = self.detail()
        self.assertEqual(state['seconds'], 33)
        self.assertEqual(state['settings']['fit'], 'height')
        self.assertEqual(state['progress']['chapter_id'], second)
        self.assertEqual([r['is_read'] for r in state['chapters']], [1, 0])
        self.assertEqual(self.post('progress', **dict(old, page=0)).status_code, 400)
        self.assertEqual(self.post('progress', **dict(old, request_id='')).status_code, 400)
        self.assertEqual(state, self.detail())

    def test_reread_requires_a_new_completion(self):
        chapter = self.load()

        def read(page=0, finished=False):
            self.send('progress', id=self.key, chapter_id=chapter, page=page, seconds=1,
                      request_id=str(uuid4()), finished=finished)
            return self.detail()['status']

        self.assertEqual(read(), 'reading')
        self.send('edit', ids=[self.key], status='done')
        self.assertEqual(read(), 'done')
        self.send('edit', ids=[self.key], status='reading')
        self.assertEqual(read(), 'reading')
        self.assertEqual(self.detail()['chapters'][0]['is_read'], 1)
        self.assertEqual(read(1, True), 'done')
        self.send('chapters/mark', id=self.key, chapters=[chapter], read=False)
        self.assertEqual(read(1), 'reading')

    def check_append(self, mode):
        chapter = self.load(mode)
        self.send('bookmarks', id=self.key, chapter_id=chapter, page=1, note='灯下')
        self.send('progress', id=self.key, chapter_id=chapter, page=1, finished=True,
                  request_id=str(uuid4()), seconds=2)
        self.send('edit', ids=[self.key], cover_chapter=chapter, cover_page=1)
        before = self.detail()
        page = '/api/comics/chapters/' + chapter + '/pages/1'
        original = self.client.get(page).content
        self.add_page('003', 'blue')
        scan = self.send('import/rescan', id=self.key)
        item = scan['items'][0]
        info = item['chapters'][0]
        self.assertEqual((info['old_pages'], info['pages'], info['added_pages']), (2, 3, 1))
        self.assertEqual(self.confirm(scan)['ids'], [self.key])
        after = self.detail()
        self.assertEqual([(r['id'], r['page_count'], r['is_read']) for r in after['chapters']], [(chapter, 3, 1)])
        for field in ('progress', 'history', 'seconds', 'bookmarks', 'cover_chapter', 'cover_page'):
            self.assertEqual(before[field], after[field])
        self.assertEqual(self.client.get(page).content, original)
        self.assertEqual(self.client.get(page[:-1] + '2').content, (self.folder / '003.png').read_bytes())
        same = self.send('import/rescan', id=self.key)
        self.assertEqual(same['items'][0]['duplicate_count'], 1)
        self.assertEqual(self.confirm(same)['ids'], [])
        self.add_page('000', 'purple')
        moved = self.send('import/rescan', id=self.key)
        self.assertTrue(moved['items'][0]['chapters'][0]['conflict'])
        self.assertEqual(self.post('import/confirm', token=moved['token'], mode=mode,
                                   items=moved['items']).status_code, 400)
        self.assertEqual(after, self.detail())

    def test_append_linked_pages(self):
        self.check_append('link')

    def test_append_copied_pages(self):
        self.check_append('copy')

    def test_replacement_and_changed_preview_cannot_overwrite(self):
        self.load()
        self.add_page('003', 'blue')
        preview = self.send('import/rescan', id=self.key)
        self.add_page('001', 'yellow')
        self.assertEqual(self.post('import/confirm', token=preview['token'], mode='link',
                                   items=preview['items']).status_code, 400)
        conflict = self.send('import/rescan', id=self.key)
        self.assertTrue(conflict['items'][0]['chapters'][0]['conflict'])
        self.assertEqual(len(self.detail()['chapters']), 1)
        self.assertEqual(self.detail()['chapters'][0]['page_count'], 2)

    def test_organization_accepts_200_characters_and_protects_legacy_names(self):
        self.load()
        for field in ('category', 'group_name'):
            for length in (199, 200):
                name = '😀' * length
                self.send('edit', ids=[self.key], **{field: name})
                self.send('edit', ids=[self.key], **{field: '新'})
                self.send('undo-organization', field=field, target='新', previous={self.key: name})
                self.assertEqual(self.detail()[field], name)
            long = '溪' * 201
            self.assertEqual(self.post('edit', ids=[self.key], **{field: long}).status_code, 400)
            with self.store.transaction() as db:
                db.execute(f'UPDATE comics SET {field}=? WHERE id=?', (long, self.key))
            self.send('edit', ids=[self.key], title='旧书', **{field: long})
            move = self.post('edit', ids=[self.key], **{field: '新'})
            self.assertEqual(move.status_code, 400)
            self.assertEqual(self.detail()[field], long)

    def test_registered_folder_and_undo_use_the_same_limit(self):
        self.load()
        for field in ('category', 'group_name'):
            for length in (199, 200):
                name = '🌊' * length
                self.send('folders', kind=field, name=name)
                self.send('edit', ids=[self.key], **{field: name})
                deleted = self.send('delete-organization', field=field, name=name)
                self.send('undo-organization', field=field, target='', previous=deleted['previous'],
                          removed=deleted['removed'])
                self.assertEqual(self.detail()[field], name)
            self.assertEqual(self.post('folders', kind=field, name='🌊' * 201).status_code, 400)

    def test_organization_batch_is_atomic_for_legacy_and_newer_edits(self):
        self.load()
        other = str(uuid4())
        with self.store.transaction() as db:
            db.execute("INSERT INTO comics(id,title,category) VALUES(?,?,?)", (other, '对岸', '夜' * 201))
        keys = [self.key, other]
        self.assertEqual(self.post('edit', ids=keys, category='新').status_code, 400)
        self.assertEqual(self.detail()['category'], '')
        self.send('edit', ids=[other], title='对岸', category='灯')
        self.send('edit', ids=keys, category='新')
        self.send('edit', ids=[other], category='更新')
        self.assertEqual(self.post('undo-organization', field='category', target='新',
                                   previous={self.key: '', other: '灯'}).status_code, 400)
        self.assertEqual(self.detail()['category'], '新')
        with self.store.read() as db:
            self.assertEqual(db.execute('SELECT category FROM comics WHERE id=?', (other,)).fetchone()[0], '更新')


class NetworkContinuityTests(unittest.TestCase):
    def setUp(self):
        self.api = test_online.OnlineTests()
        self.addCleanup(self.api.doCleanups)
        self.api.setUp()
        self.addCleanup(self.api.client.close)
        self.store = self.api.app.state.store
        self.network = self.api.app.state.comic_network
        self.rule = dict(test_online.RULE, bookSourceType=2, ruleContent={'content':'@css:section img@data-src'})
        self.api.site['/a'] = '<section><img data-src="/pa.png" alt="样张一"></section>'
        self.api.site['/b'] = '<section><img data-src="/pb.png" alt="样张二"></section>'
        self.api.site['/pa.png'] = self.api.png('blue')
        self.api.site['/pb.png'] = self.api.png('green')

    def start(self, kind='legado'):
        api = self.api
        if kind == 'legado':
            source = api.save('/comics/sources/rules/import', items=[dict(rule=self.rule)])['saved'][0]
        elif kind == 'webdav':
            source = api.save('/comics/sources/save', kind='webdav', name='画集', enabled=False,
                              url='https://books.example.org/art/')['id']
        else:
            self.form = dict(name='自定义画刊', kind='site', enabled=False, url='https://books.example.org/',
                             rules=dict(search='/search?q={query}', results='.//a', title='.//h1',
                                        chapters='.//a', images='.//img'))
            api.site['/work'] = '<div><h1>样书</h1><a href="/a">第一话</a></div>'
            api.site['/a'] = '<section><img src="/pa.png"></section>'
            source = api.save('/comics/sources/save', **self.form)['id']
            self.form['id'] = source
        self.sid = source
        api.save('/comics/sources/rules/change', ids=[source], enabled=True, allow_download=True)
        item = api.post('/comics/sources/search', source=source)['items'][0]
        self.key = api.save('/comics/sources/add', source=source, item=item)['id']
        self.first = self.detail()['chapters'][0]['id']
        self.page = '/api/comics/chapters/'+self.first+'/pages/0'
        self.cover = '/api/comics/cover/'+self.key

    def prefs(self, work=None, **settings):
        if work:
            settings.update(works={self.key:work})
        self.api.save('/preferences', items={'inkdesk.privacy':settings})

    def detail(self):
        return self.api.get('/comics/detail/'+self.key)

    def update(self):
        return self.api.post('/comics/updates/check', id=self.key)

    def download(self):
        self.api.post('/comics/downloads', id=self.key, chapters=[self.first])
        self.network._download(*self.network._claim_download())

    def set_chapters(self, *items):
        self.api.site['/toc'] = json.dumps(dict(list=[dict(url=u,title=t) for u,t in items]))

    def webdav(self, *links):
        items = ''.join('<response><href>/art/'+p+'.png</href></response>' for p in links)
        self.api.site['/art/'] = '<multistatus xmlns="DAV:">'+items+'</multistatus>'
        for p in links:
            self.api.site['/art/'+p+'.png'] = self.api.png((16,32,int(p)))

    def test_reorder_and_withdrawal_keep_bookmarks_visits_offline_and_chapter_identity(self):
        self.start()
        key, first, api = self.key, self.first, self.api
        second = self.detail()['chapters'][1]['id']
        api.save('/comics/bookmarks', id=key, chapter_id=first, page=0, note='山色')
        api.save('/comics/progress', id=key, chapter_id=first, page=0, offset=.41, request_id=str(uuid4()), finished=True)
        self.download()
        old = self.detail()
        self.set_chapters(('/b','第二话改名'), ('/c','第三话'), ('/c','第三话'))
        self.assertEqual(self.update(), {'added':1,'errors':[]})
        new = self.detail()
        self.assertEqual([row['title'] for row in new['chapters']], ['第二话改名','第三话','第一章'])
        for name in ('bookmarks','history','progress'):
            self.assertEqual(new[name], old[name])
        self.assertEqual(new['chapters'][0]['id'], second)
        last = new['chapters'][-1]
        self.assertEqual(last['id'],first)
        self.assertTrue(last['missing'] and last['downloaded'] and last['is_read'])
        updates = api.get('/comics/updates')[0]
        self.assertEqual((updates['withdrawn'],updates['renamed'],updates['added'],updates['current_missing']), (1,1,1,1))
        self.assertEqual((updates['latest'],updates['total'],updates['read_count']), ('第三话',2,0))
        api.requests.reset_mock()
        self.assertEqual(api.client.get(self.page).content, api.site['/pa.png'])
        api.requests.assert_not_called()
        self.set_chapters(('/a','第一章'), ('/b','第二话改名'))
        self.assertFalse(self.update()['errors'])
        restored = self.detail()
        self.assertEqual([r['id'] for r in restored['chapters'][:2]], [first,second])
        self.assertTrue(restored['chapters'][0]['is_read'])
        self.assertFalse(restored['chapters'][0]['missing'])
        self.assertTrue(restored['chapters'][2]['missing'])
        self.assertEqual(restored['progress'], old['progress'])
        api.save('/comics/chapters/mark', id=key, chapters=[second], read=True)
        self.assertEqual(self.detail()['status'], 'done')
        self.assertEqual(api.get('/comics')['items'][0]['count'], 2)
        self.assertEqual(api.get('/comics/updates')[0]['next_unread'], None)

    def test_withdrawn_task_cannot_fetch_remote_and_empty_update_is_not_a_withdrawal(self):
        self.start()
        api = self.api
        api.post('/comics/downloads', id=self.key, chapters=[self.first])
        before = self.detail()
        last_success = api.get('/comics/updates')[0]['last_success']
        self.set_chapters()
        self.assertTrue(self.update()['errors'])
        self.assertEqual(self.detail()['chapters'],before['chapters'])
        self.assertEqual(api.get('/comics/updates')[0]['last_success'],last_success)
        self.set_chapters(('/b','第二章'))
        self.assertFalse(self.update()['errors'])
        task = api.get('/comics/downloads')[0]
        self.assertFalse(task['can_retry'])
        self.assertEqual(task['status'],'failed')
        api.requests.reset_mock()
        self.assertEqual(api.client.get(self.page).status_code,400)
        self.assertEqual(api.post('/comics/downloads', id=self.key, chapters=[self.first])['count'],0)
        self.assertIsNone(self.network._claim_download())
        self.assertFalse(api.client.post('/api/comics/downloads/action', json=dict(
            generation=api.generation,chapter_id=self.first,status='waiting')).is_success)
        api.requests.assert_not_called()

    def test_online_album_reordering_preserves_the_old_position_and_requires_a_fresh_selection(self):
        self.webdav('1','2','3')
        self.start('webdav')
        self.api.save('/comics/progress', id=self.key, chapter_id=self.first, page=2, offset=.63, request_id=str(uuid4()))
        self.api.save('/comics/bookmarks', id=self.key, chapter_id=self.first, page=1, offset=.4, note='旧版第二页')
        before = self.detail()
        self.webdav('1','3')
        self.assertEqual(self.update(), {'added':0, 'errors':[]})
        self.assertFalse(self.update()['errors'])
        current = self.detail()
        for name in ('bookmarks','history','progress'):
            self.assertEqual(before[name],current[name])
        live, old = current['chapters']
        self.assertNotEqual(live['id'],self.first)
        self.assertEqual((old['id'],old['page_count'],old['missing'],old['revised']), (self.first,3,1,1))
        self.assertEqual((live['page_count'],live['is_new']), (2,0))
        self.assertEqual(self.api.client.get(self.page[:-1]+'1').status_code,400)
        self.assertEqual(self.api.client.get(self.page.replace(self.first,live['id'])[:-1]+'1').content,
                         self.api.site['/art/3.png'])

    def test_webdav_tail_growth_refreshes_size_and_unread_without_duplicate_chapter(self):
        self.webdav('2','1')
        self.start('webdav')
        self.assertEqual(self.api.client.get(self.page).content,self.api.site['/art/1.png'])
        self.api.save('/comics/progress', id=self.key,chapter_id=self.first,page=1,offset=.65,
                      request_id=str(uuid4()),finished=True)
        self.webdav('10','2','1')
        self.assertEqual(self.update()['errors'],[])
        current = self.detail()
        self.assertEqual(len(current['chapters']),1)
        chapter = current['chapters'][0]
        self.assertEqual((chapter['id'],chapter['page_count'],chapter['is_new'],chapter['is_read']), (self.first,3,1,0))
        self.assertEqual(current['progress']['page'],1)
        self.assertEqual(self.api.client.get(self.page[:-1]+'2').content,self.api.site['/art/10.png'])
        self.assertEqual(self.api.client.get(self.page).content,self.api.site['/art/1.png'])
        self.webdav()
        self.assertTrue(self.update()['errors'])
        self.assertEqual(self.detail()['chapters'], current['chapters'])

    def test_downloaded_album_append_and_reordered_pages_do_not_mix_revisions(self):
        self.webdav('1','2')
        self.start('webdav')
        self.download()
        self.webdav('1','2','3')
        self.assertFalse(self.update()['errors'])
        row = self.detail()['chapters'][0]
        self.assertEqual(row['page_count'], 3)
        self.assertFalse(row['downloaded'])
        self.assertEqual(self.api.get('/comics/downloads')[0]['status'],'paused')
        self.download()
        self.webdav('2','3','4')
        self.assertFalse(self.update()['errors'])
        self.assertEqual(self.api.get('/comics/updates')[0]['revised'],1)
        self.assertTrue(self.detail()['chapters'][0]['downloaded'])
        self.api.requests.reset_mock()
        self.assertEqual(self.api.client.get(self.page).content,self.api.site['/art/1.png'])
        self.assertEqual(self.api.client.get(self.page[:-1]+'2').content,self.api.site['/art/3.png'])
        self.api.requests.assert_not_called()

    def test_rule_change_invalidates_old_page_endpoint_and_cover(self):
        self.start('site')
        first = self.api.client.get(self.page)
        cover = self.api.client.get(self.cover)
        self.assertTrue(first.is_success and cover.is_success)
        form = dict(self.form, rules=dict(self.form['rules'],imagesUrl='@data-src'))
        self.api.save('/comics/sources/save', **form)
        self.api.save('/comics/sources/rules/change', ids=[self.sid],enabled=True)
        self.api.site['/a'] = '<section><img src="/pa.png" data-src="/pb.png"></section>'
        self.api.requests.reset_mock()
        self.assertEqual(self.api.client.get(self.page).content,self.api.site['/pb.png'])
        self.assertNotEqual(self.api.client.get(self.cover).content, cover.content)
        self.assertFalse(any(call.args[1].endswith('/pa.png') for call in self.api.requests.call_args_list))

    def test_cover_and_page_caches_obey_later_privacy_changes_and_allow_local_reading(self):
        self.start()
        api = self.api
        self.download()
        self.assertEqual(api.client.get(self.page).status_code,200)
        first = api.client.get(self.cover)
        self.assertTrue(first.is_success)
        self.assertIn('no-store',first.headers['cache-control'])
        self.prefs(dict(hideCover=True))
        self.assertEqual(api.client.get(self.cover).status_code,400)
        api.save('/comics/edit',ids=[self.key],custom_cover=b64encode(api.png('gray')).decode())
        self.assertEqual(api.client.get(self.cover).status_code,400)
        self.prefs(dict(rating='adult'))
        self.assertEqual(api.client.get(self.page).status_code,400)
        self.assertEqual(api.client.get(self.cover).status_code,400)
        api.requests.reset_mock()
        self.prefs(dict(rating='adult'),showAdult=True,localOnly=True,covers='show')
        self.assertEqual(api.client.get(self.page).content,api.site['/pa.png'])
        self.assertTrue(api.client.get(self.cover).is_success)
        item = api.get('/comics/storage/offline')['items'][0]
        self.assertEqual((item['source_id'],item['comic_id'],item['id']), (self.sid,self.key,self.key))
        self.assertIn('rating',item)
        api.requests.assert_not_called()

    def test_rule_preview_suppresses_private_example_before_requesting_images(self):
        self.start('site')
        self.prefs(dict(private=True,hideCover=True))
        self.api.requests.reset_mock()
        for step in (2,3,4,5):
            result = self.api.post('/comics/sources/check-rule', source=self.form, step=step)
            self.assertNotIn('样书',result['message'])
            self.assertNotIn('第一话',result['message'])
            self.assertNotIn('cover', result)
        self.assertTrue(all(call.args[1].endswith('/search?q=') for call in self.api.requests.call_args_list))

    def test_retry_checks_current_work_and_local_only_before_mutating_queue(self):
        self.start()
        api = self.api
        api.post('/comics/downloads', id=self.key, chapters=[self.first])
        api.save('/comics/downloads/action',chapter_id=self.first,status='paused')
        api.requests.reset_mock()
        for prefs in (dict(localOnly=True),dict(work=dict(rating='adult'))):
            self.prefs(**prefs)
            result = api.client.post('/api/comics/downloads/action',json=dict(generation=api.generation,chapter_id=self.first,status='waiting'))
            self.assertEqual(result.status_code, 400)
            task = api.get('/comics/downloads')[0]
            self.assertEqual(task['status'],'paused')
            self.assertFalse(task['can_retry'])
        self.prefs()
        self.assertTrue(api.get('/comics/downloads')[0]['can_retry'])
        api.save('/comics/downloads/action',chapter_id=self.first,status='waiting')
        self.assertEqual(api.get('/comics/downloads')[0]['status'],'waiting')
        api.requests.assert_not_called()

    def test_corrupt_completed_page_is_retained_and_not_reported_as_ready(self):
        self.start()
        self.download()
        api = self.api
        path = self.store.directory/'comic-downloads'/self.first/'0.page'
        path.write_bytes(b'broken-neutral')
        api.requests.reset_mock()
        self.assertEqual(api.client.get(self.page).status_code,400)
        self.assertFalse(self.detail()['chapters'][0]['downloaded'])
        task = api.get('/comics/downloads')[0]
        self.assertTrue(task['damaged'])
        self.assertEqual(task['status'],'failed')
        self.assertFalse(task['can_retry'])
        self.assertEqual(path.read_bytes(),b'broken-neutral')
        api.requests.assert_not_called()
        self.assertIn('第 1 页',task['error'])
        self.assertIn('异常',api.get('/comics/storage/offline')['items'][0]['entries'][0]['reason'])
        body = dict(generation=api.generation,chapter_id=self.first,status='waiting')
        self.assertEqual(api.client.post('/api/comics/downloads/action',json=body).status_code,400)
        # 模拟用户自行保留隔离样例。产品不移动、替换或删除异常文件。
        held = path.with_suffix('.retained')
        path.rename(held)
        self.prefs(localOnly=True)
        self.assertFalse(api.get('/comics/downloads')[0]['can_retry'])
        self.assertEqual(api.client.post('/api/comics/downloads/action',json=body).status_code,400)
        self.prefs(localOnly=False)
        self.assertTrue(api.get('/comics/downloads')[0]['can_retry'])
        self.assertFalse(self.detail()['chapters'][0]['downloaded'])
        api.post('/comics/downloads/action',**body)
        self.network._download(*self.network._claim_download())
        self.assertTrue(self.detail()['chapters'][0]['downloaded'])
        self.assertEqual(held.read_bytes(),b'broken-neutral')
        self.assertEqual(path.read_bytes(),api.site['/pa.png'])

    def test_restart_detects_empty_page_and_identifies_where_to_recover(self):
        self.webdav('1','2')
        self.start('webdav')
        self.download()
        path = self.store.directory/'comic-downloads'/self.first/'1.page'
        path.write_bytes(b'')
        self.network.reconcile()
        task = self.api.get('/comics/downloads')[0]
        self.assertEqual((task['status'],task['damaged'],task['can_retry']),('failed',1,False))
        self.assertIn('第 2 页',task['error'])
        self.assertEqual(path.read_bytes(),b'')

    def test_partial_recovery_and_rule_replacement_reject_incompatible_page_order(self):
        self.start()
        api = self.api
        api.site['/a'] = '<section><img data-src="/pa.png"><img data-src="/pb.png"></section>'
        api.post('/comics/downloads', id=self.key, chapters=[self.first])
        received = 0

        def pause_at_second(src,url,*args,**kwargs):
            nonlocal received
            if url.endswith('/pb.png'):
                received += 1
                api.save('/comics/downloads/action',chapter_id=self.first,status='paused')
            return api.fetch(src,url,*args,**kwargs)

        api.requests.side_effect = pause_at_second
        self.network._download(*self.network._claim_download())
        api.requests.side_effect = api.fetch
        self.assertEqual(received,1)
        row = api.get('/comics/downloads')[0]
        self.assertEqual((row['done'],row['status']), (1,'paused'))
        saved = api.post('/backups')
        preview = api.post('/restore/preview',path=saved['path'])
        prior = api.generation
        api.generation = api.save('/restore/commit',path=saved['path'],fingerprint=preview['fingerprint'])['generation']
        for old_request in ({}, {'generation': prior}, {'generation': ''}):
            for target in ({'chapter_id': self.first}, {'chapter_ids': [self.first]}):
                stale = api.client.post('/api/comics/downloads/action', json={**old_request, **target, 'status': 'cancelled'})
                self.assertEqual(stale.status_code, 400)
                self.assertEqual(api.get('/comics/downloads')[0]['status'], 'paused')
        old = self.store.directory/'comic-downloads'/self.first/'0.page'
        self.assertEqual(old.read_bytes(),api.site['/pa.png'])
        api.site['/a'] = '<section><img src="/pb.png"><img src="/pa.png"></section>'
        base = '/comics/sources/rules'
        changed = api.update_rule(dict(self.rule,ruleContent=dict(content='@css:section img@src')),self.sid,base)
        api.save(base+'/import', items=[changed])
        api.save(base+'/change',ids=[self.sid],enabled=True,allow_download=True)
        api.requests.reset_mock()
        # 跳过 prepare 的直接请求也不能在规则变化后混用旧图页，缩略图不触发联网。
        self.assertEqual(api.client.get(self.page+'?thumbnail=true').status_code,404)
        api.requests.assert_not_called()
        self.assertEqual(api.client.get(self.page).status_code,400)
        failed = api.client.post('/api/comics/network/prepare',json=dict(chapter_id=self.first))
        self.assertEqual(failed.status_code,400)
        self.assertTrue(self.detail()['chapters'][0]['revised'])
        self.assertFalse(api.get('/comics/downloads')[0]['can_retry'])
        self.assertEqual(api.client.get(self.page).status_code,400)
        self.assertEqual(api.client.get(self.page+'?thumbnail=true').status_code,400)
        self.assertEqual(old.read_bytes(),api.site['/pa.png'])
        self.assertFalse(old.with_name('1.page').exists())
        self.assertFalse(any(c.args[1].endswith('.png') for c in api.requests.call_args_list))
        self.assertFalse(self.update()['errors'])
        live = self.detail()['chapters'][0]
        self.assertFalse(live['missing'])
        self.assertNotEqual(live['id'],self.first)
        self.assertEqual(api.client.get(self.page.replace(self.first,live['id'])).content,api.site['/pb.png'])
        self.assertEqual(old.read_bytes(),api.site['/pa.png'])

    def test_rule_replacement_revalidates_both_image_lists_and_ignores_stale_responses(self):
        self.start()
        api = self.api
        self.assertEqual(api.client.get(self.page).content,api.site['/pa.png'])
        with self.store.transaction() as db:
            raw = json.loads(db.execute('SELECT locator FROM comic_chapters WHERE id=?',(self.first,)).fetchone()[0])
            raw['episode']['images'] = raw['images']
            db.execute('UPDATE comic_chapters SET locator=? WHERE id=?',(json.dumps(raw),self.first))
        base = '/comics/sources/rules'
        changed = api.update_rule(dict(self.rule,ruleContent=dict(content='@css:section img@src')),self.sid,base)
        api.save(base+'/import', items=[changed])
        with self.store.read() as db:
            locator = json.loads(db.execute('SELECT locator FROM comic_chapters WHERE id=?',(self.first,)).fetchone()[0])
            self.assertNotIn('images',locator)
            self.assertNotIn('images',locator['episode'])
        api.save(base+'/change',ids=[self.sid],enabled=True)
        api.site['/a'] = '<section><img src="/pb.png"></section>'
        self.assertEqual(api.client.get(self.page).content,api.site['/pb.png'])

    def test_revocation_before_write_blocks_task_and_preserves_previous_progress(self):
        self.start()
        api = self.api
        api.post('/comics/downloads',id=self.key,chapters=[self.first])
        api.save('/comics/progress',id=self.key,chapter_id=self.first,page=0,offset=.62,request_id=str(uuid4()))
        before = self.detail()['progress']
        original = self.network.read_page
        def limited(*args,**kwargs):
            result = original(*args,**kwargs)
            self.prefs(localOnly=True)
            return result
        with patch.object(self.network,'read_page',side_effect=limited):
            self.network._download(*self.network._claim_download())
        self.assertEqual(api.get('/comics/downloads')[0]['status'],'paused')
        self.assertFalse((self.store.directory/'comic-downloads'/self.first/'0.page').exists())
        self.assertEqual(self.detail()['progress'],before)

    def test_webdav_embedded_urls_are_not_restored_but_full_offline_copy_is_readable(self):
        self.webdav('1','2')
        self.start('webdav')
        self.download()
        api = self.api
        with self.store.transaction() as db:
            raw = json.loads(db.execute('SELECT locator FROM comic_chapters WHERE id=?',(self.first,)).fetchone()[0])
            raw['episode']['images'] = raw['images']
            db.execute('UPDATE comic_chapters SET locator=? WHERE id=?',(json.dumps(raw),self.first))
        saved = api.post('/backups')
        preview = api.post('/restore/preview',path=saved['path'])
        api.generation = api.save('/restore/commit',path=saved['path'],fingerprint=preview['fingerprint'])['generation']
        with self.store.read() as db:
            loc = json.loads(db.execute('SELECT locator FROM comic_chapters WHERE id=?',(self.first,)).fetchone()[0])
        self.assertNotIn('images',loc)
        self.assertNotIn('images',loc['episode'])
        api.requests.reset_mock()
        self.prefs(localOnly=True)
        self.assertEqual(api.post('/comics/network/prepare',chapter_id=self.first)['page_count'],2)
        self.assertEqual(api.client.get(self.page).content,api.site['/art/1.png'])
        api.requests.assert_not_called()

    def test_restored_incomplete_volume_is_marked_unavailable_without_replacing_archive(self):
        api = self.api
        task, _ = api.queued_file('neutral.cbz')
        self.network.volumes.run_one()
        key = api.save(api.volumes+'/action',id=task,action='add')['id']
        first = api.get('/comics/detail/'+key)['chapters'][0]['id']
        with self.store.read() as db:
            loc = json.loads(db.execute('SELECT locator FROM comic_chapters WHERE id=?',(first,)).fetchone()[0])
        path = self.store.directory/loc['path']
        path.write_bytes(b'incomplete-neutral-archive')
        api.requests.reset_mock()
        response = api.client.get('/api/comics/chapters/'+first+'/pages/0')
        self.assertEqual(response.status_code,400)
        self.assertEqual(api.volume(task)['offline'],'missing')
        self.assertEqual(path.read_bytes(),b'incomplete-neutral-archive')
        api.requests.assert_not_called()

    def test_migrate_old_tables_without_losing_active_position_or_subscriptions(self):
        self.start()
        api = self.api
        api.save('/comics/progress',id=self.key,chapter_id=self.first,page=0,offset=.57,request_id=str(uuid4()))
        original = self.detail()
        with self.store.transaction() as db:
            db.execute('ALTER TABLE comic_chapters DROP COLUMN missing')
            db.execute('ALTER TABLE comic_subscriptions DROP COLUMN renamed')
            db.execute('ALTER TABLE comic_subscriptions DROP COLUMN last_success')
            comics.create_comic_tables(db)
        after = self.detail()
        self.assertEqual(after['chapters'],original['chapters'])
        self.assertEqual(after['progress'],original['progress'])
        self.assertEqual(after['favorite'],original['favorite'])
        self.assertTrue(after['source_enabled'])
        update = api.get('/comics/updates')[0]
        self.assertEqual(update['checked'],update['last_success'])
        self.assertEqual(update['renamed'],0)

    def test_stale_search_does_not_return_results_or_touch_replaced_source(self):
        self.start('site')
        api = self.api
        def replace(src,url,*args,**kwargs):
            response = api.fetch(src,url,*args,**kwargs)
            if '/search?' in url:
                api.save('/comics/sources/save',**dict(self.form,name='第二版站点'))
            return response
        api.requests.side_effect = replace
        result = api.client.post('/api/comics/sources/search',json=dict(source=self.sid,query='样书'))
        self.assertEqual(result.status_code,400)
        site = next(r for r in api.get('/comics/sources') if r['id']==self.sid)
        self.assertEqual((site['name'],site['checked'],site['error']), ('第二版站点','',''))

    def test_stale_update_does_not_write_an_error_into_new_source(self):
        self.start('site')
        api = self.api
        before = api.get('/comics/updates')[0]
        def replace(src,url,*args,**kwargs):
            api.save('/comics/sources/save',**dict(self.form,name='新站点'))
            raise ValueError('旧站点失败')
        api.requests.side_effect = replace
        current = self.update()
        self.assertTrue(current['errors'])
        after = api.get('/comics/updates')[0]
        self.assertEqual((after['error'],after['checked']), (before['error'],before['checked']))
        self.assertEqual(after['source'],'新站点')

    def test_after_confirmed_removal_new_version_can_be_obtained_without_mixing_pages(self):
        self.webdav('1','2')
        self.start('webdav')
        self.download()
        self.webdav('2','3')
        self.assertFalse(self.update()['errors'])
        self.assertTrue(self.detail()['chapters'][0]['revised'])
        api = self.api
        route = '/comics/storage/remove'
        first = api.post(route+'-preview',chapter_id=self.first)
        self.assertFalse(api.client.post('/api'+route,json={'token':first['token']}).is_success)
        self.assertTrue(self.detail()['chapters'][0]['downloaded'])
        first = api.post(route+'-preview',chapter_id=self.first)
        second = api.post(route+'-preview',token=first['token'])
        result = api.post(route,token=second['token'])
        self.assertEqual(result,{'removed':2,'remaining':0})
        self.assertFalse(self.detail()['chapters'][0]['revised'])
        self.download()
        api.requests.reset_mock()
        self.assertEqual(api.client.get(self.page).content,api.site['/art/2.png'])
        api.requests.assert_not_called()

    def test_stale_permission_on_cancelled_task_does_not_override_original_progress(self):
        self.start()
        api = self.api
        api.post('/comics/downloads',id=self.key,chapters=[self.first])
        api.save('/comics/downloads/action',chapter_id=self.first,status='cancelled')
        api.save('/comics/sources/rules/change',ids=[self.sid],enabled=False)
        item = api.get('/comics/downloads')[0]
        self.assertFalse(item['can_retry'])
        self.assertFalse(api.client.post('/api/comics/downloads/action',json=dict(
            generation=api.generation,chapter_id=self.first,status='waiting')).is_success)
        self.assertEqual(api.get('/comics/downloads')[0]['status'],'cancelled')
        self.assertEqual(self.detail()['favorite'],1)
