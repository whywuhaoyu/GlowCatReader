"""离线检查不取远程资源、不标记损坏、不影响漫画和网书的原有阅读状态。"""
from unittest import TestCase
from unittest.mock import patch
from pathlib import Path, PureWindowsPath
from uuid import uuid4

from inkdesk import comic_network

import test_comic_continuity
import test_online


class LibraryHealthTests(TestCase):
    def setUp(self):
        self.comic = test_comic_continuity.ComicContinuityTests()
        self.addCleanup(self.comic.doCleanups)
        self.comic.setUp()

    def test_exclude_network_and_mapped_drives_before_file_access(self):
        self.assertTrue(comic_network.is_shared(PureWindowsPath(r'\\server\books\volume')))
        api = self.comic
        api.load()
        with patch('inkdesk.library_health.is_shared', return_value=True), \
                patch('inkdesk.library_health._safe', side_effect=AssertionError('unexpected read')):
            self.assertIn('映射盘', api.send('health', id=api.key)['issues'][0])
        key = str(uuid4())
        loc = {'path': f'comic-downloads/{key}/archive.cbz'}
        with patch.object(comic_network, '_locations', return_value=(None, [Path('mapped')])), \
                patch.object(comic_network, 'is_shared', return_value=True), \
                patch.object(Path, 'is_dir', side_effect=AssertionError('mapped directory')), \
                patch.object(Path, 'resolve', side_effect=AssertionError('mapped archive')):
            with self.assertRaises(comic_network.SharedLocation):
                comic_network.safe_path(api.store, key, local_only=True)
            with self.assertRaises(comic_network.SharedLocation):
                comic_network.archive_store(api.store, loc, local_only=True)

    def test_linked_images(self):
        api = self.comic
        api.load()
        first = api.detail()
        self.assertEqual(api.send('health', id=api.key)['issues'], [])
        api.add_page('002', 'blue')
        self.assertIn('文件变化', api.send('health', id=api.key)['issues'][0])
        self.assertEqual(api.detail(), first)
        self.assertFalse(api.post('health', id=api.key, generation='old').is_success)
        api.folder.joinpath('001.png').rename(api.folder / 'other.png')
        self.assertIn('缺页', api.send('health', id=api.key)['issues'][0])

    def test_managed_archive_uses_its_own_digest(self):
        api = self.comic
        api.load('copy')
        api.add_page('001', 'orange')
        self.assertEqual(api.send('health', id=api.key)['issues'], [])
        files = list((api.store.directory / 'assets' / 'comics').glob('*.cbz'))
        self.assertTrue(files)
        files[0].write_bytes(b'invalid')
        self.assertIn('无法解析', api.send('health', id=api.key)['issues'][0])
        self.assertEqual(files[0].read_bytes(), b'invalid')

    def test_no_network_or_queue_changes_for_missing_and_damaged_online_chapters(self):
        web = test_online.OnlineTests()
        self.addCleanup(web.doCleanups)
        web.setUp()
        key = web.add()
        def issues():
            web.requests.reset_mock()
            item = web.save('/books/health', book_ids=[key])['items'][0]
            web.requests.assert_not_called()
            return item['issues']
        self.assertIn('在线', issues()[0])
        web.save('/online-books/downloads/queue', book_id=key, scope='all')
        web.library.run_one()
        self.assertIn('尚未离线', issues()[0])
        web.library.run_one()
        self.assertFalse(issues())
        with web.app.state.store.transaction() as db:
            db.execute("UPDATE online_chapters SET checksum='' WHERE book_id=? AND ordinal=0", (key,))
        before = web.get('/online-books/downloads')
        self.assertIn('重新核对', issues()[0])
        self.assertEqual(before, web.get('/online-books/downloads'))
