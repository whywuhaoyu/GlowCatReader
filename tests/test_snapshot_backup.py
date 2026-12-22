"""用真实写作修订核对备份创建、核对、保全和最终切换的共同约束。"""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4
import zipfile

from fastapi.testclient import TestClient
from inkdesk.app import create_app

class SnapshotBackupTests(unittest.TestCase):
    def client(self, name):
        return self.enterContext(closing(TestClient(create_app(self.root / name))))

    @staticmethod
    def send(client, url, **body):
        return client.post('/api' + url, json=dict(generation=client.app.state.store.generation(), **body))

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.client('source')
        base = '/workbench/writing/projects'
        work = self.send(self.source, base, title='空谷', request_id=str(uuid4())).json()
        chapters = base + '/' + work['id'] + '/chapters'
        ch = self.send(self.source, chapters, expected_revision=0, title='石桥', body='第一份原稿',
                       request_id=str(uuid4())).json()['chapters'][0]
        self.path = chapters + '/' + ch['id']
        for revision in range(3):
            result = self.send(self.source, self.path, expected_revision=revision,
                               title='石桥', body='修订内容' + str(revision))
            self.assertEqual(result.status_code, 200)
        self.before = self.history(self.source)
        self.assertEqual(len(self.before), 3)
        self.store = self.source.app.state.store
        with self.store.read() as db:
            path = db.execute('SELECT d.path FROM documents d JOIN note_snapshots n ON n.document_id=d.id '
                              'WHERE n.revision=1').fetchone()[0]
        self.document = Path(path)
        self.preview = self.document.with_name('preview.json')
        self.valid = self.source.post('/api/backups', json={}).json()['path']

    def history(self, client):
        return client.get('/api' + self.path + '/revisions').json()

    def damaged(self, name):
        dest = self.root / name
        source = self.store.directory
        omit = self.document if name == 'missing-original' else self.preview
        keep_both = name in ('changed', 'changed-on-disk', 'no-digest', 'bad-utf8')
        def ignore(folder, names):
            return [omit.name] if not keep_both and Path(folder) == (source / omit).parent else []
        shutil.copytree(source, dest / 'stores' / source.name, ignore=ignore)
        shutil.copyfile(self.store.root / 'current.json', dest / 'current.json')
        path = dest / 'stores' / source.name / self.preview
        if name == 'malformed':
            path.write_bytes(b'{')
        elif name == 'empty-preview':
            path.write_bytes(b'')
        elif name == 'invalid-encoding':
            path.write_bytes(b'\xff')
        elif name == 'wrong-kind':
            data = json.loads((source / self.preview).read_bytes())
            data['kind'] = 'docx'
            path.write_text(json.dumps(data), encoding='utf-8')
        elif name == 'missing-image':
            data = json.loads((source / self.preview).read_bytes())
            data['blocks'][0]['images'] = ['assets/missing/figure.png']
            path.write_text(json.dumps(data), encoding='utf-8')
        elif name == 'broken-reference':
            shutil.copyfile(source / self.preview, path)
            with closing(sqlite3.connect(dest / 'stores' / source.name / 'inkdesk.sqlite3')) as db:
                db.execute("UPDATE note_snapshots SET document_id='not-found' WHERE revision=1")
                db.commit()
        return self.client(name)

    def legacy_archive(self, client, name):
        # 生成旧流程接受的自洽 ZIP。清单及校验和正确，只有业务依赖破损。
        output = self.root / (name + '.zip')
        with zipfile.ZipFile(self.valid) as original, zipfile.ZipFile(output, 'x') as archive:
            manifest = json.loads(original.read('manifest.json'))
            files = {}
            for key in manifest['files']:
                file = client.app.state.store.directory / key
                if file.is_file():
                    data = file.read_bytes()
                    archive.writestr(key, data)
                    files[key] = dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())
            archive.writestr('manifest.json', json.dumps({**manifest, 'files': files}))
        return str(output)

    def test_invalid_snapshots_never_published_or_previewed(self):
        for fault in ('missing-preview', 'malformed', 'missing-image', 'broken-reference',
                      'missing-original', 'empty-preview', 'invalid-encoding', 'wrong-kind'):
            with self.subTest(fault=fault):
                bad = self.damaged(fault)
                target = self.legacy_archive(bad, fault)
                responses = [bad.post('/api/backups', json={}), bad.post('/api/comics/export', json={'linked': False}),
                             self.source.post('/api/restore/preview', json={'path': target})]
                self.assertEqual([r.status_code for r in responses], [400] * 3)
                errors = [r.json()['detail'] for r in responses]
                self.assertEqual(len(set(errors)), 1)
                self.assertIn('石桥', errors[0])
                self.assertIn('修订 1', errors[0])
                self.assertFalse(bad.get('/api/backups').json())
                before = list((self.store.root / 'stores').iterdir())
                response = self.send(self.source, '/restore/commit', path=target, fingerprint='0' * 64)
                self.assertIn(errors[0], response.json()['detail'])
                self.assertEqual(list((self.store.root / 'stores').iterdir()), before)

    def test_preview_size_must_be_an_integer_before_reading(self):
        changed = self.root / 'bad-size.zip'
        with zipfile.ZipFile(self.valid) as source, zipfile.ZipFile(changed, 'x') as archive:
            manifest = json.loads(source.read('manifest.json'))
            entry = manifest['files'][self.preview.as_posix()]
            entry['size'] = float(entry['size'])
            for name in manifest['files']:
                archive.writestr(name, source.read(name))
            archive.writestr('manifest.json', json.dumps(manifest))
        response = self.source.post('/api/restore/preview', json={'path': str(changed)})
        self.assertEqual(response.status_code, 400)
        self.assertIn('文件大小', response.json()['detail'])

    def test_complete_revisions_restore_in_new_and_existing_library(self):
        new = self.client('empty')
        exported = self.source.post('/api/comics/export', json={'linked': True}).json()['path']
        for client, target in ((new, self.valid), (self.source, exported)):
            generation = client.app.state.store.generation()
            info = client.post('/api/restore/preview', json={'path': target}).json()
            result = self.send(client, '/restore/commit', path=target, fingerprint=info['fingerprint'])
            self.assertEqual(result.status_code, 200, result.text[:180])
            self.assertNotEqual(generation, client.app.state.store.generation())
            self.assertEqual(self.history(client), self.before)

    def test_changed_archive_refused_without_switch(self):
        target = self.root / 'selected.zip'
        shutil.copyfile(self.valid, target)
        pointer = self.store.root / 'current.json'
        before = pointer.read_bytes()
        info = self.source.post('/api/restore/preview', json={'path': str(target)}).json()
        replacement = self.source.post('/api/backups', json={}).json()['path']
        shutil.copyfile(replacement, target)
        result = self.send(self.source, '/restore/commit', path=str(target), fingerprint=info['fingerprint'])
        self.assertEqual(result.status_code, 400)
        self.assertIn('变化', result.json()['detail'])
        self.assertEqual(pointer.read_bytes(), before)
        self.assertEqual(self.history(self.source), self.before)

    def test_current_damaged_history_requires_confirmed_preservation(self):
        bad = self.damaged('missing-preview')
        info = bad.post('/api/restore/preview', json={'path': self.valid}).json()
        request = dict(path=self.valid, fingerprint=info['fingerprint'])
        first = self.send(bad, '/restore/commit', **request)
        self.assertEqual(first.status_code, 409)
        detail = first.json()['detail']
        self.assertIn('石桥', detail['message'])
        entry = bad.get('/api/backups').json()[0]
        self.assertFalse(entry['preservation']['restorable'])
        self.assertEqual(bad.post('/api/restore/preview', json={'path': entry['path']}).status_code, 400)
        result = self.send(bad, '/restore/commit', confirmation=detail['confirmation'], **request)
        self.assertEqual(result.status_code, 200, result.text[:160])
        self.assertEqual(self.history(bad), self.before)

    def test_material_confirmation_refuses_later_edits(self):
        bad = self.damaged('missing-preview')
        store = bad.app.state.store
        before = (store.root / 'current.json').read_bytes()
        info = bad.post('/api/restore/preview', json={'path': self.valid}).json()
        request = dict(path=self.valid, fingerprint=info['fingerprint'])
        first = self.send(bad, '/restore/commit', **request)
        self.assertEqual(first.status_code, 409)
        # 用户核对期间写入的资料不在首次保全包里，不可继续切换。
        project = self.send(bad, '/workbench/writing/projects', title='后来作品', request_id=str(uuid4()))
        self.assertEqual(project.status_code, 200)
        result = self.send(bad, '/restore/commit', **request, confirmation=first.json()['detail']['confirmation'])
        self.assertEqual(result.status_code, 400)
        self.assertIn('等待确认期间', result.json()['detail'])
        self.assertEqual((store.root / 'current.json').read_bytes(), before)
        self.assertIn('后来作品', [p['title'] for p in bad.get('/api/workbench/writing/projects').json()])

    def test_failed_final_validation_reports_unactivated_directory(self):
        info = self.source.post('/api/restore/preview', json={'path': self.valid}).json()
        pointer = self.store.root / 'current.json'
        original = pointer.read_bytes()
        with self.assertLogs('inkdesk.backup', level='WARNING') as logs:
            with patch('inkdesk.backup.validate_database', side_effect=ValueError('受控失败')):
                result = self.send(self.source, '/restore/commit', path=self.valid, fingerprint=info['fingerprint'])
        self.assertEqual(result.status_code, 400)
        self.assertEqual(pointer.read_bytes(), original)
        self.assertIn('未激活', logs.output[0])
        self.assertNotIn('石桥', logs.output[0])
        self.assertEqual(list((self.store.root / 'stores').iterdir()), [self.store.directory])

    def test_revision_bytes_survive_restore_including_empty_and_crlf(self):
        bodies = ['第一行🌙\r\n第二行\n', '', '当前正文']
        for revision, body in enumerate(bodies, 3):
            result = self.send(self.source, self.path, expected_revision=revision, title='石桥', body=body)
            self.assertEqual(result.status_code, 200, result.text[:160])
        rows = self.history(self.source)
        self.assertEqual([r['body'] for r in rows[:2]], ['', bodies[0]])
        self.assertFalse(any(r.get('error') for r in rows))
        archive = self.source.post('/api/backups', json={}).json()['path']
        target = self.client('round-trip')
        info = target.post('/api/restore/preview', json={'path': archive}).json()
        result = self.send(target, '/restore/commit', path=archive, fingerprint=info['fingerprint'])
        self.assertEqual(result.status_code, 200, result.text[:160])
        self.assertEqual(self.history(target), rows)

    def test_history_isolates_changed_missing_and_unverified_originals(self):
        for fault in ('changed', 'missing-original', 'no-digest', 'bad-utf8'):
            with self.subTest(fault=fault):
                client = self.damaged(fault)
                store = client.app.state.store
                path = store.directory / self.document
                if fault == 'changed':
                    path.write_bytes('错误正文'.encode())
                if fault == 'bad-utf8':
                    path.write_bytes(b'\xff')
                if fault in ('no-digest', 'bad-utf8'):
                    with store.transaction() as db:
                        digest = '' if fault == 'no-digest' else hashlib.sha256(path.read_bytes()).hexdigest()
                        db.execute('UPDATE documents SET sha256=? WHERE path=?', (digest, self.document.as_posix()))
                rows = self.history(client)
                self.assertEqual([r['revision'] for r in rows], [2, 1, 0])
                self.assertEqual((rows[0], rows[2]), (self.before[0], self.before[2]))
                self.assertEqual(rows[1]['body'], '')
                self.assertIn({'changed': '不一致', 'missing-original': '不存在',
                               'bad-utf8': 'UTF-8', 'no-digest': '未验证'}[fault], rows[1]['error'])
                if fault == 'no-digest':
                    with store.read() as db:
                        self.assertEqual(db.execute('SELECT sha256 FROM documents WHERE path=?',
                                                    (self.document.as_posix(),)).fetchone()[0], '')
                if fault == 'changed':
                    self.assertEqual(path.read_bytes(), '错误正文'.encode())
                result = self.send(client, self.path, expected_revision=3, title='石桥', body='继续写')
                self.assertEqual(result.status_code, 200, result.text[:160])
                self.assertEqual(self.history(client)[0]['body'], '修订内容2')

    def test_changed_revision_blocked_even_with_matching_zip_manifest(self):
        bad = self.damaged('changed-on-disk')
        path = bad.app.state.store.directory / self.document
        content = '修订内容X'.encode()
        self.assertEqual(len(content), path.stat().st_size)
        path.write_bytes(content)
        target = self.legacy_archive(bad, 'changed-on-disk')
        before = self.store.generation()
        results = [bad.post('/api/backups', json={}), bad.post('/api/comics/export', json={'linked': True}),
                   self.source.post('/api/restore/preview', json={'path': target}),
                   self.send(self.source, '/restore/commit', path=target, fingerprint='0' * 64)]
        self.assertEqual([r.status_code for r in results], [400] * 4)
        for r in results:
            self.assertIn('修订 1', r.json()['detail'])
            self.assertIn('不一致', r.json()['detail'])
        self.assertEqual(self.store.generation(), before)
        self.assertEqual(path.read_bytes(), content)

    def test_legacy_missing_digest_remains_unverified_after_restore(self):
        with self.store.transaction() as db:
            db.execute("UPDATE documents SET sha256='' WHERE path=?", (self.document.as_posix(),))
        legacy = self.source.post('/api/backups', json={}).json()['path']
        active = self.client('old-recovered')
        info = active.post('/api/restore/preview', json={'path': legacy}).json()
        self.assertEqual(self.send(active, '/restore/commit', path=legacy,
                                   fingerprint=info['fingerprint']).status_code, 200)
        self.assertIn('未验证', self.history(active)[1]['error'])
        with active.app.state.store.read() as db:
            self.assertEqual(db.execute('SELECT sha256 FROM documents WHERE path=?',
                                        (self.document.as_posix(),)).fetchone()[0], '')

    def test_changed_history_requires_preservation_before_replacement(self):
        path = self.store.directory / self.document
        path.write_bytes('与原件不同'.encode())
        info = self.source.post('/api/restore/preview', json={'path': self.valid}).json()
        body = dict(path=self.valid, fingerprint=info['fingerprint'])
        refused = self.send(self.source, '/restore/commit', **body)
        self.assertEqual(refused.status_code, 409)
        detail = refused.json()['detail']
        self.assertIn('不一致', detail['message'])
        self.assertEqual(path.read_bytes(), '与原件不同'.encode())
        saved = self.send(self.source, '/restore/commit', confirmation=detail['confirmation'], **body)
        self.assertEqual(saved.status_code, 200, saved.text[:150])
        self.assertEqual(self.history(self.source), self.before)
        self.assertEqual(path.read_bytes(), '与原件不同'.encode())
