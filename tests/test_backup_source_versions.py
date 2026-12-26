"""跨版本来源只接受已知内置定义或规范的自定义标识，避免误接入陌生站点。"""
from contextlib import closing
import json
import sqlite3
import unittest
from uuid import uuid4

from inkdesk import comic_network, online_schema
from inkdesk.backup_validation import canonical_uuid


class RestoredSourceTests(unittest.TestCase):
    def test_custom_id_must_match_canonical_representation(self):
        value = str(uuid4())
        self.assertTrue(canonical_uuid(value))
        for item in (None, 1, '', 'unavailable', '{' + value + '}', value.replace('-', '')):
            with self.subTest(item=item):
                self.assertFalse(canonical_uuid(item))

    def test_unknown_novel_reports_version_without_accepting_rules(self):
        with closing(sqlite3.connect(':memory:')) as db:
            online_schema.create_tables(db)
            db.execute("INSERT INTO novel_sources VALUES('new-project','{}',100)")
            with self.assertRaisesRegex(ValueError, '小说来源.*书库版本'):
                online_schema.validate(db)

    def test_unknown_comic_reports_version_without_accepting_rules(self):
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE comic_sources(id TEXT, data TEXT)')
            db.execute("INSERT INTO comic_sources VALUES('new-comic','{}')")
            with self.assertRaisesRegex(ValueError, '漫画来源.*书库版本'):
                comic_network.restore_network(db)

    def test_modified_builtin_stays_rejected(self):
        with closing(sqlite3.connect(':memory:')) as db:
            online_schema.create_tables(db)
            key, raw = db.execute('SELECT id,data FROM novel_sources LIMIT 1').fetchone()
            changed = dict(json.loads(raw), url='https://example.org/')
            db.execute('UPDATE novel_sources SET data=? WHERE id=?', (json.dumps(changed), key))
            with self.assertRaisesRegex(ValueError, '数据与规则不一致'):
                online_schema.validate(db)
