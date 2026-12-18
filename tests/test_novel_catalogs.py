"""光猫网络书源的程序内路由、章节归属、备份兼容和启用状态。"""
import json
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch

from inkdesk import novel_sources as novels, online_schema, source_import, source_rules


class NovelCatalogTests(unittest.TestCase):
    def test_upgrade_and_restore_keep_book_source_identity(self):
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)')
            db.execute('CREATE TABLE novel_sources(id TEXT PRIMARY KEY,data TEXT NOT NULL,priority INTEGER NOT NULL)')
            original = json.dumps(dict(novels.WIKI,enabled=True),ensure_ascii=False)
            db.execute("INSERT INTO novel_sources VALUES('wikisource',?,77)",(original,))
            online_schema.create_tables(db)
            source_import.create_tables(db)
            self.assertEqual((original,77),db.execute(
                "SELECT data, priority FROM novel_sources WHERE id='wikisource'").fetchone())
            self.assertEqual(len(novels.BUILTINS),db.execute('SELECT COUNT(*) FROM novel_sources').fetchone()[0])
            self.assertEqual(1,db.execute("SELECT SUM(json_extract(data,'$.enabled')) FROM novel_sources").fetchone()[0])
            self.assertEqual(78,db.execute(
                "SELECT MIN(priority) FROM novel_sources WHERE id!='wikisource'").fetchone()[0])
            online_schema.validate(db)
            online_schema.restore(db)
            for key, raw in db.execute('SELECT id,data FROM novel_sources'):
                self.assertEqual(json.loads(raw),dict(novels.BUILTINS[key],enabled=False))

    def test_wiki_numerals_nested_text_and_scoped_paths(self):
        url = novels.search(novels.WIKI,'说岳全传')[0]['url']
        doc = source_rules.document(('<div id="mw-content-text">'+''.join(
            f'<a href="{url}/{n}">{n}</a>' for n in ('第一二〇回','第十回','第二回','第一回','第一〇一回','第一回','读后感','第8回?x=1'))
            +'</div>').encode())
        rows=novels.chapters(novels.WIKI,url,doc)
        self.assertEqual([r['title'] for r in rows],['第一回','第二回','第十回','第一〇一回','第一二〇回'])
        chapter=source_rules.document(('<div id="mw-content-text"><div class="mw-parser-output">'
            '<div class="prose"><p>'+'测试正文'*50+'</p></div></div></div>').encode())
        with patch.object(novels,'_wiki',return_value=chapter):
            self.assertEqual(novels.content(novels.WIKI,rows[0]['url']),'测试正文'*50)
            with self.assertRaises(ValueError):
                novels.content(novels.WIKI,url+'/第一回/其他页面')
        self.assertEqual(novels.search(novels.WIKI,'三國演義')[0]['url'],'https://zh.wikisource.org/wiki/三國演義')

    def test_libershelf_search_and_read(self):
        src=novels.BUILTINS['libershelf']
        address=src['url']+'shu/42-book'
        with patch('inkdesk.comic_net_sources.request',side_effect=[
            '<section><a class="best-t" href="/zh-hans/shu/42-book"><h3>样书</h3></a>'
            '<span class="t-sm muted">作者 · 明</span></section>'.encode(),
            '<div class="toc-list"><a class="nm" href="/zh-hans/du/42-book/1">第一章</a>'
            '<a class="nm" href="/zh-hans/du/42-another/2">其他书</a></div>'.encode(),
            '<article><div class="r-text"><p>文本</p></div><span class="attr">原站署名</span></article>'.encode()
        ]) as fetch:
            item=novels.search(src,'样书')[0]
            self.assertEqual((item['url'],item['author']),(address,'作者'))
            self.assertIn('sousuo?q=',fetch.call_args.args[1])
            _, toc, root=novels.book_info(src,item)
            rows=novels.chapters(src,toc,root)
            self.assertEqual(len(rows),1)
            self.assertEqual(novels.content(src,rows[0]['url']),'文本\n原站署名')
            with self.assertRaises(ValueError):
                novels.content(src,'https://not-the-site.example.com/zh-hans/du/42-book/1')

    def test_aozora_uses_card_and_decodes_japanese(self):
        src=novels.BUILTINS['aozora']
        item=novels.search(src,'银河铁道')[0]
        card=b'<div><a href="./files/abc.html">XHTML</a></div>'
        post=('<?xml version="1.0" encoding="Shift_JIS"?><html><body><div class="main_text">'
              '<p>銀河<ruby>鉄道<rt>てつどう</rt></ruby></p></div></body></html>').encode('cp932')
        with patch('inkdesk.comic_net_sources.request',side_effect=[card,card,post]):
            _, toc, doc=novels.book_info(src,item)
            key=novels.chapters(src,toc,doc)[0]['url']
            self.assertEqual(key,item['url'])
            self.assertEqual(novels.content(src,key),'銀河鉄道')

    def test_collection_drops_navigation_and_other_books(self):
        src=novels.BUILTINS['luxun']
        item=novels.search(src,'呐喊')[0]
        doc=source_rules.document(('<table><tr><td class="tt3"><a href="001.htm">下一篇</a></td>'
            '<td><a href="002.htm">故乡</a><a href="../04/001.htm">其他作品</a></td></tr></table>').encode())
        rows=novels.chapters(src,item['url'],doc)
        self.assertEqual([r['title'] for r in rows],['故乡'])
        self.assertFalse(novels.search(src,'鲁迅',page=2))
        with self.assertRaises(ValueError):
            novels.content(src,src['url']+'03/000.htm')
