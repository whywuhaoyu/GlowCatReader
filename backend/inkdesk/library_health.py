"""仅核验本机已存在的文件和正文。不调用会拉取、修复或更新下载状态的阅读接口。"""
from io import BytesIO
import json
from pathlib import Path
from zipfile import BadZipFile

from PIL import Image

from .comic_local import _require_link, _safe, _verify, read_local
from .comic_net_sources import digest, MAX_IMAGE, verify_image
from .comic_network import SharedLocation, archive_store, is_shared, require_display, safe_path
from .comic_storage import _safe_file


def online_issues(db, key):
    """已撤下的旧章不抵当前目录的离线配额，不改写下载队列。"""
    rows = db.execute("""SELECT content,checksum,coalesce(d.status,'done') FROM online_chapters c
                       LEFT JOIN online_downloads d ON d.book_id=c.book_id AND d.chapter_id=c.id
                       WHERE c.book_id=? AND c.missing=0""", (key,))
    count = missing = damaged = 0
    for content, checksum, state in rows:
        count += 1
        if not content:
            missing += 1
        elif state != 'done' or digest(content) != checksum:
            damaged += 1
    if not count:
        return ['没有可用目录']
    issues = []
    if missing:
        issues.append('目前仅可在线阅读' if count == missing else f'有 {missing} 章尚未离线')
    if damaged:
        issues.append(f'有 {damaged} 章离线正文需要重新核对')
    return issues


def _decode(blob):
    # 仅核对文件头不能发现截断的 JPEG。
    with Image.open(BytesIO(blob)) as image:
        image.load()


def _chapter_files(store, row, loc, verified):
    count = row['page_count']
    if not count:
        raise ValueError()
    if loc['kind'] == 'network':
        if loc.get('chapter_id') != row['id'] or loc.get('damaged'):
            raise ValueError()
        folder = safe_path(store, row['id'], local_only=True)
        for i in range(count):
            page = folder / f'{i}.page'
            if not 0 < _safe_file(store, page)[3] <= MAX_IMAGE:
                raise ValueError()
            _decode(verify_image(page.read_bytes())[0])
        return

    _require_link(loc)
    if count != loc['pages']:
        raise ValueError()
    if loc['kind'] == 'download':
        store = archive_store(store, loc, local_only=True)
    path = Path(loc['path'])
    if loc['kind'] != 'local':
        base = {'copy': Path('assets/comics'), 'download': Path('comic-downloads')}.get(loc['kind'])
        if not base or path.is_absolute() or not path.is_relative_to(base):
            raise ValueError()
        path = store.directory / path
    if is_shared(path):
        raise SharedLocation()
    path = _safe(path, directory=loc['format'] == 'images')
    identity = (path, loc['sha256'])
    if loc['format'] == 'images' or identity not in verified:
        _verify(dict(loc, path=str(path)))
        verified.add(identity)
    if loc['format'] in ('pdf', 'zip-pdf'):
        from .comic_local import _pdf_file
        from .imports import PDF_LOCK, pdfium
        with _pdf_file(path, loc['format'] == 'zip-pdf') as source, PDF_LOCK, pdfium.PdfDocument(source) as document:
            if len(document) != count or any(min(document.get_page_size(i)) <= 0 for i in range(count)):
                raise ValueError()
    else:
        for i in range(count):
            _decode(read_local(store, loc, i)[0])


def comic_health(store, key, generation):
    with store.transaction(generation) as db:
        if not db.execute('SELECT 1 FROM comics WHERE id=? AND trashed=0', (key,)).fetchone():
            raise ValueError('这部漫画已不在书架上')
        require_display(db, key)
        rows = db.execute("""SELECT id,locator,page_count,downloaded FROM comic_chapters
                           WHERE comic_id=? AND missing=0 ORDER BY position""", (key,)).fetchall()
        cover = db.execute('SELECT image FROM comic_covers WHERE comic_id=?', (key,)).fetchone()
    issues, verified = [], set()
    broken = unavailable = 0
    errors = (ValueError, KeyError, TypeError, IndexError, OSError, RuntimeError, SyntaxError,
              BadZipFile, Image.DecompressionBombError)
    if cover:
        try:
            _decode(cover[0])
        except errors:
            issues.append('上传的漫画封面损坏')
    for row in rows:
        try:
            loc = json.loads(row['locator'])
            if loc.get('requires_relink'):
                issues.append('原件位置尚未确认，请重新关联')
                continue
            if loc.get('revised'):
                issues.append('章节页序有变化')
            if loc['kind'] in ('network', 'download') and not row['downloaded']:
                unavailable += 1
                continue
            _chapter_files(store, row, loc, verified)
        except SharedLocation:
            issues.append('文件可能依赖网络共享或映射盘，无法确认断网可读')
        except errors:
            broken += 1
    if not rows:
        issues.append('漫画没有可用章节')
    if unavailable:
        issues.append('目前仅可在线阅读' if unavailable == len(rows) else f'有 {unavailable} 话尚未离线')
    if broken:
        issues.append(f'有 {broken} 话缺页、文件变化或无法解析')
    with store.transaction(generation) as db:
        require_display(db, key)
        current = db.execute("""SELECT id,locator,page_count,downloaded FROM comic_chapters
                              WHERE comic_id=? AND missing=0 ORDER BY position""", (key,)).fetchall()
        if rows != current or not db.execute('SELECT 1 FROM comics WHERE id=? AND trashed=0', (key,)).fetchone():
            raise ValueError('检查过程中漫画目录发生变化，请重新检查')
    return {'id': key, 'issues': list(dict.fromkeys(issues))}
