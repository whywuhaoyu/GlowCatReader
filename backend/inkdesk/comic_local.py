"""本地漫画扫描、导入、重定位及按页读取。

预览仅向界面发放短时标识。确认时文件位置、条目和摘要一律使用服务端记录。
@author why
"""
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import threading
import time
import stat
from contextlib import contextmanager
from tempfile import TemporaryFile
from zipfile import BadZipFile, ZipFile

from fastapi import APIRouter
from lxml import etree
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field
from typing import Literal

from .books import digest_file
from .comic_archive import ARCHIVES, IMAGES, checked_name, MAX_ENTRIES, MAX_PAGE, MAX_XML, archive_page, list_archive
from .store import atomic_json, dumps, now, uid

CHAPTER = re.compile(r'^(?:第?\s*[0-9〇一二三四五六七八九十百千两]+(?:[.]\d+)?\s*[章节话卷回集册部]?|(?:c|ch|chapter|vol|episode)[ ._-]*\d+|序章|番外|后记|前言)', re.I)
SUPPORTED = set(ARCHIVES) | {'.pdf'}
MAX_PIXELS = 80_000_000


def natural(name):
    return tuple((1, int(s)) if s.isdecimal() and len(s) < 24 else (0, s.casefold())
                 for s in re.split(r'(\d+)', str(name)))


def _hash(value):
    return hashlib.sha256(dumps(value).encode()).hexdigest()


def _safe(path, *, directory=False):
    path = Path(path)
    if (not path.is_absolute() or '..' in path.parts or str(path).startswith(('\\\\.\\', '\\\\?\\'))
            or any(':' in part for part in path.parts[1:])
            or any(p.is_symlink() or p.is_junction() for p in (path, *path.parents))):
        raise ValueError('漫画路径无效或包含链接，请选择实际文件')
    if not (path.is_dir() if directory else path.is_file()):
        raise ValueError('找不到漫画原件，请检查磁盘、网络共享或重新定位文件')
    return path


def _image_file(path, name):
    if Path(name).name != name or Path(name).suffix.lower() not in IMAGES or ':' in name:
        raise ValueError('图片名称无效')
    file = path / name
    if not file.is_file() or file.is_symlink() or not 0 < file.stat().st_size <= MAX_PAGE:
        raise ValueError(f'{name} 不可用，图片为空或超过 64 MB')
    return file


def _images_digest(path, names):
    return _hash([(name, digest_file(_image_file(path, name))) for name in names])


def _metadata(raw):
    if not raw or len(raw) > MAX_XML:
        return {}
    try:
        root = etree.fromstring(raw, etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False))
    except etree.XMLSyntaxError:
        return {}
    return {key: (root.findtext(key) or '').strip()[:250] for key in ('Title', 'Series', 'Writer', 'Number', 'Volume')}


def _chapter(path, kind, digest, names, title, info=None, *, count=None, group=''):
    info = info or {}
    pages = count or len(names)
    locator = {'kind': 'local', 'format': kind, 'path': str(path), 'sha256': digest, 'pages': pages}
    if names:
        locator['entries'] = names
    if info.get('Title'):
        title = info['Title']
    elif info.get('Number'):
        title = '第' + info['Number'] + '话'
    return {'key': uid(), 'title': title, 'author': info.get('Writer', ''), 'series': info.get('Series', ''),
            'pages': pages, 'locator': locator, 'fingerprint': _hash([digest, group])}


@contextmanager
def _pdf_file(path, zipped):
    """单卷 PDF 有时装在一层 ZIP 里。只按流读取单个普通文件，绝不按包内路径写入。"""
    if not zipped:
        yield path
        return
    with ZipFile(path) as archive:
        items = [i for i in archive.infolist() if not i.is_dir()]
        if len(items)!=1 or checked_name(items[0].filename).suffix.lower()!='.pdf':
            raise ValueError('仅支持单份 PDF 的整卷 ZIP')
        info = items[0]
        if (not 0 < info.file_size <= 1024**3 or info.flag_bits & 1 or stat.S_ISLNK(info.external_attr >> 16)
                or info.file_size > 200*max(1,info.compress_size)):
            raise ValueError('包内 PDF 过大、已加密或条目类型不安全')
        with TemporaryFile() as output, archive.open(info) as stream:
            size = 0
            while data := stream.read(1024*1024):
                size += len(data)
                if size>info.file_size:
                    raise ValueError('整卷 PDF 超过标记大小')
                output.write(data)
            if size!=info.file_size:
                raise ValueError('整卷 PDF 不完整')
            output.seek(0)
            yield output


def _pdf_volume(path):
    try:
        with ZipFile(path) as archive:
            items = [i for i in archive.infolist() if not i.is_dir()]
            return len(items)==1 and checked_name(items[0].filename).suffix.lower()=='.pdf'
    except BadZipFile:
        raise ValueError('漫画压缩包损坏') from None


def scan_file(path):
    path = _safe(path)
    ext = path.suffix.lower()
    if ext not in SUPPORTED or not path.stat().st_size:
        raise ValueError('请选择可读取的漫画压缩包或 PDF')
    digest = digest_file(path)
    zipped = ext in ('.zip','.cbz') and _pdf_volume(path)
    if ext == '.pdf' or zipped:
        from .imports import PDF_LOCK, pdfium
        try:
            with _pdf_file(path,zipped) as source, PDF_LOCK, pdfium.PdfDocument(source) as pdf:
                count = len(pdf)
        except Exception as exc:
            raise ValueError('PDF 已加密、损坏或无法打开') from exc
        if not 0 < count <= MAX_ENTRIES:
            raise ValueError('PDF 页数无效或超过上限')
        return [_chapter(path, 'zip-pdf' if zipped else 'pdf', digest, [], path.stem, count=count)]
    kind = ARCHIVES[ext]
    groups, metadata = list_archive(path, kind)
    chapters = []
    common = _metadata(metadata.get(PurePosixPath('.')))
    for group, names in sorted(groups.items(), key=lambda pair: natural(pair[0])):
        info = _metadata(metadata.get(group)) or common.copy()
        if len(groups) > 1 and group not in metadata:
            info.pop('Title', None)
            info.pop('Number', None)
        title = ' / '.join(group.parts) if group.parts and len(groups) > 1 else path.stem
        chapters.append(_chapter(path, kind, digest, sorted(names, key=natural), title, info, group=str(group)))
    return chapters


def scan_download(store, path):
    base = store.directory / 'comic-downloads'
    if not Path(path).is_relative_to(base):
        raise ValueError('下载文件位于漫画下载目录之外')
    chapters = scan_file(path)
    for chapter in chapters:
        chapter['locator'].update(kind='download', path=Path(path).relative_to(store.directory).as_posix())
    return chapters


def _image_bytes(data):
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in {'JPEG', 'PNG', 'WEBP', 'GIF', 'BMP'} or image.width * image.height > MAX_PIXELS:
                raise ValueError('图片格式不支持或分辨率过大')
            return data, Image.MIME[image.format]
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError, KeyError) as exc:
        raise ValueError('漫画图片已损坏或格式不支持') from exc


def _require_link(locator):
    if locator.get('requires_relink'):
        raise ValueError('恢复的漫画原位置尚未确认，请先重新定位文件')


def restore_local(db, previous_db):
    """备份不能授予本机目录访问能力。只沿用当前库已确认的同一章节和原位置。"""
    roots, trusted = {}, {}
    if previous_db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='comic_chapters'").fetchone():
        roots = dict(previous_db.execute("SELECT id,source_key FROM comics WHERE source IN ('local','copy')"))
        for key, cid, raw in previous_db.execute('SELECT id,comic_id,locator FROM comic_chapters'):
            loc = json.loads(raw)
            if loc.get('kind') == 'local' and not loc.get('requires_relink'):
                trusted[key] = (cid, _hash(loc))
    for cid, path in db.execute("SELECT id,source_key FROM comics WHERE source IN ('local','copy')").fetchall():
        if roots.get(cid) != path:
            db.execute("UPDATE comics SET source_key='' WHERE id=?", (cid,))
    missing = 0
    for key, cid, raw in db.execute('SELECT id,comic_id,locator FROM comic_chapters').fetchall():
        if not isinstance(key, str) or not key:
            raise ValueError('备份中的漫画章节标识无效')
        loc = json.loads(raw)
        if loc.get('kind') == 'local' and trusted.get(key) != (cid, _hash(loc)):
            loc['requires_relink'] = True
            missing += 1
        # 重新序列化，避免 SQLite json_extract 和 Python 对重复字段取值不同。
        if db.execute('UPDATE comic_chapters SET locator=? WHERE id=?', (dumps(loc), key)).rowcount != 1:
            raise ValueError('备份中的漫画章节标识重复')
    return missing


def read_local(store, locator, index):
    _require_link(locator)
    if not 0 <= index < locator['pages']:
        raise ValueError('页码超出当前章节')
    kind = locator['format']
    path = Path(locator['path'])
    if locator['kind'] != 'local':
        base = {'copy': Path('assets/comics'), 'download': Path('comic-downloads')}.get(locator['kind'])
        if not base or path.is_absolute() or not path.is_relative_to(base):
            raise ValueError('漫画文件不在指定目录')
        path = store.directory / path
    try:
        _safe(path, directory=kind == 'images')
        if (kind == 'pdf' and path.suffix.lower() == '.pdf' or
                kind == 'zip-pdf' and path.suffix.lower() in ('.zip','.cbz')):
            from .imports import PDF_LOCK, pdfium
            try:
                with _pdf_file(path,kind=='zip-pdf') as source, PDF_LOCK, pdfium.PdfDocument(source) as doc:
                    page = doc[index]
                    width, height = page.get_size()
                    if min(width, height) <= 0:
                        raise ValueError('漫画页面尺寸无效')
                    scale = min(3.0, 4096 / max(width, height))
                    with io.BytesIO() as out:
                        page.render(scale=scale).to_pil().convert('RGB').save(out, format='JPEG', quality=92)
                        return out.getvalue(), 'image/jpeg'
            except Exception as exc:
                raise ValueError('漫画 PDF 页面加载失败') from exc
        name = locator['entries'][index]
        if kind == 'images':
            data = _image_file(path, name).read_bytes()
        elif ARCHIVES.get(path.suffix.lower()) == kind:
            data = archive_page(path, kind, name)
        else:
            raise ValueError('漫画文件类型已改变，请重新扫描')
        return _image_bytes(data)
    except (OSError, IndexError, KeyError) as exc:
        raise ValueError('漫画页面不存在或无法读取，请重新定位文件') from exc


def _scan(paths):
    items, warnings, seen = {}, [], set()
    files_scanned = 0

    def include(root, chapters, title):
        if not chapters:
            return
        item = items.setdefault(root, {'key': uid(), 'title': title, 'author': '', 'chapters': [], 'root': str(root)})
        for chapter in chapters:
            if chapter['series']:
                item['title'] = chapter['series']
            if chapter['author']:
                item['author'] = chapter['author']
            item['chapters'].append(chapter)

    def archive(file):
        if file in seen:
            return
        seen.add(file)
        try:
            chapters = scan_file(file)
            if CHAPTER.match(file.stem):
                root = file.parent
                while root.parent != root and CHAPTER.match(root.name):
                    root = root.parent
                if root != file.parent:
                    for chapter in chapters:
                        chapter['title'] = f'{file.parent.relative_to(root).as_posix()} / {chapter["title"]}'
                include(root, chapters, root.name or file.stem)
            else:
                include(file, chapters, file.stem)
        except (ValueError, OSError) as exc:
            warnings.append(f'{file.name} · {exc}')

    def images(folder, names, selected):
        if not names or folder in seen:
            return
        seen.add(folder)
        try:
            names.sort(key=natural)
            digest = _images_digest(folder, names)
            xml = folder / 'ComicInfo.xml'
            raw = xml.read_bytes() if xml.is_file() and not xml.is_symlink() and xml.stat().st_size <= MAX_XML else None
            root = folder
            while root != selected and CHAPTER.match(root.name):
                root = root.parent
            label = folder.name if root == folder else ' / '.join(folder.relative_to(root).parts)
            include(root, [_chapter(folder, 'images', digest, names, label, _metadata(raw))], root.name)
        except (ValueError, OSError) as exc:
            warnings.append(f'{folder.name} · {exc}')

    loose = {}
    for source in paths:
        path = Path(source)
        try:
            _safe(path, directory=path.is_dir())
        except (ValueError, OSError) as exc:
            warnings.append(f'{path.name} · {exc}')
            continue
        if path.is_file():
            if path.suffix.lower() in IMAGES:
                loose.setdefault(path.parent, set()).add(path.name)
            else:
                archive(path)
            continue
        for current, dirs, files in os.walk(path, onerror=lambda e: warnings.append(f'无法读取目录 {e.filename}')):
            folder = Path(current)
            dirs[:] = sorted((d for d in dirs if not (folder/d).is_symlink() and not (folder/d).is_junction()
                              and d not in {'__MACOSX', '.git', '$RECYCLE.BIN'}), key=natural)
            files_scanned += len(files)
            if files_scanned > 200000 or len(folder.relative_to(path).parts) > 30:
                raise ValueError('本次扫描目录过大或层级过深，请按作品分批导入')
            names = []
            for name in sorted(files, key=natural):
                file = folder / name
                if file.is_symlink() or name.startswith('._'):
                    continue
                ext = file.suffix.lower()
                if ext in IMAGES:
                    names.append(name)
                elif ext in SUPPORTED:
                    archive(file)
            images(folder, names, path)
    for folder, names in loose.items():
        images(folder, list(names), folder)
    for item in items.values():
        item['chapters'].sort(key=lambda c: natural(c['title']))
    if not items and not warnings:
        warnings.append('没有找到受支持的漫画图片、压缩包或 PDF')
    return list(items.values()), warnings


class Paths(BaseModel):
    paths: list[str] = Field(min_length=1, max_length=2000)


class ChapterChoice(BaseModel):
    key: str
    title: str = Field(max_length=600)


class ImportItem(BaseModel):
    title: str = Field(max_length=500)
    author: str = Field(default='', max_length=250)
    category: str = Field(default='', max_length=200)
    group: str = Field(default='', max_length=200)
    target_id: str | None = None
    cover_key: str = ''
    chapters: list[ChapterChoice] = Field(min_length=1)


class Confirm(BaseModel):
    token: str
    remember: bool = False
    mode: Literal['link', 'copy']
    items: list[ImportItem] = Field(min_length=1)


class Relink(Paths):
    id: str = ''


class Rescan(BaseModel):
    id: str


def _verify(locator):
    folder = locator['format'] == 'images'
    path = _safe(locator['path'], directory=folder)
    sha = _images_digest(path, locator['entries']) if folder else digest_file(path)
    if sha != locator['sha256']:
        raise ValueError(f'{path.name} 在预览后已变化，请重新扫描')


def _prepare_copy(directory, locator):
    folder = locator['format'] == 'images'
    path = _safe(locator['path'], directory=folder)
    if not folder:
        known = directory / 'assets' / 'comics' / (locator['sha256'] + path.suffix.lower())
        if known.exists() and digest_file(_safe(known)) == locator['sha256']:
            return dict(locator, kind='copy', path=known.relative_to(directory).as_posix())
    temp = directory / 'assets' / 'comics' / (uid() + '.pending')
    temp.parent.mkdir(exist_ok=True, parents=True)
    _safe(temp.parent, directory=True)
    copied = dict(locator, kind='copy')
    if folder:
        with ZipFile(temp, 'x') as cbz:
            for name in locator['entries']:
                cbz.write(_image_file(path, name), name)
        with ZipFile(temp) as cbz:
            checksum = _hash([(n, hashlib.sha256(cbz.read(n)).hexdigest()) for n in locator['entries']])
        copied.update(format='zip', sha256=digest_file(temp))
    else:
        with path.open('rb') as src, temp.open('xb') as dest:
            shutil.copyfileobj(src, dest, length=1024 * 1024)
        checksum = digest_file(temp)
    if checksum != locator['sha256']:
        raise ValueError('原件已改变，复制校验未通过，请重新扫描')
    ext = '.cbz' if folder else path.suffix.lower()
    target = temp.with_name(copied['sha256'] + ext)
    if target.exists():
        raise ValueError('资料库中存在同名文件，请刷新以核对导入结果')
    temp.rename(target)
    copied['path'] = target.relative_to(directory).as_posix()
    return copied


def _existing(db):
    return {fingerprint: comic for fingerprint, comic in db.execute(
        "SELECT fingerprint,comic_id FROM comic_chapters WHERE fingerprint<>''")}


def _linked_files(locator):
    """备份估算与批量修复使用同一判定，目录存在不代表所有页都可用。"""
    _require_link(locator)
    images = locator.get('format') == 'images'
    path = _safe(locator.get('path', ''), directory=images)
    if not images:
        yield path
        return
    if not locator.get('entries'):
        raise ValueError('缺少引用的图片列表')
    for name in locator['entries']:
        yield _image_file(path, name)


def linked_usage(locators):
    """仅统计已确认引用的文件，不扫描目录中未入库的其他图片。"""
    seen, owners, missing, total = set(), {}, set(), 0
    for loc in locators:
        pathname = loc.get('path', '')
        if not isinstance(pathname, str):
            pathname = ''
        key = loc['comic_id']
        owners.setdefault(pathname,{})[key] = dict(path=pathname,id=key,comic_id=key,
                                                   source_id=loc.get('source_id'),rating=loc.get('rating'))
        try:
            for file in _linked_files(loc):
                stat = file.stat()
                key = (stat.st_dev, stat.st_ino) if stat.st_ino else file
                if key not in seen:
                    seen.add(key)
                    total += stat.st_size
        except (ValueError, OSError, TypeError):
            missing.add(pathname)
    return {'linked': len(owners), 'linked_bytes': None if missing else total,
            'missing': [owner for path in sorted(missing) for owner in owners[path].values()]}


def _copy_key(locator):
    # 同一目录可分次选入不同图片，只有原件摘要相同的章节才可共用一份副本。
    return locator['path'], locator['sha256']


def _image_origin(path):
    return _hash(os.path.normcase(os.path.normpath(path)))


def _image_chapters(db, targets):
    """只在同一作品内找原目录。复制入库后保留目录摘要，不把路径作为副本的读取入口。"""
    result = {}
    for cid in targets:
        if not cid:
            continue
        for row in db.execute("""SELECT id,title,locator,fingerprint,page_count FROM comic_chapters
                WHERE comic_id=? AND json_extract(locator,'$.format') IN ('images','zip')""", (cid,)):
            loc = json.loads(row['locator'])
            if loc.get('kind') == 'local' and loc['format'] == 'images':
                origin = _image_origin(loc['path'])
            elif loc.get('kind') == 'copy':
                origin = loc.get('image_origin')
            else:
                continue
            # 旧复制版没有目录摘要，仅在原作品、同名话和原页指纹均匹配时允许补页。
            result.setdefault((cid, origin or ('legacy', row['title'])), []).append(row)
    return result


def _image_matches(index, target, chapter):
    loc = chapter['locator']
    if not target or loc['format'] != 'images':
        return []
    return (index.get((target, _image_origin(loc['path']))) or
            index.get((target, ('legacy', chapter['title'])), []))


def _image_increment(matches, chapter):
    if len(matches) != 1:
        return None
    old = matches[0]
    loc, prior = chapter['locator'], json.loads(old['locator'])
    count = old['page_count']
    names = loc['entries'][:count]
    if (prior.get('requires_relink') or len(names) != count or names != prior.get('entries')
            or chapter['pages'] <= count):
        return None
    prefix = _images_digest(_safe(loc['path'], directory=True), names)
    if _hash([prefix, '']) != old['fingerprint']:
        return None
    return (old['id'], old['fingerprint'], old['locator'])


def copy_locator(directory, locator, copies):
    """复制到独立快照，保留分话的页名与顺序。"""
    _require_link(locator)
    if locator.get('kind') != 'local':
        raise ValueError('只有原位置引用的漫画需要复制')
    key = _copy_key(locator)
    if key not in copies:
        # 全库备份覆盖私密引用，普通区的报错不能带出目录名或文件名。
        try:
            _verify(locator)
            copies[key] = _prepare_copy(directory, locator)
        except ValueError:
            raise ValueError('漫画原件缺失、已变化或无法读取，请核对原位置引用后再备份') from None
        except OSError:
            raise ValueError('无法复制漫画原件，请核对文件读写权限和磁盘空间') from None
    copied = copies[key]
    return dict(locator, kind='copy', path=copied['path'], format=copied['format'], sha256=copied['sha256'])


class LocalImport:
    def __init__(self, store, *, temporary_source=False):
        self.store = store
        self.temporary_source = temporary_source
        self.previews = {}
        self.lock = threading.Lock()

    def directory_file(self):
        return self.store.root / 'runtime' / ('comic-library-' + self.store.directory.name + '.json')

    def directories(self):
        path = self.directory_file()
        return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else []

    def forget(self, data: dict):
        with self.lock:
            atomic_json(self.directory_file(), [p for p in self.directories() if p != data.get('path')])
        return {'ok': True}

    def preview(self, request: Paths):
        return self._preview(request)

    def _preview(self, request, target=''):
        generation = self.store.generation()
        items, warnings = _scan(request.paths)
        with self.store.transaction(generation) as db:
            existing = _existing(db)
            trash = {r[0]: r[1] for r in db.execute('SELECT id,title FROM comics WHERE trashed=1')}
            roots = {key: cid for key, cid in db.execute(
                "SELECT source_key,MIN(id) FROM comics WHERE trashed=0 AND source IN ('local','copy') "
                "GROUP BY source_key HAVING COUNT(*)=1")}
            images = _image_chapters(db, {target or roots.get(item['root']) for item in items})
        chapters, output = {}, []
        for item in items:
            public = []
            target_id = target or roots.get(item['root'], '')
            for chapter in item['chapters']:
                duplicate_id = existing.get(chapter['fingerprint'])
                matches = _image_matches(images, target_id, chapter) if not duplicate_id else []
                change = {}
                if matches:
                    update = _image_increment(matches, chapter)
                    chapter['update'] = update
                    chapter['target'] = target_id
                    change = {'increment_target': target_id, 'conflict': not update}
                    if update:
                        count = matches[0]['page_count']
                        change.update(old_pages=count, added_pages=chapter['pages'] - count,
                                      title=matches[0]['title'])
                chapters[chapter['key']] = chapter, item['root']
                public.append({'key': chapter['key'], 'title': chapter['title'], 'pages': chapter['pages'], **change,
                               'duplicate': duplicate_id is not None,
                               'trash_id': duplicate_id if duplicate_id in trash else '',
                               'trash_title': trash.get(duplicate_id, '')})
                existing.setdefault(chapter['fingerprint'], item['key'])
            output.append({**item, 'chapters': public, 'target_id': target_id,
                           'duplicate_count': sum(ch['duplicate'] for ch in public)})
        stamp, token = time.monotonic(), uid()
        with self.lock:
            self.previews = {k: v for k, v in self.previews.items() if v[0] > stamp}
            while len(self.previews) >= 6:
                self.previews.pop(next(iter(self.previews)))
            directory = request.paths[0] if len(request.paths) == 1 and Path(request.paths[0]).is_dir() else ''
            self.previews[token] = stamp + 1800, generation, chapters, directory
        return {'token': token, 'items': output, 'warnings': warnings, 'directory': directory}

    def confirm(self, request: Confirm):
        with self.lock:
            record = self.previews.get(request.token)
        if not record or record[0] <= time.monotonic():
            raise ValueError('导入预览已过期，请重新扫描')
        _, generation, chapters, directory_root = record
        with self.store.transaction(generation) as db:
            directory = self.store.directory
            fingerprints = set(_existing(db))
            targets = dict(db.execute("SELECT id,source FROM comics WHERE trashed=0 AND source IN ('local','copy')"))
        validated, selected, skipped = {}, [], 0
        copy_keys = set()
        for item in request.items:
            if not item.title.strip() or (item.target_id and item.target_id not in targets):
                raise ValueError('漫画名称为空或合并目标不可用')
            # 同批可含新漫画和多个不同存储方式的目标，补话跟随对应作品。
            copy_item = targets[item.target_id] == 'copy' if item.target_id else request.mode == 'copy'
            pending = []
            for choice in item.chapters:
                if choice.key not in chapters or not choice.title.strip():
                    raise ValueError('请选择预览中的有效章节并填写章节名')
                chapter, root = chapters[choice.key]
                if chapter['fingerprint'] in fingerprints:
                    skipped += 1
                    continue
                if item.target_id and chapter.get('target') == item.target_id and not chapter.get('update'):
                    raise ValueError('原目录的旧页已替换、重排或存在多条记录，不能直接补页。请核对后重新扫描。')
                fingerprints.add(chapter['fingerprint'])
                locator = chapter['locator']
                key = _copy_key(locator)
                if key not in validated:
                    _verify(locator)
                    validated[key] = locator
                if copy_item:
                    copy_keys.add(key)
                pending.append((chapter, root, choice.title.strip()))
            if pending:
                selected.append((item, pending, copy_item))
        copies = {}
        if copy_keys:
            estimated = sum(file.stat().st_size for key in copy_keys for file in _linked_files(validated[key]))
            if estimated > shutil.disk_usage(directory).free:
                raise ValueError('漫画资料库所在磁盘空间不足，请改用原位置引用或分批导入')
            for key in copy_keys:
                copies[key] = _prepare_copy(directory, validated[key])
        with self.store.transaction(generation) as db:
            current, ids, stamp = _existing(db), [], now()
            images = _image_chapters(db, {item.target_id for item, _, _ in selected})
            storage = {}
            for item, pending, copy_item in selected:
                fresh = [row for row in pending if row[0]['fingerprint'] not in current]
                skipped += len(pending) - len(fresh)
                if not fresh:
                    continue
                cid = item.target_id or uid()
                if item.target_id:
                    if not db.execute("""UPDATE comics SET updated_at=?,status=CASE WHEN status='done' THEN 'reading' ELSE status END
                            WHERE id=? AND trashed=0 AND source=?""", (stamp, cid, targets[cid])).rowcount:
                        raise ValueError('合并目标已不存在，请刷新后重试')
                else:
                    db.execute('INSERT INTO comics(id,title,author,source,source_key,category,group_name,created_at,updated_at)'
                               ' VALUES(?,?,?,?,?,?,?,?,?)', (cid, item.title.strip(), item.author.strip(),
                               'copy' if copy_item else 'local', '' if self.temporary_source else fresh[0][1],
                               item.category, item.group, stamp, stamp))
                position = db.execute('SELECT COALESCE(MAX(position),-1)+1 FROM comic_chapters WHERE comic_id=?',
                                      (cid,)).fetchone()[0]
                storage[cid] = 'copy' if copy_item else 'local'
                for chapter, _, title in fresh:
                    locator = chapter['locator']
                    update = chapter.get('update') if item.target_id == chapter.get('target') else None
                    matches = _image_matches(images, item.target_id, chapter)
                    if update or matches:
                        if (not update or len(matches) != 1 or update !=
                                tuple(matches[0][key] for key in ('id', 'fingerprint', 'locator'))):
                            raise ValueError('原话或补充目标已变化，请重新扫描并核对补页范围')
                    if copy_item:
                        copied = copies[_copy_key(locator)]
                        if locator['format'] == 'images':
                            locator = dict(locator, image_origin=_image_origin(locator['path']))
                        locator = dict(locator, kind='copy', path=copied['path'], format=copied['format'],
                                       sha256=copied['sha256'])
                    if update:
                        db.execute("""UPDATE comic_chapters SET title=?,page_count=?,locator=?,fingerprint=?,is_new=1
                            WHERE id=? AND comic_id=?""",
                            (title, chapter['pages'], dumps(locator), chapter['fingerprint'], update[0], cid))
                        continue
                    chapter_id = uid()
                    if item.cover_key == chapter['key'] and not item.target_id:
                        db.execute('UPDATE comics SET cover_chapter=? WHERE id=?', (chapter_id, cid))
                    db.execute('INSERT INTO comic_chapters(id,comic_id,title,position,page_count,locator,fingerprint,is_new)'
                               ' VALUES(?,?,?,?,?,?,?,?)', (chapter_id, cid, title, position, chapter['pages'],
                               dumps(locator), chapter['fingerprint'], int(bool(item.target_id))))
                    position += 1
                if cid not in ids:
                    ids.append(cid)
        with self.lock:
            if request.remember and directory_root and self.store.directory == directory:
                try:
                    atomic_json(self.directory_file(), list(dict.fromkeys([directory_root, *self.directories()])))
                except (OSError, ValueError):
                    return {'ids': ids, 'skipped': skipped, 'storage': storage, 'warning': '漫画已保存，但未能记住收藏目录'}
            self.previews.pop(request.token, None)
        return {'ids': ids, 'skipped': skipped, 'storage': storage}

    def rescan(self, request: Rescan):
        with self.store.transaction() as db:
            row = db.execute("SELECT source_key FROM comics WHERE id=? AND trashed=0 AND source IN ('local','copy')",
                             (request.id,)).fetchone()
            if not row:
                raise ValueError('请选择本地漫画')
            if not row[0]:
                raise ValueError('该目录尚未在本机确认，请重新选择原文件或目录')
        return self._preview(Paths(paths=[row[0]]), request.id)

    def relink(self, request: Relink):
        generation = self.store.generation()
        items, warnings = _scan(request.paths)
        lookup = {}
        for item in items:
            for chapter in item['chapters']:
                lookup.setdefault(chapter['fingerprint'], (chapter['locator'], item['root']))
        if not lookup:
            raise ValueError(warnings[0] if warnings else '所选路径中未找到漫画')
        updated, missing = 0, 0
        with self.store.transaction(generation) as db:
            rows = db.execute("SELECT h.id,h.comic_id,h.fingerprint,h.locator FROM comic_chapters h "
                              "JOIN comics c ON c.id=h.comic_id WHERE c.trashed=0 "
                              "AND json_extract(h.locator,'$.kind')='local' AND (?='' OR h.comic_id=?)",
                              (request.id, request.id)).fetchall()
            for chapter_id, cid, digest, raw in rows:
                old = json.loads(raw)
                try:
                    # 批量修复仅补失联位置，不改变仍可用的引用。
                    if all(_linked_files(old)) and not request.id:
                        continue
                except (OSError, ValueError, TypeError):
                    if digest not in lookup:
                        missing += 1
                if digest not in lookup:
                    continue
                locator, root = lookup[digest]
                db.execute('UPDATE comic_chapters SET locator=? WHERE id=?', (dumps(locator), chapter_id))
                db.execute('UPDATE comics SET source_key=?,updated_at=? WHERE id=?', (root, now(), cid))
                updated += 1
        return {'updated': updated, 'missing': missing, 'warnings': warnings}


def register_local(app, store):
    importer, router = LocalImport(store), APIRouter(prefix='/api/comics/import')
    router.get('/directories')(importer.directories)
    router.post('/forget')(importer.forget)
    router.post('/preview')(importer.preview)
    router.post('/confirm')(importer.confirm)
    router.post('/relink')(importer.relink)
    router.post('/rescan')(importer.rescan)
    app.include_router(router)
