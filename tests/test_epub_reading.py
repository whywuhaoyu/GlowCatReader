"""EPUB 从导入预检到目录、正文、书签、全文搜索和旧书库恢复的回归。"""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
import zipfile

from fastapi.testclient import TestClient

from inkdesk import books
from inkdesk.app import create_app
from inkdesk.jobs import Cancelled


def make_epub(path, pages, manifest='', spine=''):
    with zipfile.ZipFile(path, 'x', compression=zipfile.ZIP_DEFLATED) as book:
        book.writestr('mimetype', 'application/epub+zip')
        book.writestr('META-INF/container.xml', '<container><rootfile full-path="content.opf"/></container>')
        for name, page in pages.items():
            if page is not None:
                book.writestr(name, page)
        if not manifest:
            manifest = ''.join(f'<item id="i{i}" href="{name}" media-type="application/xhtml+xml"/>'
                               for i, name in enumerate(pages))
        if not spine:
            spine = ''.join(f'<itemref idref="i{i}"/>' for i in range(len(pages)))
        book.writestr('content.opf', f'<package><manifest>{manifest}</manifest><spine>{spine}</spine></package>')
    return path


class EpubReadingTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.client = self.enterContext(closing(TestClient(create_app(self.root / 'data'))))
        self.library = self.client.app.state.books
        self.generation = self.client.app.state.store.generation()

    def scan(self, path):
        return self.client.post('/api/books/scan', json={'paths': [str(path)]}).json()['items'][0]

    def send(self, path, **body):
        return self.client.post('/api/books' + path, json=dict(generation=self.generation, **body))

    def load(self, path):
        item = dict(path=str(path), sha256=sha256(path.read_bytes()).hexdigest())
        return self.send('/import', items=[item]).json()['items'][0]

    def test_spine_checks_every_required_item_before_preview_or_import(self):
        for i in range(3):
            pages = dict.fromkeys(['one', 'two', 'three'], '<p>云</p>')
            pages[list(pages)[i]] = b'x' * (books.MAX_ENTRY + 1)
            path = make_epub(self.root / f'超限{i}.epub', pages)
            with self.subTest(i=i):
                result = self.scan(path)
                self.assertEqual(result['status'], 'error')
                self.assertIn(f'第 {i+1} 章', result['error'])
                self.assertIn('过大', result['error'])
                self.assertEqual(self.load(path)['error'], result['error'])

    def test_missing_unsupported_and_circular_fallback(self):
        for i, manifest in enumerate(('', '<item id="i1" href="one" media-type="text/plain"/>',
                                     '<item id="i1" href="one" media-type="text/plain" fallback="i1"/>',
                                     '<item id="i1" href="two" media-type="application/xhtml+xml"/>')):
            path = make_epub(self.root / f'缺章{i}.epub', {'one': '<p>云</p>', 'two': None},
                             '<item id="i0" href="one" media-type="text/html"/>' + manifest)
            with self.subTest(i=i):
                result = self.scan(path)
                self.assertEqual(result['status'], 'error')
                self.assertIn('第 2 章', result['error'])
                self.assertEqual(self.load(path)['error'], result['error'])

    def test_optional_resource_and_fallback_preserve_order(self):
        path = make_epub(self.root / '替代.epub', {'one': '<p>第一节</p>', 'two': '<p>第二节</p>'},
                         '<item id="a" href="missing" media-type="image/svg+xml" fallback="b"/>'
                         '<item id="b" href="one" media-type="application/xhtml+xml"/>'
                         '<item id="c" href="two" media-type="text/html"/>'
                         '<item id="extra" href="optional" media-type="image/jpeg"/>',
                         '<itemref idref="a"/><itemref idref="extra" linear="no"/><itemref idref="c"/>')
        self.assertEqual(self.scan(path)['preview'].strip(), '第一节')
        book = self.load(path)['book']
        self.assertEqual(book['chapter_count'], 2)
        self.assertEqual([self.library.chapter(book['id'], i)['text'].strip() for i in (0, 1)], ['第一节', '第二节'])

    def test_partial_search_preserves_later_hits_and_cancellation(self):
        path = make_epub(self.root / '旧藏.epub', {'one': '首篇', 'two': '长' * 600, 'three': '最后一篇'})
        key = self.load(path)['book']['id']
        with patch.object(books, 'MAX_ENTRY', 1024):
            self.assertIn('过大', self.library.detail(key)['chapters'][1]['error'])
            with self.assertRaisesRegex(ValueError, '第 2 章'):
                self.library.chapter(key, 1)
            expected = self.library.search(key, '最后一篇')
            self.assertEqual([hit['chapter'] for hit in expected['items']], [2])
            self.assertIn('第 2 章', expected['skipped'][0])
            context = Mock()
            self.library.search_job(context, dict(book_id=key, query='最后一篇'))
            self.assertEqual(context.update.call_args.kwargs['skipped'], expected['skipped'])
            context.check.side_effect = [None, None, None, Cancelled('取消搜索')]
            with self.assertRaises(Cancelled):
                self.library.search(key, '最后一篇', context)

    def test_identical_chapter_title_text_css_and_search_in_utf_encodings(self):
        for i, (encoding, mark, label) in enumerate([
                ('utf-8', b'', 'UTF-8'), ('utf-8', b'\xef\xbb\xbf', 'utf-8'),
                ('utf-16-le', b'\xff\xfe', 'UTF-16'), ('utf-16-be', b'\xfe\xff', 'UTF-16'),
                ('utf-16-le', b'', 'UTF-16LE'), ('utf-16-be', b'', 'UTF-16BE')]):
            with self.subTest(encoding=encoding, mark=mark):
                html = (f'<?xml version="1.0" encoding="{label}"?><html><head><style>p{{color:red}}</style></head>'
                        '<body><h1>渡口</h1><p>夏日长风</p></body></html>')
                path = make_epub(self.root / f'渡口{i}.epub', {'one.xhtml': mark + html.encode(encoding)})
                self.assertIn('夏日长风', self.scan(path)['preview'])
                key = self.load(path)['book']['id']
                self.assertEqual(self.library.detail(key)['chapters'][0]['title'], '渡口')
                chapter = self.library.chapter(key, 0)
                self.assertIn('夏日长风', chapter['text'])
                self.assertIn('color', chapter['original_css'])
                hits = self.library.search(key, '夏日长风')['items']
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0]['offset'], 4)  # 两个块级元素各产生一个换行。

    def test_ambiguous_invalid_and_unsupported_encoding_never_produce_preview(self):
        for i, raw in enumerate([b'\xef\xbb\xbf<?xml version="1.0" encoding="utf-16"?><p>1</p>',
                                 b'<?xml version="1.0" encoding="GBK"?><p>1</p>', b'<p>\xff</p>',
                                 b'<?xml version="1.0" encoding="u-t-f-8"?><p>1</p>',
                                 b'\xfe\xff' + '<?xml version="1.0" encoding="UTF-16LE"?>'.encode('utf-16-be'),
                                 '<p>无声明</p>'.encode('utf-16-le')]):
            with self.subTest(i=i):
                path = make_epub(self.root / f'异常编码{i}.epub', {'one': raw})
                result = self.scan(path)
                self.assertEqual((result['status'], result['preview']), ('error', ''))
                self.assertIn('第 1 章', result['error'])
                self.assertIn('编码', result['error'])
                self.assertEqual(self.load(path)['error'], result['error'])

    def test_title_probe_handles_split_codepoint_and_bad_later_chapter(self):
        first = ' ' * (65535 - len('<h1>港'.encode())) + '<h1>港湾</h1>'
        path = make_epub(self.root / '边界.epub', {'one': first, 'two': b'\xff', 'three': '夏日长风'})
        key = self.load(path)['book']['id']
        titles = self.library.detail(key)['chapters']
        self.assertEqual(titles[0]['title'], '港')
        self.assertIn('编码', titles[1]['error'])
        self.assertEqual(self.library.chapter(key, 0)['title'], '港湾')
        self.assertEqual(self.library.search(key, '夏日长风')['items'][0]['chapter'], 2)

    def test_epub_position_limits_and_scroll_only_pages(self):
        path = make_epub(self.root/'位置.epub', {'a.xhtml':'<p>岸😀</p>', 'b.xhtml':'<img src="img.png"/>', 'c.xhtml':'<p></p>'})
        prefix = '/' + self.load(path)['book']['id']
        revision = 0
        for chapter, length in enumerate((4, 0, 0)):
            state = dict(base_revision=revision, chapter=chapter, chapter_length=length, offset=length, scroll=.5)
            self.assertEqual(self.send(prefix+'/state', **dict(state, offset=length+1)).status_code, 400)
            self.assertEqual(self.send(prefix+'/bookmarks', chapter=chapter, offset=length+1).status_code, 400)
            self.assertEqual(self.send(prefix+'/annotations', chapter=chapter, offset=length+1, quote='岸').status_code, 400)
            self.assertTrue(self.send(prefix+'/state', **state).is_success)
            revision += 1
        self.assertEqual(self.send(prefix+'/state', base_revision=revision, chapter=2, scroll=1.5).status_code, 400)

    def test_image_bookmarks_keep_occurrences_and_restore_legacy_marks(self):
        path = make_epub(self.root / '图册.epub', {'one': '<img src="same.png"/>' * 12})
        key = self.load(path)['book']['id']
        route = '/' + key + '/bookmarks'
        data = dict(chapter=0, offset=0, title='插图')
        self.assertTrue(self.send(route, **data).is_success)
        anchors = [dict(index=i, y=0.25, scroll=i/12) for i in (2, 8)]
        for anchor in anchors:
            mark = self.send(route, **data, image_anchor=anchor).json()
            self.assertEqual(mark['image_anchor'], anchor)
            again = self.send(route, **data, image_anchor=anchor).json()
            self.assertEqual(again['id'], mark['id'])
        for bad in (dict(index=-1, y=0, scroll=0), dict(index=1, y=1.2, scroll=0), dict(index=True, y=0, scroll=1)):
            self.assertEqual(self.send(route, **data, image_anchor=bad).status_code, 422)
        self.assertEqual(self.send(route, **dict(data, offset=3), image_anchor=anchors[0]).status_code, 400)
        backup = self.client.post('/api/backups', json={}).json()['path']
        info = self.client.post('/api/restore/preview', json=dict(path=backup)).json()
        restored = self.client.post('/api/restore/commit', json=dict(path=backup, generation=self.generation,
                                                                    fingerprint=info['fingerprint']))
        self.assertEqual(restored.status_code, 200, restored.text[:180])
        marks = self.library.detail(key)['bookmarks']
        self.assertCountEqual([mark.get('image_anchor') for mark in marks], [None, *anchors])

    def test_broken_compression_only_skips_that_chapter(self):
        import zlib
        key = self.load(make_epub(self.root / '坏压缩.epub', {'one': '第一篇', 'two': '中间', 'three': '最后一篇'}))['book']['id']
        original = zipfile.ZipFile.read

        def read(archive, name, *args, **kwargs):
            if getattr(name, 'filename', name) == 'two':
                raise zlib.error('损坏的压缩流')
            return original(archive, name, *args, **kwargs)

        with patch.object(zipfile.ZipFile, 'read', read):
            result = self.library.search(key, '最后一篇')
            self.assertTrue(result['partial'])
            self.assertEqual(result['items'][0]['chapter'], 2)
            self.assertIn('第 2 章', result['skipped'][0])
        self.assertFalse(self.library.search(key, '最后一篇')['partial'])

    def test_image_anchor_only_on_local_epub_and_valid_on_restore(self):
        from inkdesk.books_validation import validate_books

        path = self.root / '旧书.txt'
        path.write_text('序言与第一篇。' * 15, encoding='utf-8')
        key = self.load(path)['book']['id']
        anchor = dict(index=0, scroll=.2, y=.1)
        result = self.send('/' + key + '/bookmarks', chapter=0, offset=0, image_anchor=anchor)
        self.assertEqual(result.status_code, 400)
        pic = make_epub(self.root / '旧图.epub', {'one': '<img src="a.jpg"/>'})
        key = self.load(pic)['book']['id']
        self.assertTrue(self.send('/' + key + '/bookmarks', chapter=0, offset=0, image_anchor=anchor).is_success)
        store = self.client.app.state.store
        with store.transaction() as db:
            db.execute("UPDATE book_marks SET data=json_set(data,'$.image_anchor.scroll',2) WHERE book_id=?", (key,))
            with self.assertRaisesRegex(ValueError, '图片位置无效'):
                validate_books(db, store.directory, self.assertTrue)

    def test_epub_text_coordinates_and_internal_anchors(self):
        chapter = '<p>😺一</p>\r\n\r\n<aside id="旁注"><section id="节"><p>目标</p></section></aside>'
        key = self.load(make_epub(self.root / '坐标.epub', {'first.xhtml': chapter}))['book']['id']
        page = self.library.chapter(key, 0)
        self.assertEqual(page['text'], '\n😺一\n\n\n目标')
        self.assertEqual(self.library.search(key, '目标')['items'][0]['offset'], 7)
        for mode in ('html', 'original_html'):
            self.assertIn('data-anchor="旁注"', page[mode])
            self.assertIn('data-anchor="节"', page[mode])
            self.assertNotIn('\r', page[mode])

    def test_epub_safe_table_and_distinct_percent_resources(self):
        markup = ('<table><tr><th colspan="2" onclick="x">时间</th><td rowspan="2">地点</td>'
                  '<td colspan="9999999" rowspan="-1">无效</td></tr></table>'
                  '<img src="a%2520b.png"/><img src="a%20b.png"/>')
        path = make_epub(self.root / '资源.epub', {'first.xhtml': markup, 'a%20b.png': b'red', 'a b.png': b'blue'},
                         '<item id="ch" href="first.xhtml" media-type="application/xhtml+xml"/>', '<itemref idref="ch"/>')
        key = self.load(path)['book']['id']
        page = self.library.chapter(key, 0)
        for mode in ('html', 'original_html'):
            self.assertIn('colspan="2"', page[mode])
            self.assertIn('rowspan="2"', page[mode])
            self.assertNotRegex(page[mode], '9999999|rowspan="-1"|onclick')
        urls = [v.split('"')[0] for v in page['html'].split('<img src="')[1:]]
        self.assertEqual([self.client.get(url).content for url in urls], [b'red', b'blue'])

    def test_nested_navigation_does_not_renumber_spine(self):
        nav = ('<html xmlns:epub="http://www.idpf.org/2007/ops"><nav epub:type="toc"><ol>'
               '<li><a href="a.xhtml">春雨</a><ol><li><a href="a.xhtml#%E9%9B%AA">冬<span>雪</span></a>'
               '</li></ol></li><li><a href="b.xhtml">尾声</a></li><li><a href="https://example.org">外部</a></li>'
               '<li><a href="gone.xhtml">不存在</a></li></ol></nav></html>')
        pages = {'a.xhtml': '<h1>扉页</h1><section id="雪">雪</section>', 'b.xhtml': '<p>完</p>', 'nav.xhtml': nav}
        manifest = ''.join(f'<item id="i{i}" href="{name}" media-type="application/xhtml+xml" '
                           f'properties="{"nav" if i == 2 else ""}"/>' for i, name in enumerate(pages))
        spine = '<itemref idref="i0"/><itemref idref="i1"/>'
        for i, text in enumerate((nav, '<invalid')):
            pages['nav.xhtml'] = text
            key = self.load(make_epub(self.root / f'目录{i}.epub', pages, manifest, spine))['book']['id']
            detail = self.library.detail(key)
            self.assertEqual([r['index'] for r in detail['chapters']], [0, 1])
            self.assertEqual([(r['index'], r['title'], r.get('fragment', ''), r['depth'])
                              for r in detail.get('navigation', [])],
                             [] if i else [(0, '春雨', '', 0), (0, '冬雪', '雪', 1), (1, '尾声', '', 0)])

    def test_search_across_synthetic_but_not_real_chapter_boundary(self):
        for i in (199998, 199999, 200000):
            path = self.root / f'{i}.txt'
            path.write_bytes(('🐱' + '甲' * (i - 1) + '春夏秋冬').encode())
            key = self.load(path)['book']['id']
            hits = self.library.search(key, '春夏秋冬')['items']
            self.assertEqual([(h['chapter'], h['offset']) for h in hits], [(i // 200000, i + 1 if i < 200000 else 0)])
            self.assertEqual(hits[0].get('continued', False), i < 200000)
        path = self.root / '有标题.txt'
        path.write_bytes('第一章\n春夏\n第二章\n秋冬'.encode())
        self.assertFalse(self.library.search(self.load(path)['book']['id'], '春夏\n\n秋冬')['items'])
