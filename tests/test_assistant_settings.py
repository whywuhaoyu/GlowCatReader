"""仅使用临时书库与内存中的模拟凭据，禁用真实网络和 Windows 凭据接口。"""
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import test_recovery


class AssistantSettingsTests(TestCase):
    prefix = '/workbench/assistant/'
    first = 'https://one.invalid/api'
    second = 'https://two.invalid/api'

    def setUp(self):
        self.api = test_recovery.RecoveryTests()
        self.addCleanup(self.api.doCleanups)
        self.api.setUp()
        fake = self.enterContext(patch('inkdesk.assistant_engine.os'))
        fake.name = 'nt'
        self.read = self.enterContext(patch('inkdesk.assistant_engine.Credentials.read', return_value=''))
        self.write = self.enterContext(patch('inkdesk.assistant_engine.Credentials.write'))
        self.delete = self.enterContext(patch('inkdesk.assistant_engine.Credentials.delete'))
        self.enterContext(patch('inkdesk.assistant_engine.Credentials.api', side_effect=AssertionError('不读写本机凭据')))

    def status(self):
        return self.api.get(self.prefix + 'status')

    def config(self):
        return self.api.get(self.prefix + 'config')

    def update(self, endpoint, provider='external', **kw):
        return self.api.send(self.prefix + 'config', base_url=endpoint, model='离线样例',
                             provider=provider, revision=self.config()['revision'], **kw)

    def provision(self):
        initial = self.update(self.first)
        self.assertFalse(initial['has_key'])
        self.read.return_value = uuid4().hex
        saved = self.api.send(self.prefix + 'key', revision=initial['revision'], key=uuid4().hex)
        self.assertTrue(saved['has_key'])
        self.assertFalse(saved['key_detached'])
        self.assertTrue(self.api.send(self.prefix + 'connect')['consent_required'])
        self.assertEqual(self.status()['phase'], 'ready')
        return saved

    def test_failed_replacement_never_uses_other_hosts_key(self):
        old = self.provision()
        self.assertTrue(self.update(self.first + '/')['has_key'])
        changed = self.update(self.second)
        self.assertFalse(changed['has_key'])
        self.assertTrue(changed['key_detached'])
        self.write.side_effect = ValueError('模拟凭据保存中断')
        self.assertFalse(self.api.post(self.prefix + 'key', key=uuid4().hex,
                                       revision=changed['revision']).is_success)
        self.assertFalse(self.config()['has_key'])
        self.assertFalse(self.status()['model']['configured'])
        self.assertEqual(self.status()['phase'], 'offline')
        self.assertFalse(self.api.post(self.prefix + 'key/delete', revision=old['revision']).is_success)
        self.delete.assert_not_called()
        self.assertTrue(self.update(self.second)['key_detached'])
        self.update(self.second, provider='local')
        self.assertTrue(self.update(self.second)['key_detached'])
        self.write.side_effect = None
        result = self.api.send(self.prefix + 'key', revision=self.config()['revision'], key=uuid4().hex)
        self.assertTrue(result['has_key'])
        self.assertTrue(self.status()['consent_required'])
        self.assertFalse(result['key_detached'])

    def test_reuse_and_delete_require_current_revision(self):
        before = self.provision()
        self.update(self.second, reuse_key=True)
        self.assertTrue(self.config()['has_key'])
        self.assertTrue(self.status()['consent_required'])
        self.assertFalse(self.api.post(self.prefix + 'config', base_url=self.first, provider='external',
                                       model='旧配置', reuse_key=True, revision=before['revision']).is_success)
        self.assertFalse(self.api.post(self.prefix + 'key', key=uuid4().hex,
                                       revision=before['revision']).is_success)
        self.assertEqual(self.write.call_count, 1)
        self.read.return_value = ''
        self.assertFalse(self.api.post(self.prefix + 'config', base_url=self.first, provider='external',
                                       model='无密钥', reuse_key=True).is_success)
        self.assertEqual(self.config()['base_url'], self.second)
        self.api.send(self.prefix + 'key/delete', revision=self.config()['revision'])
        self.delete.assert_called_once()
        self.assertFalse(self.status()['model']['configured'])

    def test_restore_other_endpoint_requires_credential_check(self):
        self.provision()
        backup = self.api.send('/backups')
        self.update(self.second, reuse_key=True)
        preview = self.api.client.post('/api/restore/preview', json={'path': backup['path']})
        self.assertTrue(preview.is_success)
        info = preview.json()
        self.api.send('/restore/commit', path=backup['path'], fingerprint=info['fingerprint'])
        self.api.generation = self.api.store.generation()
        self.assertEqual(self.config()['base_url'], self.first)
        self.assertFalse(self.config()['has_key'])
        self.assertTrue(self.config()['key_detached'])
        self.assertFalse(self.status()['model']['configured'])
        self.assertTrue(self.update(self.first, reuse_key=True)['has_key'])
        self.assertTrue(self.status()['consent_required'])

    def test_local_never_reads_credentials_and_invalid_address_does_not_overwrite(self):
        before = self.update('', provider='local')
        self.status()
        self.read.assert_not_called()
        for url in ('http://remote.invalid/', self.first + '/chat/completions/', self.first + '?a=1',
                    self.first + ' x', self.first + '#fragment', self.first + chr(92) + 'a'):
            self.assertFalse(self.api.post(self.prefix + 'config', base_url=url,
                                           provider='external', model='无效地址').is_success)
        self.assertEqual(self.config(), before)
        self.write.assert_not_called()
        self.assertFalse(self.update('http://127.0.0.1:1234/v1')['has_key'])
