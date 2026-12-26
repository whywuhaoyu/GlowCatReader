"""中文图源使用模拟页面验证目录边界、发布者授权及完整顺序。"""
import json
import unittest
from unittest.mock import patch
from urllib.parse import quote

from inkdesk import comic_chinese as zh
from inkdesk import comic_net_sources as net
from inkdesk import comic_open


class ChineseStripTests(unittest.TestCase):
    def setUp(self):
        self.sources = net.BUILTIN_MAP
        self.food = self.sources['foodu14']
        self.archive = self.sources['cctw-strips']
        self.pages = {}
        self.request = self.enterContext(patch.object(net, 'request', side_effect=self.fetch))

    def fetch(self, source, url):
        return self.pages[url].encode('utf-8')

    @staticmethod
    def food_page(paths):
        photos = ''.join(
            f'<li><i title="bimg">{path}</i><i title="simg"><span>{page}/{len(paths)}</span></i></li>'
            for page, path in enumerate(paths, 1))
        return ('<title>科普漫画：食物问答</title><div class="xz"><a>免费下载</a></div>'
                '<div class="mhbq"><div class="bq">食品有意思原创作品，要求不做任何修改（包括水印）'
                '并欢迎大家下载、分享（商业行为除外）。</div></div>'
                f'<ul id="photoinfo">{photos}</ul>')

    def test_public_catalog_search_and_scoped_names(self):
        self.assertTrue(self.food['allow_download'] and self.archive['allow_download'])
        self.assertEqual(self.food['discovery'], 'catalog')
        self.assertEqual(self.archive['discovery'], 'fixed')
        self.assertEqual(self.food['rating'], 'unknown')
        self.assertEqual(len(net.discover(self.food)), len(zh.ALBUMS))
        self.assertEqual(len(zh.ARTICLES), sum(len(rows) for _, _, _, rows in zh.ALBUMS.values()))
        self.assertEqual(net.discover(self.food, '《看清食品谣言》')[0]['count'], 10)
        self.assertEqual(net.discover(self.food, '味精')[0]['title'], '看清食品谣言')
        item = net.discover(self.food, '扇贝')[0]
        self.assertEqual(item['title'], '有趣的食品知识')
        self.assertIn('螃蟹', item['description'])
        self.assertFalse(net.discover(self.food, '吊白块'))
        for query in ('权利的范围', '權利的範圍', '取樣授權條款'):
            self.assertEqual(net.discover(self.archive, query)[0]['count'], 3)
        self.assertFalse(net.discover(self.archive, '食品有意思'))
        self.assertFalse(net.discover(self.food, '无关题名'))
        self.request.assert_not_called()

    def test_unpublished_or_cross_site_items_fail_before_request(self):
        for src, target in ((self.food, zh.CC_INDEX), (self.archive, self.food['url']),
                            (self.food, zh.FOOD + 'special/show-99.html')):
            with self.subTest(url=target), self.assertRaises(ValueError):
                net.episodes(src, dict(url=target))
        for target in (zh.FOOD + 'photo/show-617.html', zh.FOOD + 'photo/show-251.html',
                       zh.FOOD + 'photo/show-242.html',
                       zh.FOOD + 'photo/show-231.html?preview=1', 'https://example.org/photo/show-231.html'):
            with self.subTest(url=target), self.assertRaises(ValueError):
                net.image_urls(self.food, dict(url=target, images=['https://example.org/1.jpg']))
        with self.assertRaises(ValueError):
            net.image_urls(self.archive, dict(url=zh.ARCHIVE + 'downloads/480.html'))
        self.request.assert_not_called()

    def test_album_excludes_merchandise_and_keeps_edition_order(self):
        book = net.discover(self.food, '垃圾分类')[0]
        title = book['title']
        book['title'], book['author'] = '错误标题', '错误作者'
        url = zh.FOOD + 'photo/show-'
        self.pages[book['url']] = (
            f'<a href="{url}333.html">第二篇</a>'
            f'<a href="{url}332.html"><img src="cover.jpg"></a>'
            f'<a href="{url}332.html">第一篇</a>'
            f'<a href="{url}332.html"><div>其他关联文字</div></a>'
            f'<a href="{url}231.html">另一部作品</a>'
            f'<a href="{url}247.html">海报</a>'
            f'<a href="{url}226.html">商品样张</a>')
        episodes = net.episodes(self.food, book)
        self.assertEqual([row['title'] for row in episodes], ['第一篇', '第二篇'])
        self.assertEqual([row['count'] for row in episodes], [1, 1])
        self.assertEqual((book['title'], book['author']), (title, '食品有意思'))
        self.pages[book['url']] = f'<a href="{url}332.html">第一篇</a>'
        with self.assertRaisesRegex(ValueError, '目录已变化'):
            net.episodes(self.food, book)

    def test_food_uses_unchanged_https_pages_and_rechecks_grant(self):
        url = zh.FOOD + 'photo/show-231.html'
        images = [f'http://file8.foodmate.net/file/upload/202409/28/1234{i}.jpg' for i in range(3)]
        raw = self.food_page(images)
        self.pages[url] = raw
        episode = dict(url=url, images=['https://example.org/pretend.png'])
        self.assertEqual(net.image_urls(self.food, episode), [i.replace('http:', 'https:') for i in images])
        for a, b in [('免费下载', '查看原图'), ('（商业行为除外）', '不适用'), ('科普漫画', '商品画册'),
                     ('不做任何修改（包括水印）', '须额外授权'), ('食品有意思原创作品', '其他作品'),
                     ('2/3', '3/3'), ('file8.foodmate.net', 'example.org'),
                     ('12341.jpg', '12340.jpg'), ('12341.jpg', '12341.jpg?preview=1')]:
            with self.subTest(change=a), self.assertRaises(ValueError):
                self.pages[url] = raw.replace(a, b)
                net.image_urls(self.food, episode)
        self.pages[url] = self.food_page(images[:2])
        with self.assertRaisesRegex(ValueError, '总页数'):
            net.image_urls(self.food, episode)

    def test_archive_requires_credited_edition_and_matching_art(self):
        proof = '<div class="foot-license"><a href="http://creativecommons.org/licenses/by-sa/3.0/tw/">CC</a></div>'
        book = net.discover(self.archive)[0]
        self.pages[book['url']] = proof + ''.join(
            f'<a href="{path}">{title}</a>' for path, (title, _) in zh.CC_STRIPS.items())
        episodes = net.episodes(self.archive, book)
        self.assertEqual(len(episodes), 3)
        path = 'sites/creativecommons.tw/files/spectrum_0.jpg'
        url = episodes[1]['url']
        body = (f'<h1 id="page-title">權利的範圍</h1>'
                f'<article><img src="http://creativecommons.tw/{path}"></article>')
        self.pages[url] = proof + body
        self.assertEqual(net.image_urls(self.archive, episodes[1]), [zh.ARCHIVE + path])
        for changed in (body, proof + body.replace('spectrum_0', 'sampling_0'),
                        proof + body.replace('權利的範圍', '其他作品')):
            self.pages[url] = changed
            with self.assertRaises(ValueError):
                net.image_urls(self.archive, episodes[1])
        self.pages[book['url']] = proof + '<a href="downloads/481.html">如何應用 Creative Commons</a>'
        with self.assertRaisesRegex(ValueError, '完整'):
            net.episodes(self.archive, book)


class ChineseCommonsTests(unittest.TestCase):
    def setUp(self):
        self.source = net.BUILTIN_MAP['commons']

    def test_legacy_identity_and_catalog_search_by_title_and_author(self):
        rows = net.discover(self.source)
        self.assertEqual([row['title'] for row in rows[:5]],
                         ['民国漫画期刊集粹', '中国漫画', '时代漫画', '抗战漫画', '漫画选集'])
        self.assertEqual(rows[0]['url'], self.source['url'])
        self.assertEqual(rows[2]['url'], self.source['url'] + 'wiki/Category:Modern_Sketch')
        self.assertEqual(len({row['url'] for row in rows}), len(rows))
        by_author = {row['title'] for row in net.discover(self.source, '丰子恺')}
        self.assertTrue({'儿童漫画', '儿童生活漫画', '漫画阿Q正传', '学生漫画'} <= by_author)
        work = net.discover(self.source, '漫畫阿Q正傳')[0]
        self.assertEqual(work['title'], '漫画阿Q正传')
        self.assertEqual(work['author'], '鲁迅原著 · 丰子恺绘')
        self.assertEqual(work['url'], self.source['url'] + 'wiki/Category:' + quote('漫畫阿Q正傳'))
        self.assertEqual(net.discover(self.source, '谢趣生')[0]['title'], '新新漫画集')

    @staticmethod
    def file_row(filename, i, license_name='Public domain'):
        base = 'https://upload.wikimedia.org/wikipedia/commons/'
        info = dict(url=base + f'a/ab/{i}.pdf', pagecount=4,
                    thumburl=base + f'thumb/a/ab/{i}.pdf/page1-960px-{i}.pdf.jpg',
                    extmetadata={'LicenseShortName': {'value': license_name}})
        return dict(title='File:' + filename, imageinfo=[info])

    def test_original_issue_numbers_and_missing_or_non_public_scans(self):
        item = net.discover(self.source, '抗敌漫画')[0]
        names = list(comic_open.COMMONS_TITLES['抗敵漫畫'][2])
        rows = {str(i): self.file_row(name, i) for i, name in reversed(list(enumerate(names)))}
        rows['999'] = self.file_row('无关重印本.pdf', 999)
        with patch.object(net, 'request') as request:
            request.return_value = json.dumps(dict(query=dict(pages=rows))).encode()
            result = net.episodes(self.source, item)
            self.assertEqual([row['title'] for row in result],
                             [f'第 {tag} 期' for tag in ('1', '2', '29', '30、31', '32', '33', '34', '35', '36')])
            self.assertEqual(len(net.image_urls(self.source, result[3])), 4)
            self.assertIn('page4-960px-', net.image_urls(self.source, result[3])[-1])
            rows = {'0': self.file_row(names[0], 0, 'All rights reserved')}
            request.return_value = json.dumps(dict(query=dict(pages=rows))).encode()
            with self.assertRaisesRegex(ValueError, '公有领域'):
                net.episodes(self.source, item)
