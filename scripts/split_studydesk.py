"""只读已恢复的 StudyDesk 快照，生成独立加法导入包。不会读取账号、题库或任务历史。"""
import argparse
import base64
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import re
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit
import zipfile


def encode(value):
    return json.dumps(value, ensure_ascii=False).encode('utf-8')


def read(db, name, clause='', args=()):
    return [dict(row) for row in db.execute(f'SELECT * FROM {name} ' + clause, args)]


def selection(db):
    rows = []
    values = db.execute("""SELECT b.*,c.name AS category FROM books b
        LEFT JOIN categories c ON c.id=b.category_id
        ORDER BY json_extract(b.data,'$.removed_at') IS NOT NULL,b.created_at,b.id""")
    for n, row in enumerate(values, 1):
        d = json.loads(row['data'])
        rows.append(dict(n=n, id=row['id'], title=row['title'], author=row['author'] or '',
                         category=row['category'] or '', removed=bool(d.get('removed_at')),
                         purpose=d.get('assistant_mode') or '', sha256=row['sha256']))
    return dict(fingerprint=hashlib.sha256(encode(rows)).hexdigest(), books=rows)


def get_meta(db, key, default=None):
    row = db.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
    return json.loads(row[0]) if row else default


def include_comics(db, tables, files, data):
    for name in ['comics', 'comic_chapters', 'comic_bookmarks', 'comic_visits',
                 'comic_covers', 'comic_subscriptions', 'comic_downloads']:
        tables[name] = read(db, name)
    for cover in tables['comic_covers']:
        cover['image'] = base64.b64encode(cover['image']).decode('ascii')
    for sub in tables['comic_subscriptions']:
        raw = json.loads(sub['item'])
        sub.update(auto=0, checked='', error='', item=encode(clean_episode(raw)).decode())
    sources = {row['source_id'] for row in tables['comic_subscriptions']}
    data['sources'] = []
    for key in sorted(sources - {'pepper', 'xkcd'}):
        raw = db.execute('SELECT data FROM comic_sources WHERE id=?', (key,)).fetchone()
        if not raw:
            raise ValueError('订阅缺少来源，请核对原快照')
        original = json.loads(raw[0])
        if any(c in original.get('url', '') for c in '?@#'):
            raise ValueError('漫画来源带有临时参数或登录信息，未导出')
        rules = original.get('rules', {})
        if any(isinstance(value, str) and re.search(
                r'(?i)(?:[?&](?:token|key|api[_-]?key|password|secret|auth|signature)=|://[^/ ]+@)', value)
                for value in rules.values()):
            raise ValueError('站点规则可能包含登录信息，请在隔离快照中先移除凭据')
        fields = ('name', 'url', 'kind', 'id', 'lan', 'rules', 'domains', 'glowRating', 'glowLanguage', 'glowGenres')
        data['sources'].append({k: original[k] for k in fields if k in original})
    done = {t['chapter_id'] for t in tables['comic_downloads'] if t['status'] == 'done'}
    for task in tables['comic_downloads']:
        task.update(status='done' if task['chapter_id'] in done else 'paused', error='')
    for chapter in tables['comic_chapters']:
        locator = json.loads(chapter['locator'])
        if locator['kind'] == 'network':
            locator = dict(kind='network', source_id=locator['source_id'], chapter_id=chapter['id'],
                           episode=clean_episode(locator['episode']))
            chapter['locator'] = encode(locator).decode()
            if chapter['id'] in done or chapter['downloaded']:
                for n in range(chapter['page_count']):
                    files[f'comic-downloads/{chapter["id"]}/{n}.page'] = None
        elif locator['kind'] in ('copy', 'download'):
            files[locator['path']] = locator['sha256']
        else:
            raise ValueError('快照包含外部漫画，请先建立包含引用原件的完整备份')


def clean_episode(raw):
    for key in ('url', 'link'):
        if key in raw:
            url = urlsplit(raw[key])
            if url.username or url.password or url.query or url.fragment:
                raise ValueError('请核对带有登录信息或临时参数的漫画链接')
    return {k: raw[k] for k in ('url', 'title', 'mode', 'count', 'link', 'rating') if k in raw}


def include_writing(db, tables, data, ids):
    projects = [json.loads(r[0]) for r in db.execute("SELECT value FROM meta WHERE key LIKE 'writing_project:%'")]
    keys = {p['id'] for p in projects}
    data['projects'] = projects
    data['drafts'] = {key: json.loads(value) for key, value in db.execute(
        "SELECT key,value FROM meta WHERE key LIKE 'writing_draft:%'") if key.split(':')[1] in keys}
    if any(ref.get('book_id') and ref['book_id'] not in ids for p in projects for ref in p.get('references', [])):
        raise ValueError('作品引用的书籍未分给光猫阅读，请核对书籍去向，或选择两端各一份')
    notes = {chapter['note_id'] for p in projects for chapter in p['chapters']}
    notes.update(p['context_note_id'] for p in projects if p.get('context_note_id'))
    tables['workbench_questions'] = [r for r in read(db, 'workbench_questions')
                                    if json.loads(r['data']).get('writing_project_id') in keys]
    return notes


def include_notes(db, tables, files, target, ids, writing):
    links = [(r, json.loads(r['source'])) for r in read(db, 'workbench_note_links')]
    notes = {row['note_id'] for row, source in links if source.get('book_id') in ids} | writing
    if not notes:
        return
    tables['workbench_note_links'] = []
    for row, source in links:
        if row['note_id'] not in notes:
            continue
        if (source.get('book_id') not in ids or row['material_id'] is not None or
                source.get('system') not in ('StudyDesk', target) or row['note_id'] in writing):
            raise ValueError('笔记关联了其他用途的资料或作品，请先核对分拣范围再迁移')
        source['system'] = target
        tables['workbench_note_links'].append(dict(row, source=encode(source).decode()))
    tables['materials'] = [dict(row, category_id=None) for row in read(db, 'materials') if row['id'] in notes]
    tables['material_notes'] = [r for r in read(db, 'material_notes') if r['material_id'] in notes]
    if any(r['document_id'] for r in tables['materials']):
        raise ValueError('关联笔记含外部文档，请核对原件归属后再迁移')
    snapshots = tables['note_snapshots'] = [r for r in read(db, 'note_snapshots') if r['material_id'] in notes]
    documents = {r['document_id'] for r in snapshots}
    for row in read(db, 'documents'):
        if row['id'] in documents:
            tables['documents'].append(row)
            files[row['path']] = row['sha256']
            files[str(Path(row['path']).parent.as_posix()) + '/preview.json'] = None


def select_rows(db, choices, target):
    ink = target == 'InkDesk'
    ids = {k for k, v in choices.items() if v in ('both', 'ink' if ink else 'learn')}
    books = [b for b in read(db, 'books') if b['id'] in ids]
    files, tables = {}, {'books': books}
    docs = {b['document_id'] for b in books}
    tables['documents'] = [row for row in read(db, 'documents') if row['id'] in docs]
    for row in tables['documents']:
        files[row['path']] = row['sha256']
    categories = {r['id']: r for r in read(db, 'categories', "WHERE domain='books'")}
    included, group_ids = set(), set()
    for book in books:
        fields = json.loads(book['data'])
        fields.update(assistant_mode='fiction' if ink else 'study')
        book['data'] = encode(fields).decode()
        if fields.get('cover'):
            files[fields['cover']['path']] = fields['cover']['sha256']
        group_ids.update(fields.get('group_ids', []))
        key = book['category_id']
        while key and key not in included:
            included.add(key)
            key = categories[key]['parent_id']
    tables['categories'] = [r for k, r in categories.items() if k in included]
    for name in ('book_marks', 'book_sessions', 'book_state_receipts', 'book_workbench_questions'):
        tables[name] = [r for r in read(db, name) if r['book_id'] in ids]
    if not ink:
        for question in tables['book_workbench_questions']:
            value = json.loads(question['data'])
            for key in list(value):
                if key.startswith('writing_') or key in ('preparation_candidate', 'review_findings', 'fact_candidates'):
                    if value[key]:
                        raise ValueError('发现作品关联内容，请核对书籍的导出去向')
                    value.pop(key)
            question['data'] = encode(value).decode()
    groups = [g for g in get_meta(db, 'book_groups', []) if g['id'] in group_ids or ink and len(ids) == len(choices)]
    data = dict(tables=tables, book_groups=groups, book_reading_settings=get_meta(db, 'book_reading_settings'))
    writing = set()
    if ink:
        include_comics(db, tables, files, data)
        writing = include_writing(db, tables, data, ids)
    include_notes(db, tables, files, target, ids, writing)
    return data, files


def package(directory, product, data, files, out):
    raw = encode(data)
    manifest = dict(product=product, format='deskpack', version=1,
                    created_at=datetime.now(timezone.utc).isoformat(),
                    records_sha256=hashlib.sha256(raw).hexdigest(), files={})
    with zipfile.ZipFile(out, 'x', zipfile.ZIP_DEFLATED, compresslevel=2) as archive:
        archive.writestr('records.json', raw)
        for name, expected in sorted(files.items()):
            path = directory / name
            if (not name.startswith(('assets/', 'comic-downloads/')) or path.resolve() != path
                    or not path.resolve().is_relative_to(directory) or not path.is_file()):
                raise ValueError('缺少入库原件或文件地址未受管理，未生成可用分拣包')
            digest, size = hashlib.sha256(), 0
            with path.open('rb') as source, archive.open(name, 'w', force_zip64=True) as dest:
                for block in iter(lambda: source.read(1024 * 1024), b''):
                    digest.update(block)
                    dest.write(block)
                    size += len(block)
            if expected and expected != digest.hexdigest():
                raise ValueError('原件与数据库记录不符，未生成可用分拣包')
            manifest['files'][name] = dict(sha256=digest.hexdigest(), size=size)
        archive.writestr('manifest.json', encode(manifest))
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database', type=Path, help='在独立目录恢复并已关闭的 study.sqlite3')
    parser.add_argument('output', type=Path, help='全新本机输出目录，勿放入公开仓库')
    parser.add_argument('--choices', type=Path, help='按书籍标识指定 ink、learn 或 both')
    args = parser.parse_args()
    database = args.database.resolve(strict=True)
    if any(p.stat().st_size for p in database.parent.glob(database.name + '-wal')):
        raise ValueError('请先关闭快照并核实未写入数据库的日志')
    args.output.mkdir(parents=True, exist_ok=False)
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA query_only=ON')
        current = selection(db)
        if not args.choices:
            current.update(choices={r['id']: '' for r in current['books']})
            (args.output / 'selection.json').write_bytes(encode(current))
            return
        choice = json.loads(args.choices.read_text(encoding='utf-8-sig'))
        values = choice['choices']
        if (choice['fingerprint'] != current['fingerprint'] or set(values) != {r['id'] for r in current['books']}
                or set(values.values()) - {'ink', 'learn', 'both'}):
            raise ValueError('书架已变化或存在待分拣项目，请重新预览')
        for product in ['LearnDesk', 'InkDesk']:
            data, files = select_rows(db, values, product)
            if not any(data['tables'].values()) and not data.get('projects'):
                continue
            manifest = package(database.parent, product, data, files, args.output / (product + '.deskpack'))
            print(product, '原件', len(manifest['files']), '书籍', len(data['tables']['books']))


if __name__ == '__main__':
    main()
