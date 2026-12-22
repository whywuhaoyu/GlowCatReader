"""原生验收的隔离边界。仅使用空文件和替身，不创建窗口也不启动客户端。"""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import native_platform_smoke as native


class NativeIsolationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.qa = self.root / 'qa' / 'round'
        self.stage = self.qa / 'stage'
        self.work = self.qa / 'next'
        (self.stage / 'backend').mkdir(parents=True)
        (self.stage / 'GlowCatReader.exe').touch()
        (self.stage / 'backend/glowcatreader-server.exe').touch()

    def test_requires_new_sibling_inside_qa(self):
        self.assertEqual(native.check_paths(self.stage, self.work, self.qa), (self.stage, self.work))
        for bad in (self.root / 'outside', self.stage / 'store', self.qa, self.stage):
            with self.assertRaises(RuntimeError):
                native.check_paths(self.stage, bad, self.qa)
        self.work.mkdir()
        with self.assertRaises(RuntimeError):
            native.check_paths(self.stage, self.work, self.qa)

    def test_refuses_portable_configuration(self):
        (self.stage / 'inkdesk.env').touch()
        with self.assertRaisesRegex(RuntimeError, '本机运行配置'):
            native.check_paths(self.stage, self.work, self.qa)

    def test_rejects_unrelated_or_unready_service(self):
        native.check_store(dict(data_root=str(self.qa), generation='test'), self.qa)
        for reply in ({}, dict(data_root=str(self.stage), generation='test'),
                      dict(data_root=str(self.qa), generation='')):
            with self.assertRaises(RuntimeError):
                native.check_store(reply, self.qa)

    @unittest.skipUnless(os.name == 'nt', '仅 Windows 客户端有单实例唤醒')
    def test_existing_client_prevents_launch_before_any_work(self):
        with (patch.object(native, 'reader_processes', return_value={123: (0, 'glowcatreader.exe')}),
              patch.object(native, 'NativeWindow') as window):
            with self.assertRaisesRegex(RuntimeError, '单实例'):
                native.run(self.stage, self.work, self.qa)
            window.assert_not_called()
            self.assertFalse(self.work.exists())

    def test_only_uses_owned_child_and_listener(self):
        processes = {40: (9, 'glowcatreader-server.exe'), 41: (10, 'glowcatreader-server.exe')}
        with (patch.object(native, 'reader_processes', return_value=processes),
              patch.object(native, 'listener', return_value=12345) as port):
            self.assertIsNone(native.child_info(11, 12345))
            port.assert_not_called()
            self.assertEqual(native.child_info(10, 12345), (41, 12345))
            port.assert_called_once_with(41, 12345)
            processes[42] = (10, 'glowcatreader-server.exe')
            with self.assertRaises(RuntimeError):
                native.child_info(10, 12345)

    def test_invalid_window_rejects_capture_and_click(self):
        window = native.NativeWindow.__new__(native.NativeWindow)
        window.hwnd = 1
        window.window = lambda: 2
        for action in ('pixels', 'click', 'resize', 'shelf'):
            with self.assertRaisesRegex(RuntimeError, '隔离窗口'):
                window.probe({'action': action})
