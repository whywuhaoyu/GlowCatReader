"""受控站点和本机数据库异常覆盖整卷、分话和小说队列。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import errno
import json
import sqlite3
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_online


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.api = test_online.OnlineTests()
        self.addCleanup(self.api.doCleanups)
        self.api.setUp()
        self.addCleanup(self.api.client.close)
        self.store = self.api.app.state.store
        self.network = self.api.app.state.comic_network
        self.volumes = self.network.volumes

    def test_volume_full_disk_retries_same_task(self):
        api = self.api
        key, _ = api.queued_file('harbor.cbz')
        with patch('inkdesk.comic_net_sources.request', side_effect=OSError(errno.ENOSPC, 'private-file')):
            self.volumes.run_one()
        failed = api.volume(key)
        self.assertEqual(failed['status'], 'failed')
        self.assertIn('空间不足', failed['error'])
        self.assertNotIn('private-file', failed['error'])
        api.save(api.volumes+'/action', id=key, action='retry')
        self.volumes.run_one()
        self.assertEqual([(r['id'], r['status']) for r in api.get(api.volumes)], [(key, 'ready')])

    def test_novel_full_disk_preserves_downloaded_chapter(self):
        api = self.api
        book = api.add()
        url = '/online-books/downloads'
        self.assertEqual(api.save(url+'/queue', book_id=book, scope='all')['queued'], 2)
        api.library.run_one()
        original = self.store.transaction

        @contextmanager
        def full_on_commit(*args, **kwargs):
            with original(*args, **kwargs) as db:
                yield db
                if db.execute("SELECT count(*) FROM online_downloads WHERE status='done'").fetchone()[0] == 2:
                    error = sqlite3.OperationalError('private-file')
                    error.sqlite_errorcode = sqlite3.SQLITE_FULL
                    raise error

        with patch.object(self.store, 'transaction', full_on_commit):
            api.library.run_one()
        failed = next(r for r in api.get(url) if r['status'] == 'failed')
        self.assertIn('空间不足', failed['error'])
        self.assertNotIn('private-file', failed['error'])
        self.assertEqual(api.get(api.path)['downloaded'], 1)
        api.requests.reset_mock()
        self.assertIn('下一页内容', api.get(api.path+'/chapters/0')['text'])
        api.requests.assert_not_called()
        api.save(url+'/action', book_id=book, action='retry')
        self.assertTrue(api.library.run_one())
        self.assertFalse(api.library.run_one())
        self.assertEqual(api.get(api.path)['downloaded'], 2)

    def interrupt_page_download(self, event):
        api = self.api
        key, chapters = self.comic()
        self.assertEqual(api.post('/comics/downloads', id=key, chapters=chapters[:1])['count'], 1)
        original = self.store.transaction
        blocked = False

        @contextmanager
        def recovering(*args, **kwargs):
            nonlocal blocked
            if blocked:
                blocked = False
                raise sqlite3.OperationalError('private-file')
            with original(*args, **kwargs) as db:
                yield db

        def fail(*args):
            nonlocal blocked
            blocked = True
            raise OSError(errno.ENOSPC, 'private-file')

        waited = []

        def interrupt(seconds):
            waited.append(seconds)
            if seconds != 2:
                return len(waited) >= 3
            with self.assertRaisesRegex(ValueError, '暂时无法保存'):
                self.store.check_download_writes('pages')
            self.store.check_download_writes('novels')
            if event == 'pause':
                api.save('/comics/downloads/action', chapter_id=chapters[0], status='paused', from_status='running')
            elif event == 'change':
                with original() as db:
                    self.store.set_meta(db, 'generation', str(uuid4()))
            return event == 'exit'

        with patch.object(self.network, '_download', side_effect=fail) as download, \
                patch.object(self.store, 'transaction', recovering), \
                patch.object(self.network.stop, 'wait', side_effect=interrupt):
            self.network._worker()
        self.assertEqual(waited.count(2), 1)
        self.assertEqual(download.call_count, 1)
        self.store.check_download_writes('pages')
        with self.store.read() as db:
            row = db.execute('SELECT status,error FROM comic_downloads WHERE chapter_id=?', (chapters[0],)).fetchone()
        return key, chapters, row

    def test_page_storage_failure_respects_pause(self):
        _, _, row = self.interrupt_page_download('pause')
        self.assertEqual(row['status'], 'paused')

    def test_page_storage_failure_drops_late_write_after_library_change(self):
        _, _, row = self.interrupt_page_download('change')
        self.assertEqual(row['status'], 'running')
        self.assertFalse(row['error'])

    def test_page_storage_failure_interrupts_backoff_on_exit(self):
        _, _, row = self.interrupt_page_download('exit')
        self.assertEqual(row['status'], 'running')
        self.assertFalse(row['error'])

    def test_page_storage_interruption_only_retries_failure_record(self):
        key, chapters, row = self.interrupt_page_download('resume')
        api = self.api
        self.assertEqual(row['status'], 'failed')
        self.assertIn('空间不足', row['error'])
        self.assertNotIn('private-file', row['error'])
        self.assertEqual(api.post('/comics/downloads', id=key, chapters=chapters[:1])['count'], 1)
        self.network._download(*self.network._claim_download())
        self.assertIsNone(self.network._claim_download())

    def test_volume_availability_after_reconciliation_restore_and_refetch(self):
        api = self.api
        task, source = api.queued_file('shore.cbz')
        self.volumes.run_one()
        key = api.save(api.volumes + '/action', id=task, action='add')['id']
        path = '/comics/detail/' + key
        chapter = api.get(path)['chapters'][0]['id']
        self.assertEqual(api.volume(task)['offline'], 'available')
        api.save('/comics/progress', id=key, chapter_id=chapter, page=0, request_id=str(uuid4()), seconds=12)
        api.save('/comics/bookmarks', id=key, chapter_id=chapter, page=0, note='港口')
        before = api.get(path)
        with self.store.read() as db:
            loc = json.loads(db.execute('SELECT locator FROM comic_chapters WHERE id=?', (chapter,)).fetchone()[0])
        original = self.store.directory / loc['path']
        original.rename(original.with_name('synthetic-backup'))
        api.requests.reset_mock()
        self.network.reconcile()
        self.assertEqual(api.volume(task)['offline'], 'missing')
        archive = api.post('/backups')
        preview = api.post('/restore/preview', path=archive['path'])
        result = api.save('/restore/commit', path=archive['path'], fingerprint=preview['fingerprint'])
        api.generation = result['generation']
        self.assertEqual(api.volume(task)['offline'], 'missing')
        self.assertFalse(api.volume(task)['can_reacquire'])
        self.assertEqual(api.get('/comics')['items'][0]['downloads'], 0)
        api.requests.assert_not_called()
        api.save('/comics/sources/rules/change', ids=[source], enabled=True, allow_download=True)
        self.assertTrue(api.volume(task)['can_reacquire'])
        self.assertEqual(api.post('/comics/downloads', id=key)['task'], task)
        self.volumes.run_one()
        self.assertEqual(api.save(api.volumes + '/action', id=task, action='add')['id'], key)
        self.assertEqual(api.volume(task)['offline'], 'available')
        restored = api.get(path)
        for field in ('bookmarks', 'progress', 'seconds'):
            self.assertEqual(before[field], restored[field])
        self.assertEqual(restored['chapters'][0]['id'], chapter)
        api.save('/comics/edit', ids=[key], trashed=True)
        self.assertEqual(api.volume(task)['offline'], 'trashed')

    def test_volume_retry_keeps_work_policy_and_pending_preview_honors_revocation(self):
        api = self.api
        task, source = api.queued_file('bay.cbz')
        self.volumes.run_one()
        key = api.save(api.volumes + '/action', id=task, action='add')['id']
        with self.store.transaction() as db:
            db.execute('UPDATE comic_chapters SET downloaded=0 WHERE comic_id=?',(key,))
        data = dict(source=source,item=dict(title='bay.cbz',mode='file',url='https://comic.example.org/bay.cbz'))
        def restrict(value):
            api.save('/preferences', items={'inkdesk.privacy':{'works':{key:{'rating':value}}}})
        restrict('adult')
        api.requests.reset_mock()
        for endpoint in ('inspect','start'):
            result = api.client.post('/api'+api.volumes+'/'+endpoint, json=dict(generation=api.generation,**data))
            self.assertEqual(result.status_code,400)
        api.requests.assert_not_called()
        restrict('general')
        self.assertEqual(api.save(api.volumes+'/start',**data)['task'],task)
        self.assertEqual(api.volume(task)['comic_id'],key)
        api.save(api.volumes+'/action',id=task,action='pause')
        restrict('adult')
        api.requests.reset_mock()
        self.assertEqual(api.client.post('/api'+api.volumes+'/action',json=dict(
            generation=api.generation,id=task,action='retry')).status_code,400)
        api.requests.assert_not_called()
        restrict('general')
        api.save(api.volumes+'/action',id=task,action='retry')
        self.volumes.run_one()
        self.assertEqual(api.volume(task)['status'],'ready')
        preview = '/api'+api.volumes+'/'+task+'/preview/0/0'
        self.assertEqual(api.client.get(preview).status_code,200)
        api.save('/comics/sources/rules/change',ids=[source],allow_download=False)
        self.assertEqual(api.client.get(preview).status_code,400)
        self.assertEqual(api.volume(task)['status'],'ready')

    def comic(self):
        api = self.api
        api.site['/a'] = '<section><img data-src="/p.png"></section>'
        api.site['/p.png'] = api.png('green')
        rule = dict(test_online.RULE, bookSourceType=2, ruleContent={'content': '@css:section img@data-src'})
        sid = api.save('/comics/sources/rules/import', items=[dict(rule=rule)])['saved'][0]
        api.save('/comics/sources/rules/change', ids=[sid], enabled=True, allow_download=True)
        item = api.post('/comics/sources/search', source=sid)['items'][0]
        key = api.post('/comics/sources/add', source=sid, item=item)['id']
        return key, [r['id'] for r in api.get('/comics/detail/' + key)['chapters']]

    def test_backup_counts_volumes_pages_partial_and_missing_files(self):
        api = self.api
        def backup():
            saved = api.post('/backups')
            return saved['path'], api.post('/restore/preview', path=saved['path'])

        def volume(name, count):
            url = 'https://comic.example.org/' + name
            api.site['/' + name] = api.bundle({f'{index:02}.png': api.png((index, 16, 120)) for index in range(count)})
            sid = api.save('/comics/sources/save', kind='direct', url=url, name=name, enabled=True)['id']
            api.save('/comics/sources/rules/change', ids=[sid], allow_download=True)
            task = api.save(api.volumes + '/start', source=sid, item=dict(title=name, mode='file', url=url))['task']
            self.volumes.run_one()
            key = api.save(api.volumes + '/action', id=task, action='add')['id']
            return api.get('/comics/detail/' + key)['chapters'][0]['id']

        def counts(preview):
            return tuple(preview[name] for name in ('comic_download_files', 'comic_download_pages',
                                                    'comic_partial_pages', 'comic_missing_pages'))
        first = volume('harbor.cbz', 12)
        one, report = backup()
        self.assertEqual(counts(report), (1, 12, 0, 0))
        second = volume('ferry.cbz', 3)
        key, chapters = self.comic()
        api.site['/a'] = '<section>' + ''.join(f'<img data-src="/p{i}.png">' for i in range(12)) + '</section>'
        for i in range(12):
            api.site[f'/p{i}.png'] = api.png((25, 15, i))
        api.post('/comics/downloads', id=key, chapters=chapters[:1])
        self.network._download(*self.network._claim_download())
        self.assertEqual(counts(backup()[1]), (14, 27, 0, 0))
        with self.store.read() as db:
            location = json.loads(db.execute('SELECT locator FROM comic_chapters WHERE id=?', (second,)).fetchone()[0])
        path = self.store.directory / location['path']
        path.rename(path.with_name('moved'))
        part = self.store.directory / 'comic-downloads' / chapters[0] / '10.page'
        part.rename(part.with_suffix('.moved'))
        self.assertEqual(counts(backup()[1]), (12, 12, 11, 4))
        api.generation = api.save('/restore/commit', path=one, fingerprint=report['fingerprint'])['generation']
        api.requests.reset_mock()
        for index in range(12):
            response = api.client.get(f'/api/comics/chapters/{first}/pages/{index}')
            self.assertEqual(response.content, api.png((index, 16, 120)))
        api.requests.assert_not_called()

    def test_actual_additions_and_atomic_claim(self):
        key, chapters = self.comic()
        self.api.save('/comics/activity', paused=True)
        def queue(ids):
            return self.api.post('/comics/downloads', id=key, chapters=ids)['count']
        self.assertEqual([queue(chapters[:1]) for _ in range(3)], [1, 0, 0])
        self.assertEqual(len(self.api.get('/comics/downloads')), 1)
        with patch.object(self.store, 'transaction', side_effect=AssertionError('暂停时不能写入')):
            self.assertIsNone(self.network._claim_download())
        self.api.save('/comics/activity', paused=False)
        start = threading.Barrier(2)
        def claim(_):
            start.wait(timeout=5)
            return self.network._claim_download()
        with ThreadPoolExecutor(max_workers=2) as pool:
            claimed = list(pool.map(claim, range(2)))
        self.assertEqual([item[0] for item in claimed if item], chapters[:1])
        self.assertEqual(queue(chapters), 1)
        self.assertIsNone(self.network._claim_download())  # 同来源仍串行
        with self.store.transaction() as db:
            db.execute("UPDATE comic_downloads SET status='failed' WHERE chapter_id=?", (chapters[0],))
        self.assertEqual(queue(chapters), 1)
        with self.store.transaction() as db:
            db.execute("UPDATE comic_chapters SET downloaded=1")
            db.execute("UPDATE comic_downloads SET status='done'")
        with patch.object(self.store, 'transaction', side_effect=AssertionError('已完成时不能申请写事务')):
            self.assertIsNone(self.network._claim_download())
        self.assertEqual(queue(chapters), 0)

    def test_query_and_claim_failures_are_retried_once_without_duplicate_tasks(self):
        api = self.api
        task, _ = api.queued_file('coast.cbz')
        api.save('/online-books/downloads/queue', book_id=api.add(), scope='current')
        for worker, stop, args in ((self.volumes.worker, self.network.stop, ()),
                                    (api.library._worker, api.library.stop, (False,))):
            attempts = []
            def faulty(name):
                original = getattr(self.store, name)
                @contextmanager
                def call(*a, **kw):
                    if name not in attempts:
                        attempts.append(name)
                        raise sqlite3.OperationalError('模拟未获得数据库连接')
                    with original(*a, **kw) as db:
                        yield db
                return call
            with patch.object(self.store, 'read', faulty('read')), patch.object(self.store, 'transaction', faulty('transaction')), \
                    patch.object(stop, 'wait', side_effect=[False, False, False, True]):
                worker(*args)
            self.assertEqual(attempts, ['read', 'transaction'])
        self.assertEqual(api.volume(task)['status'], 'ready')
        self.assertEqual([r['status'] for r in api.get('/online-books/downloads')], ['done'])
        self.assertEqual(sum(bool(call.kwargs.get('output')) for call in api.requests.call_args_list), 1)

    def test_persistent_storage_error_is_sanitized_and_stop_interrupts_backoff(self):
        api = self.api
        for obj, worker, stop, args, url in (
            (self.volumes, self.volumes.worker, self.network.stop, (), api.volumes),
            (api.library, api.library._worker, api.library.stop, (False,), '/online-books/downloads')
        ):
            with patch.object(obj, 'run_one', side_effect=sqlite3.OperationalError('private-file')) as run, \
                    patch.object(stop, 'wait', side_effect=[False] * 7 + [True]) as wait:
                worker(*args)
                delays = [call.args[0] for call in wait.call_args_list]
                self.assertEqual(run.call_count, 7)
                self.assertGreater(delays[-1], delays[0])
                self.assertLessEqual(max(delays), 30)
            reply = api.client.get('/api' + url)
            self.assertEqual(reply.status_code, 400)
            self.assertIn('队列', reply.json()['detail'])
            self.assertNotIn('private-file', reply.text)
            with patch.object(stop, 'wait', side_effect=[False, True]):
                worker(*args)
            self.assertEqual(api.get(url), [])
