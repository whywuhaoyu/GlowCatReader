"""固定公开样例，不请求网络，不读取个人书库。实网验证与桌面验证另行记录。"""
import csv
from io import BytesIO, StringIO
import json
import sys
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from inkdesk import classic_catalogs, novel_sources as novels, novel_index, novel_text_editions
from inkdesk import novel_cbeta, novel_sangeng, source_rules as rules


def aozora_zip(rows, filename='list_person_all_extended.csv'):
    buf = BytesIO()
    table = StringIO()
    fields = ('図書カードURL', '作品著作権フラグ', '役割フラグ', 'XHTML/HTMLファイルURL',
              '作品名', '姓', '名', '副題', '最終更新日', '作品名読み', '姓読み', '名読み', '原題', '姓ローマ字', '名ローマ字')
    writer = csv.DictWriter(table, fieldnames=fields)
    writer.writeheader()
    for row in rows:
        writer.writerow({'作品著作権フラグ': 'なし', '役割フラグ': '著者', 'XHTML/HTMLファイルURL': 'text.html',
                         '作品名': '練習', '姓': '青木', '名': '花', '姓ローマ字': 'Aoki', **row})
    with ZipFile(buf, 'w') as archive:
        archive.writestr(filename, table.getvalue().encode('cp932'))
    return buf.getvalue()


def fixture(data):
    return rules.document(data.encode())


class ExpandedNovelTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(novel_index._indexes, {}, clear=True))
        self.enterContext(patch.dict(novel_text_editions._recent, {}, clear=True))
        self.request = self.enterContext(patch('inkdesk.comic_net_sources.request',
                                               side_effect=AssertionError('意外访问网络')))

    def responses(self, *sequence):
        self.request.side_effect = [value.encode() if isinstance(value, str) else value for value in sequence]

    def test_metadata_and_categories_stay_out_of_backup_records(self):
        self.assertEqual(set(novels.SOURCE_METADATA), set(novels.BUILTINS))
        for sid, src in novels.BUILTINS.items():
            with self.subTest(source=sid):
                self.assertEqual((sid, sid), (src['id'], src['kind']))
                self.assertFalse({'enabled', 'genres', 'rating', 'categories'}.intersection(src))
                info = novels.SOURCE_METADATA[sid]
                self.assertTrue(info['language'] and info['genres'])
                self.assertEqual(len(info['categories']), len(set(info['categories'])))
                self.assertIn(info['rating'], ('general', 'teen', 'adult', 'unknown'))
                with self.assertRaisesRegex(ValueError, '分类'):
                    novels.search(dict(src, _category='../not-a-section'))
        self.request.assert_not_called()

    def test_wiki_full_category_coverage_and_poem_number(self):
        all_books = novels.search(novels.WIKI)
        self.assertGreater(len(all_books), 32)
        self.assertEqual(len(all_books), len({item['url'] for item in all_books}))
        self.assertTrue(all(row['genres'] for row in all_books))
        self.assertEqual(4, len(novels.search(dict(novels.WIKI, _category='四大名著'))))
        url = novels.search(novels.WIKI, '明史演义')[0]['url']
        page = fixture(f'<div id="mw-content-text"><a href="{url}/第二則">后</a>'
                       f'<a href="{url}/00">0</a><a href="{url}/第一則">先</a></div>')
        self.assertEqual([r['title'] for r in novels.chapters(novels.WIKI, url, page)], ['序', '先', '后'])
        chapter = fixture('<div id="mw-content-text"><div class="mw-parser-output"><pre>'
                          + '排版正文' * 36 + '</pre></div></div>')
        with patch.object(novels, '_wiki', return_value=chapter):
            self.assertEqual(novels.content(novels.WIKI, url + '/00'), '排版正文' * 36)

    def test_key_never_changes_display_and_keeps_non_bmp(self):
        self.assertEqual(novel_index.key(' 《ＡｂＣ》 🌙 '), 'abc🌙')
        if sys.platform == 'win32':
            self.assertEqual(novel_index.key('繁體書🌙'), '繁体书🌙')
        self.assertIn('三國演義', novels.search(novels.WIKI, '三国演义')[0]['url'])

    def test_liber_topics_do_not_repeat_the_first_page(self):
        src = dict(novels.BUILTINS['libershelf'], _category='民国名家')
        self.responses('<main><a class="title" href="/zh-hans/shu/51-abc">另一本</a>'
                       '<a href="/zh-hans/zhuanti/minguo-mingjia?page=3">继续</a></main>',
                       '<main><a class="title" href="/zh-hans/shu/52-def">尾页</a></main>')
        self.assertTrue(novels.search(src, page=2)[0]['has_next'])
        self.assertFalse(novels.search(src, page=3)[0]['has_next'])
        self.assertEqual([call.args[1].split('?')[-1] for call in self.request.call_args_list], ['page=2', 'page=3'])
        self.assertEqual(novels.search(dict(src, _category='明代精选'), page=2), [])

    def test_liber_author_pages_match_author_and_refresh_facts(self):
        src = novels.BUILTINS['libershelf']
        results = '<main><a class="acard" href="/zh-hans/zuozhe/li"><strong>李某</strong></a></main>'
        author = '<main><h1>李某</h1><ul class="works">' + ''.join(
            f'<li><a href="/zh-hans/shu/{i}-abc">作品{i}</a></li>' for i in range(61)) + '</ul></main>'
        self.responses(results, author, results, author,
                       '<main><h1 class="t-h1">作品60</h1><p class="meta"><span>佚名</span>'
                       '<span>·</span><a href="/zh-hans/chaodai/han">汉</a></p><p class="book-facts">两卷</p></main>')
        page = novels.search(src, '李某')
        final, = novels.search(src, '李某', 2)
        self.assertTrue(page[0]['has_next'])
        self.assertEqual(60, len(page))
        self.assertFalse(final['has_next'])
        self.assertEqual('作品60', final['title'])
        self.assertNotIn(final['url'], {r['url'] for r in page})
        info, _, _ = novels.book_info(src, final)
        self.assertEqual(info['author'], '佚名')
        self.assertIn('两卷', info['description'])

    def test_luxun_refeng_exception_is_scoped_to_its_own_folder(self):
        src = novels.BUILTINS['luxun']
        books = novels.search(src)
        self.assertEqual(len(books), sum(len(novels.search(dict(src, _category=cat)))
                                         for cat in classic_catalogs.LUXUN_CATEGORIES))
        toc = novels.search(src, '热风')[0]['url']
        self.assertTrue(toc.endswith('/02/index.htm'))
        root = fixture('<table><tr><td><a href="000.htm">题记</a><a href="../03/000.htm">其他</a></td></tr></table>')
        row, = novels.chapters(src, toc, root)
        self.assertTrue(row['url'].endswith('/02/000.htm'))
        with self.assertRaises(ValueError):
            novels.content(src, src['url'] + '99/001.htm')

    def test_aozora_catalog_rejects_closed_rights_duplicate_and_external_entries(self):
        src = novels.BUILTINS['aozora']
        picks = novels.search(src)
        self.request.assert_not_called()
        card = src['url'] + '000234/card4321.html'
        rows = [{'図書カードURL': card}, {'図書カードURL': card}, {'図書カードURL': picks[0]['url']},
                {'図書カードURL': src['url'] + '000234/card1.html', '作品著作権フラグ': 'あり'},
                {'図書カードURL': src['url'] + '000234/card2.html', '役割フラグ': '翻訳者'},
                {'図書カードURL': 'https://example.org/cards/000234/card1.html'},
                {'図書カードURL': src['url'] + '000234/card3.html', 'XHTML/HTMLファイルURL': ''}]
        self.responses(aozora_zip(rows))
        second, = novels.search(src, page=2)
        self.assertEqual(second['url'], card)
        self.assertNotIn('_match', second)
        self.assertEqual(len(novels.search(src, 'Aoki')), 2)
        self.assertEqual(novels.search(src, page=3), [])
        self.request.assert_called_once()
        with self.assertRaisesRegex(ValueError, '书目'):
            novels.book_info(src, {'url': src['url'] + '000234/card1.html'})

    def test_aozora_rejects_foreign_archive_before_read(self):
        src = novels.BUILTINS['aozora']
        self.responses(aozora_zip([], '../list_person_all_extended.csv'), b'not a zip')
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, '书目'):
                novels.search(src, page=2)
        self.assertFalse(novel_index._indexes)

    def test_chinese_project_loader_keeps_sections_independent(self):
        src = novels.BUILTINS['kanripo']
        self.responses('*** KR3l0012 水边故事-明-李某\n*** KR9z0001 其他-汉-王某',
                       '*** KR2g0004 传记集-元-王某',
                       '[[file:KR2g0004_001.txt::001-2a][传记上卷]]\n[[file:KR3l0012_001.txt][其他书]]',
                       '#+PROPERTY: ID KR2g0004\n<pb:页一>故事¶\n下半页¶\n<pb:页二>下一页¶')
        novel, = novels.search(src)
        history, = novels.search(dict(src, _category='传记'))
        self.assertNotEqual(novel['url'], history['url'])
        _, toc, tree = novels.book_info(src, history)
        chapter, = novels.chapters(src, toc, tree)
        self.assertIn('故事下半页\n\n下一页', novels.content(src, chapter['url']))
        self.assertEqual(self.request.call_count, 4)
        with self.assertRaises(ValueError):
            novels.content(src, chapter['url'].replace('/KR2g0004_', '/KR3l0012_'))
        with self.assertRaises(ValueError):
            novels.book_info(src, {'url': 'https://raw.githubusercontent.com/alt/KR2g0004/master/Readme.org'})
        def disabled():
            raise ValueError('已停用')
        with self.assertRaisesRegex(ValueError, '停用'):
            novels.search(dict(src, _guard=disabled))

    def test_guji_requires_exact_corpus_license_files_and_volume_identity(self):
        src = novels.BUILTINS['openguji']
        item = novels.search(src, '史记')[0]
        code = item['url'].split('/')[-3]
        data = dict(book_id=code, total_chapters=1, source=dict(license='CC BY-SA 4.0'),
                    chapters=[dict(title='第一册', file='01', char_file='01.char.json')])
        chapter, = novels.chapters(src, item['url'], data)
        for changed in [dict(total_chapters=2), dict(source=dict(license='保留所有权利')), dict(book_id='其他')]:
            with self.assertRaises(ValueError):
                novels.chapters(src, item['url'], dict(data, **changed))
        self.responses(json.dumps(dict(book_id=code, volume=2, pages=[])))
        with self.assertRaisesRegex(ValueError, '册号'):
            novels.content(src, chapter['url'])
        with self.assertRaises(ValueError):
            novels.content(src, chapter['url'].replace('/01.char.json', '/01.md'))

    def test_open_stories_skip_unlicensed_links_and_keep_attribution(self):
        src = novels.BUILTINS['global-asp']
        item, = novels.search(dict(src, _category='简体中文'))
        line = ('0001|夜空|[Plain HTML](https://global-asp.github.io/stories/zh/0001_夜空.html)'
                '|[CC-BY](https://creativecommons.org/licenses/by/3.0/)')
        bad = [line.replace('CC-BY', 'CC-BY-NC'), line.replace('0001_', '0100_'), line.replace('夜空.html', 'a/b.html')]
        row, = novels.chapters(src, item['url'], '\n'.join([line] + bad))
        with self.assertRaisesRegex(ValueError, '许可'):
            novels.chapters(src, item['url'], '\n'.join(bad))
        body = '# 夜空\n##\n正文\n##\n* Text: A\n* Translation: B\n* Language: zh\n* License: [CC-BY]'
        self.responses(body, body.replace('CC-BY', 'CC-BY-NC'), body.replace('zh', 'ko'))
        text = novels.content(src, row['url'])
        self.assertTrue(text.startswith('正文'))
        self.assertIn('翻译　B', text)
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, '许可'):
                novels.content(src, row['url'])

    def test_standard_deduplicates_toc_anchors_not_other_titles(self):
        src = novels.BUILTINS['standard-ebooks']
        page = novels.search(src)
        self.assertTrue(page[0]['has_next'])
        self.assertFalse({r['url'] for r in page}.intersection(r['url'] for r in novels.search(src, page=2)))
        toc, other = [x['url'] for x in page[:2]]
        root = fixture('<nav id="toc"><a href="text/chapter-1.xhtml">一</a>'
                       '<a href="text/chapter-1.xhtml#n">插页</a><a href="text/colophon.xhtml">版权页</a>'
                       f'<a href="{other.replace("toc.xhtml", "text/chapter-2.xhtml")}">另一版本</a></nav>')
        row, = novels.chapters(src, toc, root)
        self.assertEqual('一', row['title'])
        self.responses('<html><body><section><p>Chapter content<a href="endnotes.xhtml#note-1">1</a></p>'
                       '<nav>目录</nav></section></body></html>')
        self.assertEqual(novels.content(src, row['url']), 'Chapter content')
        with self.assertRaises(ValueError):
            novels.content(src, row['url'].replace('/standardebooks/', '/other/'))

    def test_wolne_parent_title_priority_volumes_preview_and_txt_scope(self):
        src = novels.BUILTINS['wolne-lektury']
        base = src['url']
        book = base + 'api/books/lalka/'
        first = {'href': book[:-1] + '-1/', 'title': 'Lalka tom pierwszy'}
        second = {'href': book[:-1] + '-2/', 'title': 'Lalka tom drugi'}
        record = dict(url=base + 'katalog/lektura/lalka/', preview=False, children=[second, first])
        self.responses(json.dumps([second, first, {'href': book, 'title': 'Lalka'}]), json.dumps(record),
                       json.dumps(dict(record, preview=True)))
        item = novels.search(src, 'Lalka')[0]
        self.assertEqual(item['url'], book)
        _, toc, data = novels.book_info(src, item)
        self.assertEqual([r['url'] for r in novels.chapters(src, toc, data)], [first['href'], second['href']])
        with self.assertRaisesRegex(ValueError, '完整公开版本'):
            novels.book_info(src, item)
        with self.assertRaises(ValueError):
            novels.chapters(src, toc, dict(data, txt=base + 'media/book/txt/other.txt'))

    def test_author_text_parts_are_local_and_cannot_bypass_the_guard(self):
        src = novels.BUILTINS['doctorow']
        item, = novels.search(src, 'Little Brother')
        original = ('Little Brother\n\nCory Doctorow\nhttps://creativecommons.org/licenses/by-nc-sa/3.0/\n'
                    'Chapter 1\n正文甲\nChapter 2\n正文乙')
        self.responses(original, original.replace('by-nc-sa', 'by-nc-nd'))
        _, toc, data = novels.book_info(src, item)
        rows = novels.chapters(src, toc, data)
        self.assertEqual(len(rows), 3)
        self.assertTrue(novels.content(src, rows[1]['url']).startswith('正文甲'))
        self.assertTrue(novels.content(src, rows[2]['url']).startswith('正文乙'))
        with self.assertRaises(ValueError):
            novels.content(src, toc + '?part=1&extra=1')
        def disabled():
            raise ValueError('停用')
        with self.assertRaisesRegex(ValueError, '停用'):
            novels.content(dict(src, _guard=disabled), rows[1]['url'])
        self.request.assert_called_once_with(src, toc)
        with self.assertRaisesRegex(ValueError, '许可'):
            novels.book_info(src, item)

    def test_cbeta_checks_original_title_and_juan_count_before_reading(self):
        src = novels.BUILTINS['cbeta-fables']
        item, = novels.search(src, '百喻经')
        self.assertFalse(src['allow_download'])
        header = ('<TEI xmlns="http://www.tei-c.org/ns/1.0"><teiHeader><fileDesc>'
                  '<titleStmt><title level="m">百喻經</title></titleStmt>'
                  '<publicationStmt><date>2026-01-01 00:00:00</date><idno><idno type="no">209</idno></idno>'
                  '<availability><p>Available for non-commercial use</p></availability></publicationStmt>'
                  '</fileDesc></teiHeader><text><body>')
        section = ''.join(f'<milestone n="{i}" unit="juan"/><p>第{i}卷' + '测试' * 60 + '</p>' for i in range(1, 5))
        xml = header + section + '</body></text></TEI>'
        rows = novel_cbeta.volumes(xml.encode(), item['url'])
        self.assertEqual(len(rows), 4)
        self.assertIn('第3卷', rows[2][1])
        self.assertIn('2026-01-01', rows[2][1])
        for bad in (xml.replace('百喻經', '其他版本'), xml.replace('non-commercial', 'private'),
                    xml.replace('n="3"', 'n="4"'), '<!DOCTYPE TEI>' + xml, '<html/>'):
            with self.assertRaises(ValueError):
                novel_cbeta.volumes(bad.encode(), item['url'])

    def test_paged_story_requires_real_page_marker_and_first_paged_group(self):
        src = novels.BUILTINS['backrooms-en']
        def markup(page):
            return (f'<div id="page-content"><table><tr><td><a href="/intro">推荐</a></td></tr></table>'
                    f'<div class="list-pages-box"><div class="pager"><span class="current">{page}</span>'
                    '<a href="/tales/p/3">3</a></div><table><tr><td><a href="/real">故事</a></td></tr></table>'
                    '</div></div>')
        self.responses(markup(1), markup(2), markup(2))
        self.assertEqual([], novels.search(src, page=2))
        entry, = novels.search(src, page=2)
        self.assertTrue(entry['has_next'])
        self.assertEqual(entry['latest'], '1 篇')
        _, toc, root = novels.book_info(src, entry)
        row, = novels.chapters(src, toc, root)
        self.assertEqual(row['title'], '故事')
        self.assertTrue(toc.endswith('/tales/p/2'))
        with self.assertRaises(ValueError):
            novels.book_info(src, {'url': toc + '?x=1'})

    def test_unreachable_remote_does_not_count_as_connected_static_selection(self):
        src = novels.BUILTINS['luxun']
        self.request.side_effect = ValueError('连接或读取来源超时，请稍后重试')
        result = novels.test(src, '呐喊')
        self.assertEqual(('failed', '详情'), (result['level'], result['stage']))

    def test_licensed_author_index_and_per_story_rights_must_agree(self):
        src = novels.BUILTINS['rhapsodist']
        author = 'Alexander Paul Willging'
        base = src['url'] + '2012/11/22/'
        credit = '<a href="http://creativecommons.org/licenses/by-nc-sa/3.0">CC</a>'
        catalog = ('<div class="entry-content"><p><a href="' + base + 'flashfic-1">First Story</a>'
                   '<a href="' + base + 'flashfic-2">Unapproved</a>'
                   '<a href="https://example.org/2012/11/22/flashfic-3">Other</a></p>' + credit + '</div>')
        story = ('<article><div class="entry-content"><p>' + author + '</p><p>' + 'A short story. ' * 40
                 + '</p><div class="sharedaddy">分享按钮</div>' + credit + '</div></article>')
        self.responses(catalog, story, story.replace('by-nc-sa', 'by-nd'))
        item, = novels.search(src, 'First Story')
        self.assertEqual(item['url'], base + 'flashfic-1/')
        _, toc, doc = novels.book_info(src, item)
        row, = novels.chapters(src, toc, doc)
        self.assertNotIn('分享按钮', novels.content(src, row['url']))
        with self.assertRaisesRegex(ValueError, '许可'):
            novels.content(src, row['url'])
        with self.assertRaises(ValueError):
            novels.content(src, base + 'flashfic-2/')

    def test_goldman_excludes_external_publications_and_preserves_legal_notice(self):
        src = novels.BUILTINS['goldman']
        license_link = '<a href="http://creativecommons.org/licenses/by-nc-nd/3.0/us/">CC</a>'
        self.responses('<main><div class="story"><p class="story">Reunion</p><p class="storyLink">'
                       '<a href="Reunion.html">Read</a><a href="https://other.example/other.html">外站</a>'
                       '<a href="Other.html">未核对</a></p></div>' + license_link + '</main>',
                       '<div id="story-container"><div id="story-legalese">David W. Goldman' + license_link
                       + '</div><p>Reunion</p><p>' + 'Test sentence. ' * 20 + '</p><p>End</p></div>')
        _, toc, tree = novels.book_info(src, novels.search(src)[0])
        row, = novels.chapters(src, toc, tree)
        self.assertEqual('Reunion', row['title'])
        text = novels.content(src, row['url'])
        self.assertIn('David W. Goldman', text)
        self.assertIn('Reunion', text)
        self.assertIn('https://creativecommons.org/licenses/by-nc-nd/3.0/us/', text)

    def test_confirmation_screen_is_not_a_story(self):
        src = novels.BUILTINS['libershelf']
        self.responses('<article><div class="r-text">请登录后阅读完整内容。</div></article>')
        with self.assertRaisesRegex(ValueError, '访问提示'):
            novels.content(src, src['url'] + 'du/1-a/1')

    def test_text_health_probe_reads_first_chapter_not_the_copyright_preface(self):
        src = novels.BUILTINS['genpaku']
        self.responses(('(c) Sample 版権表示\n\n   1.\nSample text.\n   2.\nPart two.').encode())
        with patch.object(novels, 'content', wraps=novels.content) as opened:
            result = novels.test(src, '时间机器')
            self.assertEqual('readable', result['level'])
            self.assertTrue(opened.call_args.args[1].endswith('?part=1'))

    def test_cantonese_collects_verified_originals_without_repeated_african_versions(self):
        src = novels.BUILTINS['hambaanglaang']
        path = '/storybooks-hbl/stories/yue/'
        credit = ('<div id="colophon"><h5><span class="colophon-heading">Written by:</span>作者</h5>'
                  '<h5><a target="_blank" href="https://hambaanglaang.hk/">项目</a></h5>'
                  '<a rel="license" href="https://creativecommons.org/licenses/by/4.0/">CC</a></div>')
        contents = ('<div id="text02"><div class="def"><h3>粤文第一段</h3></div>'
                    '<div class="l1"><h3>备用语言</h3></div></div>'
                    '<div id="text03"><div class="def"><h3>第二段</h3></div></div>')
        self.responses(f'<div><a href="{path}00001/">故事</a><a href="{path}p00011/">重复译本</a></div>',
                       contents + credit, contents + credit.replace('by/4.0', 'by-nc/3.0'))
        _, toc, root = novels.book_info(src, novels.search(src)[0])
        story, = novels.chapters(src, toc, root)
        output = novels.content(src, story['url'])
        self.assertIn('粤文第一段\n\n第二段', output)
        self.assertNotIn('备用语言', output)
        with self.assertRaisesRegex(ValueError, '声明'):
            novels.content(src, story['url'])
        with self.assertRaises(ValueError):
            novels.content(src, src['url'] + 'p00011/')

    def test_cree_translation_reviews_both_collection_and_story_license(self):
        src = novels.BUILTINS['little-cree']
        entry, = novels.search(src, '小狐狸')
        body = '# 小狐狸\n##\n小狐狸走过树林。\n##\n* License: [CC BY-NC-SA]\n* Text: Author\n* Language: zh'
        self.responses('Little Cree Books https://creativecommons.org/licenses/by-nc-sa/3.0/',
                       body, body.replace('[CC BY-NC-SA]', '[CC-BY]'), 'Little Cree Books')
        _, toc, items = novels.book_info(src, entry)
        last = novels.chapters(src, toc, items)[-1]
        self.assertIn('小狐狸走过树林', novels.content(src, last['url']))
        with self.assertRaisesRegex(ValueError, '许可'):
            novels.content(src, last['url'])
        with self.assertRaisesRegex(ValueError, '许可'):
            novels.book_info(src, entry)

    def test_pratham_uses_matching_public_numbers_and_never_a_remote_download_url(self):
        src = novels.BUILTINS['pratham']
        item, = novels.search(dict(src, _category='英文'))
        index = ('0001 | [Sample](https://storyweaver.org.in/stories/9-sample) '
                 '| [CC-BY](https://creativecommons.org/licenses/by/4.0/)')
        entries = [dict(path='en/0001_first.md', name='0001_first.md', type='file',
                        download_url='https://other.example/redirect'),
                   dict(path='hi/0002_second.md', name='0002_second.md', type='file'),
                   dict(path='en/0003_third.md', name='0003_third.md', type='file')]
        more = '\n' + index.replace('0001', '0002') + '\n' + index.replace('0001', '0003').replace('CC-BY', 'CC-BY-NC')
        self.responses(index + more, json.dumps(entries), index,
                       '# Sample\n##\nStory.\n##\n* License: [CC-BY]\n* Text: Writer\n* Language: en')
        _, toc, listing = novels.book_info(src, item)
        row, = novels.chapters(src, toc, listing)
        self.assertEqual(row['url'], src['url'] + 'en/0001_first.md')
        self.assertEqual('Sample', row['title'])
        novels.book_info(src, item)
        self.assertTrue(novels.content(src, row['url']).startswith('Story.'))
        self.assertEqual(1, sum('api.github.com' in call.args[1] for call in self.request.call_args_list))
        with self.assertRaises(ValueError):
            novels.content(src, row['url'].replace('pb-source', 'global-asp'))

    def test_wiki_single_page_uses_real_section_ids_and_keeps_resume_keys(self):
        from inkdesk import novel_wiki_literature
        self.enterContext(patch.dict(novel_wiki_literature._recent, {}, clear=True))
        src = novels.WIKI
        item, = novels.search(src, '伊娑菩喻言')
        page = fixture('<div id="mw-content-text"><div class="mw-parser-output">'
                       '<div class="mw-heading"><h2 id="序">序</h2></div><p>序文</p>'
                       '<div class="mw-heading"><h2 id="故事">故事</h2></div><p>寓言正文</p>'
                       '<div class="mw-heading"><h2 id="校註">校註</h2></div><ol><li>附注</li></ol>'
                       '<div class="licenseContainer">Public domain</div></div></div>')
        with patch.object(novels, '_wiki', return_value=page) as fetch:
            _, toc, node = novels.book_info(src, item)
            first, last = novels.chapters(src, toc, node)
            self.assertEqual(['序', '故事'], [first['title'], last['title']])
            self.assertEqual(first['url'], toc + '?section=%E5%BA%8F')
            self.assertIn('序文', novels.content(src, first['url']))
            self.assertNotIn('附注', novels.content(src, last['url']))
            with self.assertRaisesRegex(ValueError, '分节'):
                novels.content(src, toc + '?section=other')
            def disabled():
                raise ValueError('已停用')
            with self.assertRaisesRegex(ValueError, '停用'):
                novels.content(dict(src, _guard=disabled), first['url'])
            fetch.assert_called_once_with(src, toc)

    def test_wiki_proofread_pages_and_foreword_are_scoped(self):
        from inkdesk import novel_wiki_literature
        self.enterContext(patch.dict(novel_wiki_literature._recent, {}, clear=True))
        src = novels.WIKI
        single = novels.search(src, '背影')[0]['url']
        article = ('<div id="mw-content-text"><div class="mw-parser-output">'
                   '<div class="prp-pages-output"><p>校对过的正文</p></div>'
                   '<div class="licenseContainer">Public domain</div></div></div>')
        single_chapter, = novels.chapters(src, single, fixture(article))
        self.assertEqual(single_chapter['url'], single)
        self.assertTrue(novels.content(src, single).startswith('校对过的正文'))
        with self.assertRaises(ValueError):
            novels.content(src, single + '/第一章')
        with self.assertRaisesRegex(ValueError, '权利'):
            novels.chapters(src, single, fixture(article.replace('licenseContainer', 'unverified')))
        toc = novels.search(src, '呼兰河传')[0]['url']
        doc = fixture(f'<div id="mw-content-text"><a href="{toc}/尾聲">尾声</a>'
                      f'<a href="{toc}/第一章">第一章</a><a href="{toc}/序">未收录</a></div>')
        self.assertEqual(['第一章', '尾声'], [r['title'] for r in novels.chapters(src, toc, doc)])

    def test_readao_home_and_book_need_separate_grants_and_matching_sections(self):
        src = novels.BUILTINS['readao']
        footer = ('<footer><p>作品采用 <a href="https://creativecommons.org/licenses/by-nc/4.0/deed.zh-hans">'
                  'CC BY-NC 4.0</a> 欢迎非商业分享</p></footer>')
        catalog = ('<main><section><h2>小说与其他</h2><a href="/books/door"><span>甲</span>'
                   '<p>门</p><p>约两万字</p></a><a href="https://other.example.org/books/evil"><span>乙</span>'
                   '<p>外域</p></a></section></main>' + footer)
        toc = ('<main><h1>门</h1><details data-article="true"><summary><span>第一篇</span>'
               '<span>起始</span></summary><a class="toc-link" href="/books/door/articles/01/sections/01">'
               '<span>第一节</span><span>清晨</span></a></details>'
               '<p>本作品采用 CC BY-NC 4.0 许可，允许署名、非商业转载、复制和改编。</p></main>' + footer)
        article = ('<a href="/books/door">目录</a><main><header><h1>清晨</h1></header>'
                   '<article class="prose-reader"><p>' + '清晨开始。' * 12 + '</p><script>ignored</script></article>'
                   '<nav>下一节</nav></main>')
        self.responses(catalog, toc, article, article.replace('清晨</h1>', '夜晚</h1>'),
                       toc.replace('本作品采用', '未授权'), toc.replace('door/articles', 'other/articles'))
        item, = novels.search(src, '甲')
        self.assertEqual(item['title'], '门')
        self.assertFalse(novels.search(dict(src, _category='汉末无名录')))
        _, url, root = novels.book_info(src, item)
        chapter, = novels.chapters(src, url, root)
        self.assertIn('第一篇 起始', chapter['title'])
        body = novels.content(src, chapter['url'])
        self.assertIn('《门》 · 甲', body)
        self.assertNotIn('下一节', body)
        self.assertNotIn('ignored', body)
        with self.assertRaisesRegex(ValueError, '目录内'):
            novels.content(src, chapter['url'] + '5')
        with self.assertRaisesRegex(ValueError, '不一致'):
            novels.content(src, chapter['url'])
        with self.assertRaisesRegex(ValueError, '许可'):
            novels.book_info(src, item)
        with self.assertRaisesRegex(ValueError, '本书'):
            novels.book_info(src, item)

    def test_readao_home_license_and_paging_before_read(self):
        src = novels.BUILTINS['readao']
        books = ''.join(f'<a href="/books/b{i}"><span>作者</span><p>书{i}</p><p>字数</p></a>' for i in range(25))
        home = '<main><section><h2>小说与其他</h2>' + books + '</section></main>'
        footer = ('<footer><p>作品采用 <a href="https://creativecommons.org/licenses/by-nc/4.0/deed.zh-hans">'
                  'CC BY-NC 4.0</a> 非商业分享</p></footer>')
        self.responses(home, home + footer)
        with self.assertRaisesRegex(ValueError, '许可'):
            novels.search(src)
        first = novels.search(src)
        last = novels.search(src, page=2)
        self.assertEqual((len(first), len(last)), (24, 1))
        self.assertTrue(first[0]['has_next'])
        self.assertFalse(last[0]['has_next'])
        self.assertNotIn(last[0]['url'], {row['url'] for row in first})

    def test_author_collection_uses_one_credited_record_and_rejects_changed_identity(self):
        src = novels.BUILTINS['sangeng']
        item, = novels.search(src, '希臘公主')
        self.assertIsNone(item['finished'])
        self.assertTrue(all(r['finished'] is None for r in novels.search(dict(src, _category='中断'))))
        self.assertTrue(all(r['finished'] for r in novels.search(dict(src, _category='完稿'))))
        meta = dict(id=novel_sangeng._COLLECTION, gated=False, private=False, cardData={'license': 'cc-by-4.0'})
        book = dict(title=item['title'], author=item['author'], year=2024, status='未完',
                    text='卷首原文。\n第一章 起点\n多行正文。\n另一段。\n第三章 终点\n第三章的内容。')
        result = dict(rows=[dict(row_idx=8, truncated_cells=[], row=book)])
        self.responses(json.dumps(meta), json.dumps(result), json.dumps(meta),
                       json.dumps(result).replace('"row_idx": 8', '"row_idx": 6'),
                       json.dumps(meta), json.dumps(result).replace('"truncated_cells": []', '"truncated_cells": ["text"]'),
                       json.dumps(dict(meta, gated='auto')), json.dumps(dict(meta, cardData={'license': 'none'})),
                       json.dumps(meta), json.dumps(dict(rows=[dict(row_idx=8, truncated_cells=[],
                                                                   row=dict(book, author='乙'))])))
        _, url, root = novels.book_info(src, item)
        rows = novels.chapters(src, url, root)
        self.assertEqual([r['title'] for r in rows], ['第一章 起点', '第三章 终点'])
        self.assertIn('offset=8&length=1', self.request.call_args_list[1].args[1])
        first = novels.content(src, rows[0]['url'])
        self.assertTrue(first.startswith('卷首原文。'))
        self.assertIn('睡半夜怎麼三更', first)
        self.assertIn('CC BY 4.0', first)
        self.assertNotIn('第三章', first)
        self.assertEqual(self.request.call_count, 2)
        for why in ('完整', '完整', '许可', '许可', '作者'):
            with self.assertRaisesRegex(ValueError, why):
                novels.book_info(src, item)
        with self.assertRaises(ValueError):
            novels.content(src, url.replace('train/8', 'train/9') + '?part=0')
        self.assertEqual(self.request.call_count, 10)

    def test_eltec_checks_language_path_author_and_real_multichapter_edition(self):
        src = novels.BUILTINS['eltec']
        path = 'https://raw.githubusercontent.com/COST-ELTeC/ELTeC-eng/master/level1/ENG18652_Carroll.xml'
        row = (f'<tr><td><a href="ENG18652.html">ENG18652</a><a href="{path}">XML</a></td>'
               '<td>eltec-1</td><td/><td/><td/><td>1865 (T2)</td><td>Alice</td><td>Carroll (1832-1898)</td></tr>')
        wrong = row.replace('ENG18652', 'ENG18651').replace('ELTeC-eng', 'ELTeC-fra')
        late = row.replace('ENG18652', 'ENG18650').replace('1898', '1998')
        other = row.replace('ENG18652', 'ENG18653').replace('_Carroll', '_Carroll%2F..%2Fother')
        table = '<table>' + row + wrong + late + other + '</table>'
        xml = ('<TEI xmlns="http://www.tei-c.org/ns/1.0" xml:id="ENG18652"><teiHeader><fileDesc>'
               '<titleStmt><respStmt><name>校订甲</name></respStmt></titleStmt>'
               '<publicationStmt><availability><licence target="https://creativecommons.org/licenses/by/4.0/"/>'
               '</availability></publicationStmt></fileDesc></teiHeader><text><body><div type="group">'
               '<div type="chapter"><head>第一章</head><p>小<hi>说</hi>正文<note>注释</note>结尾</p></div>'
               '<div type="chapter"><p/></div><div type="chapter"><p>第二章内容</p></div>'
               '</div></body></text></TEI>')
        self.responses(table, xml, xml.replace('ENG18652', 'ENG18653'), xml.replace('/by/', '/by-nc/'),
                       '<!DOCTYPE TEI>' + xml, xml.replace('第二章内容', ''))
        item, = novels.search(src, '爱丽丝梦游仙境')
        self.assertEqual([r['title'] for r in novels.search(src)], ['Alice'])
        _, toc, node = novels.book_info(src, item)
        chapters = novels.chapters(src, toc, node)
        self.assertEqual(len(chapters), 2)
        text = novels.content(src, chapters[0]['url'])
        self.assertTrue(text.startswith('小说正文结尾'))
        self.assertNotIn('注释', text)
        self.assertIn('校订甲', text)
        self.assertEqual(self.request.call_args_list[1].args[1], path)
        for why in ('书号', '许可', '书号', '多个有效'):
            with self.assertRaisesRegex(ValueError, why):
                novels.book_info(src, item)
        with self.assertRaises(ValueError):
            novels.content(src, toc.replace('/eng/', '/out/') + '?part=0')
        self.assertEqual(self.request.call_count, 6)

    def test_mimo_only_curated_cc0_books_includes_letters_and_does_not_publish_index_keys(self):
        src = novels.BUILTINS['mimotext']
        licence = 'https://creativecommons.org/publicdomain/zero/1.0/deed.en'
        meta = ('filename\ttitle\tau-name\tfirsted-yr\tcopyright_status\n'
                f'Voltaire_Amabed\tLetters\tVoltaire\t1769\t{licence}\n'
                f'Other\tOutside\tAnother\t1769\t{licence}\nVoltaire_Jenni\tPrivate\tVoltaire\t1775\tprivate\n')
        doc = ('<TEI xmlns="http://www.tei-c.org/ns/1.0" xml:id="Voltaire_Amabed"><teiHeader><fileDesc>'
               f'<publicationStmt><availability><licence target="{licence}"/></availability></publicationStmt>'
               '</fileDesc></teiHeader><text><body><div type="letter"><p>第一封正文。</p></div>'
               '<div type="letter"><p>第二封正文。</p></div></body></text></TEI>')
        self.responses(meta, doc)
        item, = novels.search(dict(src, _category='伏尔泰'))
        self.assertFalse(novels.search(dict(src, _category='狄德罗')))
        self.assertFalse(any(k.startswith('_') for k in item))
        _, toc, node = novels.book_info(src, item)
        chapters = novels.chapters(src, toc, node)
        self.assertEqual(chapters[1]['title'], '第 2 封信')
        self.assertIn('CC0', novels.content(src, chapters[1]['url']))
        with self.assertRaises(ValueError):
            novels.book_info(src, dict(item, url=item['url'].replace('Voltaire_Amabed', 'Other')))
        self.assertEqual(self.request.call_count, 2)

    def test_conha_requires_intersection_of_rights_catalog_and_version_grant(self):
        src = novels.BUILTINS['conha19']
        rights = ('cligs-idno,author,title,year of first publication,copyright\n'
                  'nh0001,甲,历史故事,1842,open domain\nnh0002,乙,受保护版本,1843,ancillary\n'
                  'nh0003,丙,未收录版本,1844,open domain\nnh0004,丁,错版,1845,open domain\n')
        table = ('idno,year,country,subgenre-theme\nnh0001,1842,Cuba,novela histórica\n'
                 'nh0002,1843,Argentina,novela histórica\nnh0004,1846,Mexico,novela histórica\n')
        doc = ('<TEI xmlns="http://www.tei-c.org/ns/1.0"><teiHeader><fileDesc>'
               '<publicationStmt><availability status="free"><p>This work is in the public domain. '
               '<ref target="https://creativecommons.org/publicdomain/mark/1.0/deed.de">Public Domain Mark</ref>'
               '</p></availability><idno type="cligs">nh0001</idno></publicationStmt></fileDesc></teiHeader>'
               '<text><body><div type="chapter"><p>第一章正文。</p></div><div type="chapter"><p>第二章正文。</p></div>'
               '</body></text></TEI>')
        self.responses(rights, table, doc, doc.replace('status="free"', 'status="restricted"'))
        item, = novels.search(src)
        self.assertEqual(item['title'], '历史故事')
        self.assertFalse(novels.search(dict(src, _category='墨西哥')))
        self.assertEqual(len(novels.search(dict(src, _category='古巴'))), 1)
        _, toc, node = novels.book_info(src, item)
        second = novels.chapters(src, toc, node)[1]
        self.assertIn('Public Domain Mark', novels.content(src, second['url']))
        with self.assertRaisesRegex(ValueError, '公有领域'):
            novels.book_info(src, item)
        with self.assertRaises(ValueError):
            novels.content(src, second['url'].replace('nh0001.xml', 'nh0002.xml'))
        self.assertEqual(self.request.call_count, 4)

    def test_dibilit_tree_edition_and_nested_chapters(self):
        import hashlib
        src = novels.BUILTINS['dibilit']
        document = (
            '<TEI xmlns="http://www.tei-c.org/ns/1.0"><teiHeader><fileDesc>'
            '<titleStmt><title type="main">Märchen</title>'
            '<author><persName><forename>Hans</forename><surname>Andersen</surname></persName></author>'
            '<editor><persName>编者</persName></editor></titleStmt>'
            '<publicationStmt><publisher><orgName role="project">Deutsches Textarchiv</orgName></publisher>'
            '<availability><licence target="https://creativecommons.org/licenses/by-sa/4.0/deed.de"/>'
            '</availability></publicationStmt></fileDesc></teiHeader>'
            '<text><body><div type="chapter"><head>上卷</head>'
            '<div type="chapter"><head>一</head><p>第一篇</p></div>'
            '<div type="chapter"><head>二</head><p>第二篇</p></div>'
            '</div></body></text></TEI>').encode()
        oid = hashlib.sha1(f'blob {len(document)}\0'.encode() + document, usedforsecurity=False).hexdigest()
        item = dict(path='data/sagen_maerchen/andersen_maerchen_1900.txt.xml', size=len(document), sha=oid,
                    mode='100644', type='blob')
        tree = [item, dict(item, path='metadata/dtabf-header/roman/other_book_1810.txt.xml'),
                dict(item, path='data/roman/huber_luise_1796.txt.xml'),
                dict(item, path='data/sagen_maerchen/other_book_1810.txt.xml'),
                dict(item, path='data/roman/outside_link_1880.txt.xml', mode='120000'),
                dict(item, path='data/roman/invalid_size_1880.txt.xml', size=9_000_000)]
        self.responses(json.dumps(dict(tree=tree, truncated=True)), json.dumps(dict(tree=tree, truncated=False)),
                       document, document.replace(b'Hans', b'Jack'))
        with self.assertRaisesRegex(ValueError, '完整目录'):
            novels.search(src)
        entry, = novels.search(src)
        self.assertEqual(novels.search(src, '安徒生'), [entry])
        self.assertEqual(novels.search(src, 'Maerchen'), [entry])
        self.assertFalse(novels.search(dict(src, _category='小说')))
        self.assertFalse(any(k.startswith('_') for k in entry))
        info, toc, node = novels.book_info(src, entry)
        self.assertEqual(info['author'], 'Hans Andersen')
        chapters = novels.chapters(src, toc, node)
        self.assertEqual([r['title'] for r in chapters], ['上卷 · 一', '上卷 · 二'])
        content = novels.content(src, chapters[1]['url'])
        self.assertIn('第二篇', content)
        self.assertIn('编者', content)
        self.assertIn('CC BY-SA 4.0', content)
        self.assertNotIn('第一篇', content)
        with self.assertRaisesRegex(ValueError, '文件版本'):
            novels.book_info(src, entry)
        with self.assertRaises(ValueError):
            novels.content(src, chapters[1]['url'].replace('sagen_maerchen', 'roman'))
        self.assertEqual(self.request.call_count, 4)
        restricted = document.replace(b'by-sa/4.0/', b'by-sa/3.0/')
        changed = dict(item, sha=hashlib.sha1(f'blob {len(restricted)}\0'.encode() + restricted,
                                             usedforsecurity=False).hexdigest())
        novel_index._indexes.clear()
        self.responses(json.dumps(dict(tree=[changed], truncated=False)), restricted)
        with self.assertRaisesRegex(ValueError, '许可'):
            novels.book_info(src, entry)
