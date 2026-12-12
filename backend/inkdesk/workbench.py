"""本地阅读、来源笔记与 DeepTutor 任务投影；学习内容始终归当前数据代次。"""
import hashlib
import json
import logging
from pathlib import Path
import re
import threading
import time
from datetime import datetime, timezone
from urllib.parse import quote
from fastapi import HTTPException
from . import workbench_models as m
from .store import atomic_json, dumps, now, uid
from .assistant_engine import AssistantEngine
from .assistant_workbench import IndependentWorkbench
from .writing import WritingWorkspace


class Workbench(WritingWorkspace, IndependentWorkbench):
    def __init__(self, store, materials, *, ai=None, bridge=None, books=None):
        self.store, self.materials, self.books = store, materials, books
        self.bridge = bridge or AssistantEngine(store, ai)
        self.lock = threading.RLock()
        self.pending = {}
        self.closed = threading.Event()

    @staticmethod
    def _fingerprint(value):
        return hashlib.sha256(dumps(value).encode('utf-8')).hexdigest()

    def _repeat(self, db, request_id, payload):
        fingerprint = self._fingerprint(payload)
        old = db.execute('SELECT fingerprint,result FROM workbench_requests WHERE id=?', (request_id,)).fetchone()
        if old:
            if old['fingerprint'] != fingerprint:
                raise HTTPException(409, '本次操作标识已用于其他内容，请重新发起操作。')
            return fingerprint, json.loads(old['result'])
        return fingerprint, None

    @staticmethod
    def _remember(db, request_id, fingerprint, result):
        db.execute('INSERT INTO workbench_requests(id,fingerprint,result) VALUES(?,?,?)',
                   (request_id, fingerprint, dumps(result)))

    def _material(self, db, material_id, version=None):
        item = self.materials.detail(material_id, db)
        if item['removed'] or item['kind'] not in ('document', 'note'):
            raise ValueError('请打开一份未移除的 PDF 或笔记。')
        note, file, document = None, None, None
        if item['kind'] == 'note':
            note = dict(db.execute('SELECT * FROM material_notes WHERE material_id=?', (material_id,)).fetchone())
            current = hashlib.sha256(note['body'].encode('utf-8')).hexdigest()
            pages = 1
        else:
            document, file = self.materials.managed_document(db, item['document_id'])
            current, pages = document['sha256'], document['pages']
        if version is not None and current != version:
            raise HTTPException(409, '资料内容已变化，请保存当前输入并重新打开后再操作。')
        return item, current, pages, note, file

    def _snapshot(self, db, item, note):
        if note is None:
            return item['document_id']
        found = db.execute('SELECT document_id FROM note_snapshots WHERE material_id=? AND revision=?',
                           (item['id'], note['revision'])).fetchone()
        if found:
            return found[0]
        key = uid()
        folder = self.store.directory / 'assets' / key
        folder.mkdir()
        suffix = '.txt' if note['format'] == 'text' else '.md'
        file = folder / ('source' + suffix)
        encoded = note['body'].encode('utf-8')
        with file.open('xb') as handle:
            handle.write(encoded)
        atomic_json(folder / 'preview.json', {'kind': 'text', 'name': item['title'] + suffix, 'sheets': [],
                    'blocks': [{'index': index, 'kind': 'line', 'text': line, 'rows': [], 'images': [], 'warning': ''}
                               for index, line in enumerate(note['body'].splitlines(), 1)]})
        db.execute('INSERT INTO documents(id,name,path,pages,sha256) VALUES(?,?,?,0,?)',
                   (key, item['title'] + suffix, file.relative_to(self.store.directory).as_posix(),
                    hashlib.sha256(encoded).hexdigest()))
        db.execute('INSERT INTO note_snapshots(material_id,revision,document_id) VALUES(?,?,?)',
                   (item['id'], note['revision'], key))
        return key

    def _check_quote(self, note, file, page, selected):
        if note is not None:
            if page != 1:
                raise ValueError('笔记引用位置无效。')
            text = note['body']
        else:
            from .imports import PDF_LOCK, pdfium
            with PDF_LOCK, pdfium.PdfDocument(file) as pdf:
                if page < 1 or page > len(pdf):
                    raise ValueError('引用页码超出资料范围。')
                pdf_page = pdf[page - 1]
                try:
                    text_page = pdf_page.get_textpage()
                    try:
                        text = text_page.get_text_range()
                    finally:
                        text_page.close()
                finally:
                    pdf_page.close()
        compact = lambda value: re.sub(r'\s+', '', value)
        if not compact(text):
            raise ValueError('当前页没有可提取文字，仍可阅读原文；扫描件文字识别尚未接入。')
        if not compact(selected) or compact(selected) not in compact(text):
            raise ValueError('选文与该页原文不一致，请重新选择单页文字。')

    def recent(self):
        with self.store.read() as db:
            paths = self.materials.paths(db)[1]
            writing_notes = self.materials.writing_internal_note_ids(db)
            rows = db.execute('SELECT r.*,m.id AS existing FROM workbench_reading r JOIN materials m ON m.id=r.material_id '
                              'WHERE m.removed=0 ORDER BY r.updated_at DESC LIMIT 16').fetchall()
            reading = [{'material': self.materials.detail(row['material_id'], db), 'page': row['page'],
                        'zoom': row['zoom'], 'scroll': row['scroll'], 'updated_at': row['updated_at']}
                       for row in rows if row['material_id'] not in writing_notes][:8]
            notes = [self.materials.item(row, paths) for row in db.execute(
                "SELECT * FROM materials WHERE kind='note' AND removed=0 ORDER BY updated_at DESC LIMIT 20")
                if row['id'] not in writing_notes][:8]
            return {'reading': reading, 'notes': notes}

    def reading(self, material_id):
        with self.store.transaction() as db:
            item, version, pages, note, file = self._material(db, material_id)
            state = db.execute('SELECT page,zoom,scroll,updated_at FROM workbench_reading WHERE material_id=? AND version=?',
                               (material_id, version)).fetchone()
            annotations = [dict(row) for row in db.execute('SELECT * FROM workbench_annotations WHERE material_id=? AND version=? ORDER BY created_at',
                                                          (material_id, version))]
            return {'material': item, 'version': version, 'note_revision': note['revision'] if note else None,
                    'pages': pages, 'body': note['body'] if note else '',
                    'original_url': '/api/documents/' + quote(item['document_id'], safe='') + '/original' if file else None,
                    'state': dict(state) if state else m.ReadingState().model_dump(),
                    'annotations': annotations, 'notes': self.notes(material_id, db),
                    'questions': self.questions(material_id, 20, db),
                    'source_links': self.source_links(material_id, db)}

    @staticmethod
    def source_location(db, source):
        unit = source.get('location_unit')
        if unit not in ('page', 'chapter', 'position'):
            book_id = source.get('book_id')
            if book_id:
                book = db.execute('SELECT format FROM books WHERE id=?', (book_id,)).fetchone()
                unit = ('page' if book['format'] == 'pdf' else 'chapter') if book else 'position'
            else:
                unit = 'page'
        offset = source.get('offset')
        # 旧书籍摘录笔记没有单独保存偏移，摘录仍存在时从原记录恢复。
        if offset is None and source.get('book_id') and source.get('annotation_id'):
            row = db.execute("SELECT data FROM book_marks WHERE id=? AND book_id=? AND kind='annotation'",
                             (source['annotation_id'], source['book_id'])).fetchone()
            if row:
                offset = json.loads(row['data']).get('offset')
        return unit, offset

    @staticmethod
    def location_text(position, unit):
        if not position:
            return ''
        if unit == 'chapter':
            return '，章节位置 ' + str(position)
        if unit == 'position':
            return '，位置 ' + str(position)
        return '，第 ' + str(position) + ' 页'

    def source_links(self, note_id, db):
        links = []
        for row in db.execute('SELECT source FROM workbench_note_links WHERE note_id=? ORDER BY created_at,id', (note_id,)):
            source = json.loads(row['source'])
            question = self.question(source['question_id'], db) if source.get('question_id') else None
            material_id = source.get('material_id') if source.get('system') == 'InkDesk' else None
            if material_id and not db.execute('SELECT 1 FROM materials WHERE id=? AND removed=0', (material_id,)).fetchone():
                material_id = None
            book_id = source.get('book_id')
            if book_id and not db.execute("SELECT 1 FROM books WHERE id=? AND json_extract(data,'$.removed_at') IS NULL", (book_id,)).fetchone():
                book_id = None
            unit, offset = self.source_location(db, source)
            citations = [dict(citation, location_unit=citation.get('location_unit') or unit)
                         for citation in source.get('sources') or []]
            links.append(m.SourceLink(system=source['system'], scope=question['scope'] if question else '', material_id=material_id, book_id=book_id,
                         title=source.get('title') or '来源资料', version=source.get('version') or '',
                         page=source.get('page'), location_unit=unit, offset=offset, quote=source.get('quote') or '',
                         question_id=source.get('question_id'), sources=citations).model_dump())
        return links

    def save_reading(self, material_id, request):
        with self.store.transaction(request.generation) as db:
            _, version, pages, _, _ = self._material(db, material_id, request.version)
            if request.page > max(pages, 1):
                raise ValueError('阅读页码超出资料范围。')
            stamp = now()
            db.execute('INSERT INTO workbench_reading(material_id,version,page,zoom,scroll,updated_at) VALUES(?,?,?,?,?,?) '
                       'ON CONFLICT(material_id) DO UPDATE SET version=excluded.version,page=excluded.page,zoom=excluded.zoom,scroll=excluded.scroll,updated_at=excluded.updated_at',
                       (material_id, version, request.page, request.zoom, request.scroll, stamp))
            return {'page': request.page, 'zoom': request.zoom, 'scroll': request.scroll, 'updated_at': stamp}

    def annotate(self, material_id, request):
        with self.store.transaction(request.generation) as db:
            fingerprint, old = self._repeat(db, request.request_id, ['annotation', material_id, request.model_dump()])
            if old is not None:
                return old
            item, version, _, note, file = self._material(db, material_id, request.version)
            self._check_quote(note, file, request.page, request.quote)
            self._snapshot(db, item, note)
            result = m.Annotation(id=uid(), material_id=material_id, version=version, page=request.page,
                                  quote=request.quote, body=request.body, created_at=now()).model_dump()
            db.execute('INSERT INTO workbench_annotations(id,material_id,version,page,quote,body,created_at) VALUES(?,?,?,?,?,?,?)',
                       tuple(result[key] for key in ('id', 'material_id', 'version', 'page', 'quote', 'body', 'created_at')))
            self._remember(db, request.request_id, fingerprint, result)
            return result

    def notes(self, material_id, db=None):
        if db is None:
            with self.store.transaction() as connection:
                return self.notes(material_id, connection)
        paths = self.materials.paths(db)[1]
        return [self.materials.item(row, paths) for row in db.execute(
            'SELECT DISTINCT m.* FROM materials m JOIN workbench_note_links l ON l.note_id=m.id '
            'WHERE l.material_id=? AND m.removed=0 ORDER BY m.updated_at DESC', (material_id,))]

    def _put_note(self, db, title, body, category_id=None, target=None, expected=None):
        stamp = now()
        if target:
            item = self.materials.detail(target, db)
            note = db.execute('SELECT body,revision FROM material_notes WHERE material_id=?', (target,)).fetchone()
            if item['removed'] or note is None:
                raise ValueError('目标笔记不存在或已移除。')
            if expected is None or note['revision'] != expected:
                raise HTTPException(409, '目标笔记已变化，请保留当前整理内容并重新核对。')
            combined = note['body'] + ('\n\n' if note['body'] else '') + body
            if len(combined) > 10_000_000:
                raise ValueError('追加后的笔记超过 1000 万字符，请保存为新笔记。')
            db.execute('UPDATE material_notes SET body=?,revision=revision+1 WHERE material_id=?', (combined, target))
            db.execute('UPDATE materials SET updated_at=? WHERE id=?', (stamp, target))
            revision = note['revision'] + 1
        else:
            if not title.strip():
                raise ValueError('请输入笔记名称。')
            self.materials.require_category(db, category_id)
            target, revision = uid(), 0
            db.execute("INSERT INTO materials(id,kind,title,category_id,format,removed,created_at,updated_at) VALUES(?,'note',?,?,'markdown',0,?,?)",
                       (target, title.strip(), category_id, stamp, stamp))
            db.execute("INSERT INTO material_notes(material_id,body,revision,format) VALUES(?,?,0,'markdown')", (target, body))
        return {'material': self.materials.detail(target, db), 'revision': revision}

    def save_note(self, material_id, request):
        with self.store.transaction(request.generation) as db:
            fingerprint, old = self._repeat(db, request.request_id, ['note', material_id, request.model_dump()])
            if old is not None:
                return old
            item, version, _, note, _ = self._material(db, material_id)
            source = {'system': 'InkDesk', 'material_id': material_id, 'title': item['title'], 'version': request.version}
            if request.question_id:
                question = self.question(request.question_id, db)
                if question['material_id'] != material_id or question['version'] != request.version:
                    raise ValueError('问答来源与当前整理资料不一致。')
                source.update(question_id=question['id'], sources=question['sources'])
            elif request.annotation_id:
                annotation = db.execute('SELECT * FROM workbench_annotations WHERE id=?', (request.annotation_id,)).fetchone()
                if not annotation or annotation['material_id'] != material_id or annotation['version'] != request.version:
                    raise ValueError('摘录来源与当前资料不一致。')
                source.update(annotation_id=annotation['id'], page=annotation['page'], quote=annotation['quote'])
            elif request.version != version:
                raise HTTPException(409, '资料内容已更新，请重新核对笔记来源。')
            else:
                source['document_id'] = self._snapshot(db, item, note)
            result = self._put_note(db, request.title, request.body, item['category_id'], request.target_note_id, request.expected_revision)
            db.execute('INSERT INTO workbench_note_links(id,note_id,material_id,source,created_at) VALUES(?,?,?,?,?)',
                       (uid(), result['material']['id'], material_id, dumps(source), now()))
            self._remember(db, request.request_id, fingerprint, result)
            return result

    def export_note(self, note_id):
        with self.store.transaction() as db:
            item = self.materials.detail(note_id, db)
            note = db.execute('SELECT body FROM material_notes WHERE material_id=?', (note_id,)).fetchone()
            if note is None or item['removed']:
                raise ValueError('请选择一份未移除的笔记。')
            sources = [json.loads(row[0]) for row in db.execute('SELECT source FROM workbench_note_links WHERE note_id=? ORDER BY created_at', (note_id,))]
            body = '# ' + item['title'] + '\n\n' + note['body']
            if sources:
                body += '\n\n---\n\n## 来源\n\n'
                for source in sources:
                    label = str(source.get('title') or '来源资料').replace('\n', ' ')
                    unit, _ = self.source_location(db, source)
                    body += '- ' + label + self.location_text(source.get('page'), unit)
                    body += '\n  来源：' + str(source.get('system') or 'InkDesk') + '；版本：' + str(source.get('version') or source.get('copied_at') or '') + '\n'
                    if source.get('quote'):
                        body += '\n' + '\n'.join('> ' + line for line in source['quote'].splitlines()) + '\n'
                    for citation in source.get('sources', []):
                        title = str(citation.get('title') or '引用资料').replace('\n', ' ')
                        body += '\n  引用：' + title
                        if citation.get('kind') == 'knowledge':
                            body += '（知识库资料）'
                        body += self.location_text(citation.get('page'), citation.get('location_unit') or unit)
                        body += '\n'
                        body += '\n> ' + str(citation.get('quote') or '').replace('\n', '\n> ') + '\n'
            folder = self.store.root / 'runtime' / 'exports'
            folder.mkdir(exist_ok=True)
            target = folder / (uid() + '.md')
            with target.open('x', encoding='utf-8', newline='\n') as handle:
                handle.write(body + '\n')
            name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', item['title']).strip(' .')[:120] or '学习笔记'
            return target, name + '-' + uid()[:8] + '.md'
