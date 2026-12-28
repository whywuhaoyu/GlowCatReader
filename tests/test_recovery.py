"""本地图书、资料候选和恢复后的偏好。全部使用新书库，不访问外部模型。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
import os
import shutil
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from inkdesk.app import create_app
from inkdesk.store import dumps


def uid():
    return str(uuid4())


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('离线测试')))
        self.app = create_app(self.root / 'data')
        self.client = self.enterContext(closing(TestClient(self.app)))
        self.store = self.app.state.store
        self.generation = self.store.generation()

    def get(self, path):
        response = self.client.get('/api' + path)
        self.assertTrue(response.is_success, response.text[:160])
        return response.json()

    def post(self, route, **body):
        return self.client.post('/api' + route, json={'generation': self.generation, **body})

    def send(self, route, **body):
        response = self.post(route, **body)
        self.assertTrue(response.is_success, response.text[:160])
        return response.json()

    def book(self):
        source = self.root / '渡口.txt'
        source.write_text(''.join(f'第{i}章 晨光\n这一段是第{i}章的正文。\n' for i in range(1, 9)), encoding='utf-8')
        result = self.send('/books/import', items=[{'path': str(source),
                                                     'sha256': hashlib.sha256(source.read_bytes()).hexdigest()}])
        return '/books/' + result['items'][0]['book']['id']

    def restore(self):
        saved = self.client.post('/api/backups', json={}).json()
        info = self.client.post('/api/restore/preview', json={'path': saved['path']}).json()
        self.send('/restore/commit', path=saved['path'], fingerprint=info['fingerprint'])
        self.assertNotEqual(self.generation, self.store.generation())

    def test_txt_range_read_matches_old_split_for_bom_gb_crlf_and_long_text(self):
        from inkdesk.books import text_chapters
        for i, (text, encoding) in enumerate((
            ('序言\r\n😀在此\r\n第1章\r\n渡口\r\n第2章\n' + '中' * 200000 + '尾声😀', 'utf-8-sig'),
            ('前言很短\r\n第一章 开篇\r\n雾港😀\r\n第二章 结尾', 'gb18030'),
            ('海😀' * 205000, 'utf-8'),
            ('\ufeff第一章\n\n第二章\n', 'utf-8'),
        )):
            with self.subTest(encoding=encoding, sample=i):
                path = self.root / f'范围 {i}.txt'
                path.write_bytes(text.encode(encoding))
                book = self.send('/books/import', items=[dict(path=str(path), encoding=encoding,
                                                             sha256=hashlib.sha256(path.read_bytes()).hexdigest())])
                key = book['items'][0]['book']['id']
                library = self.app.state.books
                expected = text_chapters(text)
                titles = [ch['title'] for ch in library.detail(key)['chapters']]
                self.assertEqual(titles, [title for title, _ in expected])
                with patch('inkdesk.books.text_contents', side_effect=AssertionError('热切章不应重新解析整本书')):
                    for n in reversed(range(len(expected))):
                        ch = library.chapter(key, n)
                        self.assertEqual((ch['title'], ch['text']), expected[n])
                    with self.assertRaises(ValueError):
                        library.chapter(key, len(expected))
                # 仅替换测试库的托管副本，检查旧边界不会套到已变更的字节上。
                library.file(key).write_bytes('替换后的段落'.encode(encoding))
                self.assertEqual(library.chapter(key, 0)['text'], '替换后的段落')

    def test_local_offsets_keep_last_position_and_validate_utf16_boundaries(self):
        file = self.root / '四字节.txt'
        file.write_bytes('一二😀'.encode())
        result = self.send('/books/import', items=[dict(path=str(file), sha256=hashlib.sha256(file.read_bytes()).hexdigest())])
        path = '/books/' + result['items'][0]['book']['id']
        url = path + '/state'
        state = self.send(url, base_revision=0, offset=2, chapter_length=4, duration_seconds=6)
        for length in (0, 4, 50000):
            with self.subTest(length=length):
                self.assertEqual(self.post(url, base_revision=1, offset=50000, chapter_length=length,
                                           duration_seconds=10, request_id=uid()).status_code, 400)
        self.assertEqual(self.post(url, base_revision=1, offset=2, chapter_length=1).status_code, 400)
        self.assertEqual(self.get(path)['state'], state)
        self.assertEqual(self.get(path)['duration_seconds'], 6)
        for route, extra in (('/bookmarks', {}), ('/annotations', {'quote':'😀'})):
            self.assertEqual(self.post(path + route, chapter=0, offset=5, **extra).status_code, 400)
            self.send(path + route, chapter=0, offset=2, **extra)
        self.assertEqual(len(self.get(path)['annotations']), 1)
        end = dict(base_revision=1, offset=4, chapter_length=4, request_id=uid(), duration_seconds=2)
        self.assertEqual(self.send(url, **end), self.send(url, **end))
        self.assertEqual(self.send(path + '/bookmarks', chapter=0, offset=4)['offset'], 4)
        saved = self.get(path)
        self.assertEqual((saved['progress'], saved['duration_seconds']), (100, 8))

    def test_comic_writes_bind_to_the_generation_that_opened_the_reader(self):
        folder = self.root / '归岸'
        folder.mkdir()
        image = Path(__file__).resolve().parents[1] / 'examples/media/storm.png'
        for i in range(2):
            (folder / f'{i}.png').write_bytes(image.read_bytes())
        scan = self.send('/comics/import/preview', paths=[str(folder)])
        chapters = [dict(key=r['key'], title='夜晚') for r in scan['items'][0]['chapters']]
        self.send('/comics/import/confirm', token=scan['token'], mode='copy',
                  items=[dict(title='归岸', author='甲', chapters=chapters)])
        key = self.get('/comics')['items'][0]['id']
        path = '/comics/detail/' + key
        ch = self.get(path)['chapters'][0]['id']
        position = dict(id=key, chapter_id=ch, page=0, seconds=2, settings={'fit':'width'}, request_id=uid())
        self.send('/comics/progress', **position)
        self.send('/comics/bookmarks', id=key, chapter_id=ch, page=0, note='保留')
        original = self.get(path)
        self.assertEqual(original['seconds'], 2)
        # 失败的恢复不切库，当前会话仍可保存。
        self.assertFalse(self.post('/restore/commit', path=str(folder/'missing.zip'), fingerprint='bad').is_success)
        self.assertEqual(self.store.generation(), self.generation)
        self.send('/comics/progress', **dict(position, request_id=uid()))
        self.assertEqual(self.get(path)['seconds'], 4)
        for _ in range(2):
            self.restore()
            current = self.get(path)
            for route, payload in (
                ('progress', dict(position, request_id=uid(), page=1, finished=True, settings={'fit':'height'})),
                ('settings', dict(reader={'fit':'height'})),
                ('bookmarks', dict(id=key, remove_id=original['bookmarks'][0]['id'])),
                ('bookmarks', dict(id=key, chapter_id=ch, page=1, note='不得写入')),
                ('chapters/mark', dict(id=key, chapters=[ch], read=True)),
            ):
                for stamp in [{}, {'generation':''}, {'generation':self.generation}]:
                    with self.subTest(route=route, generation=stamp.get('generation', 'missing')):
                        response = self.client.post('/api/comics/'+route, json=payload | stamp)
                        self.assertEqual(response.status_code, 400)
            self.assertEqual(self.get(path), current)
            self.generation = self.store.generation()
            self.send('/comics/progress', **dict(position, request_id=uid(), page=1))
            saved = self.get(path)
            self.assertEqual(saved['seconds'], current['seconds'] + 2)
            self.assertEqual(saved['progress']['page'], 1)

    def test_missing_original_repair_is_explicit_and_preserves_the_book(self):
        path = self.book()
        book = self.get(path)
        mark = self.send(path + '/bookmarks', chapter=2, offset=1, title='屋檐')
        saved = self.send(path + '/state', chapter=2, offset=3, base_revision=0)
        source = self.root / '渡口.txt'
        target = self.app.state.books.file(book['id'])
        target.rename(target.with_name('fixture-original.txt'))
        scan = self.send_scan(source)
        self.assertEqual((scan['status'], scan['duplicate_id']), ('missing_source', book['id']))
        item = {'path': str(source), 'sha256': scan['sha256']}
        self.assertEqual(self.send('/books/import', items=[item])['items'][0]['status'], 'missing_source')
        self.assertFalse(target.exists())
        self.assertEqual(self.send('/books/import', items=[dict(item, repair_id=uid())])['items'][0]['status'], 'error')
        self.assertFalse(target.exists())
        repaired = self.send('/books/import', items=[dict(item, repair_id=book['id'])])['items'][0]
        self.assertEqual(repaired['status'], 'repaired')
        self.assertEqual(target.read_bytes(), source.read_bytes())
        self.assertEqual(self.get(path)['state'], saved)
        self.assertEqual(self.get(path)['bookmarks'][0]['id'], mark['id'])
        self.assertEqual(self.send_scan(source)['status'], 'duplicate')
        source.write_bytes(b'different content')
        self.assertEqual(self.send('/books/import', items=[dict(item, repair_id=book['id'])])['items'][0]['status'], 'error')
        self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(), book['sha256'])

    def send_scan(self, source):
        return self.client.post('/api/books/scan', json={'paths': [str(source)]}).json()['items'][0]

    def test_scan_errors_are_actionable_and_omit_private_paths(self):
        from inkdesk.imports import pdfium
        source = self.root / 'private-partial.pdf'
        source.write_bytes(b'%PDF-1.5\ntruncated')
        bad = self.send_scan(source)
        self.assertIn('损坏', bad['error'])
        with patch.object(pdfium, 'PdfDocument', side_effect=pdfium.PdfiumError('private', err_code=4)):
            self.assertIn('密码', self.send_scan(source)['error'])
        with patch.object(pdfium, 'PdfDocument', side_effect=PermissionError('private name')):
            failure = self.send_scan(source)['error']
            self.assertNotIn('private', failure)
            self.assertIn('权限', failure)
        self.assertIn('找不到', self.send_scan(self.root / 'gone.txt')['error'])
        self.assertIn('格式', self.send_scan(self.root / 'not-supported.xyz')['error'])

    @unittest.skipUnless(os.name == 'nt', 'Windows 扩展路径')
    def test_long_paths_preview_import_and_restart(self):
        for index, depth in enumerate((1, 4, 6, 10)):
            plain = self.root.joinpath(*([f'含空格 以及中文 {index}' + 's' * 34] * depth), '清晨.txt')
            extended = Path('\\\\?\\' + str(plain))
            extended.parent.mkdir(parents=True)
            self.addCleanup(shutil.rmtree, Path('\\\\?\\' + str(self.root / plain.relative_to(self.root).parts[0])))
            original = f'第{index+1}本书，长路径正常。'.encode()
            extended.write_bytes(original)
            for path in (plain, extended):
                item = self.send_scan(path)
                self.assertEqual(item['status'], 'ready', item)
                self.assertEqual(item['preview'], original.decode())
            imported = self.send('/books/import', items=[{'path': str(plain), 'sha256': item['sha256']}])['items'][0]
            self.assertEqual(imported['status'], 'imported')
            key = imported['book']['id']
            reopened = create_app(self.root / 'data')
            self.assertEqual(reopened.state.books.chapter(key, 0)['text'], original.decode())
            self.assertEqual(self.send_scan(plain)['status'], 'duplicate')
            self.assertEqual(extended.read_bytes(), original)

    def test_active_seconds_keep_original_day_after_midnight_or_retry(self):
        from datetime import datetime, timedelta
        path = self.book()
        today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        midnight = int(today.timestamp()) - 86400
        samples = list(range(midnight - 30, midnight + 30))
        payload = dict(base_revision=0, request_id=uid(), session_id=uid(), duration_seconds=60,
                       active_seconds=samples)
        saved = self.send(path + '/state', **payload)
        self.assertEqual(self.send(path + '/state', **payload), saved)
        self.assertEqual(self.get(path)['duration_seconds'], 60)
        sessions = self.get(path + '/sessions')['items']
        self.assertEqual([row['duration_seconds'] for row in sessions], [30, 30])
        expected = [(today - timedelta(days=d)).date() for d in (1, 2)]
        self.assertEqual([datetime.fromisoformat(row['started_at']).astimezone().date() for row in sessions], expected)
        self.assertFalse(self.post(path + '/state', **dict(payload, request_id=uid(), base_revision=1,
                                                           duration_seconds=59)).is_success)
        self.assertEqual(self.get(path)['duration_seconds'], 60)
        self.restore()
        self.assertEqual(len(self.get(path + '/sessions')['items']), 2)

    def test_progress_version_receipt_order_and_intentional_backtracking(self):
        path = self.book()
        url = path + '/state'
        old = dict(base_revision=0, chapter=6, request_id=uid(), session_id=uid(), duration_seconds=8)
        newer = dict(old, chapter=7, request_id=uid(), offset=5, duration_seconds=12)
        current = self.send(url, **newer)
        self.assertEqual(current['revision'], 1)
        conflict = self.post(url, **old)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()['detail']['current'], current)
        self.assertEqual(self.get(path)['state'], current)
        self.assertEqual(self.get(path)['duration_seconds'], 12)
        self.assertEqual(self.send(url, **newer), current)
        self.assertEqual(self.send(url, **newer), current)
        self.assertFalse(self.post(url, **dict(newer, chapter=4)).is_success)
        restored = self.send(url, **dict(old, base_revision=1))
        self.assertEqual((restored['revision'], restored['chapter']), (2, 6))
        self.assertEqual(self.send(url, **newer), current)
        self.assertEqual(self.get(path)['state'], restored)
        self.assertEqual(self.get(path)['duration_seconds'], 20)
        self.assertEqual(self.get(path + '/sessions')['items'][0]['duration_seconds'], 20)
        first = self.send(url, base_revision=2, chapter=0, request_id=uid())
        self.assertEqual((first['chapter'], first['revision']), (0, 3))
        self.restore()
        self.assertFalse(self.post(url, **newer).is_success)
        self.assertEqual(self.get(path)['state'], first)

    def test_legacy_pending_requires_choice_unless_already_receipted(self):
        path = self.book()
        url = path + '/state'
        # v0.2.1 在指纹中包含默认值，当时没有 base_revision。
        old = dict(request_id=uid(), chapter=4, offset=2, chapter_length=26, session_id=uid(),
                   page=1, zoom=1.0, scroll=0.0, duration_seconds=10)
        digest = hashlib.sha256(dumps({k: v for k, v in old.items() if k != 'request_id'}).encode()).hexdigest()
        legacy = dict(chapter=4, offset=2, page=1, zoom=1.0, scroll=0.0, updated_at='2026-01-01T00:00:00Z')
        with self.store.transaction() as db:
            db.execute('INSERT INTO book_state_receipts VALUES(?,?,?,?,?)',
                       (path.split('/')[-1], old['request_id'], digest, dumps(legacy), legacy['updated_at']))
        current = self.send(url, chapter=7, base_revision=0, duration_seconds=3, request_id=uid())
        self.assertEqual(self.send(url, **old), legacy)
        self.assertEqual(self.post(url, **dict(old, request_id=uid())).status_code, 409)
        self.assertEqual(self.get(path)['state'], current)
        self.assertEqual(self.get(path)['duration_seconds'], 3)

    def test_same_revision_can_only_commit_once(self):
        path = self.book()
        def write(chapter):
            return self.post(path + '/state', base_revision=0, chapter=chapter, duration_seconds=4, request_id=uid())
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(write, [1, 6]))
        self.assertEqual(sorted(r.status_code for r in results), [200, 409])
        book = self.get(path)
        self.assertEqual(book['duration_seconds'], 4)
        self.assertEqual(book['state'], next(r.json() for r in results if r.is_success))

    def test_invalid_library_preferences_are_never_silently_replaced(self):
        keys = ['inkdesk.cover.design', 'inkdesk.study.v1', 'inkdesk.desk.v1',
                'inkdesk.catalogue.v1', 'inkdesk.notebook.v1']
        with self.store.transaction() as db:
            db.executemany("INSERT INTO user_preferences(key,value,updated_at) VALUES (?, ?, ?)",
                           [(k, '{bad', '2026-01-01') for k in keys])
        self.assertEqual(set(self.get('/preferences')['invalid']), set(keys))
        for key in keys:
            for value in (None, {}):
                self.assertFalse(self.post('/preferences', items={'test-good': True, key: value}).is_success)
        result = self.get('/preferences')
        self.assertEqual(set(result['invalid']), set(keys))
        self.assertNotIn('test-good', result['items'])
        self.send('/preferences', items={'test-good': True})

    def test_preferences_follow_restored_generation(self):
        key = 'inkdesk.shelf.markers'
        a = {key: {'A': ['pin', 'favorite', 'later', 'paused']}}
        b = {key: {'B': ['favorite']}}
        self.send('/preferences', items=a)
        self.restore()
        self.assertFalse(self.post('/preferences', items=b).is_success)
        self.assertFalse(self.client.post('/api/preferences', json={'items': b}).is_success)
        self.assertFalse(self.post('/preferences', generation='', items=b).is_success)
        result = self.get('/preferences')
        self.assertEqual(result['generation'], self.store.generation())
        self.assertEqual(result['items'][key], a[key])
        self.send('/preferences', generation=result['generation'], items={key: {}})
        self.assertEqual(self.get('/preferences')['items'][key], {})

    def test_missing_preferences_in_old_backup_are_not_a_first_install(self):
        self.assertFalse(self.get('/preferences').get('restored'))
        self.restore()
        state = self.get('/preferences')
        self.assertTrue(state['restored'])
        self.assertNotIn('inkdesk.shelf.markers', state['items'])


    def manuscript(self):
        path = '/workbench/writing/projects'
        value = self.send(path, request_id=uid(), title='纸舟', goal='归乡', setting='潮汐世界')
        self.project = path + '/' + value['id']
        for n in range(1, 5):
            value = self.send(self.project + '/chapters', request_id=uid(), expected_revision=value['revision'],
                              title=f'港口{n}', body=f'合成正文{n}')
        return self.send(self.project, request_id=uid(), expected_revision=value['revision'],
                         title='纸舟', goal='归乡', setting='潮汐世界',
                         character_cards=[dict(id='a', name='甲', secret='密一'), dict(id='b', name='乙')],
                         chapter_plans=[dict(chapter_id=ch['id'], title=ch['title'], events='起航',
                                             character_ids=['b' if i == 4 else 'a'])
                                        for i, ch in enumerate(value['chapters'], 1)])

    def suggest(self, project, candidate):
        workbench = self.app.state.workbench
        status = dict(phase='ready', message='合成回答', owned=False, model=dict(name='测试', location='local',
                      configured=True), consent_required=False, instance_id='fixture', multi_turn=True,
                      knowledge_qa=False)
        with patch.object(workbench.bridge, 'status', return_value=status), \
                patch.object(workbench.bridge, 'stream', return_value=iter([json.dumps(candidate, ensure_ascii=False)])):
            task = self.send(self.project + '/preparation/generate', request_id=uid(),
                             expected_revision=project['revision'])
            deadline = time.monotonic() + 8
            while task['id'] in workbench.pending and time.monotonic() < deadline:
                time.sleep(.02)
            self.assertNotIn(task['id'], workbench.pending)
        result = self.get('/workbench/questions/' + task['id'])
        self.assertEqual(result['status'], 'completed', result['error'])
        return dict(request_id=uid(), expected_revision=project['revision'], question_id=task['id'],
                    candidate=result['preparation_candidate'])

    @staticmethod
    def first_three(p):
        return dict(goal='扬帆', setting=p['setting'], character_cards=p['character_cards'],
                    chapter_plans=p['chapter_plans'][:3])

    def test_preparation_merges_by_id_and_preserves_unmentioned_material(self):
        p = self.manuscript()
        candidate = self.first_three(p)
        candidate['chapter_plans'][1]['events'] = '第二次启程'
        candidate['character_cards'] = [dict(id='a', name='甲修改')]
        candidate['chapter_plans'].append(dict(chapter_id='new5', title='新港口', character_ids=['a']))
        candidate['character_cards'].append(dict(id='c', name='丙'))
        req = self.suggest(p, candidate)
        result = self.send(self.project + '/preparation/apply', **req)
        cards = {c['id']: c for c in result['character_cards']}
        self.assertEqual(set(cards), {'a', 'b', 'c'})
        self.assertEqual((cards['a']['name'], cards['a']['secret']), ('甲修改', '密一'))
        plans = {c['chapter_id']: c for c in result['chapter_plans']}
        self.assertEqual(plans[p['chapters'][3]['id']], p['chapter_plans'][3])
        self.assertEqual(plans[p['chapters'][1]['id']]['events'], '第二次启程')
        self.assertEqual([c['body'] for c in result['chapters']], ['合成正文1', '合成正文2', '合成正文3', '合成正文4', ''])
        self.assertEqual(result, self.send(self.project + '/preparation/apply', **req))
        self.assertEqual(self.post(self.project + '/preparation/apply', **dict(req, request_id=uid())).status_code, 409)

    def test_undo_works_with_legacy_field_order_and_omitted_optional_fields(self):
        p = self.manuscript()
        meta = 'writing_project:' + p['id']
        with self.store.transaction(self.generation) as db:
            legacy = self.store.meta(db, meta)
            legacy['character_cards'][1] = {'name': '乙', 'id': 'b'}
            legacy['chapter_plans'][3] = dict(reversed(legacy['chapter_plans'][3].items()))
            self.store.set_meta(db, meta, legacy)
        candidate = dict(goal='扬帆', setting='', character_cards=[], chapter_plans=[])
        result = self.send(self.project + '/preparation/apply', **self.suggest(p, candidate))
        self.assertTrue(result['can_undo_preparation'])
        restored = self.send(self.project + '/preparation/undo', expected_revision=result['revision'], request_id=uid())
        for field in candidate:
            self.assertEqual(restored[field], p[field])

    def test_incomplete_preparation_cannot_clear_project(self):
        p = self.manuscript()
        req = self.suggest(p, self.first_three(p))
        for candidate in ({}, {'goal': '只有方向'}, {'chapter_plans': '无效'}):
            with self.subTest(candidate=candidate):
                with self.assertRaises(ValueError):
                    self.app.state.workbench.writing_parse_result(
                        {'task_kind': 'writing_preparation'}, json.dumps(candidate))
                response = self.post(self.project + '/preparation/apply',
                                     **dict(req, candidate=candidate, request_id=uid(), replace_missing=True))
                self.assertFalse(response.is_success)
                self.assertEqual(self.get(self.project), p)
        # 历史候选可能已把缺失字段补成空值，默认不能据此清空已有资料。
        empty = dict(goal='', setting='', chapter_plans=[], character_cards=[])
        saved = self.send(self.project + '/preparation/apply', **dict(req, candidate=empty))
        for key in empty:
            self.assertEqual(saved[key], p[key])

    def test_explicit_removal_and_undo_only_restore_preparation_fields(self):
        p = self.manuscript()
        candidate = dict(self.first_three(p), character_cards=p['character_cards'][:1], setting='')
        req = self.suggest(p, candidate)
        self.assertEqual(self.get(self.project), p)
        value = self.send(self.project + '/preparation/apply', **req, replace_missing=True)
        self.assertTrue(value.get('can_undo_preparation'))
        self.assertEqual((len(value['character_cards']), len(value['chapter_plans']), value['setting']), (1, 3, ''))
        ch = value['chapters'][-1]
        self.send(self.project + '/chapters/' + ch['id'], expected_revision=ch['revision'],
                  title=ch['title'], body='采用之后的独立编辑')
        current = self.get(self.project)
        undo = dict(request_id=uid(), expected_revision=current['revision'])
        result = self.send(self.project + '/preparation/undo', **undo)
        for key in candidate:
            self.assertEqual(result[key], p[key])
        self.assertEqual([x['body'] for x in result['chapters']], ['合成正文1', '合成正文2', '合成正文3', '采用之后的独立编辑'])
        self.assertFalse(result['can_undo_preparation'])
        self.assertEqual(self.send(self.project + '/preparation/undo', **undo), result)
        self.assertEqual(self.post(self.project + '/preparation/undo', request_id=uid(),
                                   expected_revision=result['revision']).status_code, 409)

    def test_stale_candidate_and_undo_do_not_replace_manual_changes(self):
        p = self.manuscript()
        req = self.suggest(p, self.first_three(p))
        value = self.send(self.project + '/preparation/apply', **req)
        manual = self.send(self.project, request_id=uid(), title='纸舟', expected_revision=value['revision'],
                           goal='我另写的方向', setting=value['setting'])
        self.assertFalse(manual.get('can_undo_preparation'))
        self.assertEqual(self.post(self.project + '/preparation/undo', request_id=uid(),
                                   expected_revision=manual['revision']).status_code, 409)
        self.assertEqual(self.post(self.project + '/preparation/apply',
                                   **dict(req, request_id=uid(), expected_revision=manual['revision'])).status_code, 409)
        self.assertEqual(self.get(self.project), manual)


    def test_plan_can_refer_to_an_existing_character_not_repeated_in_suggestion(self):
        project = self.manuscript()
        plan = dict(project['chapter_plans'][0], events='新计划', character_ids=['b'])
        request = self.suggest(project, dict(self.first_three(project), character_cards=[], chapter_plans=[plan]))
        url = self.project + '/preparation/apply'
        self.assertEqual(self.post(url, **request, replace_missing=True).status_code, 400)
        invalid = dict(request['candidate'], chapter_plans=[dict(plan, character_ids=['missing'])])
        self.assertEqual(self.post(url, **dict(request, candidate=invalid)).status_code, 400)
        duplicate = dict(request['candidate'], chapter_plans=[plan, plan])
        self.assertEqual(self.post(url, **dict(request, candidate=duplicate)).status_code, 400)
        self.assertEqual(self.get(self.project), project)
        result = self.send(url, **request)
        self.assertEqual(result['chapter_plans'][0]['events'], '新计划')
        self.assertEqual(result['chapter_plans'][0]['character_ids'], ['a', 'b'])
        self.assertEqual(result['character_cards'], project['character_cards'])



    def test_undo_keeps_history_but_marks_references_to_removed_character_stale(self):
        p = self.manuscript()
        candidate = self.first_three(p)
        candidate['character_cards'] = [*p['character_cards'], dict(id='c', name='丙')]
        applied = self.send(self.project + '/preparation/apply', **self.suggest(p, candidate))
        # 作者可在采用后把一条资料手动关联到章纲以外的人物。构造既有的已确认资料。
        chapter = applied['chapters'][0]
        key = 'writing_project:' + p['id']
        with self.store.transaction(self.generation) as db:
            value = self.store.meta(db, key)
            value['facts'].append(dict(id='f', chapter_id=chapter['id'], chapter_revision=chapter['revision'],
                                       character_id='c', text='丙到港', dependencies={}))
            self.store.set_meta(db, key, value)
        self.assertFalse(self.get(self.project)['facts'][0]['stale'])
        result = self.send(self.project + '/preparation/undo', expected_revision=applied['revision'], request_id=uid())
        self.assertTrue(result['facts'][0]['stale'])
        self.assertEqual(result['facts'][0]['text'], '丙到港')

    def test_restore_write_failure_describes_step_without_changing_active_store(self):
        self.book()
        target = self.client.post('/api/backups', json={}).json()
        info = self.client.post('/api/restore/preview', json={'path': target['path']}).json()
        previous = self.store.directory
        for symbol, step in [('inkdesk.backup.atomic_json', '切换'), ('inkdesk.backup.validate_database', '数据库')]:
            with self.subTest(step=step), patch(symbol, side_effect=OSError(28, 'fixture-internal-path')):
                response = self.post('/restore/commit', path=target['path'], fingerprint=info['fingerprint'])
                self.assertEqual(response.status_code, 400)
                self.assertIn(step, response.json()['detail'])
                self.assertNotIn('fixture-internal-path', response.text)
                self.assertEqual(self.store.directory, previous)
                self.assertEqual(self.store.generation(), self.generation)
                self.assertEqual(json.loads((self.store.root / 'current.json').read_text())['generation'], self.generation)
                self.assertEqual(len(self.get('/books')['items']), 1)

    def test_ui_waits_for_privacy_before_workers_and_does_not_recreate_them(self):
        front = self.root / 'front'
        front.mkdir()
        (front / 'index.html').write_text('<main></main>', encoding='utf-8')
        app = create_app(self.root / 'desktop', front)
        store = app.state.store
        network = app.state.comic_network
        online = app.state.online_books
        generation = store.generation()
        hooks = [(online, 'check', None), (online, 'run_one', False), (network, 'check', None),
                 (network, '_claim_download', None), (network.volumes, 'run_one', None)]
        probes = [self.enterContext(patch.object(target, name, return_value=result)) for target, name, result in hooks]
        with TestClient(app) as client:
            def confirm(local_only, saved_generation=generation):
                return client.post('/api/preferences/confirm', json={'generation': saved_generation,
                                                                     'localOnly': local_only})

            def save(local_only):
                return client.post('/api/preferences', json={'generation': generation,
                                   'items': {'inkdesk.privacy': {'localOnly': local_only}}})

            threads = [*online.threads, *network.workers]
            self.assertTrue(threads and all(t.is_alive() for t in threads))
            self.assertTrue(client.get('/api/bootstrap').is_success)
            self.assertTrue(client.get('/api/preferences').is_success)
            self.assertEqual(confirm(False, uid()).status_code, 400)
            self.assertEqual(confirm(True).status_code, 400)
            self.assertIsNone(store.background_online)
            # 模拟首屏渲染出错，一直没有确认。覆盖最慢的整卷下载轮询间隔。
            time.sleep(.85)
            self.assertFalse(any(p.called for p in probes))
            self.assertTrue(save(True).is_success)
            self.assertIsNone(store.background_online)
            self.assertTrue(confirm(True).is_success)
            self.assertIs(store.background_online, False)
            self.assertEqual(confirm(False).status_code, 400)
            self.assertTrue(save(False).is_success)
            self.assertIs(store.background_online, True)
            self.assertTrue(confirm(False).is_success)
            self.assertTrue(confirm(False).is_success)
            deadline = time.monotonic() + 6
            while not all(p.called for p in probes) and time.monotonic() < deadline:
                time.sleep(.05)
            self.assertTrue(all(p.called for p in probes))
            self.assertEqual(threads, [*online.threads, *network.workers])
            self.assertEqual(client.get('/').status_code, 200)
            self.assertIs(store.background_online, True)
            self.assertEqual(client.get('/', headers={'Sec-Fetch-Dest': 'document'}).status_code, 200)
            self.assertIsNone(store.background_online)
            with store.transaction() as db:
                db.execute("UPDATE user_preferences SET value='[]' WHERE key='inkdesk.privacy'")
            self.assertEqual(confirm(False).status_code, 400)
            self.assertIsNone(store.background_online)
        self.assertFalse(any(t.is_alive() for t in threads))

    def test_privacy_preferences_distinguish_empty_from_invalid_and_reject_lossy_writes(self):
        key = 'inkdesk.privacy'
        self.assertNotIn(key, self.get('/preferences')['items'])
        self.assertNotIn(key, self.get('/preferences')['invalid'])
        saved = {'localOnly': True, 'works': {'sample': {'private': True, 'hideCover': True}}}
        self.send('/preferences', items={key: saved})
        for invalid in (None, [], {'localOnly': 1}, {'covers': 'yes'}, {'works': []},
                        {'works': {'sample': {'private': 'false'}}}, {'works': {'sample': {'rating': 'bad'}}},
                        {'ratings': {'__proto__': 'adult'}}, {'works': {'sample': {'hideTitles': True}}}):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.post('/preferences', items={'inkdesk.theme': 'dark', key: invalid}).status_code, 400)
                self.assertEqual(self.get('/preferences')['items'], {key: saved})
        self.assertEqual(self.post('/preferences/privacy-reset', confirmed=True).status_code, 400)
        self.assertEqual(self.get('/preferences')['items'][key], saved)

    def test_damaged_privacy_requires_explicit_same_library_reset_and_preserves_raw_record(self):
        key = 'inkdesk.privacy'
        path = '/preferences/privacy-reset'
        self.send('/preferences', items={key: {'localOnly': True}, 'inkdesk.theme': 'paper'})
        raw = '{"localOnly":true,"works":{"sample":'
        with self.store.transaction() as db:
            db.execute('UPDATE user_preferences SET value=? WHERE key=?', (raw, key))
        self.restore()
        self.assertEqual(self.post(path, confirmed=True).status_code, 400)
        self.generation = self.store.generation()
        prefs = self.get('/preferences')
        self.assertEqual(prefs['invalid'], [key])
        self.assertNotIn(key, prefs['items'])
        self.assertNotIn('sample', str(prefs))
        self.assertEqual(self.post('/preferences', items={key: {}}).status_code, 400)
        self.assertEqual(self.post(path, confirmed=False).status_code, 400)
        self.assertEqual(self.post(path, confirmed='true').status_code, 422)
        with self.store.read() as db:
            self.assertEqual(db.execute('SELECT value FROM user_preferences WHERE key=?', (key,)).fetchone()[0], raw)
        self.send(path, confirmed=True)
        self.assertEqual(self.post(path, confirmed=True).status_code, 400)
        with self.store.read() as db:
            copies = db.execute("SELECT value FROM meta WHERE key LIKE 'privacy_recovery:%'").fetchall()
            self.assertEqual(len(copies), 1)
            self.assertEqual(bytes.fromhex(json.loads(copies[0][0])['hex']), raw.encode())
        with TestClient(create_app(self.root / 'data')) as client:
            body = client.get('/api/preferences').json()
            self.assertFalse(body['invalid'])
            self.assertEqual(body['items'], {key: {'localOnly': True}, 'inkdesk.theme': 'paper'})
            self.assertNotIn('sample', str(body))

    def test_invalid_preference_does_not_block_reading_or_replace_valid_preferences(self):
        self.send('/preferences', items={'inkdesk.shelf.markers': {}, 'inkdesk.platforms': {}})
        with self.store.transaction() as db:
            db.execute('UPDATE user_preferences SET value=? WHERE key=?', ('{broken-fixture', 'inkdesk.platforms'))
        body = self.get('/preferences')
        self.assertEqual(body['items'], {'inkdesk.shelf.markers': {}})
        self.assertEqual(body['invalid'], ['inkdesk.platforms'])
        self.assertNotIn('broken-fixture', str(body))
        self.assertFalse(self.get('/books')['items'])
