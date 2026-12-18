"""只使用合成页面验证内置故事目录，不联网、不读取个人书库。"""
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from inkdesk import story_catalogs as stories


def html(content):
    return f'<div id="page-content">{content}</div>'.encode()


class StoryCatalogTests(unittest.TestCase):
    def setUp(self):
        self.sources = {s['id']: s for s in stories.SOURCES}
        self.pages = {
            '/wanderers:the-library-cn': html('<div class="list-pages-box"><ul>'
                                              '<li><a href="/wanderers:dream">奇境</a></li></ul></div>'),
            '/tales-cn': html('<table><tr><td><a href="/moon">月亮</a></td><td>日期</td>'
                              '<td><span class="printuser">小王</span></td></tr></table>'),
            '/tales': html('<table><tr><td><a href="/river">河畔</a></td></tr></table>'),
            '/content-list': html('<ul class="content-panel"><li><a href="/zoo">动物园</a></li>'
                                  '<li><a href="/zoo#another">重复</a><a href="/station">车站</a></li>'
                                  '<li><a href="//other.example/story">外站</a><a href="/a?key=x">参数</a>'
                                  '<a href="/p/2">翻页</a><a href="/missing" class="newpage">缺页</a>'
                                  '<a href="/system:settings">设置</a><a href="/content-list">自己</a></li></ul>'),
            '/zoo': html('<script>bad()</script><div class="rate-container">评分</div>'
                         '<div style="display: none;"><p>版式代码</p></div><div id="toc">目录</div>'
                         '<p>第一段</p><div style="display:none" class="collapsible-block-unfolded">'
                         '<table><tr><td>折叠故事</td></tr></table></div><p>第二段</p>'),
        }
        self.fetch = self.enterContext(patch('inkdesk.comic_net_sources.request', side_effect=self.load))

    def load(self, src, url):
        self.assertTrue(url.startswith(src['url']))
        return self.pages[urlsplit(url).path]

    def test_local_catalogs_and_online_only(self):
        for src in stories.SOURCES:
            self.assertFalse(src['allow_download'])
            self.assertNotIn('enabled', src)
            self.assertTrue(stories.search(src, '  '))
            self.assertEqual(stories.search(src, '动物园', 2), [])
        self.fetch.assert_not_called()

    def test_catalog_order_and_clean_text(self):
        src = self.sources['rule-cn']
        info, url, root = stories.book_info(src, stories.search(src)[0])
        self.assertEqual(info['url'], url)
        rows = stories.chapters(src, url, root)
        self.assertEqual([row['title'] for row in rows], ['动物园', '车站'])
        self.assertEqual(stories.content(src, rows[0]['url']), '第一段\n折叠故事\n第二段')
        self.assertEqual(self.fetch.call_count, 2)

    def test_search_and_single_story_refresh(self):
        src = self.sources['backrooms-cn']
        item, = stories.search(src, '小王')
        self.assertEqual(item['title'], '月亮')
        self.assertEqual(item['author'], '小王')
        self.assertEqual([args.args[1] for args in self.fetch.call_args_list],
                         [src['url'] + 'tales-cn', src['url'] + 'tales'])
        info, url, root = stories.book_info(src, dict(url=item['url'], title='旧标题'))
        self.assertEqual(info, item)
        self.assertEqual(stories.chapters(src, url, root), [dict(title='正文', url=item['url'])])
        self.assertEqual(len(stories.search(src, '后室')), 2)
        self.assertEqual(len(stories.search(src, '都市传说')), 2)

    def test_other_indexes_and_partial_failure(self):
        scp = self.sources['scp-cn']
        item, = stories.search(scp, '奇境')
        self.assertEqual(item['author'], scp['name'])
        self.assertIn('CC BY-SA', item['description'])
        self.assertEqual(item['url'], scp['url'] + 'wanderers:dream')
        src = self.sources['liminal-cn']
        self.pages['/tales-cn'] = b'<title>unavailable</title>'
        self.pages['/tales'] = html('<div class="list-pages-box"><p><a href="/forest">森林</a></p></div>')
        item, = stories.search(src, '森林')
        self.assertEqual(stories.book_info(src, item)[0], item)
        with self.assertRaises(ValueError):
            stories.search(src, '没有匹配')

    def test_only_catalog_articles(self):
        src = self.sources['rule-cn']
        for url in ('https://other.example/zoo', '/system:settings', '/zoo?token=fake', '/p/2'):
            with self.assertRaises(ValueError):
                stories.book_info(src, dict(url=url))
            with self.assertRaises(ValueError):
                stories.content(src, url)
        self.fetch.assert_not_called()
        with self.assertRaisesRegex(ValueError, '公开目录'):
            stories.book_info(src, dict(url=src['url'] + 'unlisted'))
        self.pages['/zoo'] = html('<div class="page-rate-widget-box">评分</div>')
        with self.assertRaisesRegex(ValueError, '正文'):
            stories.content(src, src['url'] + 'zoo')
