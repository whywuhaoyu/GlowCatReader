"""简思阅的目录、地址和内容约束。全部请求均在内存中响应。"""
import unittest
from unittest.mock import patch

from inkdesk import novel_sources as novels


class JiansiyueTests(unittest.TestCase):
    def setUp(self):
        self.src = novels.BUILTINS['jiansiyue']
        self.row = novels.search(self.src, '吴承恩')[0]
        self.load = self.enterContext(patch('inkdesk.novel_jiansiyue.rules.load'))

    def test_fixed_search_respects_category(self):
        self.assertEqual(len(novels.search(self.src)), 10)
        self.assertEqual(sum(item['chapters'] for item in novels.search(self.src)), 565)
        self.assertEqual(len(novels.search(self.src, '四大名著')), 4)
        self.assertFalse(novels.search(self.src, page=2))
        self.assertFalse(novels.search(dict(self.src, _category='诸子'), '西游记'))
        self.assertEqual(self.row['title'], '西游记')
        self.load.assert_not_called()

    def test_text_and_sequence(self):
        self.load.side_effect = [
            dict(name='西游记', author='吴承恩', tocUrl='xiyouji/toc.json'),
            dict(chapters=[dict(title=f'第{i}回', url=f'chapters/{i:03}.json') for i in range(1, 101)]),
            dict(content='  潮来时，渡船驶向灯塔。\n'),
        ]
        book, toc, node = novels.book_info(self.src, self.row)
        rows = novels.chapters(self.src, toc, node)
        self.assertEqual((book['title'], rows[-1]['title']), ('西游记', '第100回'))
        self.assertEqual(novels.content(self.src, rows[1]['url']), '潮来时，渡船驶向灯塔。')
        self.assertEqual(self.load.call_args.args[1], self.src['url'] + 'books/xiyouji/chapters/002.json')

    def test_only_reviewed_paths_and_versions(self):
        for path in ('other.json', 'books/lunyu/chapters/021.json', 'books/xiyouji/chapters/000.json',
                     'books/xiyouji/chapters/001.json?version=1', 'books/else/chapters/001.json'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                novels.content(self.src, self.src['url'] + path)
        with self.assertRaises(ValueError):
            novels.book_info(self.src, dict(url='https://example.org/other.json'))
        self.load.assert_not_called()
        self.load.return_value = dict(name='西游记', author='吴承恩', tocUrl='../changed.json')
        with self.assertRaises(ValueError):
            novels.book_info(self.src, self.row)
        for count in (1, 100):
            self.load.return_value = dict(chapters=[dict(title='样本', url='chapters/001.json')] * count)
            with self.assertRaises(ValueError):
                novels.chapters(self.src, self.row['url'], None)
        for data in ([], {}, {'content': '  '}, {'content': ['误作正文']}):
            self.load.return_value = data
            with self.assertRaises(ValueError):
                novels.content(self.src, self.src['url'] + 'books/lunyu/chapters/002.json')
