"""仅管理此资料库自身下载且能通过本机写入凭据复核的离线漫画。"""
from collections import OrderedDict
import hashlib
import json
from pathlib import Path
import re
import stat
import time
from uuid import UUID

from .comic_network import _drop_page_list, _locations, archive_store, has_album_position, merge_ratings, safe_path
from .comic_net_sources import ARCHIVES
from .store import dumps, uid, now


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
            h.downloaded,d.status,d.done,s.source_id,json_extract(s.item,'$.rating') AS rating FROM comic_chapters h JOIN comics c ON h.comic_id=c.id
            JOIN comic_subscriptions s ON s.comic_id=c.id LEFT JOIN comic_downloads d ON d.chapter_id=h.id
            WHERE c.source='network' AND (h.downloaded=1 OR d.done>0)
            ORDER BY c.title,c.id,h.position""")


def _digest(evidence):
    return hashlib.sha256(dumps(evidence).encode()).hexdigest()


def _remaining(row, files):
    """只能继续上次双确认后中断的移除，不接受普通下载的残页。"""
    if row['downloaded']:
        return files, None
    pending = json.loads(row['locator']).get('pending_removal')
    if not pending:
        return files, None
    first, stop = pending['first'], pending['stop']
    if (type(first) is not int or type(stop) is not int or not 0 < first < stop <= len(files)
            or stop-first != row['done'] or not pending['digest']
            or any(p.exists() or p.is_symlink() for p in files[:first]+files[stop:])):
        raise ValueError('原先的离线文件范围已变化，已保留')
    return files[first:stop], pending['digest']


def _summary(store, db):
    groups, shared = {}, {}
    for row in _downloads(db):
        group = groups.setdefault(row['comic_id'], dict(id=row['comic_id'], comic_id=row['comic_id'],
                                  title=row['comic_title'], source_id=row['source_id'], rating=row['rating'], size=0, entries=[]))
        item = dict(id=row['id'], titles=[row['title']], size=0, path='', count=0, reason='', archive=False, pending_removal=False)
        try:
            files, archive = _owned_files(store, row)
            files, prior = _remaining(row, files)
            item['pending_removal'] = bool(prior)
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
            if json.loads(row['locator']).get('damaged'):
                item['reason'] = '离线页异常，已保留原文件，请核对备份'
            elif row['status'] in ('waiting','running') or not (row['downloaded'] or prior):
                item['reason'] = '下载尚未完成'
            elif item['count'] != len(files):
                item['reason'] = '文件不完整，请重新获取'
        except (IndexError, KeyError, OSError, TypeError, ValueError):
            item['reason'] = '文件缺失或位置无效'
        group['entries'].append(item)
        group['size'] += item['size']
    return merge_ratings(db,list(groups.values()))


def _plan(store, db, key):
    row = next((r for r in _downloads(db) if r['id'] == key), None)
    if not row or row['status'] in ('waiting','running'):
        raise ValueError('请先刷新下载记录，正在下载的章节不可移除')
    files, archive = _owned_files(store, row)
    files, prior = _remaining(row, files)
    if not (row['downloaded'] or prior) or json.loads(row['locator']).get('damaged'):
        raise ValueError('请先核对下载记录和文件完整性')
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
            if (row['comic_id'] != entry['comic_id'] or (not archive and key != entry['id'])
                    or not (entry['downloaded'] or prior)):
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
    if prior and _digest(evidence) != prior:
        raise ValueError('剩余文件与上次核对时不同，已保留')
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
            remaining = evidence[removed:]
            for chapter, _ in result['chapters']:
                loc = json.loads(db.execute('SELECT locator FROM comic_chapters WHERE id=?',(chapter,)).fetchone()[0])
                if remaining:
                    # 只记录本机核对过的连续剩余页及其身份和内容摘要，不沿用旧确认。
                    first = int(Path(result['files'][removed]['path']).stem)
                    loc['pending_removal'] = dict(first=first,stop=first+len(remaining),digest=_digest(remaining))
                    db.execute("""INSERT OR IGNORE INTO comic_downloads(chapter_id,status,updated)
                                VALUES(?,'failed',?)""",(chapter,now()))
                else:
                    loc.pop('pending_removal',None)
                    if loc.get('kind') == 'network' and (loc.get('refresh') or loc.get('revised')):
                        # 移除的是离线副本，旧书签和阅读位置仍然属于原版。
                        _drop_page_list(loc, False)
                        if not has_album_position(db, chapter):
                            loc.pop('revised', None)
                            loc.pop('page_signature', None)
                        loc.pop('damaged', None)
                        loc.pop('damaged_page', None)
                db.execute('UPDATE comic_chapters SET downloaded=0,locator=? WHERE id=?',(dumps(loc),chapter))
                db.execute("""UPDATE comic_downloads SET status=?,done=?,size=?,updated=?,error=?
                            WHERE chapter_id=?""", ('failed' if remaining else 'cancelled', len(remaining),
                            sum(entry[0][3] for entry in remaining), now(),
                            '移除未完成，请在存储管理中重新核对剩余文件' if remaining else '',chapter))
            network.clear_cache()
            return {'removed':removed, 'remaining':len(evidence)-removed}
