"""使用隔离书库和本地目录样本，验证发现页收到的是单本作品的实际题材。"""
import unittest
from unittest.mock import patch

import test_online as fixtures
from inkdesk import novel_index


class CatalogGenreTests(unittest.TestCase):
    setUp = fixtures.OnlineTests.setUp
    fetch = fixtures.OnlineTests.fetch
    get = fixtures.OnlineTests.get
    post = fixtures.OnlineTests.post
    save = fixtures.OnlineTests.save

    def comics(self, source, query):
        result = self.post('/comics/sources/search', source=source, query=query)
        self.assertFalse(result['error'])
        return result['items']

    def test_adventure_in_traditional_catalog_keeps_rating_and_excludes_warnings(self):
        def card(slug, title, badge, footer='適合一般老少觀賞'):
            return (f'<article class="comic-card"><a class="card-cover" href="/bookcase/{slug}.htm"></a>'
                    f'<span class="genre-badge">{badge}</span><div class="card-title">{title}</div>'
                    f'<span class="author">甲</span><div class="card-footer">{footer}</div></article>')

        self.site.update({
            '/b.html': card('a', '遠行', '動作．冒險') + card('b', '校刊', '少年．搞笑')
                       + card('c', '受限作品', '動作．冒險', '需確認年齡'),
            '/c.html': '<html></html>', '/cgirl.html': '<html></html>', '/f.html': '<html></html>',
        })
        route = '/comics/sources/rules/change'
        self.save(route, ids=['weicomic'], enabled=True)
        books = self.comics('weicomic', '冒险')
        self.assertEqual([b['title'] for b in books], ['遠行'])
        self.assertEqual(books[0]['genres'], ['动作', '冒险', '连载'])
        self.assertEqual(books[0]['rating'], 'general')
        self.assertEqual(self.comics('weicomic', '冒險'), books)
        self.assertEqual(self.comics('weicomic', '热血'), books)
        self.assertEqual([b['title'] for b in self.comics('weicomic', '国漫')], ['遠行', '校刊'])
        self.save(route, ids=['weicomic'], enabled=False)
        self.requests.reset_mock()
        response = self.client.post('/api/comics/sources/search', json=dict(source='weicomic', query='冒险'))
        self.assertEqual(response.status_code, 400)
        self.requests.assert_not_called()

    def test_comic_series_does_not_assign_battle_genres_to_every_spinoff(self):
        self.site['/book/app/'] = """
            <a href="javascript:enterBookApp('逆熵入侵篇','/book/app/1006')"></a>
            <a href="javascript:enterBookApp('女武神的餐桌','/book/app/1013')"></a>
            <a href="javascript:enterBookApp('同地址新作品','/book/app/1001')"></a>"""
        self.save('/comics/sources/rules/change', ids=['bh3'], enabled=True)
        self.assertEqual([b['title'] for b in self.comics('bh3', '热血')], ['逆熵入侵篇'])
        cooking, = self.comics('bh3', '美食')
        self.assertEqual(cooking['genres'], ['日常', '美食', '游戏改编'])
        self.assertFalse(self.comics('bh3', '冒险'))
        self.assertTrue(all(b['region'] == '国漫' for b in self.comics('bh3', '国漫')))
        response = self.client.post('/api/comics/sources/rules/change',
                                    json=dict(generation=self.generation, ids=['bh3'], allow_download=True))
        self.assertEqual(response.status_code, 400)

    def test_novel_item_tags_survive_search_without_fetching_each_book(self):
        self.enterContext(patch.dict(novel_index._indexes, {}, clear=True))
        self.site['/'] = """
            <main><section><h2>小说与其他</h2>
            <a href="/books/kan-bu-jian-de-yin-guo"><span>甲</span><p>看不见的因果</p></a>
            <a href="/books/chang-shu-zhi-men"><span>乙</span><p>换了书名</p></a>
            <a href="/books/other"><span>丙</span><p>常数之门</p></a>
            </section></main><footer><p>采用 <a href="https://creativecommons.org/licenses/by-nc/4.0/deed.zh-hans">
            CC BY-NC 4.0</a> 非商业分享</p></footer>"""
        self.save('/novel-sources/rules/change', ids=['readao', 'cn-originals'], enabled=True)
        catalog = next(row for row in self.get('/novel-sources') if row['id'] == 'readao')
        self.assertTrue({'都市', '悬疑', '科幻', '冒险'} <= set(catalog['genres']))
        route = '/novel-sources/search'
        for genre in ('都市', '悬疑', '科幻'):
            book, = self.post(route, source='readao', query=genre)
            self.assertEqual(book['title'], '看不见的因果')
            self.assertIn(genre, book['genres'])
        self.assertFalse(self.post(route, source='readao', query='悬疑', category='汉末无名录'))
        fantasy, = self.post(route, source='cn-originals', query='玄幻')
        self.assertEqual(fantasy['title'], '编神纪')
        self.assertIn('玄幻', fantasy['genres'])
        self.assertNotIn('悬疑', fantasy['genres'])
        self.requests.assert_called_once()
