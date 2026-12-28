"""位置只取自新进度。退出重读、旧时长、书库切换和漫画重放互不污染。"""
import unittest
from datetime import datetime
from uuid import uuid4

import test_online
import test_recovery
import test_comic_continuity


class ReadingJournalTests(unittest.TestCase):
    def setUp(self):
        self.api = test_recovery.RecoveryTests()
        self.addCleanup(self.api.doCleanups)
        self.api.setUp()
        self.path = self.api.book()
        self.key = self.path.rsplit('/', 1)[-1]

    def test_old_sessions_do_not_make_up_locations(self):
        with self.api.store.transaction() as db:
            db.execute("INSERT INTO book_sessions VALUES('legacy',?,'2015-10-11','2015-10-11',321)", (self.key,))
        self.assertEqual(self.api.send(self.path + '/journey')['items'], [])
        view = self.api.send('/books/almanac', book_ids=[self.key])
        self.assertEqual(sum(i['seconds'] for i in view['items']), 321)
        self.assertFalse(self.api.send('/books/almanac')['items'])
        self.assertFalse(self.api.post(self.path + '/journey/start', action='reread',
                                      entry_id='sample', updated_at='').is_success)

    def test_round_starts_with_a_real_position_and_is_idempotent(self):
        path = self.path
        state = self.api.send(path + '/state', base_revision=0, session_id='test', request_id=str(uuid4()),
                              duration_seconds=13, chapter=4, offset=2)
        with self.api.store.transaction() as db:
            db.execute("UPDATE books SET status='read' WHERE id=?", (self.key,))
        original = dict(action='reread', entry_id=str(uuid4()), updated_at=state['updated_at'])
        a = self.api.send(path + '/journey/start', **original)
        self.assertTrue(a['location']['completed'])
        self.assertEqual(self.api.client.get('/api' + path).json()['status'], 'reading')
        self.assertEqual((a['location']['chapter'], a['location']['offset']), (4, 2))
        self.assertFalse(self.api.post(path + '/journey/start', generation='stale', **original).is_success)
        self.api.send(path + '/state', base_revision=1, session_id='next', request_id=str(uuid4()),
                      duration_seconds=7, chapter=1, offset=0)
        self.assertEqual(self.api.send(path + '/journey/start', **original), a)
        self.assertFalse(self.api.post(path + '/journey/start', action='review', entry_id='changed',
                                      updated_at='2000-01-01').is_success)
        locations = self.api.send(path + '/journey')['items']
        self.assertEqual(len(locations), 3)
        self.assertEqual(next(i for i in locations if i['action']=='reread')['location']['chapter'], 4)
        view = self.api.send('/books/almanac', book_ids=[self.key, self.key])
        self.assertEqual(sum(i['seconds'] for i in view['items']), 20)
        self.assertEqual(sum(i['rereads'] for i in view['items']), 1)
        self.api.send('/books/remove', book_ids=[self.key])
        self.assertFalse(self.api.send('/books/almanac', book_ids=[self.key])['items'])
        self.assertFalse(self.api.post(path + '/journey').is_success)

    def test_comic_daily_seconds_are_not_duplicated_on_replay(self):
        api = test_comic_continuity.ComicContinuityTests()
        self.addCleanup(api.doCleanups)
        api.setUp()
        chapter = api.load()
        payload = dict(id=api.key, chapter_id=chapter, page=1, offset=0, half='left', seconds=17,
                       request_id=str(uuid4()))
        payload['active_seconds'] = [int(datetime(2025, 1, 2).timestamp()) + i for i in range(-8, 9)]
        api.send('progress', **payload)
        api.send('progress', **payload)
        self.assertEqual(api.detail()['history'][0]['half'], 'left')
        bookmark = dict(id=api.key, chapter_id=chapter, page=1, offset=0.34, note='按半页回看')
        mark = api.send('bookmarks', **bookmark, half='right')['bookmarks'][0]
        self.assertEqual(mark['half'], 'right')
        self.assertEqual(api.send('bookmarks', **bookmark)['bookmarks'][0]['half'], 'right')
        self.assertEqual(api.send('bookmarks', id=api.key, remove_id=mark['id'], note=bookmark['note'])['bookmarks'], [])
        self.assertEqual(api.detail()['progress']['half'], 'left')
        result = api.client.post('/api/books/almanac', json={'generation': api.generation, 'comic_ids': [api.key]})
        self.assertTrue(result.is_success)
        self.assertEqual(sum(i['seconds'] for i in result.json()['items']), 17)
        self.assertEqual([(row['day'], row['seconds']) for row in result.json()['items'] if row['seconds']],
                         [('2025-01-02', 9), ('2025-01-01', 8)])
        bad = api.post('progress', **{**payload, 'request_id': str(uuid4()), 'seconds': 16})
        self.assertFalse(bad.is_success)
        self.assertEqual(api.detail()['seconds'], 17)

    def test_online_session_splits_across_midnight_and_receipts_do_not_repeat(self):
        web = test_online.OnlineTests()
        self.addCleanup(web.doCleanups)
        web.setUp()
        key = web.add()
        midnight = int(datetime(2025, 1, 2).timestamp())
        payload = dict(request_id=str(uuid4()), chapter=0, offset=2, chapter_length=9,
                       session_id='daily', duration_seconds=3, active_seconds=[midnight - 1, midnight, midnight + 1])
        web.save(web.path + '/state', **payload)
        web.save(web.path + '/state', **payload)
        web.save(web.path + '/state', **{**payload, 'request_id': str(uuid4()), 'active_seconds': [midnight + 2] * 3})
        result = web.save('/books/almanac', book_ids=[key])
        self.assertEqual([(r['day'], r['seconds']) for r in result['items']], [('2025-01-02', 5), ('2025-01-01', 1)])
