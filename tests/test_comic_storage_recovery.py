"""使用临时原件、模拟图源和本机测试库验证漫画存储隐私、剩余文件及分级。"""
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from inkdesk.app import create_app
import test_comic_continuity


class StorageRecovery(unittest.TestCase):
    def setUp(self):
        fixture = test_comic_continuity.NetworkContinuityTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.case = fixture
        self.api = fixture.api
        self.route = '/comics/storage/remove'

    def preview(self, **args):
        return self.api.post(self.route+'-preview',**args)

    def rejected(self, preview=False, **args):
        route = '/api'+self.route+('-preview' if preview else '')
        self.assertEqual(self.api.client.post(route,json=args).status_code,400)

    def changed_album(self):
        t = self.case
        t.webdav('1','2','3')
        t.start('webdav')
        self.api.save('/comics/progress',id=t.key,chapter_id=t.first,page=1,offset=.3,
                      request_id=str(uuid4()),seconds=12)
        self.api.save('/comics/bookmarks',id=t.key,chapter_id=t.first,page=1,note='窗口')
        t.download()
        t.webdav('2','3','4')
        self.assertFalse(t.update()['errors'])
        self.assertTrue(t.detail()['chapters'][0]['revised'])
        return t.store.directory/'comic-downloads'/t.first

    def interrupt(self, folder, index=1):
        first = self.preview(chapter_id=self.case.first)
        second = self.preview(token=first['token'])
        original = Path.unlink

        def occupied(path, *args, **kwargs):
            if path == folder/f'{index}.page':
                raise PermissionError('隔离样例占用')
            if path.parent != folder:
                raise AssertionError('不得移除样例以外的文件')
            return original(path,*args,**kwargs)

        with patch.object(Path,'unlink',occupied):
            result = self.api.post(self.route,token=second['token'])
        self.assertEqual(result,{'removed':1,'remaining':3-index})
        self.rejected(token=second['token'])

    def test_repeat_interruption_requires_new_reviews_and_preserves_progress_after_restart(self):
        folder = self.changed_album()
        t = self.case
        before = t.detail()
        self.interrupt(folder)
        self.assertFalse((folder/'0.page').exists())
        self.assertTrue(t.detail()['chapters'][0]['revised'])
        self.assertFalse(self.api.get('/comics/downloads')[0]['can_retry'])
        self.api.client.close()
        reopened = create_app(t.store.root)
        self.api.client = TestClient(reopened)
        self.addCleanup(self.api.client.close)
        t.network = reopened.state.comic_network
        t.network.reconcile()
        entry = self.api.get('/comics/storage/offline')['items'][0]['entries'][0]
        self.assertEqual((entry['count'],entry['reason'],entry['pending_removal']),(2,'',True))
        new = self.preview(chapter_id=t.first)
        self.assertEqual([Path(f['path']).name for f in new['files']],['1.page','2.page'])
        self.rejected(token=new['token'])
        self.assertTrue((folder/'1.page').exists())
        self.interrupt(folder,2)
        last = self.preview(chapter_id=t.first)
        self.assertEqual([Path(f['path']).name for f in last['files']],['2.page'])
        second = self.preview(token=last['token'])
        self.assertEqual(self.api.post(self.route,token=second['token']),{'removed':1,'remaining':0})
        chapter = t.detail()['chapters'][0]
        self.assertFalse(chapter['downloaded'])
        self.assertTrue(chapter['revised'])
        self.assertFalse(self.api.get('/comics/downloads')[0]['can_retry'])
        self.assertEqual(self.api.client.get(t.page[:-1]+'1').status_code,400)
        self.assertFalse(t.update()['errors'])
        live, old = t.detail()['chapters']
        self.assertEqual((old['id'],old['missing']), (t.first,1))
        self.assertNotEqual(live['id'],t.first)
        old_page = t.page
        t.first = live['id']
        t.download()
        self.api.requests.reset_mock()
        self.assertEqual(self.api.client.get(old_page[:-1]+'1').status_code,400)
        new_page = old_page.replace(old['id'],t.first)
        self.assertEqual(self.api.client.get(new_page).content,self.api.site['/art/2.png'])
        self.assertEqual(self.api.client.get(new_page[:-1]+'1').content,self.api.site['/art/3.png'])
        self.api.requests.assert_not_called()
        for key in ('progress','bookmarks','seconds'):
            self.assertEqual(t.detail()[key],before[key])

    def test_remaining_pages_are_rechecked_and_changed_original_is_kept(self):
        folder = self.changed_album()
        self.interrupt(folder)
        first = self.preview(chapter_id=self.case.first)
        (folder/'1.page').write_bytes(b'changed neutral sample')
        self.rejected(True,token=first['token'])
        self.rejected(True,chapter_id=self.case.first)
        self.assertTrue(self.api.get('/comics/storage/offline')['items'][0]['entries'][0]['reason'])
        self.assertEqual((folder/'1.page').read_bytes(),b'changed neutral sample')
        self.assertTrue((folder/'2.page').is_file())

    def test_unexpected_reappearing_file_prevents_resume_and_is_never_included(self):
        folder = self.changed_album()
        self.interrupt(folder)
        (folder/'0.page').write_bytes(b'new file')
        self.rejected(True,chapter_id=self.case.first)
        self.assertEqual((folder/'0.page').read_bytes(),b'new file')
        self.assertTrue((folder/'1.page').is_file())

    def test_unfinished_download_without_a_removal_record_cannot_be_removed(self):
        t = self.case
        t.webdav('1','2')
        t.start('webdav')

        def pause(src,url,*args,**kwargs):
            if url.endswith('/2.png'):
                self.api.save('/comics/downloads/action',chapter_id=t.first,status='paused')
            return self.api.fetch(src,url,*args,**kwargs)

        self.api.requests.side_effect = pause
        t.download()
        entry = self.api.get('/comics/storage/offline')['items'][0]['entries'][0]
        self.assertEqual((entry['count'],entry['reason']),(1,'下载尚未完成'))
        self.rejected(True,chapter_id=t.first)

        # 旧任务仍按原来的文件保护规则保留，换版后可以另选新条目继续阅读。
        old = t.store.directory/'comic-downloads'/t.first/'0.page'
        previous = old.read_bytes()
        self.api.requests.side_effect = self.api.fetch
        t.webdav('2','3')
        self.assertFalse(t.update()['errors'])
        self.assertFalse(t.update()['errors'])
        live, archived = t.detail()['chapters']
        self.assertEqual((archived['id'],archived['missing'],archived['revised']), (t.first,1,1))
        self.assertEqual(self.api.client.get(t.page).status_code,400)
        self.assertEqual(self.api.client.get(t.page.replace(t.first,live['id'])).content,self.api.site['/art/2.png'])
        self.rejected(True,chapter_id=t.first)
        self.assertEqual(old.read_bytes(),previous)

    def link(self, name, color, filename='001.png'):
        root = self.case.store.root.parent/name
        chapter = root/'第一话'
        chapter.mkdir(parents=True)
        page = chapter/filename
        page.write_bytes(self.api.png(color))
        data = self.api.save('/comics/import/preview',paths=[str(root)])
        key = self.api.save('/comics/import/confirm',token=data['token'],mode='link',items=data['items'])['ids'][0]
        return key,page

    def test_relink_uses_page_content_and_leaves_available_volume_in_place(self):
        first, page = self.link('远行 上', 'blue')
        other, still_here = self.link('远行 下', 'green')
        root = page.parent.parent.parent
        moved = root / '移动后' / '远行 上'
        moved.parent.mkdir()
        page.parent.parent.rename(moved)
        # 同名目录与图片在另一个卷中也可能存在，不能只按文件名补错卷。
        impostor = root / '另一版' / '远行 上' / '第一话'
        impostor.mkdir(parents=True)
        (impostor / page.name).write_bytes(self.api.png('yellow'))
        route = '/comics/import/relink'
        refused = self.api.save(route, paths=[str(impostor.parent)], id=first)
        self.assertEqual((refused['updated'], refused['missing']), (0, 1))
        before = self.api.get('/comics/detail/' + other)
        repaired = self.api.save(route, paths=[str(moved), str(still_here.parent.parent)], id='')
        self.assertEqual((repaired['updated'], repaired['missing']), (1, 0))
        self.assertEqual(before, self.api.get('/comics/detail/' + other))
        current = self.api.get('/comics/detail/' + first)
        chapter = current['chapters'][0]['id']
        reread = self.api.client.get('/api/comics/chapters/' + chapter + '/pages/0')
        self.assertEqual(reread.content, self.api.png('blue'))
        again = self.api.save(route, paths=[str(moved)], id='')
        self.assertEqual((again['updated'], again['missing']), (0, 0))

    def test_missing_link_paths_filter_by_owner_without_changing_totals_or_backup(self):
        public,a = self.link('窗前','blue')
        private,b = self.link('松枝','red')
        hidden,c = self.link('远山','yellow')
        restricted,d = self.link('江水','green')
        works = {private:{'private':True},hidden:{'hideTitle':True},restricted:{'rating':'adult'}}
        self.case.prefs(works=works,showAdult=False)
        storage = '/comics/storage'
        def check_size():
            sizes = self.api.get(storage)
            self.assertEqual(sizes['linked'],4)
            self.assertEqual(sizes['linked_bytes'],sum(f.stat().st_size for f in (a,b,c,d)))
            self.assertFalse(sizes['missing'])
        check_size()
        for f in (a,b,c,d):
            f.rename(f.with_suffix('.retained'))
        ordinary = self.api.get(storage)
        self.assertEqual(ordinary['linked'],4)
        self.assertIsNone(ordinary['linked_bytes'])
        self.assertEqual([r['id'] for r in ordinary['missing']],[public])
        self.assertEqual(ordinary['missing'][0]['path'],str(a.parent))
        for f in (b,c,d):
            self.assertNotIn(f.parent.parent.name,json.dumps(ordinary,ensure_ascii=False))
        def private_rows():
            return {r['id']:r for r in self.api.get(storage+'?private=true')['missing']}
        self.assertEqual(set(private_rows()),{private,hidden})
        self.case.prefs(works=works,showAdult=True,separate=True)
        self.assertEqual(set(private_rows()),{private,hidden,restricted})
        self.assertEqual(private_rows()[restricted]['rating'],'adult')
        self.assertEqual([r['id'] for r in self.api.get(storage)['missing']],[public])
        self.case.prefs(works=works,showAdult=True,separate=False)
        self.assertEqual({r['id'] for r in self.api.get(storage)['missing']},{public,restricted})
        for f in (a,b,c,d):
            f.with_suffix('.retained').rename(f)
        check_size()
        exported = self.api.post('/comics/export',linked=True)
        self.assertEqual((exported['comic_linked_chapters'],exported['comic_copied_chapters']),(0,4))
        check_size()

    def test_source_upgrade_and_work_rating_are_applied_without_fetching_rule_lists(self):
        t = self.case
        t.start()
        t.download()
        self.api.requests.reset_mock()

        def check():
            shelf = self.api.get('/comics')['items'][0]
            detail = t.detail()
            group = self.api.get('/comics/storage/offline')['items'][0]
            for row in (shelf,detail,group):
                self.assertEqual((row['id'],row['source_id'],row['rating']),(t.key,t.sid,'adult'))

        with self.subTest('作品上调'):
            t.prefs(work={'rating':'adult'})
            check()
        t.prefs(works={})
        with self.subTest('来源偏好上调'):
            t.prefs(ratings={'comic:'+t.sid:'adult'})
            check()
        with self.subTest('来源声明上调'):
            base = '/comics/sources/rules'
            t.prefs(ratings={'comic:'+t.sid:'general'})
            changed = self.api.update_rule(dict(t.rule,glowRating='adult'),t.sid,base)
            self.api.save(base+'/import',items=[changed])
            check()
        self.api.requests.assert_not_called()

    @unittest.skipUnless(os.name=='nt','Windows 文件共享占用规则')
    def test_actual_open_page_stops_windows_removal_and_releases_for_new_confirmations(self):
        folder = self.changed_album()
        first = self.preview(chapter_id=self.case.first)
        second = self.preview(token=first['token'])
        with (folder/'1.page').open('rb') as opened:
            part = self.api.post(self.route,token=second['token'])
            self.assertEqual(part,{'removed':1,'remaining':2})
            self.assertEqual(opened.read(),self.api.site['/art/2.png'])
        fresh = self.preview(chapter_id=self.case.first)
        self.assertEqual(len(fresh['files']),2)
        final = self.preview(token=fresh['token'])
        self.assertEqual(self.api.post(self.route,token=final['token']),{'removed':2,'remaining':0})
        self.assertTrue(self.case.detail()['chapters'][0]['revised'])
        self.assertFalse(self.case.update()['errors'])
        live, original = self.case.detail()['chapters']
        self.assertEqual((live['revised'], original['id'], original['missing']), (0, self.case.first, 1))

    def test_missing_path_shared_with_hidden_work_cannot_escape_through_public_work(self):
        first,page = self.link('山岭','green')
        second,_ = self.link('树影','red')
        with self.case.store.transaction() as db:
            db.execute("""UPDATE comic_chapters SET locator=json_set(locator,'$.path',?,'$.requires_relink',1)
                        WHERE comic_id=?""",(str(page.parent),second))
        self.case.prefs(works={second:{'private':True}})
        self.assertFalse(self.api.get('/comics/storage')['missing'])
        self.case.prefs(works={first:{'private':True},second:{'private':True}})
        rows = self.api.get('/comics/storage?private=true')['missing']
        self.assertEqual([r['path'] for r in rows],[str(page.parent)])

    def test_failed_backup_does_not_disclose_a_hidden_page_name(self):
        key, page = self.link('清风','blue','雨后清晨.png')
        self.case.prefs(works={key:{'private':True}})
        page.rename(page.with_suffix('.retained'))
        response = self.api.client.post('/api/comics/export',json={'linked':True})
        self.assertEqual(response.status_code,400)
        self.assertNotIn('雨后清晨',response.json()['detail'])
        self.assertNotIn('清风',response.json()['detail'])
        self.assertTrue(page.with_suffix('.retained').is_file())
