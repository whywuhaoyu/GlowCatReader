"""正式制品必须能追溯到同一次完整、干净的构建。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import build_record, package


class ReleaseIntegrityTests(TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.stage = Path(work.name).resolve() / 'GlowCatReader'
        self.stage.mkdir()
        self.file = self.stage / 'GlowCatReader.exe'
        self.file.write_bytes(b'program v1')
        self.commit = '1' * 40

    def record(self, *, skipped=False, before=True, after=True):
        with patch.object(build_record, 'identity', side_effect=[
                dict(commit=self.commit, clean=before), dict(commit=self.commit, clean=after)]):
            build_record.record(self.stage, begin=True, skipped=skipped)
            build_record.record(self.stage, begin=False)

    def test_same_version_different_commit_or_program(self):
        self.record()
        self.assertEqual(build_record.verify(self.stage, self.commit), self.commit)
        with self.assertRaises(ValueError):
            build_record.verify(self.stage, '2' * 40)
        self.file.write_bytes(b'program v2')
        with self.assertRaises(ValueError):
            build_record.verify(self.stage, self.commit)

    def test_absent_and_incomplete(self):
        with self.assertRaises(ValueError):
            build_record.verify(self.stage, self.commit)
        with patch.object(build_record, 'identity', return_value=dict(commit=self.commit, clean=True)):
            build_record.record(self.stage, begin=True)
        with self.assertRaises(ValueError):
            build_record.verify(self.stage, self.commit)

    def test_skipped_or_dirty_build(self):
        for i, flags in enumerate([dict(skipped=True), dict(before=False), dict(after=False)]):
            with self.subTest(**flags):
                self.stage = self.stage.with_name('build' + str(i))
                self.stage.mkdir()
                (self.stage / 'GlowCatReader.exe').write_bytes(b'program v1')
                self.record(**flags)
                with self.assertRaises(ValueError):
                    build_record.verify(self.stage, self.commit)

    def test_dirty_checkout_stops_before_writing_any_distribution(self):
        dest = self.stage.parent / 'release'
        with patch.object(package, 'git', return_value=' M backend/server.py'), self.assertRaises(ValueError):
            package.package(self.stage, dest)
        self.assertFalse(dest.exists())
