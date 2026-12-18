"""数据库一致快照与附件成套备份。恢复失败保留旧代次目录。"""
import hashlib
from contextlib import closing, contextmanager
import json
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import re
import zipfile
import tempfile
from .backup_validation import validate_database
from .books_validation import validate_book_archive
from .store import SCHEMA_VERSION, atomic_json, dumps, now, uid


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _check_snapshot_schema(db):
    # 备份只承载数据；自定义触发器可在恢复期间悄悄改回已经校验过的漫画位置。
    db.execute('PRAGMA trusted_schema=OFF')
    if db.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger','view') LIMIT 1").fetchone():
        raise ValueError('备份数据库含不受支持的触发器或视图')
    if any(row[2] in ('virtual', 'shadow') for row in db.execute('PRAGMA table_list')):
        raise ValueError('备份数据库含不受支持的虚拟表')


def safe_members(archive):
    names = set()
    canonical, folders = set(), set()
    for item in archive.infolist():
        path = PurePosixPath(item.filename)
        if item.is_dir():
            continue
        if path.is_absolute() or '..' in path.parts or '\\' in item.filename or ':' in item.filename or item.filename in names or (item.external_attr >> 16) & 0o170000 == 0o120000:
            raise ValueError('备份包含不安全或重复的附件路径')
        parts = item.filename.split('/')
        if any(not p or p in ['.', '..'] or p.endswith(('.', ' ')) or re.search(r'[<>"|?*\x00-\x1f]', p) or re.fullmatch(r'(?:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?', p, re.I) for p in parts):
            raise ValueError('文件包含不安全的 Windows 路径')
        normalized = '/'.join(parts).casefold()
        # 离线导出可包含数万页，通过祖先目录索引检查冲突，避免逐项两两比较。
        parents = [p.as_posix().casefold() for p in path.parents if p != PurePosixPath('.')]
        if normalized in canonical or normalized in folders or any(p in canonical for p in parents):
            raise ValueError('备份路径在 Windows 上发生冲突')
        folders.update(parents)
        canonical.add(normalized)
        names.add(item.filename)
    return names


class Backups:
    def __init__(self, store, jobs):
        self.store, self.jobs = store, jobs

    def create(self, label='手动备份', progress=None):
        return self._save(label, progress, preservation=False, comics=True)

    def export_comics(self, linked):
        return self._save('含离线漫画的完整备份', None, preservation=False, comics=True, linked=linked)

    def _save(self, label, progress, *, preservation, comics=False, linked=False):
        directory = self.store.root / 'backups'
        directory.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='local-backup-', dir=self.store.root / 'runtime') as temporary:
            path = self._create(label, progress, Path(temporary), preservation=preservation, comics=comics, linked=linked)
            info = self._inspect_file(path, allow_preservation=preservation)
            prefix = 'InkDesk-preservation-' if info.get('preservation') else 'InkDesk-'
            filename = prefix + info['created_at'].replace(':', '').replace('-', '').replace('.', '') + '-' + uid() + '.zip'
            destination = directory / filename
            if destination.exists():
                raise ValueError('本地备份文件已存在，未覆盖原备份')
            # 同一数据根内完成校验后再移动；Windows rename 不覆盖同名文件。
            path.rename(destination)
            return {'name': destination.name, 'path': str(destination), 'bytes': destination.stat().st_size,
                    'sha256': info['fingerprint'], 'created_at': info['created_at'],
                    **({'preservation': info['preservation']} if info.get('preservation') else {})}

    def _create(self, label, progress, staging, *, preservation=False, comics=False, linked=False):
        # 仅在数据库快照与文件清单采集瞬间持全局锁；大体积复制、哈希与 ZIP 压缩全部在锁外完成，避免备份期间冻结全站。
        with self.store.lock:
            snapshot = staging / 'inkdesk.sqlite3'
            with closing(sqlite3.connect(self.store.database.as_uri() + '?mode=ro', uri=True)) as original, closing(sqlite3.connect(snapshot)) as target:
                original.backup(target)
            files = {'inkdesk.sqlite3': snapshot}
            if comics:
                from .comic_network import download_files
                files.update(download_files(self.store))
            for folder in ['assets', 'imports', 'journal']:
                for file in (self.store.directory / folder).rglob('*'):
                    if file.is_file() and not file.is_symlink() and not file.name.endswith('.pending'):
                        files[file.relative_to(self.store.directory).as_posix()] = file
        if linked:
            # 只改备份内的快照，原库仍指向用户目录。
            from .comic_local import copy_locator
            copies = {}
            with closing(sqlite3.connect(snapshot)) as db:
                for chapter_id, raw in db.execute("SELECT id,locator FROM comic_chapters WHERE json_extract(locator,'$.kind')='local'").fetchall():
                    copied = copy_locator(staging, json.loads(raw), copies)
                    files[copied['path']] = staging / copied['path']
                    db.execute('UPDATE comic_chapters SET locator=? WHERE id=?', (dumps(copied), chapter_id))
                db.execute("UPDATE comics SET source='copy' WHERE source='local'")
                db.commit()
        total_bytes = sum(file.stat().st_size for file in files.values() if file.is_file())
        completed_bytes = 0
        if progress:
            progress(phase='backup', message='正在备份数据库和原始资料',
                     completed_bytes=0, total_bytes=total_bytes)
        with closing(sqlite3.connect(snapshot)) as snapshot_db:
            snapshot_version = self.store.meta(snapshot_db, 'schema_version')
        manifest = {'format': 'inkdesk-backup', 'version': 2, 'schema_version': snapshot_version,
                    'created_at': now(), 'label': label, 'files': {}}
        path = staging / 'backup.zip'
        with zipfile.ZipFile(path.with_suffix('.pending'), 'w', zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
            for key, file in files.items():
                if not file.is_file():
                    continue
                digest, size = hashlib.sha256(), 0
                with file.open('rb') as source, archive.open(key, 'w', force_zip64=True) as target:
                    for block in iter(lambda: source.read(1024 * 1024), b''):
                        target.write(block)
                        digest.update(block)
                        size += len(block)
                        completed_bytes += len(block)
                        if progress:
                            progress(completed_bytes=completed_bytes)
                manifest['files'][key] = {'sha256': digest.hexdigest(), 'size': size}
            with closing(sqlite3.connect(snapshot.as_uri() + '?mode=ro', uri=True)) as snapshot_db:
                issues = validate_book_archive(snapshot_db, manifest['files'], allow_damaged=preservation)
            if issues:
                manifest['preservation'] = {'restorable': False, 'issues': issues}
            archive.writestr('manifest.json', dumps(manifest))
        path.with_suffix('.pending').replace(path)
        return path

    @contextmanager
    def local_archive(self, path):
        yield Path(path)

    def inspect(self, path):
        with self.local_archive(path) as local:
            return self._inspect_file(local)

    def _inspect_file(self, path, *, allow_preservation=False):
        file = Path(path)
        if not file.is_file() or file.suffix.lower() != '.zip':
            raise ValueError('请选择光猫阅读的完整备份 ZIP')
        fingerprint = sha256_file(file)
        with zipfile.ZipFile(file) as archive:
            names = safe_members(archive)
            if 'manifest.json' not in names or archive.getinfo('manifest.json').file_size > 64 * 1024 * 1024:
                raise ValueError('备份缺少有效清单')
            manifest = json.loads(archive.read('manifest.json'))
            if manifest.get('format') != 'inkdesk-backup' or manifest.get('version') not in (1, 2) or manifest.get('schema_version') != SCHEMA_VERSION:
                raise ValueError('备份格式或数据库版本不兼容')
            if 'preservation' in manifest and not allow_preservation:
                raise ValueError('此归档仅用于保全损坏数据，不能直接恢复')
            files = manifest.get('files')
            if not isinstance(files, dict) or set(files) != names - {'manifest.json'} or 'inkdesk.sqlite3' not in files:
                raise ValueError('备份清单与文件不一致')
            total = 0
            for name, entry in files.items():
                allowed = ('assets/', 'imports/', 'journal/', 'comic-downloads/') if manifest['version'] == 2 else ('assets/', 'imports/')
                if name != 'inkdesk.sqlite3' and not name.startswith(allowed):
                    raise ValueError('备份包含非数据文件')
                if not isinstance(entry, dict) or entry.get('size') != archive.getinfo(name).file_size:
                    raise ValueError('备份文件大小不一致')
                total += entry['size']
            if total > shutil.disk_usage(self.store.root).free * .8:
                raise ValueError('数据盘剩余空间不足以恢复并保留原数据')
            for name, entry in files.items():
                digest = hashlib.sha256()
                with archive.open(name) as handle:
                    for block in iter(lambda: handle.read(1024 * 1024), b''):
                        digest.update(block)
                if digest.hexdigest() != entry['sha256']:
                    raise ValueError('备份校验失败：' + name)
            # 清单只证明文件与清单一致，还要核对归档中的数据库书籍记录。
            with tempfile.TemporaryDirectory(prefix='book-backup-check-', dir=self.store.root / 'runtime') as temporary:
                snapshot = Path(temporary) / 'inkdesk.sqlite3'
                with archive.open('inkdesk.sqlite3') as source, snapshot.open('wb') as target:
                    shutil.copyfileobj(source, target, 1024 * 1024)
                with closing(sqlite3.connect(snapshot.as_uri() + '?mode=ro', uri=True)) as snapshot_db:
                    _check_snapshot_schema(snapshot_db)
                    issues = validate_book_archive(snapshot_db, files, allow_damaged=allow_preservation)
                    from .comics import validate_comic_archive
                    validate_comic_archive(snapshot_db, files)
                    from .online_schema import validate as validate_online
                    validate_online(snapshot_db)
                    linked_chapters = copied_chapters = 0
                    if snapshot_db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='comic_chapters'").fetchone():
                        linked_chapters, copied_chapters = snapshot_db.execute(
                            """SELECT COUNT(CASE WHEN json_extract(locator,'$.kind')='local' THEN 1 END),
                                      COUNT(CASE WHEN json_extract(locator,'$.kind')='copy' THEN 1 END)
                                 FROM comic_chapters""").fetchone()
            marker = manifest.get('preservation')
            if marker is not None:
                if not allow_preservation:
                    raise ValueError('此归档仅用于保全损坏数据，不能直接恢复')
                if not issues or marker != {'restorable': False, 'issues': issues}:
                    raise ValueError('保全归档的损坏标记与实际内容不一致')
            elif issues:
                raise ValueError('保全归档缺少损坏标记')
        return {'fingerprint': fingerprint, 'created_at': manifest['created_at'], 'files': len(files), 'bytes': total,
                'comic_download_files': sum(name.startswith('comic-downloads/') for name in files),
                'comic_linked_chapters': linked_chapters, 'comic_copied_chapters': copied_chapters,
                **({'preservation': marker} if marker is not None else {})}

    def restore(self, request):
        with self.jobs.lock:
            if self.jobs.suspended:
                raise ValueError('已有恢复或退出操作正在执行')
            self.jobs.suspended = True
        try:
            return self._restore(request)
        finally:
            with self.jobs.lock:
                self.jobs.suspended = False

    def _restore(self, request):
        with self.local_archive(request.path) as local:
            return self._restore_file(request, local)

    def _restore_file(self, request, local, *, empty_target=False):
        info = self._inspect_file(local)
        if info['fingerprint'] != request.fingerprint:
            raise ValueError('备份在预览后发生变化，请重新核对')
        self.jobs.cancel_all()
        if self.store.generation() != request.generation:
            raise ValueError('数据已改变，请重新载入')
        # empty_target 仅供独立命令行恢复到刚创建、尚无用户数据的目录。
        with self.store.lock:
            if self.store.generation() != request.generation:
                raise ValueError('数据已改变，请重新载入')
            rollback = None if empty_target else self._save('恢复前数据保全', None, preservation=True, comics=True)
            self.store.maintenance = True
            old_directory = self.store.directory
            new_directory = self.store.root / 'stores' / uid()
            try:
                new_directory.mkdir()
                with zipfile.ZipFile(local) as archive:
                    names = safe_members(archive)
                    manifest = json.loads(archive.read('manifest.json'))
                    for name in names - {'manifest.json'}:
                        destination = new_directory.joinpath(*PurePosixPath(name).parts)
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        with archive.open(name) as source, destination.open('wb') as target:
                            shutil.copyfileobj(source, target, 1024 * 1024)
                        if sha256_file(destination) != manifest['files'][name]['sha256']:
                            raise ValueError('恢复时发现文件发生变化，原数据保留')
                if sha256_file(local) != request.fingerprint:
                    raise ValueError('恢复期间备份文件发生变化，原数据保留')
                database = new_directory / 'inkdesk.sqlite3'
                with closing(sqlite3.connect(database)) as db:
                    _check_snapshot_schema(db)
                    if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or db.execute('PRAGMA foreign_key_check').fetchall():
                        raise ValueError('恢复数据库完整性校验失败')
                    version = self.store.meta(db, 'schema_version')
                    if version != SCHEMA_VERSION or version != manifest['schema_version']:
                        raise ValueError('恢复数据库内部版本不兼容')
                    from .material_schema import create_tables as create_material_tables
                    create_material_tables(db)
                    from .workbench_schema import create_tables as create_workbench_tables, interrupt_pending
                    create_workbench_tables(db)
                    interrupt_pending(db)
                    from .books_schema import create_tables as create_book_tables, interrupt_pending as interrupt_book_questions
                    create_book_tables(db)
                    from .comics import create_comic_tables
                    create_comic_tables(db)
                    from . import online_schema
                    online_schema.create_tables(db)
                    interrupt_book_questions(db)
                    # 外部任务不是备份资产；恢复后的库不续接旧代次的推理结果。
                    db.execute('UPDATE workbench_questions SET remote_id=NULL,instance_id=NULL')
                    db.execute("CREATE INDEX IF NOT EXISTS ix_jobs_parent ON jobs(json_extract(data,'$.parent_job'),kind)")
                    validate_database(db, new_directory)
                    previous_generation = self.store.meta(db, 'generation')
                    generation = uid()
                    self.store.set_meta(db, 'generation', generation)
                    self.store.set_meta(db, 'reading_assistant_consent', '')
                    db.execute("UPDATE jobs SET status='paused' WHERE status IN ('running','queued')")
                    self.store.set_meta(db, 'schema_version', SCHEMA_VERSION)
                    from .comic_local import restore_local
                    from .comic_network import restore_network
                    with closing(sqlite3.connect(self.store.database.as_uri() + '?mode=ro', uri=True)) as previous_db:
                        unconfirmed = restore_local(db, previous_db)
                    restore_network(db)
                    online_schema.restore(db)
                    db.commit()
                for folder in ['assets', 'imports', 'journal']:
                    (new_directory / folder).mkdir(exist_ok=True)
                with closing(sqlite3.connect(database)) as db:
                    validate_database(db, new_directory)
                atomic_json(self.store.root / 'current.json', {'store': new_directory.name, 'generation': generation})
                self.store.directory = new_directory
            except Exception:
                self.store.directory = old_directory
                raise
            finally:
                self.store.maintenance = False
            message = '备份已恢复，原数据已保留。网络来源已暂停。'
            if unconfirmed:
                message += f' 另有 {unconfirmed} 话漫画的原位置尚未在本机确认，请到漫画空间重新定位。'
            if rollback and rollback.get('preservation'):
                issues = rollback['preservation']['issues']
                missing = sum(item['status'] == 'missing' for item in issues)
                message += f' 恢复前有 {len(issues)} 本书的原件异常，其中 {missing} 本缺失。请检查保全记录，这份保全归档无法直接恢复。'
            return {'generation': generation, 'rollback': rollback, 'message': message}

    def list(self):
        result = []
        for file in sorted((self.store.root / 'backups').glob('*.zip'), reverse=True):
            if not file.is_file():
                continue
            item = {'name': '本机备份 · ' + file.name, 'path': str(file), 'bytes': file.stat().st_size}
            marked = file.name.startswith('InkDesk-preservation-')
            try:
                with zipfile.ZipFile(file) as archive:
                    info = archive.getinfo('manifest.json')
                    if info.file_size > 10 * 1024 * 1024:
                        raise ValueError('归档清单过大')
                    manifest = json.loads(archive.read(info))
                    if not isinstance(manifest, dict):
                        raise ValueError('归档清单无效')
                    if manifest.get('format') != 'inkdesk-backup':
                        raise ValueError('这份归档不属于当前应用')
                    if isinstance(manifest.get('created_at'), str):
                        item['created_at'] = manifest['created_at']
                    if isinstance(manifest.get('label'), str):
                        item['label'] = manifest['label']
                    marked = marked or 'preservation' in manifest
                    marker = manifest.get('preservation')
                    if marked:
                        issues = marker.get('issues') if isinstance(marker, dict) else None
                        if not isinstance(issues, list) or any(not isinstance(issue, dict) or issue.get('status') not in ('missing', 'changed') for issue in issues):
                            raise ValueError('保全记录无效')
                        item['preservation'] = {'restorable': False, 'issues': [
                            {'title': str(issue.get('title') or ''), 'path': issue.get('path') if isinstance(issue.get('path'), str) else None, 'status': issue['status']}
                            for issue in issues]}
            except (OSError, ValueError, KeyError, zipfile.BadZipFile, UnicodeError):
                if marked:
                    item['preservation'] = {'restorable': False, 'issues': None}
            result.append(item)
        return result
