"""写作轻量回执、修订、依赖、角色范围和助手异常。只用临时书库与内存流。"""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

import httpx
from fastapi.testclient import TestClient
from inkdesk.app import create_app
from inkdesk.store import uid

PROJECTS = '/api/workbench/writing/projects'
TASKS = '/api/workbench/questions/'


class WritingWorkflow(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = root
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('离线测试')))
        app = create_app(root / 'store')
        self.client = self.enterContext(closing(TestClient(app)))
        self.work = app.state.workbench
        self.store = app.state.store
        self.generation = self.store.generation()
        self.engine = self.work.bridge
        self.status = dict(phase='ready', message='合成模型', owned=False, model=dict(name='合成', location='local',
                           configured=True), consent_required=False, instance_id='fixture')
        self.enterContext(patch.object(self.engine, 'status', return_value=self.status))
        self.project = PROJECTS + '/' + self.send(PROJECTS, title='灯塔')['id']
        self.chapter = self.create('出发', '潮汐')
        self.endpoint = self.chapter + '/generate'

    def send(self, path, **body):
        reply = self.post(path, **body)
        self.assertTrue(reply.is_success, reply.text[:150])
        return reply.json()

    def post(self, path, **body):
        return self.client.post(path, json={'generation': self.generation, 'request_id': uid(), **body})

    def get(self, path):
        reply = self.client.get(path)
        self.assertTrue(reply.is_success, reply.text[:150])
        return reply.json()

    def create(self, title, body):
        chapters = self.project + '/chapters'
        work = self.send(chapters, expected_revision=self.get(self.project)['revision'], title=title, body=body)
        return chapters + '/' + work['chapters'][-1]['id']

    def finish(self, task):
        deadline = time.monotonic() + 8
        while task['id'] in self.work.pending and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertNotIn(task['id'], self.work.pending)
        return self.get(TASKS + task['id'])

    def request(self, **values):
        work = self.get(self.project)
        return dict(expected_revision=work['chapters'][0]['revision'], project_revision=work['revision'], **values)

    def generate(self, **values):
        return self.finish(self.send(self.endpoint, **self.request(**values)))

    def test_receipt_history_and_concurrent_edit(self):
        self.assertEqual(self.get(self.chapter + '/revisions/page'), {'items': [], 'total': 0, 'has_more': False})
        body = dict(expected_revision=0, title='离港', body='新稿', request_id=uid())
        saved = self.send(self.chapter, **body)
        self.assertEqual(self.send(self.chapter, **body), saved)
        self.assertEqual(saved['saved_revision'], 1)
        self.assertEqual(len(self.get(self.chapter + '/revisions')), 1)
        for changed in (dict(body, body='他稿'), dict(body, request_id=uid()), dict(body, expected_revision=1)):
            self.assertEqual(self.post(self.chapter, **changed).status_code, 409)
        for revision in range(1, 53):
            if revision in (1, 50, 51, 52):
                page = self.get(self.chapter + '/revisions/page')
                self.assertEqual((len(page['items']), page['total'], page['has_more']),
                                 (min(50, revision), revision, revision > 50))
                self.assertNotIn('body', page['items'][0])
            self.send(self.chapter, expected_revision=revision, title='离港', body='第%d稿' % revision)
        # 翻页前新增一条修订，按旧页最后一项继续取，不能把第 2 条重复带回来。
        earlier = self.get(self.chapter + '/revisions/page?before_revision=2')
        self.assertEqual([i['revision'] for i in page['items'] + earlier['items']], list(reversed(range(52))))
        self.assertEqual(self.get(self.chapter + '/revisions/0')['body'], '潮汐')
        current = self.send(self.chapter, **body)
        self.assertEqual((current['saved_revision'], current['chapter']['revision'], current['chapter']['body']),
                         (1, 53, '第52稿'))

    def test_unavailable_revisions_remain_independent(self):
        for i in range(3):
            self.send(self.chapter, expected_revision=i, title='出发', body=str(i))
        with self.store.transaction(self.generation) as db:
            db.execute("UPDATE documents SET path=path||'.missing' WHERE id IN (SELECT document_id FROM note_snapshots WHERE revision=1)")
        page = self.get(self.chapter + '/revisions/page')
        self.assertEqual(['error' in i for i in page['items']], [False, True, False])
        self.assertIn('error', self.get(self.chapter + '/revisions/1'))
        self.assertEqual(self.get(self.chapter + '/revisions/0')['body'], '潮汐')
        with self.store.transaction(self.generation) as db:
            db.execute("UPDATE documents SET path=path||'.missing' WHERE id IN (SELECT document_id FROM note_snapshots)")
        self.assertTrue(all('error' in i for i in self.get(self.chapter + '/revisions/page')['items']))
        self.assertEqual(self.get(self.project)['chapters'][0]['body'], '2')

    def test_catalog_counts_nonblank_code_points_like_the_editor(self):
        self.send(self.chapter, expected_revision=0, title='访碑', body='甲 𠮷\n乙\t🌕\u3000')
        chapter = self.get(PROJECTS + '?catalog=true')[0]['chapters'][0]
        self.assertEqual(chapter['words'], 4)

    def test_summary_and_save_do_not_return_other_chapters(self):
        with self.store.transaction(self.generation) as db:
            key = self.project.rsplit('/', 1)[1]
            project = self.work._writing_project(db, key)
            for index in range(999):
                note = self.work._put_note(db, '港口%d' % index, '甲' * 2000)
                project['chapters'].append(dict(id=uid(), note_id=note['material']['id']))
            self.work._writing_save(db, project)
        summary = self.client.get(PROJECTS)
        self.assertEqual(summary.json()[0]['chapter_count'], 1000)
        self.assertNotIn('chapters', summary.json()[0])
        self.assertLess(len(summary.content), 100 * 1024)
        catalog = self.get(PROJECTS + '?catalog=true')[0]['chapters']
        self.assertEqual((len(catalog), catalog[-1]['words']), (1000, 2000))
        self.assertNotIn('body', catalog[-1])
        for revision in range(5):
            reply = self.post(self.chapter, expected_revision=revision, title='出发', body='乙' * 2000 + str(revision))
            self.assertLess(len(reply.content), 100 * 1024)
            self.assertNotIn('甲', reply.text)
            self.assertEqual(reply.json()['chapter']['revision'], revision + 1)
        self.assertEqual(len(self.get(self.chapter + '/revisions')), 5)
        self.assertEqual(self.get(self.project)['chapters'][0]['revision'], 5)

    def confirm(self, path, **extra):
        context = self.get(path + '/context')
        basis = dict(expected_revision=context['chapter_revision'], dependencies=context['dependencies'])
        self.send(path + '/review', **basis)
        body = dict(request_id=uid(), **basis, **extra)
        result = self.send(path + '/confirm', **body)
        self.assertEqual(self.send(path + '/confirm', **body), result)
        return result

    def test_confirm_later_chapter_again_binds_new_predecessor(self):
        second = self.create('归来', '候鸟')
        self.confirm(second)
        self.confirm(self.chapter)
        work = self.confirm(second)
        last = work['chapters'][1]
        first_id = work['chapters'][0]['id']
        self.assertIn('confirmation:' + first_id, last['confirmation']['dependencies'])
        self.assertEqual(last['review']['dependencies'], last['confirmation']['dependencies'])
        saved = self.send(self.chapter, expected_revision=0, title='出发', body='海浪')
        self.assertEqual(set(saved['stale_confirmations']), {first_id, last['id']})
        self.assertEqual(set(saved['stale_reviews']), {first_id, last['id']})
        for fmt in ('md', 'txt'):
            self.assertEqual(self.get(self.project + '/export?format=' + fmt)['unconfirmed'], ['出发', '归来'])

    def test_confirm_without_new_facts_preserves_existing_memory(self):
        result = json.dumps({'facts': [dict(text='涨潮', quote='潮汐')]})
        with patch.object(self.engine, 'stream', return_value=iter([result])):
            task = self.generate(kind='facts')
        memory = task['fact_candidates'][0]['id']
        before = self.confirm(self.chapter, question_id=task['id'], selected_ids=[memory])
        after = self.confirm(self.chapter)
        self.assertEqual(before['facts'], after['facts'])
        self.assertFalse(after['facts'][0]['stale'])
        self.assertEqual(after['chapters'][0]['confirmation']['memory_ids'], [memory])

    def test_new_plan_with_no_characters_invalidates_prior_fact_context(self):
        work = self.get(self.project)
        cards = [dict(id='a', name='江晓', secret='不能带入事实提取')]
        work = self.send(self.project, expected_revision=work['revision'], title='灯塔', character_cards=cards)
        chapter_id = work['chapters'][0]['id']

        def context():
            with self.store.read() as db:
                return self.work._writing_context(db, work['id'], chapter_id, facts_only=True)

        before = context()
        self.assertIn('江晓', before['context'])
        self.assertNotIn('不能带入事实提取', before['context'])
        self.send(self.project, expected_revision=work['revision'], title='灯塔', character_cards=cards,
                  chapter_plans=[dict(chapter_id=chapter_id, title='出发', exclude_characters=True)])
        after = context()
        self.assertNotIn('江晓', after['context'])
        key = 'identities:' + chapter_id
        self.assertNotEqual(before['dependencies'][key], after['dependencies'][key])

    def test_character_scope_and_independent_plan_names(self):
        self.create('出发', '第二段')
        cards = [dict(id='a', name='甲', secret='秘甲'), dict(id='b', name='乙', secret='秘乙')]
        work = self.get(self.project)
        plans = [dict(chapter_id=chapter['id'], title='出发') for chapter in work['chapters']]
        for ids, exclude, expected in (([], False, [True, True]), (['a'], False, [True, False]), ([], True, [False, False])):
            plans[0].update(character_ids=ids, exclude_characters=exclude)
            work = self.send(self.project, expected_revision=work['revision'], title='灯塔', character_cards=cards, chapter_plans=plans)
            with patch.object(self.engine, 'stream', return_value=iter(['完整正文'])) as stream:
                self.assertEqual(self.generate()['status'], 'completed')
                text = str(stream.call_args.args[0])
                self.assertEqual(['秘甲' in text, '秘乙' in text], expected)
        first = self.send(self.chapter, expected_revision=0, title='离港', body='潮汐')
        self.assertEqual(first['plan_title'], '离港')
        self.assertEqual([p['title'] for p in self.get(self.project)['chapter_plans']], ['离港', '出发'])
        plans[0]['title'] = '独立计划'
        self.send(self.project, expected_revision=first['revision'], title='灯塔', character_cards=cards, chapter_plans=plans)
        self.send(self.chapter, expected_revision=1, title='远航', body='潮汐')
        self.assertIn('计划标题：独立计划', self.get(self.chapter + '/context')['context'])
        self.assertNotIn('独立计划', self.get(self.project + '/export')['content'])

    def book(self):
        source = self.root / '归来.txt'
        source.write_bytes('灯塔在海岸。灯塔在海岸。'.encode())
        result = self.send_book(source)
        return result['items'][0]['book']

    def send_book(self, source):
        reply = self.client.post('/api/books/import', json=dict(generation=self.generation,
            items=[dict(path=str(source), sha256=sha256(source.read_bytes()).hexdigest())]))
        self.assertTrue(reply.is_success)
        return reply.json()

    def test_reference_retry_reenable_and_distinct_positions(self):
        book = self.book()
        url = self.project + '/references'
        excerpt = dict(id=uid(), kind='excerpt', title='归来', book_id=book['id'], version=book['sha256'],
                       page=1, quote='灯塔在海岸。', offset=0, end_offset=6)
        body = dict(expected_revision=1, request_id=uid(), reference=excerpt)
        saved = self.send(url, **body)
        self.assertEqual(saved, self.send(url, **body))
        self.assertEqual(saved, self.send(url, expected_revision=saved['revision'], reference=dict(excerpt, id=uid())))
        inactive = self.send(url, expected_revision=saved['revision'], reference=dict(saved['references'][0], enabled=False))
        enabled = self.send(url, expected_revision=inactive['revision'], reference=dict(excerpt, id=uid()))
        self.assertEqual(saved['references'], enabled['references'])
        self.assertEqual(self.get(self.chapter + '/context')['context'].count(excerpt['quote']), 1)
        other = self.send(url, expected_revision=enabled['revision'], reference=dict(excerpt, id=uid(), offset=6, end_offset=12))
        self.assertEqual(len(other['references']), 2)
        bad = dict(excerpt, id=uid(), quote='不存在的原句')
        self.assertEqual(self.post(url, expected_revision=other['revision'], reference=bad).status_code, 400)

    def test_question_codepoint_limit(self):
        book = self.book()
        url = '/api/workbench/books/' + book['id'] + '/questions'
        for length in (399, 400, 401):
            question = '  灯塔\n' + '😀' * (length - 3) + '  '
            with patch.object(self.engine, 'stream', return_value=iter(['合成答案'])):
                reply = self.post(url, version=book['sha256'], assistant_mode='fiction', question=question, scope='chapter', page=1)
                if length == 401:
                    self.assertEqual(reply.status_code, 400)
                else:
                    self.assertEqual(self.finish(reply.json())['status'], 'completed')
        self.assertEqual(len(self.get(url)), 2)

    def test_rewrite_intent_and_cancelled_preparation_resume(self):
        started, release = threading.Event(), threading.Event()
        original = self.work._writing_sources
        def blocked(question):
            started.set()
            release.wait(5)
            return original(question)

        extra = '节奏更紧凑。'
        request = self.request(kind='rewrite', instruction=extra)
        with patch.object(self.engine, 'stream', side_effect=lambda *a, **k: iter(['合成候选'])) as stream:
            with patch.object(self.work, '_writing_sources', side_effect=blocked):
                task = self.send(self.endpoint, **request)
                try:
                    self.assertTrue(started.wait(5))
                    for _ in range(2):
                        reply = self.client.post(TASKS + task['id'] + '/cancel', json=dict(generation=self.generation))
                        self.assertEqual(reply.json()['status'], 'cancelled')
                finally:
                    release.set()
                self.assertEqual(self.finish(task)['sources'], [])
                stream.assert_not_called()
            retry = dict(request, resume_question_id=task['id'])
            self.assertEqual(self.post(self.endpoint, **dict(retry, kind='draft')).status_code, 409)
            self.status['instance_id'] = 'changed'
            self.assertEqual(self.post(self.endpoint, **retry).status_code, 409)
            self.status['instance_id'] = 'fixture'
            result = self.finish(self.send(self.endpoint, **retry))
            self.assertEqual((result['status'], result['writing_operation']), ('completed', 'rewrite'))
            messages = str(stream.call_args.args[0])
            self.assertIn('润色', messages)
            self.assertNotIn('生成一章原创草稿', messages)
            self.assertEqual(messages.count(extra), 1)
            self.generate(kind='draft', instruction=extra)
            messages = str(stream.call_args.args[0])
            self.assertIn('生成一章原创草稿', messages)
            self.assertEqual(messages.count(extra), 1)
            self.assertEqual(stream.call_count, 2)
            self.send(self.chapter, expected_revision=0, title='出发', body='新版')
            self.assertEqual(self.post(self.endpoint, **dict(retry, expected_revision=1, project_revision=2)).status_code, 409)

    def test_repeated_quote_uses_utf16_position_in_actual_segment(self):
        quote = '渡船到了。'
        prefix = '😀开篇' + quote
        body = prefix + '潮' * (1822 - len(prefix) - 3) + '归来时' + quote + '浪' * 1300
        self.send(self.chapter, title='出发', body=body, expected_revision=0)
        finding = dict(category='time', quote=quote, issue='核对时间', evidence='归来时')
        def stream(messages, *args, **kwargs):
            yield json.dumps(dict(review_findings=[finding] if '归来时' in messages[1]['content'] else []))
        with patch.object(self.engine, 'stream', side_effect=stream):
            task = self.generate(kind='review')
        self.assertEqual(task['status'], 'completed', task['error'])
        self.assertEqual(len(task['review_findings']), 1)
        result = task['review_findings'][0]
        self.assertEqual((result['offset'], result['end_offset'], result['chapter_revision']), (1823, 1828, 1))
        ambiguous = self.work.writing_parse_result(task, json.dumps(dict(review_findings=[finding])))
        self.assertIsNone(ambiguous['review_findings'][0]['end_offset'])

    def model(self, external):
        self.status['model']['location'] = 'external' if external else 'local'
        self.enterContext(patch.object(self.engine, 'config', return_value=dict(
            provider=self.status['model']['location'], base_url='https://invalid.test', model='合成')))
        self.enterContext(patch.object(self.engine.credentials, 'read', return_value=''))
        if not external:
            ai = Mock()
            ai.require_ready.return_value = dict(port=1, model='合成', owned=False)
            self.enterContext(patch.object(self.engine, 'ai', ai))
            self.engine.local_profiles[(1, '合成')] = dict(qwen3=False, thinking_only=False)

    def simulated(self, text, status=200):
        transport = httpx.MockTransport(lambda req: httpx.Response(status, content=text.encode('utf-8')))
        client = httpx.Client(transport=transport, trust_env=False)
        with patch('inkdesk.assistant_engine.httpx.Client', return_value=client):
            return self.generate()

    def test_model_http_errors_never_persist_or_log_the_response(self):
        self.model(True)
        marker = '诊断正文只在模拟响应中出现'
        for status in (401, 403, 422, 429, 503):
            with self.subTest(status=status), self.assertLogs(level='ERROR') as logs:
                task = self.simulated(marker if status == 503 else json.dumps({'error': marker}, ensure_ascii=False), status)
                self.assertEqual(task['status'], 'failed')
                self.assertIn('HTTP ' + str(status), task['error'])
                self.assertNotIn(marker, str(task) + str(logs.output))
                self.assertIn(task['error'].split('诊断编号 ')[1].rstrip('）'), logs.output[0])
                self.assertTrue(all(record.exc_info is None for record in logs.records))

    def test_sse_and_local_stream_finish_and_damaged_events(self):
        self.model(True)
        for external in (True, False):
            if not external:
                self.model(False)
            def frame(text='', finish=''):
                if external:
                    return 'data: ' + json.dumps({'choices': [{'delta': {'content': text}, 'finish_reason': finish}]}) + '\n'
                return json.dumps({'message': {'content': text}, 'done': bool(finish), 'done_reason': finish}) + '\n'
            for reason in ('stop', 'eos', 'end_turn'):
                text = frame('甲<th') + frame('ink>隐藏</think>乙') + frame('丙', reason)
                if external:
                    text = ': keep-alive\n\ndata:\n\n' + text + 'data: {"choices":[],\ndata: "usage":{}}\n\ndata: [DONE]\n'
                task = self.simulated(text)
                self.assertEqual((task['text'], task['status'], task['termination_reason']), ('甲乙丙', 'completed', 'normal'))
            for reason, expected in (('length', 'length'), ('content_filter', 'filtered'), ('tool_calls', 'tool_call'),
                                     ('unknown', 'incomplete'), ('', 'network')):
                with self.assertLogs(level='ERROR'):
                    task = self.simulated(frame('旧稿', reason))
                self.assertEqual((task['status'], task['text'], task['termination_reason']), ('failed', '旧稿', expected))
            with self.assertLogs(level='ERROR'):
                task = self.simulated(frame('甲') + ('data: ' if external else '') + '损坏\n' + frame('丙', 'stop'))
            self.assertEqual((task['status'], task['text'], task['termination_reason']), ('failed', '甲', 'incomplete'))
            self.assertEqual(self.get(self.project)['chapters'][0]['body'], '潮汐')
