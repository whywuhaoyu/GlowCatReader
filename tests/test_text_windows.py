"""大书导入、定位和跨段检索必须与旧书原文的切分结果一致。"""
import codecs
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from inkdesk.books import (TEXT_PART, TextEncodingError, file_version, scan_text, text_chapters,
                           text_index, text_length, text_search_sections, txt_part)


class TextWindowTests(unittest.TestCase):
    def setUp(self):
        self.file = Path(self.enterContext(tempfile.TemporaryDirectory())) / '长书.txt'
        self.addCleanup(text_index.cache_clear)

    def check(self, body, encoding):
        self.file.write_bytes(body.encode(encoding))
        expected = text_chapters(body)
        row = {'sha256': '', 'encoding': encoding}
        with patch.object(Path, 'read_bytes', side_effect=AssertionError('不应一次载入整本 TXT')):
            self.assertEqual(scan_text(self.file, encoding)[:3], (encoding, body[:600], len(expected)))
            self.assertEqual(txt_part(row, self.file), [chapter[0] for chapter in expected])
            _, parts = text_index(self.file, '', encoding, file_version(self.file))
            self.assertEqual([part[3] for part in parts], [text_length(text) for _, text in expected])
            for index in reversed(range(len(expected))):
                self.assertEqual(txt_part(row, self.file, index), expected[index])

    def test_continuation_is_not_a_title_and_old_chapter_offsets_stay_valid(self):
        width = 256 * 1024 + TEXT_PART
        for body, encoding in [
            ('海' * width + '第1章 假标题\r\n第2章 真标题\r\n第3章', 'utf-8-sig'),
            ('\n' * (256 * 1024 - 2) + '第十章 雨\r\n' + '中😀' * TEXT_PART + '\n后记', 'gb18030'),
            ('序章\r\n' + '甲' * (TEXT_PART - 2) + '\n第2章\r\n尾声\r\n', 'utf-8'),
            ('😀' * (TEXT_PART * 3) + '\r\n', 'utf-8'),
            (' ' * 5 + '前言' + '甲' * TEXT_PART + '\n第1章\n', 'gb18030'),
            ('\ufeff第一章\n结尾', 'utf-8'),
            ('', 'utf-8-sig'),
        ]:
            with self.subTest(encoding=encoding, size=len(body)):
                self.check(body, encoding)

    def test_auto_encoding_checks_the_entire_file_and_handles_bom(self):
        self.file.write_bytes(b'a' * 600_000 + '海'.encode('gb18030'))
        self.assertEqual(scan_text(self.file)[:3], ('gb18030', 'a' * 600, 4))
        with self.assertRaises(TextEncodingError):
            scan_text(self.file, 'utf-8')
        with self.assertRaises(ValueError):
            scan_text(self.file, 'latin-1')
        self.file.write_bytes(codecs.BOM_UTF8 + b'hello')
        self.assertEqual(scan_text(self.file)[:3], ('utf-8-sig', 'hello', 1))

    def test_search_suffix_does_not_cross_real_chapter_heading(self):
        body = '岸' * (TEXT_PART - 1) + '雾港\n第一章\n正文'
        self.file.write_bytes(body.encode('utf-8-sig'))
        row = {'sha256': '', 'encoding': 'utf-8-sig'}
        with patch.object(Path, 'read_bytes', side_effect=AssertionError('检索不应加载整本 TXT')):
            total, chapters = text_search_sections(row, self.file, 4)
            first, second, third = chapters
        self.assertEqual(total, 3)
        self.assertEqual(first[1][-3:], '雾港\n')
        self.assertEqual(first[2], TEXT_PART)
        self.assertEqual(second, (1, '港\n', 2))
        self.assertEqual(third, (2, '\n正文', 3))
