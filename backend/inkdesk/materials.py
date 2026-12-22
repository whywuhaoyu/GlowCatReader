"""分类、目录和独立正文；目录操作不改变原件及题目来源。"""
import hashlib
import json
import mimetypes
import os
import tempfile
from pathlib import Path
from fastapi import HTTPException
from . import documents
from .store import atomic_json, now, uid


VIDEO_FORMATS = {'.mp4', '.webm', '.m4v', '.mov', '.avi', '.mkv', '.wmv', '.ogv'}


def title(value):
    value = value.strip()
    if not value:
        raise ValueError('请输入名称')
    return value


class Materials:
    def __init__(self, store, batches):
        self.store, self.batches = store, batches

    @staticmethod
    def require_category(db, category_id, domain='learning'):
        if category_id is not None and not db.execute('SELECT 1 FROM categories WHERE id=? AND domain=?', (category_id, domain)).fetchone():
            raise ValueError('分类不存在，请刷新后重试')

    @staticmethod
    def paths(db, domain='learning'):
        categories = {row['id']: dict(row) for row in db.execute(
            'SELECT id,parent_id,name,position,created_at,updated_at FROM categories WHERE domain=?', (domain,))}
        result = {}
        for key in categories:
            path, seen, current = [], set(), key
            while current:
                if current in seen or current not in categories:
                    raise ValueError('分类层级无效，请检查数据')
                seen.add(current)
                row = categories[current]
                path.append(row['name'])
                current = row['parent_id']
            result[key] = list(reversed(path))
        return categories, result

    @staticmethod
    def descendants(categories, key):
        selected = {key}
        while True:
            expanded = selected | {item['id'] for item in categories.values() if item['parent_id'] in selected}
            if expanded == selected:
                return selected
            selected = expanded

    def categories(self, db=None, *, domain='learning'):
        if db is None:
            with self.store.transaction() as connection:
                return self.categories(connection, domain=domain)
        categories, _ = self.paths(db, domain)
        counts = {}
        query = ("SELECT category_id FROM books WHERE json_extract(data,'$.removed_at') IS NULL" if domain == 'books' else
                 'SELECT category_id FROM materials WHERE removed=0')
        for row in db.execute(query):
            current = row[0]
            while current:
                counts[current] = counts.get(current, 0) + 1
                current = categories[current]['parent_id']
        return [dict(row, count=counts.get(row['id'], 0)) for row in sorted(categories.values(), key=lambda row: (row['position'], row['created_at'], row['id']))]

    def category_save(self, request, category_id=None, *, domain='learning'):
        name = title(request.name)
        with self.store.transaction(request.generation) as db:
            self.require_category(db, request.parent_id, domain)
            categories, _ = self.paths(db, domain)
            if category_id:
                if category_id not in categories:
                    raise ValueError('分类不存在')
                if request.parent_id in self.descendants(categories, category_id):
                    raise ValueError('分类不能移动到自身或后代分类')
            if any(row['id'] != category_id and row['parent_id'] == request.parent_id and row['name'].casefold() == name.casefold() for row in categories.values()):
                raise ValueError('同一父分类下已存在同名分类')
            stamp = now()
            if category_id:
                db.execute('UPDATE categories SET parent_id=?,name=?,position=?,updated_at=? WHERE id=? AND domain=?', (request.parent_id, name, request.position, stamp, category_id, domain))
            else:
                category_id = uid()
                position = db.execute('SELECT COALESCE(MAX(position),-1)+1 FROM categories WHERE parent_id IS ? AND domain=?', (request.parent_id, domain)).fetchone()[0]
                db.execute('INSERT INTO categories(id,parent_id,name,position,created_at,updated_at,domain) VALUES(?,?,?,?,?,?,?)', (category_id, request.parent_id, name, position, stamp, stamp, domain))
            return next(row for row in self.categories(db, domain=domain) if row['id'] == category_id)

    @staticmethod
    def writing_internal_note_ids(db):
        excluded = set()
        for row in db.execute("SELECT value FROM meta WHERE key LIKE 'writing_project:%'"):
            try:
                project = json.loads(row[0])
            except (TypeError, ValueError):
                continue
            if project.get('context_note_id'):
                excluded.add(project['context_note_id'])
            for chapter in project.get('chapters', []):
                if chapter.get('note_id'):
                    excluded.add(chapter['note_id'])
        return excluded

    @staticmethod
    def item(row, paths):
        value = dict(row)
        value['removed'] = bool(value['removed'])
        value['category_path'] = paths.get(value['category_id'], [])
        return value

    def listing(self, category_id='all', kind='all', q='', removed=False, page=1, page_size=20):
        with self.store.read() as db:
            categories, paths = self.paths(db)
            selected = None
            if category_id not in ('all', 'unclassified'):
                self.require_category(db, category_id)
                selected = self.descendants(categories, category_id)
            writing_notes = self.writing_internal_note_ids(db)
            # 平时只读目录；用户明确搜索时同时匹配已保存的笔记正文，不打开媒体文件。
            rows = [self.item(row, paths) for row in db.execute('SELECT * FROM materials WHERE removed=?', (int(removed),))
                    if row['id'] not in writing_notes]
            query = q.strip().casefold()
            note_matches = {row[0] for row in db.execute('SELECT material_id,body FROM material_notes')
                            if query in row[1].casefold()} if query else set()
            rows = [row for row in rows if (kind == 'all' or row['kind'] == kind)
                    and (category_id != 'unclassified' or row['category_id'] is None)
                    and (selected is None or row['category_id'] in selected)
                    and (not query or query in row['title'].casefold() or query in '/'.join(row['category_path']).casefold()
                         or row['id'] in note_matches)]
            rows.sort(key=lambda row: (row['created_at'], row['id']), reverse=True)
            return {'items': rows[(page-1)*page_size:page*page_size], 'total': len(rows), 'page': page, 'page_size': page_size}

    def detail(self, material_id, db=None):
        if db is None:
            with self.store.transaction() as connection:
                return self.detail(material_id, connection)
        row = db.execute('SELECT * FROM materials WHERE id=?', (material_id,)).fetchone()
        if not row:
            raise ValueError('资料不存在')
        return self.item(row, self.paths(db)[1])

    def sources(self):
        with self.store.transaction() as db:
            return [{'id': row['id'], 'name': row['name'], 'pages': row['pages'], 'kind': 'pdf' if Path(row['path']).suffix.lower() == '.pdf' else 'text'}
                    for row in db.execute('SELECT id,name,path,pages FROM documents') if Path(row['path']).suffix.lower() in ({'.pdf'} | documents.TEXT_TYPES)]

    def managed_document(self, db, document_id):
        row = db.execute('SELECT * FROM documents WHERE id=?', (document_id,)).fetchone()
        if not row:
            raise ValueError('原文档不存在')
        file = (self.store.directory / row['path']).resolve()
        if not file.is_relative_to(self.store.directory / 'assets') or not file.is_file():
            raise ValueError('受管原件不存在或路径无效')
        return row, file

    def copy_document(self, db, file, *, expected_sha256=None):
        key = uid()
        folder = self.store.directory / 'assets' / key
        target = folder / ('source' + file.suffix.lower())
        digest = hashlib.sha256()
        with tempfile.TemporaryDirectory(prefix='document-', dir=self.store.root / 'runtime') as temporary:
            pending = Path(temporary) / target.name
            with file.open('rb') as source, pending.open('xb') as output:
                while block := source.read(1024 * 1024):
                    output.write(block)
                    digest.update(block)
                output.flush()
                os.fsync(output.fileno())
            if expected_sha256 is not None and digest.hexdigest() != expected_sha256:
                raise ValueError('文件在导入时发生变化，请重新扫描')
            pages = 0
            if file.suffix.lower() == '.pdf':
                from .imports import PDF_LOCK, pdfium
                with PDF_LOCK, pdfium.PdfDocument(pending) as pdf:
                    pages = len(pdf)
            db.execute('INSERT INTO documents(id,name,path,pages,sha256) VALUES(?,?,?,?,?)',
                       (key, file.name, target.relative_to(self.store.directory).as_posix(), pages, digest.hexdigest()))
            folder.mkdir()
            pending.rename(target)
        return key, target

    def note(self, material_id, request=None):
        with self.store.transaction(request.generation if request else None) as db:
            row = db.execute('SELECT body,revision,format FROM material_notes WHERE material_id=?', (material_id,)).fetchone()
            if not row:
                raise ValueError('笔记不存在')
            if request:
                if request.expected_revision != row['revision']:
                    raise HTTPException(409, '笔记已被其他操作保存，请保留当前正文后刷新核对')
                if request.body != row['body']:
                    db.execute('UPDATE material_notes SET body=?,revision=revision+1 WHERE material_id=?', (request.body, material_id))
                    db.execute('UPDATE materials SET updated_at=? WHERE id=?', (now(), material_id))
                    row = db.execute('SELECT body,revision,format FROM material_notes WHERE material_id=?', (material_id,)).fetchone()
            return dict(row)
