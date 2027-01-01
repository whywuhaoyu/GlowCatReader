"""数据库一致快照与附件成套备份。恢复失败保留旧代次目录。"""
import hashlib
from contextlib import closing, contextmanager
import json
import logging
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import re
import zipfile
import tempfile
from fastapi import HTTPException
from .backup_validation import validate_database
from .material_validation import validate_materials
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


def _exclude_previews(db):
    # 仅处理私有副本。旧预览可能溢出多页，重建快照使已释放的内容也不进入 ZIP。
    if db.execute("SELECT 1 FROM jobs WHERE kind IN ('book_scan','book_search') LIMIT 1").fetchone():
        db.execute('PRAGMA secure_delete=ON')
        db.execute("DELETE FROM jobs WHERE kind IN ('book_scan','book_search')")
        db.commit()
        db.execute('VACUUM')


def _unreferenced_assets(db, files):
    # documents 本身也是资料入口。保留回收站、写作修订、共享文档及同目录的预览资源。
    documents = {path for path, in db.execute('SELECT path FROM documents')}
    folders = {str(PurePosixPath(path).parent) for path in documents}
    covers = {path for pair in db.execute(
        "SELECT json_extract(data,'$.cover.path'),json_extract(data,'$.cover_previous.path') FROM books")
        for path in pair if path}
    skipped = []
    for path in files:
        if not path.startswith('assets/') or path in documents or path in covers:
            continue
        # 仅识别程序生成的两类路径，旧版或用途不明的附件继续保留。
        if re.fullmatch(r'assets/covers/[a-f0-9]{64}\.(?:png|jpe?g|webp)', path):
            skipped.append(path)
        elif (re.fullmatch(r'assets/[a-f0-9-]{36}/(?:source\.(?:txt|md|epub|pdf)|preview\.json)', path)
              and str(PurePosixPath(path).parent) not in folders):
            skipped.append(path)
    return sorted(skipped)


def _comic_coverage(db, files):
    downloads = [name for name in files if name.startswith('comic-downloads/')]
    pages = {}
    for name in downloads:
        match = re.fullmatch(r'comic-downloads/([a-f0-9-]{36})/(0|[1-9][0-9]{0,8})\.page', name)
        if match and files[name]['size'] > 0:
            pages.setdefault(match[1], []).append(int(match[2]))
    linked = copied = complete = partial = missing = 0
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='comic_chapters'").fetchone():
        for key, raw, count, downloaded in db.execute('SELECT id,locator,page_count,downloaded FROM comic_chapters'):
            loc = json.loads(raw)
            if loc['kind'] == 'local':
                linked += 1
            elif loc['kind'] == 'copy':
                copied += 1
            elif loc['kind'] == 'download':
                # 同一归档可含多章。按章节逐一计页，归档缺失时只记缺口。
                if files.get(loc['path'], {}).get('size', 0) > 0:
                    complete += count
                else:
                    missing += count
            elif loc['kind'] == 'network' and loc.get('chapter_id') == key:
                available = sum(index < count for index in pages.get(key, []))
                if downloaded and available == count:
                    complete += count
                elif available or downloaded:
                    partial += available
                    missing += count - available
    return dict(comic_linked_chapters=linked, comic_copied_chapters=copied,
                comic_download_files=len(downloads), comic_download_pages=complete,
                comic_archive_files=sum(PurePosixPath(name).stem == 'archive' for name in downloads),
                comic_partial_pages=partial, comic_missing_pages=missing)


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
        self.pending_preservation = None

    def create(self, label='手动备份', progress=None):
        return self._save(label, progress, preservation=False, comics=True)

    def export_comics(self, linked):
        return self._save('本地备份', None, preservation=False, comics=True, linked=linked)

    def _save(self, label, progress, *, preservation, comics=False, linked=False):
        directory = self.store.root / 'backups'
        directory.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='local-backup-', dir=self.store.root / 'runtime') as temporary:
            path, skipped = self._create(label, progress, Path(temporary), preservation=preservation, comics=comics, linked=linked)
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
                    'label': info['label'], 'skipped_assets': skipped,
                    'comic_linked_chapters': info['comic_linked_chapters'],
                    'comic_copied_chapters': info['comic_copied_chapters'],
                    **({'preservation': info['preservation']} if info.get('preservation') else {})}

    def _snapshot_files(self, staging, comics):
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
        with closing(sqlite3.connect(snapshot)) as db:
            _exclude_previews(db)
        return files

    def _damage_marker(self, db, files, allow_damaged, open_preview):
        from .online_schema import validate as validate_online
        issues = validate_book_archive(db, files, allow_damaged=allow_damaged)
        chapters = validate_online(db, allow_damaged=allow_damaged)
        try:
            validate_materials(db, files=files, open_preview=open_preview)
        except ValueError as error:
            if not allow_damaged:
                raise
            # 只记录首次阻断原因。保全包二次核对时必须得到相同的业务错误。
            issues.append({'kind': 'material', 'title': str(error), 'status': 'changed'})
        if not issues and not chapters:
            return None
        marker = {'restorable': False, 'issues': issues + chapters}
        if chapters:
            marker.update(source_generation=self.store.meta(db, 'generation'), online_chapters=len(chapters))
        return marker

    def _create(self, label, progress, staging, *, preservation=False, comics=False, linked=False):
        files = self._snapshot_files(staging, comics)
        snapshot = files['inkdesk.sqlite3']
        with closing(sqlite3.connect(snapshot)) as db:
            skipped = [] if preservation else _unreferenced_assets(db, files)
            original_count = db.execute("SELECT COUNT(*) FROM comic_chapters WHERE json_extract(locator,'$.kind')='local'").fetchone()[0]
        for path in skipped:
            files.pop(path)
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
        scope = {'linked_chapters': 0 if linked else original_count,
                 'embedded_chapters': original_count if linked else 0}
        if original_count:
            label += (' · 已包含 ' if linked else ' · 需另存 ') + str(original_count) + ' 话漫画原件'
        elif label == '本地备份':
            label += ' · 无原位置引用'
        manifest = {'format': 'inkdesk-backup', 'version': 2, 'schema_version': snapshot_version,
                    'created_at': now(), 'label': label, 'comic_scope': scope, 'files': {}}
        path = staging / 'backup.zip'
        with zipfile.ZipFile(path.with_suffix('.pending'), 'w', zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
            for key, file in files.items():
                if not file.is_file():
                    if preservation:
                        raise ValueError('保全期间有原文件无法读取')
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
                if preservation:
                    marker = self._damage_marker(snapshot_db, manifest['files'], True, lambda key: files[key].open('rb'))
                    if marker:
                        manifest['preservation'] = marker
                else:
                    validate_book_archive(snapshot_db, manifest['files'])
            archive.writestr('manifest.json', dumps(manifest))
        path.with_suffix('.pending').replace(path)
        return path, skipped

    @contextmanager
    def local_archive(self, path):
        yield Path(path)

    def inspect(self, path):
        try:
            with self.local_archive(path) as local:
                return self._inspect_file(local)
        except (OSError, sqlite3.Error, zipfile.BadZipFile, json.JSONDecodeError) as error:
            raise ValueError('备份无法完整读取。请核对 ZIP 文件和备份清单，当前书库未改变。') from error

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
                if (not isinstance(entry, dict) or type(entry.get('size')) is not int
                        or entry['size'] != archive.getinfo(name).file_size):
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
                with closing(sqlite3.connect(snapshot)) as snapshot_db:
                    _check_snapshot_schema(snapshot_db)
                    # 与恢复时相同，只在隔离的数据库副本上补充旧版资料表和分类字段。
                    from .material_schema import create_tables as create_material_tables
                    create_material_tables(snapshot_db)
                    expected_marker = self._damage_marker(snapshot_db, files, allow_preservation, archive.open)
                    from .comics import validate_comic_archive
                    validate_comic_archive(snapshot_db, files)
                    coverage = _comic_coverage(snapshot_db, files)
            marker = manifest.get('preservation')
            if marker is not None:
                if not allow_preservation:
                    raise ValueError('此归档仅用于保全损坏数据，不能直接恢复')
                if marker != expected_marker:
                    raise ValueError('保全归档的损坏标记与实际内容不一致')
            elif expected_marker:
                raise ValueError('保全归档缺少损坏标记')
        return {'fingerprint': fingerprint, 'created_at': manifest['created_at'], 'files': len(files), 'bytes': total,
                'label': manifest.get('label'), **coverage,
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

    def _confirm_preservation(self, request):
        pending = self.pending_preservation
        self.pending_preservation = None
        if not pending or pending[:2] != (request.generation, request.fingerprint):
            raise ValueError('本次核对已失效，请重新预览备份')
        rollback = pending[2]
        if request.confirmation != rollback['sha256']:
            raise ValueError('本次保全记录与确认内容不一致')
        # 只使用本机此前已核验的路径，不接受客户端提供的保全文件路径。
        info = self._inspect_file(rollback['path'], allow_preservation=True)
        if info['fingerprint'] != rollback['sha256'] or info.get('preservation') != rollback['preservation']:
            raise ValueError('保全包已变化，请重新核对')
        with zipfile.ZipFile(rollback['path']) as archive:
            expected = json.loads(archive.read('manifest.json'))['files']
        # 确认时重新取快照，避免用户核对期间的新编辑未被保全。外层持有书库写锁。
        with tempfile.TemporaryDirectory(prefix='check-preservation-', dir=self.store.root / 'runtime') as folder:
            current = self._snapshot_files(Path(folder), comics=True)
            if current.keys() != expected.keys() or any(
                    file.stat().st_size != expected[key]['size'] or sha256_file(file) != expected[key]['sha256']
                    for key, file in current.items()):
                raise ValueError('等待确认期间当前书库已变化，请暂停下载或等待更新结束后重新核对并保全')
        return rollback

    def _preserve_current(self, request):
        try:
            if request.confirmation:
                return self._confirm_preservation(request)
            self.pending_preservation = None
            rollback = self._save('恢复前数据保全', None, preservation=True, comics=True)
        except ValueError as error:
            raise ValueError('当前书库保全失败，未切换书库。' + str(error)) from error
        except (OSError, sqlite3.Error, zipfile.BadZipFile) as error:
            raise ValueError('当前书库保全失败，未切换书库。请检查磁盘空间和文件读写权限。') from error
        marker = rollback.get('preservation', {})
        count = marker.get('online_chapters', 0)
        material = next((i['title'] for i in marker.get('issues', []) if i.get('kind') == 'material'), '')
        if count or material:
            warning = (f'当前书库有 {count} 章离线正文校验异常。' if count else '')
            if material:
                warning += f'当前书库有资料校验异常。{material}。'
            self.pending_preservation = (request.generation, request.fingerprint, rollback)
            raise HTTPException(409, detail={
                'code': 'preservation_required', 'confirmation': rollback['sha256'],
                'name': rollback['name'],
                'message': warning + '已保全原始数据并复核，保全包不能直接恢复。'
                           '继续将切换到选中的备份，原书库目录会保留。取消将留在当前书库。',
            })
        return rollback

    def _restore_file(self, request, local, *, empty_target=False):
        try:
            info = self._inspect_file(local)
        except ValueError as error:
            raise ValueError('待恢复备份校验失败，未切换书库。' + str(error)) from error
        except (OSError, sqlite3.Error, zipfile.BadZipFile) as error:
            raise ValueError('待恢复备份无法完整读取，未切换书库。请检查文件和磁盘空间。') from error
        if info['fingerprint'] != request.fingerprint:
            raise ValueError('备份在预览后发生变化，请重新核对')
        self.jobs.cancel_all()
        if self.store.generation() != request.generation:
            raise ValueError('数据已改变，请重新载入')
        # empty_target 仅供独立命令行恢复到刚创建、尚无用户数据的目录。
        with self.store.lock:
            if self.store.generation() != request.generation:
                raise ValueError('数据已改变，请重新载入')
            rollback = None if empty_target else self._preserve_current(request)
            self.store.maintenance = True
            old_directory = self.store.directory
            destination_store = self.store.root / 'stores' / uid()
            # 让解压路径与最终 stores/<UUID> 等长，避免有效附件仅在 Windows 中转时超长。
            temporary_id = destination_store.name.replace('-', '')[:27]
            new_directory = self.store.root / 'runtime' / ('restore-' + temporary_id)
            stage = '解压待恢复备份'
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
                stage = '校验并写入恢复数据库'
                database = new_directory / 'inkdesk.sqlite3'
                with closing(sqlite3.connect(database)) as db:
                    _check_snapshot_schema(db)
                    if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or db.execute('PRAGMA foreign_key_check').fetchall():
                        raise ValueError('恢复数据库完整性校验失败')
                    version = self.store.meta(db, 'schema_version')
                    if version != SCHEMA_VERSION or version != manifest['schema_version']:
                        raise ValueError('恢复数据库内部版本不兼容')
                    _exclude_previews(db)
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
                    # 即使旧备份没有任何标记，也不从恢复前的设备缓存迁入收藏或官网目录。
                    self.store.set_meta(db, 'preferences_restored', True)
                    self.store.set_meta(db, 'reading_assistant_consent', '')
                    db.execute("UPDATE jobs SET status='paused' WHERE status IN ('running','queued')")
                    self.store.set_meta(db, 'schema_version', SCHEMA_VERSION)
                    from .comic_local import restore_local
                    from .comic_network import restore_network
                    with closing(sqlite3.connect(self.store.database.as_uri() + '?mode=ro', uri=True)) as previous_db:
                        unconfirmed = restore_local(db, previous_db)
                        # 库内配置可以恢复，本机密钥不会随库切换。只沿用此前已确认的同一地址。
                        restored = self.store.meta(db, 'reading_assistant_config') or {}
                        previous = self.store.meta(previous_db, 'reading_assistant_config') or {}
                        if restored and (previous.get('key_pending') or
                                         restored.get('base_url') != previous.get('base_url')):
                            restored['key_pending'] = True
                            self.store.set_meta(db, 'reading_assistant_config', restored)
                    restore_network(db)
                    online_schema.restore(db)
                    db.commit()
                for folder in ['assets', 'imports', 'journal']:
                    (new_directory / folder).mkdir(exist_ok=True)
                with closing(sqlite3.connect(database)) as db:
                    validate_database(db, new_directory)
                stage = '切换书库'
                new_directory = new_directory.rename(destination_store)
                atomic_json(self.store.root / 'current.json', {'store': new_directory.name, 'generation': generation})
                self.store.directory = new_directory
            except (OSError, sqlite3.Error, zipfile.BadZipFile) as error:
                self.store.directory = old_directory
                raise ValueError(f'{stage}失败，原书库仍在使用。请检查书库路径长度、磁盘空间、文件完整性与读写权限。') from error
            except Exception:
                self.store.directory = old_directory
                raise
            finally:
                self.store.maintenance = False
                if self.store.directory == old_directory and new_directory.exists():
                    logging.getLogger(__name__).warning('恢复目录未激活，保留 %s/%s，阶段 %s',
                                                        new_directory.parent.name, new_directory.name, stage)
            message = '备份已恢复，原数据已保留。网络来源已暂停。'
            if unconfirmed:
                message += f' 另有 {unconfirmed} 话漫画的原位置尚未在本机确认，请到漫画空间重新定位。'
            if rollback and rollback.get('preservation'):
                marker = rollback['preservation']
                issues = [item for item in marker['issues'] if item.get('kind') not in ('online_chapter', 'material')]
                if any(item.get('kind') == 'material' for item in marker['issues']):
                    message += ' 恢复前有资料校验异常。'
                if issues:
                    missing = sum(item['status'] == 'missing' for item in issues)
                    message += f' 恢复前有 {len(issues)} 份书籍文件异常，其中 {missing} 份缺失。'
                if marker.get('online_chapters'):
                    message += f" 恢复前有 {marker['online_chapters']} 章离线正文校验异常。"
                message += '请检查保全记录，这份保全归档无法直接恢复。'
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
                    if not marked and not isinstance(manifest.get('comic_scope'), dict):
                        purpose = item.get('label')
                        if not purpose or purpose == '含离线漫画的完整备份':
                            purpose = '旧版备份'
                        item['label'] = purpose + ' · 原件范围待核对'
                    marker = manifest.get('preservation')
                    if marked:
                        issues = marker.get('issues') if isinstance(marker, dict) else None
                        if not isinstance(issues, list) or any(not isinstance(issue, dict) or issue.get('status') not in ('missing', 'changed') for issue in issues):
                            raise ValueError('保全记录无效')
                        item['preservation'] = {'restorable': False, 'issues': [
                            {'title': str(issue.get('title') or ''), 'path': issue.get('path') if isinstance(issue.get('path'), str) else None, 'status': issue['status']}
                            for issue in issues]}
                        item['preservation']['material_error'] = next((
                            str(issue.get('title', ''))[:240] for issue in issues if issue.get('kind') == 'material'), '')
                        item['preservation']['online_chapters'] = sum(
                            issue.get('kind') == 'online_chapter' for issue in issues)
            except (OSError, ValueError, KeyError, zipfile.BadZipFile, UnicodeError):
                if marked:
                    item['preservation'] = {'restorable': False, 'issues': None}
            result.append(item)
        return result
