"""仅用样本测试，不访问公网或本机书库。"""
import unittest
from unittest.mock import patch

from inkdesk import weicomic as wc


def card(path, title='样书', author='甲'):
    return (f'<article class="comic-card"><a class="card-cover" href="{path}"></a>'
            f'<div class="card-title">{title}</div><span class="author">{author}</span>'
            '<div class="card-desc">内容简介</div></article>')


def manifest(*paths):
    rows = ''.join(f'<頁 圖片="{path}"/>' for path in paths)
    return f'<漫畫><漫畫內容區>{rows}</漫畫內容區></漫畫>'


class WeicomicTests(unittest.TestCase):
    def setUp(self):
        self.source = dict(kind='weicomic', name='创意漫画', url=wc.BASE)
        self.pages = {
            'b.html': card('bookcase/demo.htm') + card('https://invalid.example/bookcase/test.htm'),
            'c.html': card('/comicview-shocomic/xyz/', '短篇', '作者：乙') + card('/comicview-shocomic/uncredited/', author='作者：'),
            'f.html': '',
            'cgirl.html': card(wc.BASE + 'comicview-shocomic/xyz/') + card('https://other.example/comicview-shocomic/z/'),
            'bookcase/demo.htm': '''<a href="/comicview-strcomic/demo02/">2</a>
                <a href="../comicview-strcomic/demo01/">1</a><a href="/comicview-strcomic/demo02/">占位</a>
                <a href="/comicview-strcomic/other03/">其他作品</a><a href="https://other.example/comicview-strcomic/demo03/">外部</a>''',
            'strcomic/demo01.xml': manifest('comic/demo/01/001.jpg', 'comic/demo/01/002.JPG'),
            'shocomic/xyz.xml': manifest('comic/xyz/00.png'),
        }
        self.request = self.enterContext(patch.object(wc.net, 'request', side_effect=self.fetch))

    def fetch(self, src, url):
        self.assertTrue(url.startswith(wc.BASE))
        return self.pages[url[len(wc.BASE):]].encode('utf-8')

    def test_catalog_author_and_lazy_chapters(self):
        books = wc.search(self.source)
        self.assertEqual([(b['title'], b['author']) for b in books], [('样书', '甲'), ('短篇', '乙')])
        self.assertEqual(wc.search(self.source, '乙'), books[1:])
        item = {'url': books[0]['url'], 'title': '旧标题', 'mode': 'series'}
        chapters = wc.episodes(self.source, item)
        self.assertEqual(item['author'], '甲')
        self.assertEqual([c['title'] for c in chapters], ['第 1 话', '第 2 话'])
        self.assertFalse(any(call.args[1].endswith('.xml') for call in self.request.call_args_list))
        self.assertEqual(wc.images(self.source, chapters[0]), [
            wc.BASE + 'strcomic/comic/demo/01/001.jpg', wc.BASE + 'strcomic/comic/demo/01/002.JPG'])
        short = {'url': books[1]['url'], 'title': '短篇', 'mode': 'series'}
        episode, = wc.episodes(self.source, short)
        self.assertEqual(short['author'], '乙')
        self.assertEqual(episode['images'], [wc.BASE + 'shocomic/comic/xyz/00.png'])
        self.assertEqual(episode['count'], 1)

    def test_reject_unlisted_or_external_entries(self):
        for url in ('https://other.example/comicview-strcomic/demo01/', wc.BASE + 'comicview-strcomic/../x/',
                    wc.BASE + 'comicview-shocomic/xyz/?token=not-accepted'):
            with self.assertRaises(ValueError):
                wc.images(self.source, {'url': url})
        self.request.assert_not_called()
        with self.assertRaises(ValueError):
            wc.episodes(self.source, {'url': wc.BASE + 'bookcase/removed.htm'})

    def test_bad_xml_and_page_escape(self):
        for content in ('<漫畫>', '<!DOCTYPE x><漫畫/>', manifest(), manifest('comic/a/../../x.jpg'),
                        manifest('https://other.example/comic/x.jpg'), manifest('comic/a/b.jpg?auth=x'),
                        manifest('comic/a/%2e%2e/x.jpg'), manifest('admin/x.jpg')):
            self.pages['shocomic/xyz.xml'] = content
            with self.subTest(content=content), self.assertRaises(ValueError):
                wc.images(self.source, {'url': wc.BASE + 'comicview-shocomic/xyz/'})
