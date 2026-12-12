"""仅管理此资料库自身下载且能通过本机写入凭据复核的离线漫画。"""
from collections import OrderedDict
import hashlib
import json
from pathlib import Path
import re
import stat
import time
from uuid import UUID

from .comic_network import _locations, archive_store, safe_path
from .comic_net_sources import ARCHIVES
from .store import uid, now


def _safe_file(store, path):
    # 下载目录由本机 runtime 选择，绝不接受还原库或浏览器给出的绝对删除路径。
    key = path.parent.name
    if (str(UUID(key)) != key or path.parent.parent.name != 'comic-downloads'
            or path.parents[2] not in _locations(store)[1] or path.resolve(strict=True) != path
            or not (re.fullmatch(r'(0|[1-9][0-9]*)\.page', path.name)
                    or (path.stem == 'archive' and path.suffix in ARCHIVES))):
        raise ValueError('下载路径已变化，无法确认归属')
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not info.st_ino
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError('仅能移除独立的普通下载文件')
    return [str(path), info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]


def _receipt(store, key):
    if str(UUID(key)) != key:
        raise ValueError('无效的下载目录')
    folder = store.root / 'runtime' / ('comic-receipts-' + store.directory.name)
    path = folder / (key + '.jsonl')
    if path.resolve() != path:
        raise ValueError('下载记录路径无效')
    return path


def record_download(store, path):
    """仅在下载器把新建文件写入最终位置后调用。备份不携带本机删除授权。"""
    identity = _safe_file(store, path)
    receipt = _receipt(store, path.parent.name)
    receipt.parent.mkdir(parents=True, exist_ok=True)
    with receipt.open('a', encoding='utf-8', newline='\n') as handle:
        handle.write(json.dumps(identity, ensure_ascii=False) + '\n')


def _receipts(store, folder):
    receipt = _receipt(store, folder.name)
    if not receipt.is_file():
        return {}
    with receipt.open(encoding='utf-8') as stream:
        return {row[0]: row for row in map(json.loads, stream)}


def _owned_files(store, row):
    locator = json.loads(row['locator'])
    if locator.get('kind') == 'download':
        base = archive_store(store, locator)
        path = base.directory / locator['path']
        if path.relative_to(base.directory).as_posix() != locator['path']:
            raise ValueError('下载路径无效')
        return [path], True
    if (locator.get('kind') != 'network' or row['id'] != locator.get('chapter_id')
            or not 0 < row['page_count'] <= 30000):
        raise ValueError('无效的下载章节')
    folder = safe_path(store, row['id'])
    return [folder / f'{i}.page' for i in range(row['page_count'])], False


def _downloads(db):
    return db.execute("""SELECT c.title AS comic_title,h.id,h.comic_id,h.title,h.locator,h.page_count,
            h.downloaded,d.status FROM comic_chapters h JOIN comics c ON h.comic_id=c.id
            JOIN comic_subscriptions s ON s.comic_id=c.id LEFT JOIN comic_downloads d ON d.chapter_id=h.id
            WHERE c.source='network' AND (h.downloaded=1 OR d.done>0)
            ORDER BY c.title,c.id,h.position""")


def _summary(store, db):
    groups, shared = {}, {}
    for row in _downloads(db):
        group = groups.setdefault(row['comic_id'], dict(id=row['comic_id'], title=row['comic_title'], size=0, entries=[]))
        item = dict(id=row['id'], titles=[row['title']], size=0, path='', count=0, reason='', archive=False)
        try:
            files, archive = _owned_files(store, row)
            path = files[0] if archive else files[0].parent
            if archive and path in shared:
                shared[path]['titles'].append(row['title'])
                continue
            item.update(archive=archive, path=str(path))
            if archive:
                shared[path] = item
            receipts = _receipts(store, files[0].parent)
            for file in files:
                if not file.exists():
                    continue
                identity = _safe_file(store, file)
                item['count'] += 1
                item['size'] += identity[3]
                if receipts.get(str(file)) != identity:
                    item['reason'] = '缺少本机下载凭据或文件已更改，仅可查看'
            if not row['downloaded'] or row['status'] in ('waiting','running'):
                item['reason'] = '下载尚未完成'
            elif item['count'] != len(files):
                item['reason'] = '文件不完整，请重新获取'
        except (IndexError, KeyError, OSError, TypeError, ValueError):
            item['reason'] = '文件缺失或位置无效'
        group['entries'].append(item)
        group['size'] += item['size']
    return list(groups.values())


def _plan(store, db, key):
    row = next((r for r in _downloads(db) if r['id'] == key), None)
    if not row or not row['downloaded'] or row['status'] in ('waiting','running'):
        raise ValueError('请先刷新下载记录，正在下载的章节不可移除')
    files, archive = _owned_files(store, row)
    receipts = _receipts(store, files[0].parent)
    affected, protected = [], set()
    archive_path = json.loads(row['locator']).get('path')
    # 同一压缩包中的多话共享实体文件，必须一起提示和更新。其他本地引用一律保留。
    for entry in db.execute('SELECT id,comic_id,title,locator,downloaded FROM comic_chapters'):
        loc = json.loads(entry['locator'])
        if loc.get('kind') == 'local' and loc.get('path'):
            protected.add(Path(loc['path']))
        if ((archive and loc.get('kind') == 'download' and loc.get('path') == archive_path)
                or (not archive and loc.get('kind') == 'network' and loc.get('chapter_id') == key)):
            if row['comic_id'] != entry['comic_id'] or not entry['downloaded'] or (not archive and key != entry['id']):
                raise ValueError('文件由其他漫画共用，已保留')
            affected.append([entry['id'], entry['title']])
    evidence, output = [], []
    for path in files:
        identity = _safe_file(store, path)
        if receipts.get(str(path)) != identity or path in protected or any(p in protected for p in path.parents):
            raise ValueError('文件已变更、正被本地漫画引用或无法确认本机下载记录')
        with path.open('rb') as source:
            checksum = hashlib.file_digest(source, 'sha256').hexdigest()
        evidence.append((identity, checksum))
        output.append(dict(path=str(path), size=identity[3], purpose='离线漫画整包' if archive else '漫画离线页'))
    return dict(id=key, title=row['comic_title'], chapters=affected, files=output), evidence


def register_storage(app, store, network):
    """移除请求只接受短时、单次凭据。每一轮确认均重新解析真实文件，不接收客户端路径。"""
    tickets = OrderedDict()

    @app.get('/api/comics/storage/offline')
    def offline():
        with store.transaction() as db:
            return {'items': _summary(store, db)}

    @app.post('/api/comics/storage/remove-preview')
    def preview(body: dict):
        with network.pause_writes(), store.transaction() as db:
            generation = store.meta(db, 'generation')
            phase, key, previous = 1, body.get('chapter_id'), None
            if 'token' in body:
                prior = tickets.pop(str(body['token']), None)
                if not prior or prior[0] <= time.monotonic() or generation != prior[1] or prior[2] != 1:
                    raise ValueError('确认已失效，请重新检查下载文件')
                phase, key, previous = 2, prior[3], prior[4]
            try:
                result, evidence = _plan(store, db, key)
            except (IndexError, KeyError, OSError, TypeError, ValueError) as exc:
                raise ValueError('文件不完整、仍被引用或缺少下载凭据，已保留') from exc
            if previous and previous != (result, evidence):
                raise ValueError('下载文件已变化，请重新检查')
            token = uid()
            while len(tickets) >= 8:
                tickets.popitem(last=False)
            tickets[token] = (time.monotonic()+300, generation, phase, key, (result, evidence))
            return dict(result, token=token, phase=phase)

    @app.post('/api/comics/storage/remove')
    def remove(body: dict):
        with network.pause_writes(), store.transaction() as db:
            prior = tickets.pop(str(body.get('token')), None)
            if not prior or prior[0] <= time.monotonic() or prior[1] != store.meta(db,'generation') or prior[2] != 2:
                raise ValueError('请重新核对下载文件并完成两次确认')
            try:
                result, evidence = _plan(store, db, prior[3])
            except (IndexError, KeyError, OSError, TypeError, ValueError) as exc:
                raise ValueError('下载文件已变化或无法确认归属，已保留') from exc
            if (result,evidence) != prior[4]:
                raise ValueError('文件或用途已变化，已保留')
            removed = 0
            for identity, _ in evidence:
                try:
                    path = Path(identity[0])
                    if _safe_file(store, path) != identity:
                        break
                    path.unlink()
                    removed += 1
                except (ValueError, OSError):
                    break
            if not removed:
                raise ValueError('文件被占用或位置已改变，已保留')
            for chapter, _ in result['chapters']:
                db.execute('UPDATE comic_chapters SET downloaded=0 WHERE id=?', (chapter,))
                remaining = evidence[removed:]
                db.execute("""UPDATE comic_downloads SET status=?,done=?,size=?,updated=?,error=''
                            WHERE chapter_id=?""", ('failed' if remaining else 'cancelled', len(remaining),
                            sum(entry[0][3] for entry in remaining), now(), chapter))
            network.clear_cache()
            return {'removed':removed, 'remaining':len(evidence)-removed}
