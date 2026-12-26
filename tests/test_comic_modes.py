"""在中性本地站点样例中核对换源对照位置与各类收藏的追更能力。"""
import unittest
from uuid import uuid4

import test_comic_continuity


class ComicModesTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_comic_continuity.NetworkContinuityTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.api = self.fixture.api

    def shelf(self):
        return {r['id']: r for r in self.api.get('/comics')['items']}

    def test_switch_positions_follow_chapter_ids_even_after_renaming_and_removal(self):
        t, api = self.fixture, self.api
        t.start()
        original, chapter = t.key, t.first
        self.assertIsNone(t.detail()['current_title'])
        api.save('/comics/progress', id=original, chapter_id=chapter, page=0, offset=.27, request_id=str(uuid4()))
        before = t.detail()['progress']
        t.set_chapters(('/b', '第二章'), ('/a', '番外 · 散步'))
        self.assertFalse(t.update()['errors'])
        self.assertEqual(t.detail()['current_title'], '番外 · 散步')
        self.assertFalse(t.detail()['current_missing'])
        t.set_chapters(('/b', '第二章'))
        self.assertFalse(t.update()['errors'])
        t.webdav('1', '2', '3')
        t.start('webdav')
        self.assertIsNone(t.detail()['current_title'])
        self.assertFalse(t.detail()['current_missing'])
        api.save('/comics/progress', id=t.key, chapter_id=t.first, page=2, offset=.41, request_id=str(uuid4()))
        api.requests.reset_mock()
        shelf = self.shelf()
        target = t.detail()
        for row in [api.get('/comics/detail/'+original), shelf[original]]:
            self.assertEqual((row['current_title'], row['current_missing'], row['progress']), ('番外 · 散步', 1, before))
        for row in [target, shelf[t.key]]:
            self.assertEqual(row['current_title'], target['chapters'][0]['title'])
            self.assertEqual(row['progress'], dict(chapter_id=t.first, page=2, offset=.41))
            self.assertFalse(row['current_missing'])
        api.requests.assert_not_called()

    def test_shelf_modes_distinguish_fixed_stream_and_volume_from_disabled_series_and_album(self):
        t, api = self.fixture, self.api
        t.start()
        series = t.key
        api.save('/comics/sources/rules/change', ids=[t.sid], enabled=False)
        t.webdav('1', '2')
        t.start('webdav')
        album = t.key
        api.site['/feed'] = ('<feed xmlns="http://www.w3.org/2005/Atom" xmlns:p="urn:pages">'
                             '<entry><title>四季</title><link rel="stream" p:count="4" '
                             'href="/pages/{pageNumber}.png"/></entry></feed>')
        sid = api.save('/comics/sources/save', kind='opds', name='画册', enabled=True,
                       url='https://books.example.org/feed')['id']
        item = api.post('/comics/sources/search', source=sid)['items'][0]
        stream = api.save('/comics/sources/add', source=sid, item=item)['id']
        task, _ = api.queued_file('sample.cbz')
        t.network.volumes.run_one()
        volume = api.save(api.volumes+'/action', id=task, action='add')['id']
        expected = {series: 'series', album: 'webimages', stream: 'stream', volume: 'file'}
        shelf = self.shelf()
        updates = {r['comic_id']: r for r in api.get('/comics/updates')}
        for key, mode in expected.items():
            for row in [shelf[key], api.get('/comics/detail/'+key), updates[key]]:
                self.assertEqual(row['mode'], mode)
                self.assertTrue(row['favorite'])
        self.assertFalse(updates[series]['enabled'])
        self.assertEqual(shelf[volume]['downloads'], 1)
        api.requests.reset_mock()
        self.assertEqual(api.post('/comics/updates/check'), dict(added=0, errors=[]))
        self.assertEqual(api.requests.call_count, 1)
        self.assertEqual(api.requests.call_args.args[0]['id'], t.sid)
