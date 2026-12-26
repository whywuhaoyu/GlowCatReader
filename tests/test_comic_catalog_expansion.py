"""公开漫画适配的离线回归。所有外站回应均为最小构造样例。"""
from io import BytesIO
import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from PIL import Image

from inkdesk import comic_editions as editions
from inkdesk import comic_net_sources as net
from inkdesk import comic_open, comic_volumes, source_rules, weicomic


class PublicComicTests(unittest.TestCase):
    def setUp(self):
        self.pages = {}
        self.request = self.enterContext(patch.object(net, 'request', side_effect=self.fetch))

    def fetch(self, source, url, *args, **kwargs):
        data = self.pages[url]
        if kwargs.get('method') == 'HEAD' or isinstance(data, bytes):
            return data
        return data.encode() if isinstance(data, str) else json.dumps(data).encode()

    def test_all_sources_have_truthful_discovery_and_categories(self):
        self.assertIs(editions.SOURCE_METADATA, net.SOURCE_METADATA)
        self.assertEqual(set(net.BUILTIN_MAP), set(net.SOURCE_METADATA))
        for key, row in net.BUILTIN_MAP.items():
            with self.subTest(key=key):
                self.assertIn(row['discovery'], ('catalog', 'fixed', 'search'))
                self.assertIn(row['rating'], ('unknown', 'general', 'teen', 'adult'))
                self.assertTrue(row['language'] and row['genres'])
        self.assertTrue(net.SOURCE_METADATA['xkcd']['paged'])
        self.assertEqual(net.SOURCE_METADATA['xkcd-en']['discovery'], 'fixed')
        self.assertFalse(net.BUILTIN_MAP['ubunchu']['allow_download'])
        self.assertTrue(net.BUILTIN_MAP['scitechvista']['allow_download'])
        self.assertTrue(net.BUILTIN_MAP['bound-law']['allow_download'])

    def test_source_upgrade_and_restore_keep_progress_and_use_publisher_permissions(self):
        import sqlite3
        from uuid import uuid4
        from inkdesk import comic_network, comics

        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)')
        comics.create_comic_tables(db)
        key, chapter, copied = (str(uuid4()) for _ in range(3))
        source = net.BUILTIN_MAP['turnoff']
        for sid, raw in (('turnoff', dict(source, enabled=True, allow_download=False)),
                         ('weicomic', dict(net.BUILTIN_MAP['weicomic'], enabled=True, allow_download=True))):
            db.execute('UPDATE comic_sources SET data=? WHERE id=?', (json.dumps(raw), sid))
        copy = dict(source, id=copied, enabled=True, allow_download=True)
        db.execute('INSERT INTO comic_sources(id,data,priority) VALUES(?,?,1000)', (copied, json.dumps(copy)))
        progress = json.dumps(dict(chapter_id=chapter, page=0, offset=.35))
        db.execute("INSERT INTO comics(id,title,source,progress) VALUES(?,?,'network',?)", (key, '旧书架', progress))
        db.execute("INSERT INTO comic_subscriptions(comic_id,source_id,item,auto) VALUES(?,'turnoff','{}',1)", (key,))
        loc = dict(kind='network', chapter_id=chapter, source_id='turnoff', images=['https://turnoff.us/image/en/1.png'])
        db.execute("""INSERT INTO comic_chapters(id,comic_id,title,position,page_count,locator,downloaded)
                      VALUES(?,?,'原话',0,1,?,1)""", (chapter, key, json.dumps(loc)))

        def source_data(sid):
            return json.loads(db.execute('SELECT data FROM comic_sources WHERE id=?', (sid,)).fetchone()[0])

        comics.create_comic_tables(db)
        self.assertTrue(source_data('turnoff')['enabled'])
        self.assertTrue(source_data('turnoff')['allow_download'])
        self.assertFalse(source_data('weicomic')['allow_download'])
        comic_network.restore_network(db)
        for sid in ('turnoff', 'weicomic', copied):
            self.assertFalse(source_data(sid)['enabled'])
        self.assertTrue(source_data('turnoff')['allow_download'])
        self.assertFalse(source_data('weicomic')['allow_download'])
        self.assertFalse(source_data(copied)['allow_download'])
        self.assertEqual(db.execute('SELECT progress FROM comics WHERE id=?', (key,)).fetchone(), (progress,))
        self.assertEqual(db.execute('SELECT auto FROM comic_subscriptions WHERE comic_id=?', (key,)).fetchone(), (0,))
        saved, downloaded = db.execute('SELECT locator,downloaded FROM comic_chapters WHERE id=?', (chapter,)).fetchone()
        self.assertEqual(downloaded, 1)
        self.assertNotIn('images', json.loads(saved))
        self.request.assert_not_called()

    def test_imported_source_receives_real_page_number(self):
        rule = dict(kind='legado', url='https://public.example.org/', id='imported', _page=3)
        with patch.object(source_rules, 'search', return_value=[]) as search:
            net.discover(rule, '图书')
            search.assert_called_once_with(rule, '图书', 3)

    def test_pepper_versions_keep_original_chinese_identity_and_omit_unavailable_episodes(self):
        base = net.PEPPER
        src = net.BUILTIN_MAP['pepper']
        self.pages[base + '0_sources/episodes.json'] = [
            dict(name='ep01_Example', translated_languages=['cn', 'ja', 'zz'], total_pages=1),
            dict(name='ep02_Second', translated_languages=['cn'], total_pages=4),
        ]
        menu = '<a href="/ja/webcomics/peppercarrot.html">日本語</a>'
        self.pages[base + 'cn/webcomics/peppercarrot.html'] = menu + (
            '<a href="/cn/webcomic/ep01_Example.html">第一话</a><a href="/cn/webcomic/ep02_Second.html">第二话</a>')
        self.pages[base + 'ja/webcomics/peppercarrot.html'] = menu + (
            '<a href="/ja/webcomic/ep01_Example.html">ひとつ</a><a href="/ja/webcomic/ep02_Second.html">ふたつ</a>')
        cn, ja = net.discover(src)
        self.assertEqual((cn['url'], cn['title'], cn['count']), (base, src['name'], 2))
        self.assertEqual([r['title'] for r in net.episodes(src, cn)], ['第一话', '第二话'])
        self.assertEqual(net.discover(src, '日本語'), [ja])
        ep, = net.episodes(src, ja)
        self.assertEqual((ep['title'], ep['count']), ('ひとつ', 2))
        first, second = '/low-res/ja_Example_E01P00.jpg', '/low-res/ja_Example_E01P01.jpg'
        self.pages[ep['url']] = ''.join(f'<img src="{s}">' for s in [
            second, first, second, '/low-res/en_Example_E01P00.jpg', '/low-res/ja_Example_E02P02.jpg'])
        self.assertEqual(net.image_urls(src, ep), [base.rstrip('/') + first, base.rstrip('/') + second])
        self.pages[ep['url']] = f'<img src="{second}">'
        with self.assertRaisesRegex(ValueError, '连续'):
            net.image_urls(src, ep)
        with self.assertRaisesRegex(ValueError, '版本地址'):
            net.episodes(src, {'url': base + 'cn/webcomics/peppercarrot.html'})

    def test_pepper_collections_only_list_actual_translations_and_order_original_panels(self):
        src, base = net.BUILTIN_MAP['pepper'], net.PEPPER
        index = base + 'ja/webcomics/miniFantasyTheater.html'
        self.pages[base + '0_sources/episodes.json'] = [
            dict(name='ep01_Example', translated_languages=['cn'], total_pages=1)]
        self.pages[base + 'cn/webcomics/peppercarrot.html'] = (
            '<a href="/cn/webcomics/miniFantasyTheater.html">四格</a>'
            '<a href="/cn/webcomics/misc.html">其他</a>')
        self.assertFalse(net.discover(src, '迷你奇幻剧场 · 简体中文'))
        book, = net.discover(src, '迷你奇幻剧场 · 日文')
        self.assertEqual(book['url'], index)
        self.pages[index] = ''.join(
            f'<figure class="thumbnail {kind}"><figcaption><a href="/{lang}/miniFantasyTheater/{num}.html">'
            f'{num}</a></figcaption></figure>'
            for kind, lang, num in [('translated', 'ja', '003'), ('notranslation', 'ja', '004'),
                                    ('translated', 'en', '002'), ('translated', 'ja', '001')])
        first, last = net.episodes(src, book)
        self.assertEqual((first['title'], last['title'], first['mode']), ('001', '003', 'pepper-mini'))
        root = base + '0_sources/miniFantasyTheater/low-res/'
        paths = [f'{root}panels/ja_001{letter}_miniFantasyTheater.jpg' for letter in 'abcd']
        license_link = '<a href="https://creativecommons.org/licenses/by-sa/4.0/deed.ja">CC BY-SA</a>'
        self.pages[first['url']] = license_link + ''.join(
            f'<img src="{url}">' for url in [paths[2], paths[0], paths[1], paths[3],
                                             root + 'ja_001_miniFantasyTheater.jpg',
                                             paths[0].replace('/ja_', '/en_')])
        self.assertEqual(net.image_urls(src, first), paths)
        self.pages[first['url']] = self.pages[first['url']].replace(paths[0], 'https://invalid.example.org/1.png')
        with self.assertRaisesRegex(ValueError, '连续'):
            net.image_urls(src, first)
        with self.assertRaisesRegex(ValueError, '语言版本'):
            net.episodes(src, dict(url=base + 'cn/webcomics/miniFantasyTheater.html'))

    def test_pepper_shorts_keep_first_page_and_require_per_story_license(self):
        src, base = net.BUILTIN_MAP['pepper'], net.PEPPER
        item = dict(url=base + 'en/webcomics/misc.html')
        name = '2024-12-24_The-Magic-of-Christmas'
        self.pages[item['url']] = ''.join(
            f'<figure class="translated"><figcaption><a href="/en/webcomic-misc/{key}.html">Title</a>'
            '</figcaption></figure>' for key in [name, 'not-an-approved-short'])
        chapter, = net.episodes(src, item)
        self.assertEqual((chapter['mode'], chapter['count']), ('pepper-misc', 4))
        images = [f'{base}0_sources/misc/{name}/low-res/en_P0{n}_Christmas.jpg' for n in range(1, 5)]
        markup = ''.join(f'<img src="{url}">' for url in reversed(images))
        self.pages[chapter['url']] = markup
        with self.assertRaisesRegex(ValueError, '开放许可'):
            net.image_urls(src, chapter)
        self.pages[chapter['url']] = markup + '<a href="https://creativecommons.org/licenses/by/4.0/deed.en">CC</a>'
        self.assertEqual(net.image_urls(src, chapter), images)
        with self.assertRaisesRegex(ValueError, '未收录'):
            net.image_urls(src, dict(chapter, mode='pepper-mini'))

    def test_pepper_cover_offset_applies_only_to_main_series_and_preserves_all_first_pages(self):
        import sqlite3
        from inkdesk import comic_network, comics

        db = sqlite3.connect(':memory:')
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        db.execute('CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)')
        comics.create_comic_tables(db)
        for mode, offset in (('pepper', 1), ('pepper-mini', 0), ('pepper-misc', 0)):
            with self.subTest(mode=mode):
                db.execute("INSERT INTO comics(id,title,source) VALUES(?,?,'network')", (mode, mode))
                db.execute("INSERT INTO comic_subscriptions(comic_id,source_id,item) VALUES(?,'pepper','{}')", (mode,))
                pages = [net.PEPPER + name for name in ('000.jpg', '001.jpg')]
                chapter = net.entry('第一话', net.PEPPER + mode, mode, count=2, images=pages)
                comic_network._merge_chapters(db, mode, net.BUILTIN_MAP['pepper'], [chapter], False)
                row = db.execute("""SELECT c.cover_page, h.page_count, h.locator FROM comics c
                                    JOIN comic_chapters h ON h.comic_id=c.id WHERE c.id=?""", (mode,)).fetchone()
                self.assertEqual((row['cover_page'], row['page_count']), (offset, 2))
                self.assertEqual(json.loads(row['locator'])['images'], pages)

    def test_islieb_paginated_author_search_filters_non_comics_and_ignores_untrusted_metadata(self):
        from inkdesk import comic_islieb as author

        src = net.BUILTIN_MAP['islieb']
        title = 'Hallo &amp; Welt'
        url = 'https://islieb.de/hallo-welt/'
        first = 'https://islieb.de/blog/wp-content/uploads/2026/10/a.png'
        second = 'https://islieb.de/comics/06/b.jpg'
        body = (f'<img src="{first}"><div class="comic-post"><img src="{second}"><img src="{first}">'
                f'<img src="{first}"></div>')
        row = dict(date='2026-10-16T09:00:00', categories=[11, 1], title=dict(rendered=title),
                   link=url, content=dict(protected=False, rendered=body))
        queries = []

        def respond(source, link):
            if link == author.ARCHIVE:
                return b'<a href="https://creativecommons.org/licenses/by-nc-nd/4.0/deed.de">CC</a>'
            self.assertTrue(link.startswith(author.POSTS))
            query = parse_qs(urlsplit(link).query)
            self.assertEqual(query['categories'], ['1'])
            queries.append(query)
            if 'slug' in query:
                return json.dumps([row]).encode()
            return json.dumps([
                row, row, dict(row, categories=[11]), dict(row, link='https://islieb.de/other/extra/'),
                dict(row, link='https://islieb.de/locked/', content=dict(protected=True, rendered=body)),
                dict(row, link='https://islieb.de/promo/', content=dict(protected=False, rendered='<p>Promo</p>')),
                dict(row, link='https://islieb.de/mixed/', content=dict(
                    protected=False, rendered=body.replace(second, 'http://islieb.de/comics/06/b.jpg'))),
            ]).encode()

        self.request.side_effect = respond
        book, = net.discover(dict(src, _page=3), 'Hallo & Welt')
        self.assertEqual(queries[0]['offset'], ['40'])
        self.assertEqual(queries[0]['search'], ['Hallo & Welt'])
        self.assertEqual((book['title'], book['url'], book['cover_url']), ('Hallo & Welt · 单篇', url, second))
        book.update(author='不可信', title='更改书名')
        chapter, = net.episodes(src, book)
        self.assertEqual((book['author'], book['title']), ('islieb', 'Hallo & Welt · 单篇'))
        self.assertEqual(queries[-1]['slug'], ['hallo-welt'])
        self.assertEqual(net.image_urls(src, chapter), [second, first])
        del chapter['images']
        self.assertEqual(net.image_urls(src, chapter), [second, first])
        with self.assertRaisesRegex(ValueError, '公开漫画分类'):
            net.episodes(src, dict(url='https://islieb.de/other/'))

    def test_islieb_grouped_by_year_uses_source_offsets_and_keeps_distinct_english_edition(self):
        from inkdesk import comic_islieb as author

        src = net.BUILTIN_MAP['islieb']
        de, = net.discover(src, '2026 年选集')
        en, = net.discover(src, 'Hey Ok Yay')
        self.assertFalse(net.discover(dict(src, _page=2), '2026 年选集'))
        self.request.assert_not_called()
        self.pages[author.ARCHIVE] = '<main>没有许可</main>'
        with self.assertRaisesRegex(ValueError, '开放许可'):
            net.episodes(src, de)
        self.pages[author.ARCHIVE] = '<a href="https://creativecommons.org/licenses/by-nc-nd/4.0/deed.de">CC</a>'
        post = 'https://heyokyay.com/hello/'
        earlier = 'https://heyokyay.com/%f0%9f%90%a7/'
        artwork = 'https://heyokyay.com/comics/01/original.png'
        self.pages[author.ENGLISH] = ('<div class="entry-content"><ul>' + ''.join(
            f'<li><a href="{link}">{n}.</a></li>' for n, link in enumerate([
                post, 'https://heyokyay.com/a%2fb/', 'https://islieb.de/other/', earlier])) + '</ul></div>')
        self.pages[earlier] = (f'<article class="category-comics"><div class="comic-post"><img src="{artwork}">'
                               '</div></article><img src="https://heyokyay.com/comics/01/unrelated.png">')
        chapters = net.episodes(src, en)
        self.assertEqual([ch['url'] for ch in chapters], [earlier, post])
        self.assertEqual(net.image_urls(src, chapters[0]), [artwork])
        with self.assertRaisesRegex(ValueError, '公开漫画目录'):
            net.episodes(src, dict(url='https://heyokyay.com/some-page/'))
        posts = [dict(title='A', url='https://islieb.de/a/', date='2026-01-01'),
                 dict(title='B', url='https://islieb.de/b/', date='2026-12-31')]
        with patch.object(author, '_posts', side_effect=[(posts[:1], 100), (posts[1:], 1)]) as fetch:
            self.assertEqual(net.episodes(src, de), posts)
            self.assertEqual([call.kwargs['offset'] for call in fetch.call_args_list], [0, 100])
        with patch.object(author, '_posts', return_value=(posts, 100)):
            with self.assertRaisesRegex(ValueError, '页码或日期'):
                net.episodes(src, de)

    def test_healthy_league_uses_exact_title_and_original_language_file_before_download(self):
        src = net.BUILTIN_MAP['healthy-league']
        en = src['url'].replace('/tc/', '/en/')
        zh_file = '/files/pdf/comic_strip_issue_1_ch.pdf'
        en_file = '/files/pdf/comic_strip_issue_2_en.pdf'
        self.pages[src['url']] = (
            f'<h1>健康聯盟漫畫</h1><a title="第1話：我哋都準備好！" href="{zh_file}"></a>'
            f'<a title="第1話：我哋都準備好！" href="{zh_file}"></a>'
            '<a title="第2話：癌症要點預防呢?!" href="https://example.org/files/pdf/comic_strip_issue_2_ch.pdf"></a>')
        self.pages[en] = (f'<h1>Healthy League Comic Strips</h1>'
                          f'<a title="Issue 2: Cancers are preventable" href="{en_file}"></a>')
        zh, english = net.discover(src, '健康联盟')
        self.assertEqual(zh['url'], 'https://www.chp.gov.hk' + zh_file)
        self.assertEqual((zh['language'], english['language']), ('繁体中文', '英文'))
        self.assertEqual(net.discover(src, 'We are ready'), [])
        self.pages[zh['url']] = {'size': 4100, 'mime': 'application/pdf'}
        self.assertEqual(comic_volumes.inspect(src, zh)['size'], 4100)
        self.pages[src['url']] = self.pages[src['url']].replace('我哋都準備好', '更改後的標題')
        with self.assertRaisesRegex(ValueError, '公开卷册'):
            comic_volumes.inspect(src, zh)
        self.pages[en] = '<h1>Another story</h1>'
        with self.assertRaisesRegex(ValueError, '标题'):
            net.discover(src)

    def test_mhlw_language_subject_and_file_rechecked_before_download(self):
        src = net.BUILTIN_MAP['mhlw-manga']
        heading = '<main><h1>マンガでわかる働く人の安全と健康（教育用教材）</h1>'
        page = (heading + '<h2>共通教材</h2>'
                '<a href="/content/11300000/common_JP.pdf">日本語［PDF形式：400KB］</a>'
                '<a href="/content/11300000/common_ZH.pdf">中国語［PDF形式：400KB］</a>'
                '<a href="/content/11300000/common_ZH.pdf">　</a>'
                '<a href="//foreign.example.com/content/11300000/other.pdf">英語</a>'
                '<a href="/content/11300000/unrelated.pdf?test=1">韓国語</a>'
                '<h2>介護業</h2><a href="/content/11300000/nursing.pdf">韓国語[PDF形式：400KB]</a>'
                '<h2>政策について</h2><a href="/content/11300000/not-manga.pdf">日本語</a></main>')
        self.pages[src['url']] = page
        books = net.discover(src)
        self.assertEqual([b['language'] for b in books], ['简体中文', '日文', '韩文'])
        self.assertEqual(net.discover(src, '通用篇 · 简体中文'), [books[0]])
        self.assertEqual(net.discover(src, '介護業'), [books[2]])
        self.pages[books[0]['url']] = {'size': 4200, 'mime': 'application/pdf'}
        self.assertEqual(comic_volumes.inspect(src, books[0])['size'], 4200)
        self.pages[src['url']] = page.replace('common_ZH.pdf', 'withdrawn.pdf')
        with self.assertRaisesRegex(ValueError, '公开卷册'):
            comic_volumes.inspect(src, books[0])
        self.pages[src['url']] = page.replace('教育用教材', '新闻')
        with self.assertRaisesRegex(ValueError, '目录'):
            net.discover(src)

    def test_gee_original_language_and_story_index_filter_non_chapter_posts(self):
        from inkdesk import comic_serials as serials

        src = net.BUILTIN_MAP['grisebouille']
        books = net.discover(src)
        self.assertEqual(len({book['url'] for book in books}), 8)
        book, = net.discover(src, 'The Meteor System')
        prefix = serials.GEE + 'en/'
        self.pages[book['url']] = '<main><div class="episodes">' + ''.join(
            f'<a href="{prefix}{slug}"><div class="episode-name">{title}</div>'
            f'<div class="episode-nb">({n})</div></a>' for n, slug, title in [
                (2, 'ep2-example', 'Two'), (1, 'ep1-example', 'One'), (0, 'introduction', 'Intro'),
                (3, 'making-of', 'The making of'), (4, 'ep4-cross-site?x=1', 'Unverified')]) + '</div></main>'
        first, second = net.episodes(src, book)
        self.assertEqual([first['title'], second['title']], ['1. One', '2. Two'])
        self.assertEqual(first['url'], prefix + 'ep1-example')
        images = [first['url'] + f'/tms_001_{n:02}.png' for n in range(1, 7)]
        html = (f'<main><a class="nav-series" href="{book["url"]}">Index</a>'
                + ''.join(f'<img src="{url}">' for url in images) + '</main><img src="/icon.png">'
                '<a href="https://creativecommons.org/licenses/by-sa/4.0/deed.en">CC</a>')
        self.pages[first['url']] = html
        self.assertEqual(net.image_urls(src, first), images)
        for wrong in (html.replace('licenses/by-sa', 'licenses/other'),
                      html.replace(book['url'], book['url'] + '-other'),
                      html.replace('tms_001_01.png', 'tms_001_15.png'),
                      html.replace('tms_001_03.png', 'tms_002_03.png')):
            with self.assertRaises(ValueError):
                self.pages[first['url']] = wrong
                net.image_urls(src, first)
        with self.assertRaisesRegex(ValueError, '未收录'):
            net.episodes(src, dict(url=serials.GEE + 'serie/other'))

    def test_stories_first_volume_original_filenames_and_per_post_license(self):
        from inkdesk import comic_serials as serials

        src = net.BUILTIN_MAP['pekoeblaze']
        selected, = net.discover(src, 'Libraria')
        self.pages[serials.STORIES] = '<article><h1>Unrelated</h1></article>'
        self.pages[serials.STORIES + 'page/2/'] = ''.join(
            f'<article><h1><a href="{serials.PEKOE + key}">{name}</a></h1></article>'
            for key, name, _ in reversed(serials.VOLUMES[0][1]))
        rows = net.episodes(src, selected)
        self.assertEqual([r['count'] for r in rows], [2, 3, 8, 9, 8, 8])
        comic = rows[1]
        prefix = serials.PEKOE + 'wp-content/uploads/2013/05/2013-artwork-stories-volume-1-page-'
        paths = [prefix + page + '.jpg' for page in ('1', '21', '3')]
        page = ('<article><div class="entry-content"><p>Creative Commons BY-NC-ND licence</p>'
                + ''.join(f'<img data-orig-file="{path}">' for path in paths) + '</div></article>')
        self.pages[comic['url']] = page
        self.assertEqual(net.image_urls(src, comic), paths)
        self.pages[comic['url']] = page.replace('BY-NC-ND', 'BY-SA')
        with self.assertRaisesRegex(ValueError, '许可'):
            net.image_urls(src, comic)
        self.pages[comic['url']] = page.replace('page-21', 'page-2')
        with self.assertRaisesRegex(ValueError, '页序'):
            net.image_urls(src, comic)
        self.pages[serials.STORIES + 'page/2/'] = '<article>withdrawn</article>'
        with self.assertRaisesRegex(ValueError, '缺少'):
            net.episodes(src, selected)
        with self.assertRaisesRegex(ValueError, '选集'):
            net.image_urls(src, dict(comic, url=serials.PEKOE + 'another-comic/'))

    def test_brogo_uses_only_listed_months_and_never_invents_missing_days(self):
        from inkdesk import comic_serials as serials

        src = net.BUILTIN_MAP['brogo']
        base = serials.BROGO
        book, = net.discover(src, 'Malcolm Wilson')
        self.pages[base + 'home.html'] = ('<a href="archives/">Archive</a>'
                                           '<a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA</a>')
        self.pages[src['url']] = ''.join(f'<a href="{n}">{n}</a>' for n in reversed(range(2005, 2026)))
        chapters = net.episodes(src, book)
        self.assertEqual(len(chapters), 127)
        self.assertEqual((chapters[0]['title'], chapters[-1]['title']), ('2005 年 1 月', '2025 年 12 月'))
        self.assertEqual(chapters[4]['title'], '2005 年 6 月')
        self.pages[chapters[0]['url']] = ('<img src="../../comics/strip2005-1-1.gif"><img src="logo.gif">'
                                         '<img src="../../comics/strip2005-1-4.gif">')
        self.assertEqual(net.image_urls(src, chapters[0]), [base + f'comics/strip2005-1-{n}.gif' for n in (1, 4)])
        april = chapters[14]
        self.pages[april['url']] = ('<img src="../../comics/strip2006-4-18.gif">'
                                    '<img src="../../comics/strip2006-4-18(2).gif">')
        self.assertEqual(len(net.image_urls(src, april)), 2)
        october = chapters[120]
        self.pages[october['url']] = ''.join(
            f'<img src="../../comics/strip2019-9-{day}.gif">' for day in range(22, 27))
        self.assertEqual(len(net.image_urls(src, october)), 5)
        self.pages[october['url']] += '<img src="../../comics/strip2019-9-27.gif">'
        with self.assertRaisesRegex(ValueError, '归档图页'):
            net.image_urls(src, october)
        self.pages[chapters[0]['url']] = '<img src="../../comics/strip2005-2-1.gif">'
        with self.assertRaisesRegex(ValueError, '当月'):
            net.image_urls(src, chapters[0])
        with self.assertRaisesRegex(ValueError, '该月份'):
            net.image_urls(src, dict(chapters[0], url=base + 'archives/2005/may.html'))
        self.pages[base + 'home.html'] = '<a href="archives/">Archive</a>'
        with self.assertRaisesRegex(ValueError, '许可'):
            net.episodes(src, book)

    def test_gee_special_numbering_requires_exact_original_page_list(self):
        from inkdesk import comic_serials as serials

        src = net.BUILTIN_MAP['grisebouille']
        for name, files in serials.GEE_SPECIAL.items():
            with self.subTest(name=name):
                series = 'en/serie/comic-trip-en' if name.startswith('en/') else 'serie/comic-trip'
                url = serials.GEE + name
                chapter = net.entry('Example', url, 'grisebouille', series=series)
                body = (f'<main><a class="nav-series" href="{serials.GEE}{series}">Index</a>'
                        + ''.join(f'<img src="{serials.GEE}{p}">' for p in files)
                        + '</main><a href="https://creativecommons.org/licenses/by-sa/4.0/deed.fr">CC</a>')
                self.pages[url] = body
                self.assertEqual(net.image_urls(src, chapter), [serials.GEE + p for p in files])
                self.pages[url] = body.replace(files[0], 'not-listed.png')
                with self.assertRaisesRegex(ValueError, '原版'):
                    net.image_urls(src, chapter)
        self.assertEqual(len(serials.GEE_SPECIAL['en/lets-chill-out-about-spoilers']), 13)
        self.assertNotIn('je-hais-le-telephone/ct_011_09.png', serials.GEE_SPECIAL['je-hais-le-telephone'])

    def test_ubunchu_uses_verified_publication_filenames_without_repository_api_requests(self):
        src = net.BUILTIN_MAP['ubunchu']
        cn, ja = net.discover(src, 'Ubuntu')
        first, = net.episodes(src, cn)
        self.assertEqual(first['count'], 11)
        self.assertTrue(first['images'][0].endswith('/ch01/ubunchu01_0001.png'))
        chapters = net.episodes(src, ja)
        self.assertEqual(len(chapters), 8)
        self.assertEqual([len(set(ch['images'])) for ch in chapters], [11] * 8)
        self.assertTrue(chapters[0]['images'][0].endswith('/01/ubunchu01_ja_release/ubunchu01_01.png'))
        self.assertTrue(chapters[1]['images'][-1].endswith('/02/ubunchu02_ja_release/ubunchu02_11.png'))
        self.assertTrue(chapters[2]['images'][0].endswith('/03/ubunchu03_ja_release/ubunchu03_0001.png'))
        self.assertTrue(chapters[3]['images'][0].endswith('/04/ubunchu04_ja-release/ubunchu04_0001.png'))
        self.assertTrue(chapters[-1]['images'][-1].endswith('/08/ubunchu08_ja-release/ubunchu08_0011.png'))
        self.assertTrue(all(urlsplit(p).hostname == 'raw.githubusercontent.com'
                            for ch in chapters + [first] for p in ch['images']))
        with self.assertRaisesRegex(ValueError, '公开目录'):
            net.episodes(src, {'url': ja['url'] + '/foreign'})
        self.request.assert_not_called()

    def test_ndl_approved_iiif_manifests_only(self):
        src = net.BUILTIN_MAP['ndl']
        books = net.discover(src, '北斋漫画')
        self.assertEqual(len(books), 15)
        self.assertEqual(books[7]['url'], src['url'])
        u = books[7]['url']
        pages = [u.removesuffix('manifest.json') + f'R{n:07d}/full/full/0/default.jpg' for n in (1, 2)]
        manifest = dict(label='北斎漫画. ８編', metadata=[dict(label='Access Restrictions', value='PDM')],
                        sequences=[dict(canvases=[{'images': [{'resource': {'@id': p}}]} for p in pages])])
        self.pages[u] = manifest
        ep, = net.episodes(src, books[7])
        self.assertEqual((ep['url'], ep['images']), (u, pages))
        manifest['metadata'][0]['value'] = 'restricted'
        with self.assertRaisesRegex(ValueError, '公有领域'):
            net.episodes(src, books[7])
        manifest['metadata'][0]['value'] = 'PDM'
        manifest['sequences'][0]['canvases'][1]['images'][0]['resource']['@id'] = pages[0]
        with self.assertRaisesRegex(ValueError, '对应卷册'):
            net.episodes(src, books[7])
        with self.assertRaisesRegex(ValueError, '公开目录'):
            net.episodes(src, dict(url=u.replace('851653', '900000')))

    def test_legacy_sources_only_accept_listed_work_urls(self):
        src = net.BUILTIN_MAP['turnoff']
        with self.assertRaisesRegex(ValueError, '未收录'):
            net.episodes(src, dict(url='https://turnoff.us/other'))
        self.request.assert_not_called()
        self.pages[src['url']] = '<a class="post-link" href="/geek/2">二</a><a class="post-link" href="/geek/1">一</a>'
        chapters = net.episodes(src, net.discover(src)[0])
        self.assertEqual([r['title'] for r in chapters], ['一', '二'])
        self.pages[chapters[0]['url']] = '<img src="/ad.jpg"><img src="/image/en/1.png">'
        self.assertEqual(net.image_urls(src, chapters[0]), ['https://turnoff.us/image/en/1.png'])
        src = net.BUILTIN_MAP['ludicrital']
        self.pages[src['url']] = '<a href="pages/0.html">首页</a><a href="pages/WIP.html">未完成</a>'
        first, = net.episodes(src, net.discover(src)[0])
        self.assertEqual(first['title'], '首页')
        src = net.BUILTIN_MAP['nose-ears']
        self.assertEqual(net.discover(src, '德文')[0]['url'], 'https://wuzzy.neocities.org/de/comic/')

    def test_xkcd_archive_pages_are_real_and_unlisted_links_stay_out(self):
        src = net.BUILTIN_MAP['xkcd']
        base = src['url']
        self.pages[base] = ('<a href="/comic?lg=cn&id=13">[13] 茶</a><a href="/comic?lg=cn&id=12">[12] 水</a>'
                            '<a href="/comic?lg=cn&id=13">下一话</a><a href="?lg=cn&page=2">&gt;|</a>')
        self.pages[base + '?lg=cn&page=2'] = ('<a href="/comic?lg=cn&id=11">[11] 山</a>'
                                               '<a href="/comic?lg=cn&id=2">[3] 错误编号</a>')
        main, one, two = net.discover(src)
        self.assertEqual((main['url'], main['count']), (base, 2))
        self.assertEqual([c['title'] for c in net.episodes(src, main)], ['[12] 水', '[13] 茶'])
        self.assertTrue(one['title'].startswith('XKCD 单篇'))
        article, = net.discover(dict(src, _page=2), '山')
        self.assertEqual(net.discover(dict(src, _page=3)), [])
        self.pages[article['url']] = ('<a href="https://xkcd.com/11">原文</a><img src="/logo.jpg">'
                                      '<img src="/resources/compiled_cn/a.jpg" alt="山">')
        chapter, = net.episodes(src, article)
        self.assertEqual(chapter['images'], [base + 'resources/compiled_cn/a.jpg'])
        self.pages[article['url']] = '<a href="https://xkcd.com/12">其他作品</a>'
        with self.assertRaisesRegex(ValueError, '可核实'):
            net.episodes(src, article)
        with self.assertRaisesRegex(ValueError, '地址无效'):
            net.episodes(src, dict(url=two['url'] + '&next=bad'))

    def test_commons_uses_file_licence_and_real_issue_sequence(self):
        src = net.BUILTIN_MAP['commons']
        self.assertEqual(net.discover(src)[0]['url'], src['url'])
        from urllib.parse import quote

        matches = net.discover(src, '時代漫畫')
        self.assertCountEqual([row['title'] for row in matches], ['时代漫画', '新时代漫画'])
        category = src['url'] + 'wiki/Category:'
        modern, = (row for row in matches if row['url'] == category + 'Modern_Sketch')
        newer, = (row for row in matches if row['url'] == category + quote('新時代漫畫'))
        self.assertEqual((modern['title'], newer['title']), ('时代漫画', '新时代漫画'))
        result = {}

        def scan(n, allowed=True):
            label = 'Modernsketch30issue.pdf' if n == 30 else f'Modern-Sketch {n:02d}.pdf'
            info = dict(url='https://upload.wikimedia.org/books/' + label.replace(' ', '_'),
                        thumburl='https://thumb.wikimedia.org/books/page1-960px-scan.jpg',
                        pagecount=n, size=123, extmetadata={'LicenseShortName': {'value': 'Public domain' if allowed else 'unknown'}})
            return {'title': 'File:' + label, 'imageinfo': [info]}

        result[30], result[4], result[8], result[90] = scan(30), scan(4), scan(8, False), scan(90)

        def licensed(src, url):
            names = parse_qs(urlsplit(url).query)['titles'][0].split('|')
            self.assertIn('File:Modernsketch30issue.pdf', names)
            self.assertNotIn('File:Modern-Sketch 30.pdf', names)
            return json.dumps({'query': {'pages': result}}).encode()

        self.request.side_effect = licensed
        first, last = net.episodes(src, modern)
        self.assertEqual([first['count'], last['count']], [4, 30])
        self.assertTrue(net.image_urls(src, last)[-1].endswith('/page30-960px-scan.jpg'))
        with self.assertRaisesRegex(ValueError, '没有收录'):
            net.episodes(src, {'url': src['url'] + 'wiki/Category:Other'})

    def test_cc0_prints_deduplicate_impressions_and_require_creator(self):
        src = net.BUILTIN_MAP['cma-daumier']

        def print_row(n, accession='1950.101', *, licence='CC0', artist=1638, host='openaccess-cdn.clevelandart.org'):
            return dict(share_license_status=licence, type='Print', creators=[dict(id=artist, role='artist')],
                        series='Caricaturana', title=f'原作 {n}', catalogue_raisonne='Daumier Register / Delteil ' + str(n),
                        accession_number=accession, images=dict(web={'url': f'https://{host}/{accession}/{accession}_web.jpg'}))

        self.pages[src['url']] = dict(data=[print_row(9), print_row(10, licence='copyright'),
                                            print_row(4, '1948.802'), print_row(9, '1924.103'),
                                            print_row(3, artist=99), print_row(11, host='unknown.example.org')])
        book, = net.discover(src)
        self.assertEqual(book['count'], 2)
        episodes = net.episodes(src, book)
        self.assertEqual([r['title'].split(' · ')[0] for r in episodes], ['Delteil 4', 'Delteil 9'])
        self.assertIn('1948.802', episodes[0]['images'][0])

    def test_weicomic_ratings_are_rechecked_from_the_directory(self):
        src = net.BUILTIN_MAP['weicomic']

        def card(path, label, kind='card-footer'):
            return (f'<article class="comic-card"><a class="card-cover" href="{path}"></a>'
                    '<div class="card-title">栗子</div><div class="author">原作者</div>'
                    f'<span class="{kind}">{label}</span></article>')

        self.pages[weicomic.BASE + 'b.html'] = (
            card('bookcase/open.htm', '適合一般老少觀賞') + card('bookcase/other.htm', '本漫畫為女性向作品') +
            card('bookcase/blocked.htm', '本漫畫禁止十八歲以下觀賞'))
        self.pages[weicomic.BASE + 'c.html'] = card('/comicview-shocomic/short/', '')
        self.pages[weicomic.BASE + 'cgirl.html'] = '<html></html>'
        self.pages[weicomic.BASE + 'f.html'] = (
            card('/comicview-4/demo/', '本漫畫適合一般老少觀賞', 'card-warning') +
            card('/comicview-4/missing/', '', 'card-warning') + card('/comicview-4/warning/', '原站分级提示', 'card-warning'))
        self.pages[weicomic.BASE + '4/demo.xml'] = '<漫畫><漫畫內容區><頁 圖片="comic/demo/001.jpg"/></漫畫內容區></漫畫>'
        rows = net.discover(src)
        self.assertEqual([r['rating'] for r in rows], ['general', 'unknown', 'unknown', 'general'])
        episode, = net.episodes(src, rows[-1])
        self.assertEqual(episode['images'], [weicomic.BASE + '4/comic/demo/001.jpg'])
        for path in ('bookcase/blocked.htm', 'comicview-4/missing/', 'comicview-4/warning/'):
            with self.assertRaisesRegex(ValueError, '未找到'):
                net.episodes(src, dict(url=weicomic.BASE + path, rating='general'))

    def test_whole_volume_revalidates_catalog_before_requesting_file(self):
        src = net.BUILTIN_MAP['diesel']
        slug = 'dieselsweeties_volume02_webcomic_ebook.pdf'
        self.pages[src['url']] = (
            f'<a href="{slug}">第二卷</a><a href="random.pdf">广告</a><a href="https://foreign.example/{slug}">其他</a>')
        book, = net.discover(src)
        self.pages[book['url']] = dict(mime='application/pdf', size=1234)
        self.assertEqual(comic_volumes.inspect(src, book)['size'], 1234)
        with self.assertRaisesRegex(ValueError, '目录中没有'):
            comic_volumes.inspect(src, dict(book, url=src['url'] + 'random.pdf'))
        with self.assertRaisesRegex(ValueError, '整卷'):
            net.episodes(src, book)
        with self.assertRaisesRegex(ValueError, '允许下载'):
            comic_volumes.inspect(dict(src, allow_download=False), book)

    def test_nasa_mobile_edition_and_special_issue_skip_other_files(self):
        src = net.BUILTIN_MAP['nasa-astro']
        assets = 'https://assets.science.nasa.gov/content/dam/science/psd/astrobiology/graphic-histories/'
        self.pages[src['url']] = (f'<h3>Issue #2 (Korean Edition)</h3><a href="{assets}hi.pdf">Full Resolution PDF</a>'
                                  f'<a href="{assets}lo.pdf">Mobile PDF (3MB)</a>'
                                  '<h3>Issue #1</h3><a href="https://other.example.org/f.pdf">Mobile PDF</a>'
                                  f'<h3>AstrobioBot Issue #1</h3><a href="{assets}bot.pdf">Full Resolution PDF</a>')
        first, second = net.discover(src)
        self.assertEqual((first['language'], first['url']), ('韩文', assets + 'lo.pdf'))
        self.assertEqual(second['url'], assets + 'bot.pdf')
        self.assertEqual(net.discover(src, '韩文'), [first])

    def test_science_comic_requires_original_credit_licence_and_complete_pages(self):
        src = net.BUILTIN_MAP['scitechvista']
        book, = net.discover(src, '病毒与人类')
        url = book['url']
        images = ''.join(f'<img class="wcmImageHolder" src="/FileDownload/Article/{i}.jpg">' for i in range(11))
        article = (f'<h2 class="kf-det-title">【漫畫】{book["title"]}</h2>'
                   '<div class="DetailContent"><p>HEHO健康</p>'
                   '<div class="Stv-CCPL"><a href="https://creativecommons.org/licenses/by-nc-nd/3.0/tw/">许可</a></div>'
                   f'<div class="kf-det-content">{images}</div></div>')
        self.pages[url] = article
        episode, = net.episodes(src, book)
        self.assertEqual([path.rsplit('/', 1)[1] for path in episode['images']], [f'{i}.jpg' for i in range(11)])
        for old, new in [('HEHO健康', ''), ('/tw/', '/other/'), ('/10.jpg', '/1.jpg'),
                         ('/FileDownload/', 'https://example.org/'), (book['title'], '其他专栏')]:
            with self.subTest(replace=old):
                self.pages[url] = article.replace(old, new)
                with self.assertRaises(ValueError):
                    net.episodes(src, book)
        with self.assertRaisesRegex(ValueError, '明确许可'):
            net.episodes(src, dict(url=url + 'invalid'))

    def test_wipo_requires_current_publisher_label_language_and_exact_attachment(self):
        from inkdesk.comic_publications import WIPO
        src = net.BUILTIN_MAP['wipo-comics']
        editions = net.discover(src)
        self.assertEqual(len({item['url'] for item in editions}), 19)
        self.assertEqual([r['title'] for r in net.discover(src, '简体中文')],
                         ['商标漫画书 · 简体中文', '版权漫画书 · 简体中文', '专利漫画书 · 简体中文'])
        self.assertEqual(len(net.discover(src, 'Patents')), 6)
        portuguese, = net.discover(src, '葡萄牙文')
        self.assertTrue(portuguese['url'].endswith('/pt/wipo_pub_484.pdf'))
        item = editions[0]
        official = f'<h1>商标漫画书</h1><a href="{item["url"]}">中文</a>'
        self.pages[WIPO + '65'] = official
        self.pages[item['url']] = dict(mime='application/pdf', size=123)
        self.assertEqual(comic_volumes.inspect(src, item)['size'], 123)
        for old, new in [('中文', 'English'), ('商标漫画书', '其他作品'), ('www.wipo.int', 'wrong.example.org')]:
            self.pages[WIPO + '65'] = official.replace(old, new)
            self.request.reset_mock()
            with self.assertRaisesRegex(ValueError, '出版方'):
                comic_volumes.inspect(src, item)
            self.request.assert_called_once_with(src, WIPO + '65')
        self.request.reset_mock()
        with self.assertRaisesRegex(ValueError, '目录中没有'):
            comic_volumes.inspect(src, dict(item, url=item['url'] + '?unknown=true'))
        self.request.assert_not_called()

    def test_educational_pdf_selects_only_official_complete_reading_edition(self):
        src = net.BUILTIN_MAP['jma-manga']
        self.pages[src['url']] = ('<a href="manga_east_01.pdf">南海トラフマンガ東側編【閲覧用】</a>'
                                  '<a href="manga_west_01.pdf">南海トラフマンガ西側編【印刷用】</a>'
                                  '<a href="manga_east_02.pdf">南海トラフマンガ東側編【閲覧用】</a>'
                                  '<a href="https://example.org/manga_west_01.pdf">南海トラフマンガ西側編【閲覧用】</a>')
        book, = net.discover(src, '东侧篇')
        self.assertEqual(net.discover(src), [book])
        self.assertTrue(book['url'].endswith('/manga_east_01.pdf'))
        self.pages[book['url']] = dict(mime='application/pdf', size=250)
        self.assertEqual(comic_volumes.inspect(src, book)['size'], 250)
        self.pages[src['url']] = '<html></html>'
        with self.assertRaisesRegex(ValueError, '整卷阅读版'):
            comic_volumes.inspect(src, book)
        yodo = net.BUILTIN_MAP['yodo-comic']
        self.pages[yodo['url']] = ('<a href="nb3uba0000001yxy-att/comic.pdf">防災学習マンガ　ぼくたちのハザードマップ</a>'
                                  '<a href="nb3uba0000001yxy-att/comic1.pdf">ぼくたちのハザードマップ 1</a>')
        complete, = net.discover(yodo)
        self.assertTrue(complete['url'].endswith('/comic.pdf'))

    def test_licensed_pdf_rechecks_release_and_rejects_unlisted_files(self):
        src = net.BUILTIN_MAP['cc-works']
        book, = net.discover(src)
        self.pages[book['url']] = dict(mime='application/pdf', size=500)
        self.pages[src['url']] = f'<a href="{book["url"]}">Public domain</a>'
        self.assertEqual(comic_volumes.inspect(src, book)['size'], 500)
        self.assertEqual(comic_open.test(src)['stage'], '整卷文件')
        self.pages[src['url']] = '<a href="https://example.org/copy.pdf">Public domain</a>'
        with self.assertRaisesRegex(ValueError, '未列出'):
            comic_volumes.inspect(src, book)
        self.pages[src['url']] = f'<a href="{book["url"]}">Unknown</a>'
        self.assertIn('许可说明', comic_open.test(src)['error'])
        nylnook = net.BUILTIN_MAP['nylnook']
        title = net.discover(nylnook, '青蛙')[0]
        self.pages[title['url']] = dict(mime='application/pdf', size=600)
        page = nylnook['url'] + 'climate-frogs/'
        self.pages[page] = (f'<a href="{title["url"]}">PDF</a>'
                            '<a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA</a>')
        self.assertEqual(comic_volumes.inspect(nylnook, title)['size'], 600)
        self.pages[page] = f'<a href="{title["url"]}">PDF</a>'
        with self.assertRaisesRegex(ValueError, '许可声明'):
            comic_volumes.inspect(nylnook, title)

    def test_duke_book_has_separate_covers_and_uses_print_order(self):
        src = net.BUILTIN_MAP['bound-law']
        title, = net.discover(src)
        base = 'https://law.duke.edu/centers/cspd/comics/2006/medium/BbL_'
        self.pages[editions.DUKE + 'frontcover'] = f'<img src="{base}frontcover.jpg">'
        back = editions.DUKE + 'backcover'
        self.pages[back] = f'<a href="74">上一页</a><img src="{base}backcover.jpg">'
        episode, = net.episodes(src, title)
        self.assertEqual(episode['count'], 77)
        self.assertEqual(episode['images'][:2], [base + 'frontcover.jpg', base + '000.jpg'])
        self.assertEqual(episode['images'][-2:], [base + '074.jpg', base + 'backcover.jpg'])
        self.pages[back] = self.pages[back].replace('href="74"', 'href="75"')
        with self.assertRaisesRegex(ValueError, '图版目录'):
            net.episodes(src, title)

    def test_health_does_not_count_a_tiny_placeholder_as_a_readable_chapter(self):
        src = net.BUILTIN_MAP['turnoff']
        self.pages[src['url']] = '<a class="post-link" href="/geek/1">第一话</a>'
        self.pages['https://turnoff.us/geek/1'] = '<img src="/image/en/frame.png">'
        data = BytesIO()
        Image.new('RGB', (1, 1)).save(data, 'PNG')
        self.pages['https://turnoff.us/image/en/frame.png'] = data.getvalue()
        test = comic_open.test(src)
        self.assertEqual((test['level'], test['stage']), ('connected', '图片解码'))
        self.assertIn('占位图', test['error'])
