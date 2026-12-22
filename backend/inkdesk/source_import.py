"""小说、漫画的批量预检、导入与诊断。预检不会请求任何书源或执行规则。"""
import hashlib
import json
from typing import Literal
from urllib.parse import urlsplit
from pydantic import BaseModel, Field

from . import comic_net_sources as net, source_rules as rules, novel_sources
from .store import dumps, now, uid


class Preview(BaseModel):
    content: str = Field(default='', max_length=rules.MAX_IMPORT)
    url: str = Field(default='', max_length=4096)


class Selection(BaseModel):
    rule: dict
    action: Literal['skip', 'update', 'copy'] = 'skip'
    target_id: str = Field(default='', max_length=128)
    target_revision: str = Field(default='', max_length=64)


class Apply(BaseModel):
    generation: str
    items: list[Selection] = Field(min_length=1, max_length=rules.MAX_RULES)


class Keys(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=rules.MAX_RULES)


class Change(Keys):
    generation: str
    enabled: bool | None = None
    allow_download: bool | None = None


class Trial(BaseModel):
    rule: dict
    query: str = Field(default='',max_length=160)


class Check(BaseModel):
    source: str
    query: str = Field(default='', max_length=160)


def create_tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS novel_sources(
        id TEXT PRIMARY KEY, data TEXT NOT NULL, priority INTEGER NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS source_tests(
        family TEXT NOT NULL, id TEXT NOT NULL, checked TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(family,id))''')
    # 已经排过序的自定义书源保持原位，新增内置来源依次排在末尾。
    for src in novel_sources.BUILTINS.values():
        db.execute('''INSERT OR IGNORE INTO novel_sources
                      SELECT ?,?,COALESCE(MAX(priority),-1)+1 FROM novel_sources''',
                   (src['id'], dumps(dict(src, enabled=False))))


def identity(src):
    return src['kind'], src['url'].rstrip('/')


def public_rule(src):
    if src['kind'] == 'legado':
        return rules.normalize(src['rules'],str(src['rules'].get('bookSourceType'))=='2')['rules']
    if src['kind'] not in ('opds','webdav','direct','site') or src.get('lan') or '{token}' in src['url']:
        raise ValueError('内置来源、局域网地址和含凭据的配置不参与导出')
    # 只导出通过公网校验的字段。不能把检测日志、设备权限或本机密钥混进分享文件。
    safe = {k: src[k] for k in ('name','kind','url','domains','rules') if k in src}
    clean = rules.normalize(safe, True)
    return {k:clean[k] for k in safe}


def _preview(data, comic, candidates):
    known = set(candidates)
    raw = data.content
    if data.url:
        if raw:
            raise ValueError('请选择粘贴内容或 HTTPS 链接中的一种')
        url = rules.public_url(data.url)
        raw = net.request({'url':url}, url, rules.MAX_IMPORT)
    if len(raw if isinstance(raw, bytes) else raw.encode()) > rules.MAX_IMPORT:
        raise ValueError('单次导入文件总量不能超过 4 MB')
    try:
        obj = json.loads(raw.lstrip('\ufeff') if isinstance(raw, str) else raw)
    except (ValueError, UnicodeError, RecursionError):
        raise ValueError('不是完整的 UTF-8 JSON，请检查文件或链接返回内容') from None
    items = obj if isinstance(obj, list) else [obj]
    if not 0 < len(items) <= rules.MAX_RULES:
        raise ValueError('每批可预检 1 至 500 条规则')
    result = []
    for i, item in enumerate(items, 1):
        label = (item.get('bookSourceName') or item.get('name')) if isinstance(item, dict) else ''
        label = label[:90] if isinstance(label, str) and '://' not in label else ''
        try:
            src = rules.normalize(item, comic)
            targets, revision = candidates.get(identity(src), ([], ''))
            result.append(dict(index=i, name=src['name'], kind=src['kind'], host=urlsplit(src['url']).hostname,
                               duplicate=identity(src) in known, rule=public_rule(src), error='',
                               targets=targets, target_revision=revision))
            known.add(identity(src))
        except (ValueError, TypeError, AttributeError, RecursionError, KeyError) as e:
            result.append(dict(index=i, name=label or f'规则 {i}', error=str(e)[:160] if type(e) is ValueError else '规则结构不完整'))
    return result


def pause(db, key, comic, *, stop_follow=True):
    if comic:
        db.execute("""UPDATE comic_downloads SET status='paused',updated=? WHERE status IN ('waiting','running')
            AND chapter_id IN (SELECT h.id FROM comic_chapters h JOIN comic_subscriptions s
            ON h.comic_id=s.comic_id WHERE s.source_id=?)""", (now(), key))
        db.execute('UPDATE comic_subscriptions SET auto=0 WHERE source_id=?', (key,))
        db.execute("UPDATE comic_volumes SET status='paused' WHERE source_id=? AND status IN ('waiting','running')",(key,))
    else:
        db.execute("""UPDATE online_downloads SET status='paused',ticket='',updated=? WHERE status IN ('waiting','running')
            AND book_id IN (SELECT id FROM online_books WHERE source_id=?)""", (now(), key))
        if stop_follow:
            db.execute('UPDATE online_books SET follow=0 WHERE source_id=?', (key,))


def register(app, store, *, comic_network=None):
    comic = comic_network is not None
    base = '/api/comics/sources' if comic else '/api/novel-sources'
    table = 'comic_sources' if comic else 'novel_sources'
    family = 'comic' if comic else 'novel'
    builtin = {item['id'] for item in net.BUILTINS} if comic else set(novel_sources.BUILTINS)

    def sources(db):
        return {r[0]:json.loads(r[1]) for r in db.execute(f'SELECT id,data FROM {table} ORDER BY priority,rowid')}

    def rows():
        with store.read() as db:
            checks = {r[0]: dict(json.loads(r[2]),checked=r[1]) for r in db.execute(
                'SELECT id,checked,result FROM source_tests WHERE family=?', (family,))}
            return [dict(s, builtin=k in builtin, test=checks.get(k), host=urlsplit(s['url']).hostname,
                         exportable=k not in builtin and not s.get('lan') and '{token}' not in s['url'])
                    for k,s in sources(db).items()]

    if not comic:
        app.get(base, name='novel_source_list')(rows)
    else:
        app.get(base + '/rules', name='comic_rule_list')(rows)

    def update_candidates(current):
        groups = {}
        for key, src in current.items():
            group = groups.setdefault(identity(src), {})
            if key in builtin or src.get('lan') or '{token}' in src['url']:
                continue
            if comic and net.credential_path(store.root, src).is_file():
                continue
            group[key] = src
        result = {}
        for site, group in groups.items():
            # 排序只改变 priority。绑定已预览的副本集合及配置，不能在中途自动改选其他目标。
            snapshot = json.dumps(group, ensure_ascii=False, sort_keys=True).encode('utf-8')
            targets = [dict(id=key, name=src['name'], enabled=src['enabled'],
                            allow_download=bool(src.get('allow_download'))) for key, src in group.items()]
            result[site] = targets, hashlib.sha256(snapshot).hexdigest()
        return result

    @app.post(base + '/rules/preview', name=family+'_rule_preview')
    def preview(data: Preview):
        with store.read() as db:
            candidates = update_candidates(sources(db))
        return _preview(data, comic, candidates)

    @app.post(base + '/rules/import', name=family+'_rule_import')
    def apply(data: Apply):
        # 提交时重新校验对象与重复关系，不信任客户端的预览结果。
        with store.transaction(data.generation) as db:
            current = sources(db)
            candidates = update_candidates(current)
            known, updated = set(candidates), set()
            builtin_only = {identity(s) for k, s in current.items() if k in builtin}
            builtin_only.difference_update(identity(s) for k, s in current.items() if k not in builtin)
            priority = db.execute(f'SELECT COALESCE(MAX(priority),0) FROM {table}').fetchone()[0]
            saved, skipped = [], 0
            for item in data.items:
                src = rules.normalize(item.rule, comic)
                site = identity(src)
                if item.action == 'skip' and site in known:
                    skipped += 1
                    continue
                key = None
                if item.action == 'update':
                    targets, revision = candidates.get(site, ([], ''))
                    if not item.target_id:
                        # 旧客户端对仅有内置项的站点请求更新时，仍按跳过处理。
                        if not item.target_revision and site in builtin_only:
                            skipped += 1
                            continue
                        raise ValueError('请选择要更新的目标来源，或改为另存')
                    if item.target_revision != revision or not any(t['id'] == item.target_id for t in targets):
                        raise ValueError('更新目标或同址来源已变化，请重新读取规则并选择目标')
                    key = item.target_id
                    if key in updated:
                        raise ValueError('同一批规则不能重复更新同一个目标，请分别选择或另存')
                    updated.add(key)
                src.update(id=key or uid(), enabled=False, allow_download=False)
                if key:
                    if comic and net.credential_path(store.root,src).is_file():
                        raise ValueError('此站配置过本机凭据，请手动编辑或另存来源')
                    pause(db, key, comic)
                    if not comic:
                        for book,url,cover in db.execute("SELECT id,url,cover FROM online_books WHERE source_id=? AND cover!=''",(key,)).fetchall():
                            try:
                                rules.image_url(src,url,cover)
                            except ValueError:
                                # 域名授权变更只影响旧封面，不能阻断整本书的离线阅读或备份。
                                db.execute("UPDATE online_books SET cover='' WHERE id=?",(book,))
                    db.execute(f'UPDATE {table} SET data=? WHERE id=?', (dumps(src),key))
                    db.execute('DELETE FROM source_tests WHERE family=? AND id=?', (family,key))
                    if comic:
                        db.execute("UPDATE comic_sources SET checked='',error='' WHERE id=?", (key,))
                else:
                    priority += 1
                    db.execute(f'INSERT INTO {table}(id,data,priority) VALUES(?,?,?)', (src['id'], dumps(src),priority))
                known.add(site)
                builtin_only.discard(site)
                saved.append(src['id'])
            return dict(saved=saved,skipped=skipped)

    @app.post(base + '/rules/export', name=family+'_rule_export')
    def export(data: Keys):
        with store.read() as db:
            return [public_rule(src) for key,src in sources(db).items() if key in data.ids and key not in builtin]

    @app.post(base + '/rules/change', name=family+'_rule_change')
    def change(data: Change):
        with store.transaction(data.generation) as db:
            current = sources(db)
            for key in dict.fromkeys(data.ids):
                if key not in current:
                    raise ValueError('来源不存在，请刷新后再试')
                src = current[key]
                if data.allow_download is not None:
                    if key in builtin or src['kind'] not in ('legado','site','opds','webdav','direct'):
                        raise ValueError('内置来源的离线权限由原站授权决定')
                    src['allow_download'] = data.allow_download
                if data.enabled is not None:
                    src['enabled'] = data.enabled
                if not src['enabled'] or data.allow_download is False:
                    pause(db, key, comic, stop_follow=not src['enabled'])
                db.execute(f'UPDATE {table} SET data=? WHERE id=?', (dumps(src),key))
        return rows()

    @app.post(base + '/rules/order', name=family+'_rule_order')
    def reorder(data: Keys):
        with store.transaction() as db:
            if set(sources(db)) != set(data.ids) or len(set(data.ids)) != len(data.ids):
                raise ValueError('来源列表已变化，请重新排序')
            db.executemany(f'UPDATE {table} SET priority=? WHERE id=?', enumerate(data.ids))
        return rows()

    @app.post(base + '/rules/try', name=family+'_rule_try')
    def trial(data: Trial):
        from . import comic_open
        src = rules.normalize(data.rule,comic)
        return (comic_open if comic else novel_sources).test(src,data.query)

    @app.post(base + '/rules/test', name=family+'_rule_test')
    def test(data: Check):
        generation = store.generation()
        with store.read() as db:
            src = sources(db).get(data.source)
        if not src:
            raise ValueError('该来源已失效')
        if comic:
            from . import comic_open
            result = comic_open.test(comic_network.source(data.source,disabled=True), data.query)
        else:
            result = novel_sources.test(dict(src), data.query)
        with store.transaction(generation) as db:
            if sources(db).get(data.source) != src:
                raise ValueError('规则已更新，请重新检测')
            db.execute('INSERT OR REPLACE INTO source_tests VALUES(?,?,?,?)', (family, data.source, now(), dumps(result)))
        return result
