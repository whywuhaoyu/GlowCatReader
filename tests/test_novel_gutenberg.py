"""古腾堡中文版本权限、回目和镜像访问边界。仅使用人工构造的格式样例，不读取外部书籍。"""
from collections import OrderedDict
from hashlib import sha256
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from inkdesk import novel_gutenberg as pg, novel_sources as novels


def digest(value):
    return sha256(value.encode()).hexdigest()


class GutenbergEditionTests(TestCase):
    def setUp(self):
        self.src = novels.BUILTINS['gutenberg-zh']
        self.enterContext(patch.object(pg, '_RECENT', OrderedDict()))
        self.enterContext(patch.object(pg, '_next_request', 0.0))
        self.clock = 100.0
        self.enterContext(patch.object(pg, 'time', SimpleNamespace(monotonic=lambda: self.clock, sleep=self.sleep)))
        self.request = self.enterContext(patch('inkdesk.comic_net_sources.request', side_effect=self.mirror))
        self.calls = []

    def sleep(self, seconds):
        self.clock += seconds

    def mirror(self, src, url, limit):
        src['_guard']()
        self.calls.append((self.clock, url))
        self.assertIn(url, self.files)
        self.assertLessEqual(len(self.files[url]), limit)
        return self.files[url]

    def fixture(self):
        self.body = ('整理者署名\n\n第一回  上篇\n--------\n第一回  上篇\n' + '第一篇内容。' * 36
                     + '\n\n二回\u00a0\u00a0下篇\n' + '第二篇内容。' * 35)
        self.notice = 'This eBook is for the use of anyone [test notice] Project Gutenberg™ License'
        self.license = 'START: FULL LICENSE\n1.E.1. [test]\n\n' + self.notice + '\n\n1.E.2. [test]\nSection 5. [test]'
        self.enterContext(patch.object(pg, '_LICENSE_DIGESTS', {digest(self.license)}))
        book = pg.Edition('样书', '樣書', '甲', 'Author, A', '历史演义', 2, digest(self.body))
        self.enterContext(patch.dict(pg._BOOKS, {'12345': book}, clear=True))
        self.item, = novels.search(self.src, '样书')
        self.book_url = self.item['url']
        self.rdf_url = 'https://gutenberg.pglaf.org/cache/epub/12345/pg12345.rdf'
        self.txt_url = 'https://gutenberg.pglaf.org/cache/epub/12345/pg12345.txt'
        self.text = ('Original header\nTitle: 樣書\nAuthor: A Author\nLanguage: Chinese\n[eBook #12345]\n'
                     'Other information and formats: www.gutenberg.org/ebooks/12345\n'
                     '*** START OF THE PROJECT GUTENBERG EBOOK 樣書 ***\n' + self.body
                     + '\n*** END OF THE PROJECT GUTENBERG EBOOK 樣書 ***\n' + self.license)
        self.rdf = (f'<r:RDF xmlns:r="{pg._NS["r"]}" xmlns:d="{pg._NS["d"]}" xmlns:p="{pg._NS["p"]}">'
                    '<p:ebook r:about="ebooks/12345"><d:title>樣書</d:title>'
                    '<d:creator><p:agent><p:name>Author, A</p:name></p:agent></d:creator>'
                    '<d:type><r:Description><r:value>Text</r:value></r:Description></d:type>'
                    '<d:language><r:Description><r:value>zh</r:value></r:Description></d:language>'
                    '<d:publisher>Project Gutenberg</d:publisher><d:rights>Public domain in the USA.</d:rights>'
                    '<d:license r:resource="license"/>'
                    f'<d:hasFormat><p:file r:about="{self.book_url}.txt.utf-8">'
                    f'<d:extent>{len(self.text.encode())}</d:extent></p:file></d:hasFormat>'
                    '</p:ebook></r:RDF>')
        self.files = {self.rdf_url: self.rdf.encode(), self.txt_url: self.text.encode()}

    def test_selected_catalog_and_navigation_use_landing_urls_only(self):
        pages = []
        for number in range(1, 1 + len(pg._BOOKS)):
            items = novels.search(self.src, page=number)
            self.assertTrue(items)
            pages.extend(items)
            if not items[-1]['has_next']:
                self.assertFalse(novels.search(self.src, page=number + 1))
                break
        self.assertEqual(len(pages), len(pg._BOOKS))
        self.assertEqual(len(set(x['url'] for x in pages)), len(pages))
        for item in pages:
            self.assertRegex(item['url'], r'^https://www\.gutenberg\.org/ebooks/[0-9]+$')
            self.assertFalse(any(k.startswith('_') for k in item))
        for query in ('刘鹗', '老殘遊記', '老残游记', '23850'):
            self.assertIn('老残游记', [x['title'] for x in novels.search(self.src, query)])
        self.assertFalse(novels.search(dict(self.src, _category='历史演义'), '老残游记'))
        self.request.assert_not_called()

    def test_file_is_shared_and_license_is_attached_to_every_book(self):
        self.fixture()
        info, toc, root = novels.book_info(self.src, self.item)
        rows = novels.chapters(self.src, toc, root)
        self.assertEqual(info['title'], '样书')
        self.assertEqual([row['title'] for row in rows], ['第一回 上篇', '二回 下篇', '原版完整许可'])
        self.assertEqual(rows[-1]['url'], pg.license_url(toc))
        self.assertEqual(rows[-1]['url'], toc + '?part=license')
        first, second, terms = [novels.content(self.src, row['url']) for row in rows]
        for part in (first, second, terms):
            self.assertTrue(part.startswith(self.notice))
        self.assertIn('原版完整许可', first)
        self.assertIn('第二篇内容', second)
        self.assertNotIn('第一篇内容', second)
        self.assertIn('整理者署名', terms)
        self.assertIn(self.book_url, terms)
        self.assertIn('Original header', terms)
        self.assertIn(self.license, terms)
        novels.book_info(self.src, self.item)
        self.assertEqual([u for _, u in self.calls], [self.rdf_url, self.txt_url])
        self.assertGreaterEqual(self.calls[1][0] - self.calls[0][0], 2.0)
        invalidated = dict(self.src, _guard=Mock(side_effect=ValueError('来源权限变化')))
        with self.assertRaisesRegex(ValueError, '权限变化'):
            novels.content(invalidated, rows[0]['url'])
        self.assertEqual(self.request.call_count, 2)

    def test_reference_and_rights_must_match_before_text_is_fetched(self):
        self.fixture()
        for bad in (
            self.rdf.replace('Public domain in the USA.', 'Copyrighted.'),
            self.rdf.replace('Author, A', 'Author, B'),
            self.rdf.replace('>zh<', '>en<'),
            self.rdf.replace('<d:publisher>', '<d:contributor>乙</d:contributor><d:publisher>'),
            self.rdf.replace('ebooks/12345', 'ebooks/12346'),
            self.rdf.replace('r:resource="license"', 'r:resource="other"'),
            '<!DOCTYPE RDF>' + self.rdf,
        ):
            self.files[self.rdf_url] = bad.encode()
            with self.assertRaises(ValueError):
                novels.book_info(self.src, self.item)
        self.assertTrue(all(u == self.rdf_url for _, u in self.calls))

    def test_truncated_revised_and_unlicensed_files_do_not_enter_memory(self):
        self.fixture()
        for bad in (self.text[:-5], self.text.replace('内容', '改写'), self.text.replace('Section 5', 'Section 4'),
                    self.text.replace('Title:', 'Wrong:'), self.text.replace('[eBook #12345]', '[eBook #12340]')):
            self.files[self.txt_url] = bad.encode()
            with self.assertRaises(ValueError):
                novels.book_info(self.src, self.item)
            self.assertFalse(pg._RECENT)
        gap = self.text.replace('二回', '三回')
        pg._BOOKS['12345'] = pg._BOOKS['12345']._replace(digest=digest(self.body.replace('二回', '三回')))
        self.files[self.txt_url] = gap.encode()
        with self.assertRaisesRegex(ValueError, '顺序'):
            novels.book_info(self.src, self.item)

    def test_arbitrary_addresses_and_automatic_redirects_are_rejected(self):
        self.fixture()
        for url in (self.txt_url, self.book_url + '?part=3', self.book_url + '?part=01', self.book_url + '?part=0',
                    self.book_url + '?part=license#extra', self.book_url.replace('12345', '99999') + '?part=1'):
            with self.assertRaises(ValueError):
                novels.content(self.src, url)
        self.request.assert_not_called()

        def redirect(src, url, limit):
            src['_guard']()
            src['_guard']()

        self.request.side_effect = redirect
        with self.assertRaisesRegex(ValueError, '重定向'):
            novels.book_info(self.src, self.item)
        self.assertEqual(self.request.call_count, 1)
