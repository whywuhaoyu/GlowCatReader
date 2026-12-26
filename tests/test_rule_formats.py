"""静态规则兼容边界。HTML、JSON 和像素均为本地构造，不连接真实站点。"""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))

from inkdesk import comic_net_sources as net, comic_open, novel_sources, source_rules as rules
import test_online as fixtures


class RuleFormats(unittest.TestCase):
    def setUp(self):
        self.site = dict(fixtures.PAGE)
        self.fetch = self.enterContext(patch('inkdesk.comic_net_sources.request', side_effect=self.read))

    def read(self, src, url, *args, **kwargs):
        self.assertIn(urlsplit(url).hostname, ('books.example.org', 'pages.example.org'))
        value = self.site[urlsplit(url).path]
        return value if isinstance(value, bytes) else value.encode()

    def test_css_alternatives_concat_and_index(self):
        self.site['/search'] = (
            '<section id="works"><div class="result"><span>作者甲</span><a href="/work">海岸</a></div>'
            '<div class="result"><span>作者乙</span><a href="/next">岛屿</a></div></section>')
        spec = dict(bookList='id.works@children', name='h2@text||a@text',
                    bookUrl='tag.a.0@href', author='span@text')
        src = rules.normalize(dict(fixtures.RULE, ruleSearch=json.dumps(spec)))
        items = rules.search(src, '海岸 & 山', 4)
        self.assertEqual(['海岸', '岛屿'], [r['title'] for r in items])
        self.assertEqual('作者乙', items[-1]['author'])
        whole = dict(spec, bookList='class.result@html')
        self.assertEqual(items, rules.search(rules.normalize(dict(fixtures.RULE, ruleSearch=whole)), '海岸 & 山', 4))
        self.assertEqual('https://books.example.org/next', items[-1]['url'])
        self.assertEqual({'k':['海岸 & 山'], 'p':['4']}, parse_qs(urlsplit(self.fetch.call_args.args[1]).query))
        page = rules.document(self.site['/search'].encode())
        self.assertEqual(['海岸', '岛屿'], rules.select(page, 'class.result.0@a@text&&class.result.-1@a@text'))

    def test_legado_bracket_index_and_children(self):
        node = rules.document(b'<article><div class="line">a<b>x</b> b</div><div class="line">c</div></article>')
        for expr in ('class.line[-1]@text', 'children[1]@text', 'tag.div[-1]@text', 'children.1@text'):
            with self.subTest(expr=expr):
                rules.check_selector(expr)
                self.assertEqual('c', rules.field(node, expr))
        self.assertEqual('a b', rules.field(node, 'class.line.0@ownText'))
        self.assertEqual('a\nb', rules.field(node, 'class.line.0@textNodes'))

    def test_column_order_combines_static_css_lists(self):
        self.site['/toc'] = (
            '<div class="odd"><a href="/a">一</a><a href="/c">三</a></div>'
            '<div class="even"><a href="/b">二</a></div>')
        toc = dict(chapterList='class.odd@a%%class.even@a', chapterName='text', chapterUrl='href')
        src = rules.normalize(dict(fixtures.RULE, ruleToc=toc))
        rows = rules.chapters(src, 'https://books.example.org/toc')
        self.assertEqual(['一', '二', '三'], [row['title'] for row in rows])
        for expr in ('class.odd%%$.chapters', 'class.odd%%class.even&&a', 'class.odd%%'):
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                rules.normalize(dict(fixtures.RULE, ruleToc=dict(toc, chapterList=expr)))

    def test_xpath_detail_status_and_relative_links(self):
        self.site['/work'] = (
            '<article><h1>行旅</h1><b>已完结</b><time>2026</time><img src="/cover.jpg">'
            '<a class="contents" href="toc">章节</a></article>')
        spec = dict(init='@XPath://article', name='./h1/text()', bookStatus='./b/text()',
                    coverUrl='./img/@src', updateTime='./time/text()',
                    tocUrl='./a[contains(@class,"contents")]/@href')
        src = rules.normalize(dict(fixtures.RULE, ruleBookInfo=spec))
        item, toc, root = rules.book_info(src, rules.search(src, '行旅')[0])
        self.assertEqual(('行旅', True, '2026'), (item['title'], item['finished'], item['updated']))
        self.assertEqual('https://books.example.org/cover.jpg', item['cover_url'])
        self.assertEqual('https://books.example.org/toc', toc)
        self.assertIsNone(root)
        chapters = rules.chapters(src, toc)
        self.assertEqual(['第一章', '第二章'], [c['title'] for c in chapters])
        self.assertEqual('😀测试\n分段\n下一页内容', rules.body(src, chapters[0]['url']))

    def test_jsonpath_negative_index_and_pagination(self):
        self.site['/search'] = json.dumps({'works':[{'name':['旧名', '现名'], 'book-url':'/work'}]})
        spec = dict(bookList='@JSONPath:$.works[*]', name='$.name[-1]', bookUrl="$['book-url']")
        self.site['/a'] = json.dumps(dict(paragraphs=['开始', '<p>中间</p><script>ignored()</script>'], next='/more'))
        self.site['/more'] = json.dumps(dict(paragraphs=['结束']))
        src = rules.normalize(dict(fixtures.RULE, ruleSearch=spec,
                                   ruleContent=dict(content='$.paragraphs[*]', nextContentUrl='@json:$.next')))
        self.assertEqual('现名', rules.search(src)[0]['title'])
        self.assertEqual('开始\n中间\n结束', rules.body(src, 'https://books.example.org/a'))

    def test_static_discovery_and_more_than_one_hundred_rows(self):
        spec = dict(bookList='@css:.work', name='a@text', bookUrl='a@href')
        src = rules.normalize(dict(fixtures.RULE, exploreUrl='文学::/fiction?page={{page}}\n随笔::/notes',
                                   ruleExplore=spec))
        self.site['/fiction'] = ''.join(
            f'<div class="work"><a href="/{i}">第 {i} 本</a></div>' for i in range(137))
        rows = rules.search(dict(src, _category='文学'), page=3)
        self.assertEqual(137, len(rows))
        self.assertEqual('第 136 本', rows[-1]['title'])
        self.assertEqual('https://books.example.org/fiction?page=3', self.fetch.call_args.args[1])

    def test_comic_image_domains_lazy_pages_and_placeholder(self):
        spec = dict(fixtures.RULE, bookSourceType=2, imageDomains=['pages.example.org'],
                    ruleContent=dict(content='@css:section img', nextContentUrl='.next@href'))
        self.site['/a'] = (
            '<section><img data-src="https://pages.example.org/p.png" src="/blank.png"></section>'
            '<a class="next" href="/more">下一页</a>')
        self.site['/more'] = '<section><img data-original="/q.png"></section>'
        self.site['/p.png'] = self.site['/logo.png'] = fixtures.OnlineTests.png('green')
        src = rules.normalize(spec, comic=True)
        self.assertEqual(['https://pages.example.org/p.png', 'https://books.example.org/q.png'],
                         rules.body(src, 'https://books.example.org/a', comic=True))
        result = comic_open.test(src, '画集')
        self.assertEqual(('readable', '图片解码'), (result['level'], result['stage']), result)
        self.site['/a'] = '<section><img src="/logo.png"></section>'
        result = comic_open.test(src, '画集')
        self.assertEqual(('connected', '图片解码'), (result['level'], result['stage']), result)
        self.site['/a'] = '<section><img src="https://other.example.org/p.png"></section>'
        with self.assertRaisesRegex(ValueError, '图片域名'):
            rules.body(src, 'https://books.example.org/a', comic=True)

    def test_blocked_page_is_not_readable(self):
        src = rules.normalize(fixtures.RULE)
        for notice in ('请先登录', '请完成验证码', '本章为付费章节'):
            with self.subTest(notice=notice):
                self.site['/a'] = f'<article>{notice}</article>'
                result = novel_sources.test(src, '行旅')
                self.assertEqual(('connected', '正文'), (result['level'], result['stage']))
                self.assertTrue(result['error'])

    def test_disallowed_syntax_is_rejected_before_network(self):
        for expr in ('@js:noop()', 'article##replace', '$.list[?(@.id)]', '@XPath:document("test")'):
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                rules.normalize(dict(fixtures.RULE, ruleContent=dict(content=expr)))
        for arg in (dict(bookSourceUrl='http://books.example.org/'), dict(searchUrl='https://other.example.org/'),
                    dict(webView=True), dict(ruleBookInfo='{"loginUrl":"/account"}')):
            with self.subTest(field=next(iter(arg))), self.assertRaises(ValueError):
                rules.normalize(dict(fixtures.RULE, **arg))
        self.fetch.assert_not_called()

    def test_opds_static_feed_and_file_require_acquisition(self):
        self.site['/feed'] = (
            '<feed xmlns="http://www.w3.org/2005/Atom">'
            '<entry><title>海滩</title><link rel="http://opds-spec.org/acquisition" href="beach.cbz"/></entry>'
            '<entry><title>目录</title><link rel="subsection" type="application/atom+xml" href="next"/></entry>'
            '<entry><title>外部说明</title><link href="help.html"/></entry>'
            '<link rel="next" href="?page=2"/></feed>')
        src = rules.normalize(dict(name='画册', kind='opds', url='https://books.example.org/feed'), comic=True)
        rows = net.discover(src)
        self.assertEqual(['file', 'folder', 'folder'], [r['mode'] for r in rows])
        self.assertEqual('https://books.example.org/beach.cbz', rows[0]['url'])
        self.assertEqual('https://books.example.org/feed?page=2', rows[2]['url'])
        self.assertFalse(src['enabled'])

    def test_webdav_manual_personal_source_and_public_directory(self):
        config = dict(name='画册', kind='webdav', url='https://books.example.org/album/')
        with self.assertRaisesRegex(ValueError, '手动添加'):
            rules.normalize(dict(config, lan=True), comic=True)
        self.fetch.assert_not_called()
        src = rules.normalize(config, comic=True)
        self.site['/album/'] = '<multistatus xmlns="DAV:">' + ''.join(
            f'<response><href>/album/{p}</href></response>' for p in ('', '10.png', '2.png', '01.png', 'readme.txt')
        ) + '</multistatus>'
        items = net.discover(src)
        self.assertEqual('PROPFIND', self.fetch.call_args.kwargs['method'])
        self.assertEqual(['webimages'], [i['mode'] for i in items])
        images = net.image_urls(src, net.episodes(src, items[0])[0])
        self.assertEqual(['01.png', '2.png', '10.png'], [url.rsplit('/', 1)[1] for url in images])

    def test_native_site_json_path_and_image_decoding(self):
        spec = dict(format='json', search='/search?query={query}', results='data.works',
                    resultsTitle='name', resultsUrl='url', title='data.name', author='data.writer',
                    chapters='data.chapters', chaptersTitle='number', chaptersUrl='link',
                    images='pages', imagesUrl='url')
        src = rules.normalize(dict(kind='site', name='光猫样本', url='https://books.example.org/', rules=spec),
                              comic=True)
        self.site['/search'] = json.dumps(dict(data=dict(works=[dict(name='风帆', url='/work')])))
        self.site['/work'] = json.dumps(dict(data=dict(name='风帆', writer='甲', chapters=[dict(number='一', link='/a')])))
        self.site['/a'] = json.dumps(dict(pages=[dict(url='/p.png')]))
        self.site['/p.png'] = fixtures.OnlineTests.png('blue')
        result = comic_open.test(src, '风帆')
        self.assertEqual(('readable', '图片解码'), (result['level'], result['stage']), result)
        self.assertIn('1 话 · 首话 1 页', result['sample'])

    def test_documented_examples_keep_their_type_and_are_not_automatically_enabled(self):
        examples = Path(__file__).resolve().parents[1] / 'docs' / 'examples'
        for file, comic in [('wikisource-novel.json', False), ('xkcd-comic.json', True)]:
            with self.subTest(file=file):
                data = json.loads((examples / file).read_text(encoding='utf-8'))
                src = rules.normalize(data, comic=comic)
                self.assertEqual(data['bookSourceName'], src['name'])
                self.assertFalse(src['enabled'])
                self.assertEqual(src, rules.normalize(src['rules'], comic=comic))
        self.fetch.assert_not_called()

    def test_unrecognized_flat_image_fields_are_not_reported_as_a_novel(self):
        # 仅检测字段布局。这里没有采用任何站点的图源包。
        flat = dict(ruleSearchUrl='/search', ruleSearchList='div.item', ruleContentUrlContent='img@src')
        with self.assertRaisesRegex(ValueError, '平铺字段'):
            rules.normalize(flat, comic=True)
        self.fetch.assert_not_called()
