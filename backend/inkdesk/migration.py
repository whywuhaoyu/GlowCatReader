"""导入本产品的离线分拣包。按本地表结构写入，不执行包内 SQL 或程序。"""
import base64
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import zipfile

from pydantic import BaseModel, ConfigDict, Field

from .backup import safe_members, sha256_file
from .backup_validation import validate_database
from .store import dumps, now


class Package(BaseModel):
    model_config = ConfigDict(extra='forbid')
    generation: str = Field(min_length=1)
    path: str = Field(min_length=1)


class ImportPackage(Package):
    fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')


BOOK_TABLES = (
    'categories', 'documents', 'books', 'book_marks', 'book_sessions',
    'book_state_receipts', 'book_workbench_questions',
)
PRODUCT = 'InkDesk'
READING_MODE = 'fiction'
TABLES = BOOK_TABLES + (
    'comics', 'comic_chapters', 'comic_bookmarks', 'comic_visits', 'comic_covers',
    'comic_subscriptions', 'comic_downloads', 'materials', 'material_notes', 'note_snapshots',
    'workbench_questions', 'workbench_note_links',
)
DATA_KEYS = {'tables', 'book_groups', 'book_reading_settings', 'projects', 'drafts', 'sources'}


def _extra_files(rows, files):
    from uuid import UUID
    from urllib.parse import urlsplit

    def clean(item):
        for name in ('url', 'link'):
            if not item.get(name):
                continue
            url = urlsplit(item[name])
            _require(url.scheme in ('http', 'https') and url.hostname and
                     not (url.username or url.password or url.query or url.fragment), '请重新配置含登录信息或临时参数的漫画来源')
        _require(item.get('rating','unknown') in ('unknown','general','teen','adult'), '漫画作品的分级无效')
        return {k: item[k] for k in ('url', 'title', 'mode', 'count', 'link', 'rating') if k in item}

    comics = {row['id'] for row in rows.get('comics', [])}
    chapters = {row['id']: row['comic_id'] for row in rows.get('comic_chapters', [])}
    for table in ('comic_chapters', 'comic_visits', 'comic_covers', 'comic_subscriptions'):
        _require(all(row['comic_id'] in comics for row in rows.get(table, [])))
    for table in ('comic_downloads', 'comic_bookmarks', 'comic_visits'):
        _require(all(row['chapter_id'] in chapters for row in rows.get(table, [])))
    _require(all(chapters[row['chapter_id']] == row['comic_id'] for row in rows.get('comic_visits', [])))
    sources = {}
    for sub in rows.get('comic_subscriptions', []):
        sub.update(auto=0, checked='', error='', item=dumps(clean(json.loads(sub['item']))))
        sources[sub['comic_id']] = sub['source_id']
    downloaded = set()
    for task in rows.get('comic_downloads', []):
        if task['status'] == 'done':
            downloaded.add(task['chapter_id'])
        else:
            task.update(status='paused', error='')
    for chapter in rows.get('comic_chapters', []):
        key = chapter['id']
        _require(isinstance(chapter['page_count'], int) and 0 < chapter['page_count'] <= 200000)
        _require(str(UUID(key)) == key and 0 < chapter['page_count'] <= 100000)
        locator = json.loads(chapter['locator'])
        if locator['kind'] == 'copy':
            path = locator['path']
            _require(re.fullmatch(r'assets/comics/[\w.-]+\.(?:cbz|zip|cbr|rar|cb7|7z|pdf)', path, re.I))
            files[path] = locator['sha256']
        elif locator['kind'] == 'network':
            _require(locator['chapter_id'] == key and locator['source_id'] == sources.get(chapter['comic_id']))
            chapter['locator'] = dumps(dict(kind='network', chapter_id=key,
                                            source_id=locator['source_id'], episode=clean(locator['episode'])))
            if key in downloaded or chapter['downloaded']:
                _require(len(files) + chapter['page_count'] <= 200000)
                for n in range(chapter['page_count']):
                    files[f'comic-downloads/{key}/{n}.page'] = None
        elif locator['kind'] == 'download':
            _require(re.fullmatch(r'comic-downloads/' + key + r'/archive\.(?:cbz|zip|cbr|rar|cb7|7z|pdf)', locator['path'], re.I))
            files[locator['path']] = locator['sha256']
        else:
            raise ValueError('请先建立包含外部引用原件的完整备份')


def _merge_extra(db, data, store):
    from uuid import UUID
    from . import comic_net_sources as net
    from .writing import WritingWorkspace

    for source in data.get('sources', []):
        key = source['id']
        _require(str(UUID(key)) == key and not any(c in source.get('url', '') for c in '?@#'))
        clean = dict(net.validate_source(source), id=key, enabled=False, allow_download=False)
        db.execute('INSERT INTO comic_sources(id,data,priority) VALUES(?,?,?)', (key, dumps(clean), 100))
    for sub in data['tables'].get('comic_subscriptions', []):
        row = db.execute('SELECT data FROM comic_sources WHERE id=?', (sub['source_id'],)).fetchone()
        _require(row and not json.loads(row[0]).get('enabled'), '请先关闭对应的漫画来源，迁移后再启用')
    from .writing_models import RecoveryDraft

    projects = data.get('projects', [])
    tables = data['tables']
    chapters = {p['id']: {c['id'] for c in p['chapters']} for p in projects}
    notes = {c['note_id'] for p in projects for c in p['chapters']}
    notes.update(p['context_note_id'] for p in projects if p.get('context_note_id'))
    selected = {b['id'] for b in tables.get('books', [])}
    _require(all(not ref.get('book_id') or ref['book_id'] in selected
                 for p in projects for ref in p.get('references', [])), '作品引用了未分配的书籍')
    _check_notes(tables, notes)
    for row in tables.get('workbench_questions', []):
        _require(row['material_id'] in notes and json.loads(row['data']).get('writing_project_id') in chapters)
    for project in projects:
        key = project['id']
        _require(str(UUID(key)) == key)
        db.execute('INSERT INTO meta VALUES(?,?)', ('writing_project:' + key, dumps(project)))
        workspace = WritingWorkspace()
        workspace.store = store
        state, _ = workspace._writing_state(db, key)
        _require(len(state['chapters']) == len(project['chapters']), '作品章节不完整')
    for key, draft in data.get('drafts', {}).items():
        checked = RecoveryDraft.model_validate(draft)
        _require(key == f'writing_draft:{checked.project_id}:{checked.object_id}' and
                 checked.project_id in chapters and
                 (checked.object_id == 'profile' or checked.object_id in chapters[checked.project_id]))
        # 保留旧代次，恢复时由本人核对，草稿不会覆盖已保存版本。
        db.execute('INSERT INTO meta VALUES(?,?)', (key, dumps(draft)))


def _summary(data):
    rows = data['tables']
    return [f'漫画 {len(rows.get("comics", []))} 部', f'章节 {len(rows.get("comic_chapters", []))} 章',
            f'已离线 {sum(r["status"] == "done" for r in rows.get("comic_downloads", []))} 章',
            f'原创作品 {len(data.get("projects", []))} 部']


def _require(ok, message='分拣包内容无效'):
    if not ok:
        raise ValueError(message)


def _check_notes(tables, writing):
    selected = {b['id'] for b in tables.get('books', [])}
    notes = set(writing)
    for link in tables.get('workbench_note_links', []):
        source = json.loads(link['source'])
        _require(source.get('system') == PRODUCT and source.get('book_id') in selected
                 and link['material_id'] is None and link['note_id'] not in writing,
                 '读书笔记关联了未分配的书籍或作品')
        notes.add(link['note_id'])
    _require(all(m['kind'] == 'note' and not m['document_id'] and not m['category_id']
                 for m in tables.get('materials', [])), '只接收关联笔记和正文')
    _require({r['id'] for r in tables.get('materials', [])} == notes, '关联笔记不匹配')
    _require({r['material_id'] for r in tables.get('material_notes', [])} == notes, '缺少笔记正文')
    _require(all(r['material_id'] in notes for r in tables.get('note_snapshots', [])))


def _record_files(rows):
    selected = {r['id'] for r in rows.get('books', [])}
    for table in ('book_sessions', 'book_state_receipts', 'book_marks', 'book_workbench_questions'):
        _require(all(row['book_id'] in selected for row in rows.get(table, [])), '分拣包混入了其他书籍的阅读记录')
    categories = {r['id'] for r in rows.get('categories', [])}
    _require(all(not b['category_id'] or b['category_id'] in categories for b in rows.get('books', [])))
    _require(all(not r['parent_id'] or r['parent_id'] in categories for r in rows.get('categories', [])))
    snapshots = {r['document_id'] for r in rows.get('note_snapshots', [])}
    books = {b['document_id'] for b in rows.get('books', [])}
    _require(books <= {d['id'] for d in rows.get('documents', [])}, '所选书籍缺少原件')
    files = {}
    for row in rows.get('documents', []):
        if row['id'] in snapshots:
            _require(row['id'] not in books and re.fullmatch(r'assets/[a-f0-9-]{36}/source\.(?:txt|md)', row['path']))
            files[row['path']] = row['sha256']
            files[Path(row['path']).with_name('preview.json').as_posix()] = None
            continue
        _require(row['id'] in books, '只接收与所选书籍或作品关联的文档')
        path = row['path']
        _require(re.fullmatch(r'assets/[a-f0-9-]{36}/source\.(?:txt|epub|pdf)', path))
        files[path] = row['sha256']
    for book in rows.get('books', []):
        data = json.loads(book['data'])
        data['assistant_mode'] = READING_MODE
        book['data'] = dumps(data)
        for cover in (data.get('cover'), data.get('cover_previous')):
            if not isinstance(cover, dict) or not cover.get('path'):
                continue
            _require(re.fullmatch(r'assets/covers/[\w.-]+\.(?:png|jpe?g|webp)', cover['path']))
            files[cover['path']] = cover['sha256']
    for row in rows.get('categories', []):
        _require(row['domain'] == 'books', '分拣包混入了非书籍分类')
    _extra_files(rows, files)
    return files


def _inspect(archive):
    entries = archive.infolist()
    _require(len(entries) <= 200002 and sum(x.file_size for x in entries) <= 128 * 1024**3,
             '分拣包过大，请分批导入')
    names = safe_members(archive)
    _require('manifest.json' in names and archive.getinfo('manifest.json').file_size <= 32 * 1024**2)
    manifest = json.loads(archive.read('manifest.json'))
    _require(manifest['format'] == 'deskpack' and manifest['version'] == 1)
    _require(manifest['product'] == PRODUCT, '这是其他应用的分拣包')
    _require('records.json' in names and archive.getinfo('records.json').file_size <= 256 * 1024**2)
    raw = archive.read('records.json')
    records_hash = hashlib.sha256(raw).hexdigest()
    _require(records_hash == manifest['records_sha256'], '分拣记录摘要不一致')
    data = json.loads(raw)
    _require(isinstance(data, dict) and set(data) <= DATA_KEYS)
    rows = data['tables']
    _require(isinstance(rows, dict) and set(rows) <= set(TABLES), '存在不允许导入的业务表')
    _require(all(isinstance(items, list) and all(isinstance(x, dict) for x in items) for items in rows.values()))
    refs = _record_files(rows)
    attachments = manifest['files']
    _require(set(attachments) == set(refs) and names == set(refs) | {'records.json', 'manifest.json'},
             '归档与附件引用不一致，请重新分拣')
    total = 0
    for key, digest in refs.items():
        info = archive.getinfo(key)
        entry = attachments[key]
        minimum = 0 if key.endswith(('/source.md', '/source.txt')) else 1
        _require(minimum <= info.file_size == entry['size'] <= 16 * 1024**3 and
                 re.fullmatch('[0-9a-f]{64}', entry['sha256']) and
                 (not digest or entry['sha256'] == digest), '附件大小或摘要不一致')
        total += info.file_size
    checksum = json.dumps([PRODUCT, records_hash, attachments], sort_keys=True, separators=(',', ':'))
    fingerprint = hashlib.sha256(checksum.encode()).hexdigest()
    books = rows.get('books', [])
    deleted = sum(bool(json.loads(b['data']).get('removed_at')) for b in books)
    summary = [f'书籍 {len(books)} 本（含回收站 {deleted} 本）', f'阅读记录 {len(rows.get("book_sessions", []))} 条']
    if rows.get('workbench_note_links'):
        summary.append(f"关联笔记 {len({row['note_id'] for row in rows['workbench_note_links']})} 条")
    summary.extend(_summary(data))
    return data, attachments, dict(fingerprint=fingerprint, created_at=manifest['created_at'],
                                   files=len(attachments), bytes=total, summary='，'.join(summary))


def _merge(db, data, store):
    db.execute('PRAGMA defer_foreign_keys=ON')
    for name in TABLES:
        rows = data['tables'].get(name, [])
        if not rows:
            continue
        columns = [c[1] for c in db.execute(f'PRAGMA table_info({name})')]
        _require(columns and all(set(r) == set(columns) for r in rows), '源记录版本与本机不一致')
        query = f'INSERT INTO {name} VALUES(' + ','.join('?' for _ in columns) + ')'
        for row in rows:
            if name == 'comic_covers':
                value = base64.b64decode(row['image'], validate=True)
                _require(len(value) <= 16 * 1024**2)
                row = dict(row, image=value)
            db.execute(query, [row[c] for c in columns])
    groups = store.meta(db, 'book_groups') or []
    ids = {g['id']: g for g in groups}
    for incoming in data.get('book_groups', []):
        if incoming['id'] in ids:
            _require(ids[incoming['id']] == incoming, '已有同名分组，未覆盖本机内容')
        else:
            ids[incoming['id']] = incoming
    if ids:
        store.set_meta(db, 'book_groups', list(ids.values()))
    if data.get('book_reading_settings') and not store.meta(db, 'book_reading_settings'):
        store.set_meta(db, 'book_reading_settings', data['book_reading_settings'])
    _merge_extra(db, data, store)
    _require(not db.execute('PRAGMA foreign_key_check').fetchone(), '分拣包缺少关联记录')


def _copy(archive, files, directory, created):
    for name, entry in files.items():
        dest = directory / name
        _require(dest.resolve().is_relative_to(directory.resolve()) and not dest.is_symlink(),
                 '不能将文件写到本应用目录外')
        if dest.exists():
            _require(dest.is_file() and sha256_file(dest) == entry['sha256'], '本机已有不同版本的附件，未覆盖')
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        with archive.open(name) as source, dest.open('xb') as output:
            created.append(dest)
            for chunk in iter(lambda: source.read(1024 * 1024), b''):
                digest.update(chunk)
                output.write(chunk)
        _require(digest.hexdigest() == entry['sha256'], '附件校验失败，未提交迁移')


def transfer(store, request, *, commit=False):
    path = Path(request.path)
    _require(path.is_absolute() and path.suffix.lower() == '.deskpack' and path.is_file(),
             '请选择本机的 .deskpack 分拣包')
    # 文件校验、数据库事务及回滚共享同一把可重入锁，避免并发请求接管未提交的附件。
    with store.lock:
        return _transfer(store, request, path, commit)


def _transfer(store, request, path, commit):
    created = []
    try:
        with zipfile.ZipFile(path) as archive, store.transaction(request.generation) as db:
            data, files, report = _inspect(archive)
            key = report['fingerprint']
            if commit:
                _require(key == request.fingerprint, '分拣包已改变，请重新预览')
            if not commit:
                for name, entry in files.items():
                    with archive.open(name) as stream:
                        _require(hashlib.file_digest(stream, 'sha256').hexdigest() == entry['sha256'],
                                 '附件校验失败，请重新生成分拣包')
            exists = db.execute('SELECT 1 FROM migrations WHERE fingerprint=?', (key,)).fetchone()
            report['existing'] = bool(exists)
            if exists:
                return dict(report, message='已导入过这份分拣包，未重复写入')
            if not commit:
                # 在独立内存库验证依赖与冲突，预览不写正式记录和原件。
                with store.read() as src, closing(sqlite3.connect(':memory:')) as temp:
                    temp.row_factory = sqlite3.Row
                    src.backup(temp)
                    _merge(temp, data, store)
                return report
            _merge(db, data, store)
            _copy(archive, files, store.directory, created)
            validate_database(db, store.directory)
            db.execute('INSERT INTO migrations VALUES(?,?,?)', (key, now(), dumps(report)))
            return dict(report, message='已导入' + report['summary'])
    except Exception as error:
        # 只撤回本次以排他方式新建、尚未入库的附件。
        for item in created:
            item.unlink(missing_ok=True)
        if isinstance(error, sqlite3.IntegrityError):
            raise ValueError('本机已有重复的书籍或记录，未覆盖原内容') from error
        if isinstance(error, (KeyError, TypeError, AttributeError, zipfile.BadZipFile,
                              json.JSONDecodeError, UnicodeDecodeError, sqlite3.Error, OSError, RuntimeError)):
            raise ValueError('无法读取分拣包，请核对文件和格式') from error
        raise


def register(app, store):
    @app.post('/api/migration/preview')
    def preview(body: Package):
        return transfer(store, body)

    @app.post('/api/migration/commit')
    def commit(body: ImportPackage):
        return transfer(store, body, commit=True)
