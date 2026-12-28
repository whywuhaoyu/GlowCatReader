"""恢复备份前校验书籍与字体引用。"""
import hashlib
import json
from datetime import datetime
from pathlib import PurePosixPath


def validate_book_archive(db, files, *, allow_damaged=False):
    """将归档内文件的实际摘要与同一数据库快照的书籍摘要核对。"""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='books'").fetchone():
        return []  # 旧版备份尚无书籍空间。
    issues = []
    for book_id, title, digest, path, document_digest, raw in db.execute(
            'SELECT b.id,b.title,b.sha256,d.path,d.sha256,b.data FROM books b LEFT JOIN documents d ON d.id=b.document_id ORDER BY b.id'):
        entry = files.get(path) if isinstance(path, str) else None
        if not isinstance(entry, dict) or not digest or digest != document_digest or entry.get('sha256') != digest:
            issues.append({'book_id': book_id, 'title': title, 'path': path, 'expected_sha256': digest,
                           'document_sha256': document_digest,
                           'actual_sha256': entry.get('sha256') if isinstance(entry, dict) else None,
                           'status': 'changed' if isinstance(entry, dict) else 'missing'})
        data = json.loads(raw)
        for key in ('cover', 'cover_previous'):
            cover = data.get(key)
            if cover is None:
                continue
            cover = cover if isinstance(cover, dict) else {}
            path, digest = cover.get('path'), cover.get('sha256')
            entry = files.get(path) if isinstance(path, str) else None
            if not digest or not isinstance(entry, dict) or entry.get('sha256') != digest:
                issues.append({'book_id': book_id, 'title': title + ('（封面）' if key == 'cover' else '（上一次封面）'), 'path': path,
                               'expected_sha256': digest, 'document_sha256': digest,
                               'actual_sha256': entry.get('sha256') if isinstance(entry, dict) else None,
                               'status': 'changed' if isinstance(entry, dict) else 'missing'})
    if issues and not allow_damaged:
        raise ValueError('备份书籍文件与记录摘要不一致：' + str(issues[0]['title']))
    return issues


def validate_books(db, directory, require):
    documents = {row[0]: (row[1], row[2]) for row in db.execute('SELECT id,path,sha256 FROM documents')}
    categories = {row[0] for row in db.execute("SELECT id FROM categories WHERE domain='books'")}
    raw_groups = db.execute("SELECT value FROM meta WHERE key='book_groups'").fetchone()
    groups = json.loads(raw_groups[0]) if raw_groups else []
    require(isinstance(groups, list), '书籍分组目录无效')
    group_ids, group_names = set(), set()
    for group in groups:
        require(isinstance(group, dict) and isinstance(group.get('id'), str) and group['id']
                and group['id'] not in group_ids, '书籍分组身份无效或重复')
        name = group.get('name')
        require(isinstance(name, str) and name == name.strip() and 0 < len(name) <= 100
                and name.casefold() not in group_names, '书籍分组名称无效或重复')
        for key in ('created_at', 'updated_at'):
            require(isinstance(group.get(key), str), '书籍分组时间无效')
            try:
                datetime.fromisoformat(group[key])
            except ValueError as error:
                raise ValueError('备份业务校验失败：书籍分组时间无效') from error
        group_ids.add(group['id'])
        group_names.add(name.casefold())
    book_ids = set()
    pdf_ids = set()
    epub_ids = set()
    for key, document, title, author, category, fmt, digest, status, encoding, raw in db.execute(
            'SELECT id,document_id,title,author,category_id,format,sha256,status,encoding,data FROM books'):
        require(isinstance(key, str) and key and isinstance(title, str) and title.strip(), '书籍身份或标题无效')
        require(isinstance(author, str) and (category is None or category in categories), '书籍作者或分类无效')
        require(document in documents and documents[document][1] == digest, '书籍原件或摘要不一致')
        require(fmt in ('txt', 'epub', 'pdf') and documents[document][0].lower().endswith('.' + fmt), '书籍格式无效')
        path = documents[document][0]
        target = directory.joinpath(*PurePosixPath(path).parts).resolve()
        require(target.is_relative_to((directory / 'assets').resolve()) and target.is_file(), '书籍原件缺失')
        with target.open('rb') as file:
            checksum = hashlib.file_digest(file, 'sha256').hexdigest()
        require(checksum == digest, '书籍原件内容与摘要不一致')
        require(status in ('want', 'reading', 'read') and encoding in ('', 'utf-8', 'utf-8-sig', 'gb18030'), '书籍状态或编码无效')
        data = json.loads(raw)
        require(isinstance(data, dict) and type(data.get('chapter_count')) is int and data['chapter_count'] >= 0, '书籍章节无效')
        if 'removed_at' in data:
            require(isinstance(data['removed_at'], str) and bool(data['removed_at']), '书籍回收站时间无效')
            try:
                datetime.fromisoformat(data['removed_at'])
            except ValueError as error:
                raise ValueError('备份业务校验失败：书籍回收站时间无效') from error
        require(data.get('assistant_mode', 'study') in ('study', 'fiction'), '书籍阅读用途无效')
        require(isinstance(data.get('assistant_preferences', ''), str)
                and len(data.get('assistant_preferences', '')) <= 4000, '书籍阅读偏好无效')
        members = data.get('group_ids', [])
        require(isinstance(members, list) and all(isinstance(group_id, str) and group_id in group_ids for group_id in members)
                and len(set(members)) == len(members), '书籍分组关联无效或重复')
        opened = data.get('last_opened_at', '')
        require(isinstance(opened, str), '书籍最近打开时间无效')
        if opened:
            try:
                datetime.fromisoformat(opened)
            except ValueError as error:
                raise ValueError('备份业务校验失败：书籍最近打开时间无效') from error
        for cover in (data.get('cover'), data.get('cover_previous')):
            if cover is None:
                continue
            require(isinstance(cover, dict), '书籍封面记录无效')
            path, cover_digest = cover.get('path'), cover.get('sha256')
            require(isinstance(path, str) and path.startswith('assets/covers/') and '\\' not in path
                    and ':' not in path and all(p and p not in ('.', '..') for p in path.split('/')), '书籍封面路径无效')
            require(isinstance(cover_digest, str) and len(cover_digest) == 64
                    and all(char in '0123456789abcdef' for char in cover_digest), '书籍封面摘要无效')
            formats = {'PNG': ('.png',), 'JPEG': ('.jpg', '.jpeg'), 'WEBP': ('.webp',)}
            require(cover.get('format') in formats and PurePosixPath(path).suffix.lower() in formats[cover['format']], '书籍封面格式无效')
            require(type(cover.get('width')) is int and 0 < cover['width'] <= 8192
                    and type(cover.get('height')) is int and 0 < cover['height'] <= 8192
                    and cover['width'] * cover['height'] <= 20_000_000, '书籍封面尺寸无效')
            target = directory.joinpath(*PurePosixPath(path).parts).resolve()
            require(target.is_relative_to((directory / 'assets' / 'covers').resolve()) and target.is_file(), '书籍封面文件缺失')
            require(0 < target.stat().st_size <= 12 * 1024 * 1024, '书籍封面文件过大')
            with target.open('rb') as file:
                checksum = hashlib.file_digest(file, 'sha256').hexdigest()
            require(checksum == cover_digest, '书籍封面内容与摘要不一致')
        if fmt == 'pdf':
            pdf_ids.add(key)
        if fmt == 'epub':
            epub_ids.add(key)
        state = data.get('state')
        if state is not None:
            require(isinstance(state, dict) and type(state.get('chapter')) is int and state['chapter'] >= 0
                    and type(state.get('offset')) is int and state['offset'] >= 0 and type(state.get('page')) is int
                    and state['page'] >= 1 and type(state.get('revision', 0)) is int
                    and state.get('revision', 0) >= 0, '书籍阅读位置无效')
            if 'pdf_y' in state:
                require(fmt == 'pdf' and type(state['pdf_y']) in (int, float)
                        and 0 <= state['pdf_y'] <= 1, 'PDF 页内坐标无效')
        require(type(data.get('duration_seconds', 0)) is int and data.get('duration_seconds', 0) >= 0, '阅读时长无效')
        book_ids.add(key)
    for key, book_id, kind, raw in db.execute('SELECT id,book_id,kind,data FROM book_marks'):
        value = json.loads(raw)
        require(book_id in book_ids and kind in ('bookmark', 'annotation') and isinstance(value, dict)
                and type(value.get('chapter')) is int and value['chapter'] >= 0
                and type(value.get('offset')) is int and value['offset'] >= 0, '书籍标记无效')
        if 'image_anchor' in value:
            from .books_models import ImageAnchor
            require(book_id in epub_ids and kind == 'bookmark' and value['offset'] == 0, '图片位置不适用于该标记')
            try:
                ImageAnchor.model_validate(value['image_anchor'])
            except ValueError as error:
                raise ValueError('EPUB 书签图片位置无效') from error
        if 'pdf_anchor' in value:
            from .books_models import PdfAnchor
            require(book_id in pdf_ids and kind == 'annotation', 'PDF 摘录位置不适用于该标记')
            try:
                PdfAnchor.model_validate(value['pdf_anchor'])
            except ValueError as error:
                raise ValueError('PDF 摘录位置无效') from error
    for key, book_id, started, updated, duration in db.execute('SELECT id,book_id,started_at,updated_at,duration_seconds FROM book_sessions'):
        require(book_id in book_ids and isinstance(key, str) and key and isinstance(started, str) and isinstance(updated, str)
                and type(duration) is int and duration >= 0, '阅读记录无效')
    for book_id, request_id, digest, raw in db.execute('SELECT book_id,request_id,payload_sha256,state FROM book_state_receipts'):
        state = json.loads(raw)
        require(book_id in book_ids and isinstance(request_id, str) and 0 < len(request_id) <= 100
                and isinstance(digest, str) and len(digest) == 64
                and all(char in '0123456789abcdef' for char in digest)
                and isinstance(state, dict) and type(state.get('chapter')) is int and state['chapter'] >= 0
                and type(state.get('offset')) is int and state['offset'] >= 0
                and type(state.get('page')) is int and state['page'] >= 1
                and type(state.get('revision', 0)) is int and state.get('revision', 0) >= 0, '阅读记录去重数据无效')
    for key, name, fmt, path, digest in db.execute('SELECT id,name,format,path,sha256 FROM book_fonts'):
        require(isinstance(path, str) and path.startswith('assets/fonts/') and '\\' not in path
                and ':' not in path and all(p and p not in ('.', '..') for p in path.split('/')), '字体路径无效')
        target = directory.joinpath(*PurePosixPath(path).parts).resolve()
        require(target.is_relative_to((directory / 'assets' / 'fonts').resolve()) and target.is_file(), '字体文件缺失')
        require(fmt in ('ttf', 'otf', 'woff', 'woff2') and target.suffix.lower() == '.' + fmt, '字体格式无效')
        with target.open('rb') as file:
            checksum = hashlib.file_digest(file, 'sha256').hexdigest()
        require(checksum == digest, '字体文件校验失败')
    for book_id, raw in db.execute('SELECT book_id,data FROM book_workbench_questions'):
        require(book_id in book_ids and isinstance(json.loads(raw), dict), '书籍问答记录无效')
