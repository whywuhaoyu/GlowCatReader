"""作者自刊样例只用自编文字和目录，无需网络及真实书库。"""
from dataclasses import replace
from hashlib import sha256
import unittest
from unittest.mock import patch

from inkdesk import novel_cn_originals as originals, novel_sources as novels


class ChineseOriginalsTests(unittest.TestCase):
    def setUp(self):
        self.src = novels.BUILTINS['cn-originals']
        self.enterContext(patch.dict(originals._recent, {}, clear=True))
        self.request = self.enterContext(patch('inkdesk.comic_net_sources.request',
                                               side_effect=AssertionError('意外联网')))

    def test_one_directory_finds_books_by_author_genre_original_name_and_topic(self):
        catalog = novels.search(self.src)
        self.assertEqual(len(catalog), len(originals._EDITIONS))
        self.assertEqual(len(catalog), len({r['url'] for r in catalog}))
        self.assertEqual({s['id'] for s in originals.SOURCES}, {'cn-originals'})
        self.assertEqual(novels.SOURCE_METADATA['cn-originals']['discovery'], 'fixed')
        self.assertTrue(self.src['allow_download'])
        self.assertTrue(all(row['rating'] == 'unknown' for row in catalog))
        self.assertEqual(len(novels.search(self.src, '郭锐灵')), 7)
        self.assertEqual(novels.search(self.src, '深空漂流')[0]['title'], '关键一票')
        self.assertEqual(novels.search(self.src, '修仙')[0]['title'], '编神纪')
        self.assertTrue(novels.search(self.src, '丝路秘旅·壹')[0]['finished'])
        self.assertIsNone(novels.search(self.src, '周宛萍')[0]['finished'])
        self.assertIn('AI', novels.search(self.src, '布布')[0]['description'])
        for group in originals.CATEGORIES:
            with self.subTest(group=group):
                actual = novels.search(dict(self.src, _category=group))
                self.assertEqual(actual, [row for row in catalog if group in row['genres']])
        self.assertFalse(novels.search(self.src, '不存在的书名6513'))
        self.assertFalse(novels.search(self.src, page=2))
        self.request.assert_not_called()

    def test_unknown_books_and_parts_cannot_request_an_unreviewed_file(self):
        book = novels.search(self.src, '编神纪')[0]
        with self.assertRaises(ValueError):
            novels.book_info(self.src, {'url': 'https://github.com/example/test/tree/main'})
        for suffix in ('', '?part=01', '?part=１', '?part=-1', '?part=18', '?part=0&url=test', '/secret?part=0'):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                novels.content(self.src, book['url'] + suffix)
        self.request.assert_not_called()

    def test_fixed_editions_check_all_file_names_without_anonymous_catalogue_api(self):
        for press, count in [('song', 100), ('fengtian', 288)]:
            book = next(b for b in originals._EDITIONS if b.press == press)
            rows = originals._by_file(self.src, book, originals._PRESSES[press], '')
            self.assertEqual(len(rows), count)
            self.assertEqual(len({path for _, path in rows}), count)
            self.request.assert_not_called()

    def test_license_change_fails_before_fetching_text(self):
        self.request.side_effect = [b'<html>Terms have changed</html>']
        with self.assertRaisesRegex(ValueError, '授权'):
            novels.book_info(self.src, novels.search(self.src, '郭锐灵')[0])
        self.assertEqual(self.request.call_count, 1)

    def test_document_or_index_cannot_point_outside_published_files(self):
        book = originals._EDITIONS[1]
        bad = '| 01 | [第一章](novel/../../other.md) |'
        with self.assertRaisesRegex(ValueError, '目录'):
            originals._by_file(self.src, book, originals._PRESSES['dao'], bad)
        with patch.object(originals.contents, 'SONG', (('', ('001_other.md',)),)):
            song = next(b for b in originals._EDITIONS if b.press == 'song')
            with self.assertRaisesRegex(ValueError, '目录'):
                originals._by_file(self.src, song, originals._PRESSES['song'], '')
        with self.assertRaisesRegex(ValueError, '完整'):
            originals._decode(b'  <!doctype HTML>' + b'x' * 400)

    def test_author_group_headings_are_attached_to_the_next_chapter_with_preface_intact(self):
        book = originals._EDITIONS[0]
        original = ('序言\n第一卷：海港\n楔子\n第一章 清晨\n白帆。\n第二章 星光\n夜航。\n第一卷：海港 · 完\n'
                    '第二卷：山间\n第一章 小径\n山风。\n')
        rows = list(originals._segments(book, original, 1))
        self.assertEqual([name for name, _ in rows], ['第一卷：海港 · 第一章 清晨', '第一卷：海港 · 第二章 星光',
                                                      '第二卷：山间 · 第一章 小径'])
        self.assertTrue(rows[0][1].startswith('序言\n第一卷：海港\n楔子\n'))
        self.assertIn('第一卷：海港 · 完', rows[1][1])
        self.assertNotIn('第二卷', rows[1][1])
        self.assertIn('第二卷：山间', rows[2][1])
        with self.assertRaisesRegex(ValueError, '缺失正文'):
            list(originals._segments(book, '第一章 清晨\n第二章 星光\n夜航。', 1))

    def test_double_space_in_original_heading_and_numbering_reset_between_volumes(self):
        joy = next(b for b in originals._EDITIONS if b.press == 'joy')
        rows = list(originals._segments(joy, '## 8\n原文。\n##  9  \n尾声。\n', 1))
        self.assertEqual(rows, [('第8章', '原文。'), ('第9章', '尾声。')])
        second = next(b for b in originals._EDITIONS if b.press == 'crown')
        self.assertEqual(list(originals._segments(second, '### **第一章：群山**\n山路。', 3)),
                         [('第3卷 · 第一章：群山', '山路。')])

    def test_fixed_snapshot_has_stable_credits_and_rechecks_disabled_state(self):
        # 只替换自编样例的声明指纹和章数，调用真实的目录、分章和正文入口。
        book = replace(originals._EDITIONS[0], count=2)
        declaration = ('作者公开目录。' * 38).encode()
        publication = replace(originals._PRESSES['guo'], fingerprint=sha256(declaration).hexdigest())
        self.enterContext(patch.dict(originals._PRESSES, {'guo': publication}))
        self.enterContext(patch.dict(originals._BOOKS, {book.url: book}))
        first, second = '晚风吹动船帆。' * 42, '远处的灯塔亮了。' * 29
        data = ('第一章 风\n' + first + '\n第二章 灯\n' + second).encode()
        self.request.side_effect = [declaration, data]
        info, url, root = novels.book_info(self.src, dict(url=book.url, title='伪造书名'))
        rows = novels.chapters(self.src, url, root)
        self.assertEqual(info['title'], book.title)
        self.assertNotEqual(rows[0]['url'], rows[1]['url'])
        for item, expected in zip(rows, (first, second)):
            text = novels.content(self.src, item['url'])
            self.assertTrue(text.startswith(expected + '\n\n'))
            for credit in ('郭锐灵', 'github.com/raphiphopgreen/novels', 'CC BY-NC-ND 4.0', '禁止演绎'):
                self.assertIn(credit, text)

        def stopped():
            raise ValueError('测试书源停用')

        with self.assertRaisesRegex(ValueError, '停用'):
            novels.content(dict(self.src, _guard=stopped), rows[1]['url'])
        self.assertEqual(self.request.call_count, 2)

    def test_reading_text_does_not_execute_formatting_or_follow_embedded_media(self):
        raw = ('# 图示\n**说明**\n***\n```py\nx = 3 ** 4\n```\n[资料](https://invalid.example/)\n'
               '![原图](https://invalid.example/p.png)\n`原句`')
        self.assertEqual(originals._plain(raw), '图示\n说明\n＊　＊　＊\nx = 3 ** 4\n资料\n原图\n原句')
        self.request.assert_not_called()

    def test_addition_rechecks_declaration_and_health_never_masks_an_unavailable_body(self):
        book = replace(originals._EDITIONS[0], count=2)
        declaration = ('测试许可。' * 42).encode()
        publisher = replace(originals._PRESSES['guo'], fingerprint=sha256(declaration).hexdigest())
        self.enterContext(patch.dict(originals._PRESSES, {'guo': publisher}))
        self.enterContext(patch.dict(originals._BOOKS, {book.url: book}))
        sample = ('第一章 码头\n' + '出发。' * 49 + '\n第二章 港口\n' + '返航。' * 52).encode()
        self.request.side_effect = [declaration, sample, declaration, declaration, b'<html>unavailable</html>']
        info, url, root = novels.book_info(self.src, dict(url=book.url))
        self.assertEqual(novels.book_info(self.src, info)[2], root)
        self.assertEqual(self.request.call_count, 3)
        result = novels.test(self.src, '郭锐灵')
        self.assertNotEqual(result['level'], 'readable')
        self.assertEqual(self.request.call_count, 5)
        self.assertNotIn(url, originals._recent)
        self.assertNotIn('_health_check', self.src)
        self.request.side_effect = [declaration, sample, b'declaration changed']
        novels.book_info(self.src, info)
        with self.assertRaisesRegex(ValueError, '授权'):
            novels.book_info(self.src, info)
        self.assertNotIn(url, originals._recent)
