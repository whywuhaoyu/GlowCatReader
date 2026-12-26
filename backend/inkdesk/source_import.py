"""小说、漫画的批量预检、导入与诊断。预检不会请求任何书源或执行规则。"""
import hashlib
import json
from typing import Literal
from urllib.parse import urlsplit
from pydantic import BaseModel, Field

from . import comic_net_sources as net, source_rules as rules, novel_sources, source_policy as policy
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
    generation: str = Field(min_length=1, max_length=100)
    items: list[Selection] = Field(min_length=1, max_length=rules.MAX_RULES)


class Keys(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=rules.MAX_RULES)


class Ordered(Keys):
    generation: str = Field(min_length=1, max_length=100)


class Change(Ordered):
    enabled: bool | None = None
    allow_download: bool | None = None
    adult_confirmed: bool = False


class Trial(BaseModel):
    rule: dict
    query: str = Field(default='',max_length=160)


class Check(BaseModel):
    source: str
    query: str = Field(default='', max_length=160)


def create_tables(db):
    from . import source_feeds
    source_feeds.create_tables(db)
    db.execute('''CREATE TABLE IF NOT EXISTS source_consents(
        family TEXT NOT NULL, id TEXT NOT NULL, PRIMARY KEY(family,id))''')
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
    spec = src.get('rules', {})
    # 站内可以有多个目录或检索接口。同一接口修正正文提取方式仍可显式更新。
    return (src['kind'], src['url'].rstrip('/'), spec.get('searchUrl', spec.get('search', '')),
            spec.get('ruleSearch', {}).get('bookList', spec.get('results', '')),
            tuple(section['url'] for section in spec.get('glowExplore', [])))


def public_rule(src):
    if src['kind'] == 'legado':
        return rules.normalize(src['rules'],str(src['rules'].get('bookSourceType'))=='2')['rules']
    if src['kind'] not in ('opds','webdav','direct','site') or src.get('lan') or '{token}' in src['url']:
        raise ValueError('内置来源、局域网地址和含凭据的配置不参与导出')
    # 只导出通过公网校验的字段。不能把检测日志、设备权限或本机密钥混进分享文件。
    safe = {k: src[k] for k in ('name','kind','url','domains','rules','glowRating','glowLanguage','glowGenres') if k in src}
    clean = rules.normalize(safe, True)
    return {k:clean[k] for k in safe}


def compatibility(item, src):
    warnings = []
    if src['kind'] == 'legado':
        sections = dict(rules.FIELDS)
        if src['rules'].get('glowExplore'):
            sections['ruleExplore'] = rules.FIELDS['ruleSearch']
        for section, fields in sections.items():
            spec = item.get(section)
            if spec and isinstance(spec,str):
                spec = json.loads(spec)
            if isinstance(spec, dict) and any(v and k not in fields for k,v in spec.items()):
                warnings.append(section + ' 中的附加字段未使用')
        if item.get('ruleExplore') and not src['rules'].get('glowExplore'):
            warnings.append('缺少静态发现地址，仅可检索')
    elif src['kind'] == 'site' and any(v and k not in src['rules'] for k, v in item['rules'].items()):
        warnings.append('站点规则中的附加字段未使用')
    if item.get('allow_download') or item.get('allowDownload'):
        warnings.append('不导入下载权限，需另行确认')
    return warnings


def rule_guard(store, generation, family='', src=None, saved=False):
    # 网络层会在每一次请求（含重定向）前调用。临时规则没有入库，不应被当成已启用来源。
    def guard():
        with store.read() as db:
            if store.meta(db, 'generation') != generation:
                raise ValueError('书库已切换，请重新打开来源中心')
            if src is None:
                policy.require_network(db)
                return
            policy.permit(db, src, family)
            if saved:
                table = 'comic_sources' if family == 'comic' else 'novel_sources'
                row = db.execute(f'SELECT data FROM {table} WHERE id=?', (src['id'],)).fetchone()
                if not row or json.loads(row[0]) != src:
                    raise ValueError('来源已更改，请重新检测')
    return guard


def _preview(data, comic, candidates, guard=None):
    known = set(candidates)
    raw = data.content
    if data.url:
        if raw:
            raise ValueError('请选择粘贴内容或 HTTPS 链接中的一种')
        url = rules.public_url(data.url)
        raw = net.request({'url':url, '_guard':guard}, url, rules.MAX_IMPORT)
        if guard:
            guard()
    if len(raw if isinstance(raw, bytes) else raw.encode()) > rules.MAX_IMPORT:
        raise ValueError('单次导入文件总量不能超过 4 MB')
    try:
        obj = json.loads(raw.lstrip('\ufeff') if isinstance(raw, str) else raw)
    except (ValueError, UnicodeError, RecursionError):
        raise ValueError('不是完整的 UTF-8 JSON，请检查文件或链接返回内容') from None
    if isinstance(obj, dict) and isinstance(obj.get('sources'), list):
        obj = obj['sources']
    items = obj if isinstance(obj, list) else [obj]
    if not 0 < len(items) <= rules.MAX_RULES:
        raise ValueError('每批可预检 1 至 500 条规则')
    result = []
    for i, item in enumerate(items, 1):
        label = f'第 {i} 条'
        rating = 'adult' if isinstance(item,dict) and item.get('glowRating') == 'adult' else 'unknown'
        try:
            src = rules.normalize(item, comic)
            targets, revision = candidates.get(identity(src), ([], ''))
            result.append(dict(index=i, name=src['name'], kind=src['kind'], host=urlsplit(src['url']).hostname,
                               duplicate=identity(src) in known, rule=public_rule(src), error='',
                               signature=hashlib.sha256(dumps(identity(src)).encode()).hexdigest(),
                               **policy.metadata(src,'comic' if comic else 'novel'),
                               warnings=compatibility(item, src),
                               targets=targets, target_revision=revision))
            known.add(identity(src))
        except (ValueError, TypeError, AttributeError, RecursionError, KeyError) as e:
            result.append(dict(index=i, name=label, rating=rating, error=str(e)[:160] if type(e) is ValueError else '规则结构不完整'))
    return result


def pause(db, key, comic):
    if comic:
        db.execute("""UPDATE comic_downloads SET status='paused',updated=? WHERE status IN ('waiting','running')
            AND chapter_id IN (SELECT h.id FROM comic_chapters h JOIN comic_subscriptions s
            ON h.comic_id=s.comic_id WHERE s.source_id=?)""", (now(), key))
        db.execute('UPDATE comic_subscriptions SET auto=0 WHERE source_id=?', (key,))
        db.execute("UPDATE comic_volumes SET status='paused' WHERE source_id=? AND status IN ('waiting','running')",(key,))
    else:
        db.execute("""UPDATE online_downloads SET status='paused',ticket='',updated=? WHERE status IN ('waiting','running')
            AND book_id IN (SELECT id FROM online_books WHERE source_id=?)""", (now(), key))
        # 追更是读者对单书的选择。来源恢复后继续沿用，暂停期间调度器跳过。


def store_rule(db, root, src, family, key=None):
    comic = family == 'comic'
    table = 'comic_sources' if comic else 'novel_sources'
    src.update(id=key or uid(), enabled=False, allow_download=False)
    if key:
        if comic and net.credential_path(root,src).is_file():
            raise ValueError('此站配置过本机凭据，请手动编辑或另存来源')
        pause(db, key, comic)
        policy.revoke(db, family, key)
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
            from .comic_network import invalidate_source_pages
            invalidate_source_pages(db,key)
            db.execute("UPDATE comic_sources SET checked='',error='' WHERE id=?", (key,))
    else:
        priority = db.execute(f'SELECT COALESCE(MAX(priority),0)+1 FROM {table}').fetchone()[0]
        db.execute(f'INSERT INTO {table}(id,data,priority) VALUES(?,?,?)', (src['id'], dumps(src),priority))


def register(app, store, *, comic_network=None):
    comic = comic_network is not None
    base = '/api/comics/sources' if comic else '/api/novel-sources'
    table = 'comic_sources' if comic else 'novel_sources'
    family = 'comic' if comic else 'novel'
    builtin = {item['id'] for item in net.BUILTINS} if comic else set(novel_sources.BUILTINS)

    def sources(db):
        return {r[0]:json.loads(r[1]) for r in db.execute(f'SELECT id,data FROM {table} ORDER BY priority,rowid')}

    def shareable(src):
        if src['id'] in builtin or comic and net.credential_path(store.root, src).is_file():
            return None
        if src['kind'] == 'legado':
            # 入库、更新与恢复均已按白名单规范化，批量浏览时不重复编译选择器。
            return src['rules']
        try:
            return public_rule(src)
        except (ValueError, TypeError, KeyError):
            return None

    def rows():
        with store.read() as db:
            checks = {r[0]: dict(json.loads(r[2]),checked=r[1]) for r in db.execute(
                'SELECT id,checked,result FROM source_tests WHERE family=?', (family,))}
            for item in checks.values():
                if family == 'novel' and str(item.get('sample','')).startswith('《'):
                    item['sample'] = '曾通过正文检测，可重新检测查看章节统计'
            prefs = policy.settings(db)
            consents = {r[0] for r in db.execute('SELECT id FROM source_consents WHERE family=?', (family,))}
            feeds = dict(db.execute('''SELECT source,name FROM source_feed_links l
                                    JOIN source_feeds f ON l.feed=f.id WHERE family=?''',(family,)))
            added = dict(db.execute(f'SELECT id,rowid FROM {table}'))
            return [dict(s, **policy.metadata(s, family, prefs), adult_confirmed=k in consents,
                         feed=feeds.get(k), added=added[k],
                         builtin=k in builtin, test=checks.get(k), host=urlsplit(s['url']).hostname,
                         exportable=shareable(s) is not None)
                    for k,s in sources(db).items()]

    if not comic:
        app.get(base, name='novel_source_list')(rows)
    else:
        app.get(base + '/rules', name='comic_rule_list')(rows)

    def update_candidates(current):
        groups = {}
        for key, src in current.items():
            group = groups.setdefault(identity(src), {})
            if shareable(src) is None:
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
            if data.url:
                policy.require_network(db)
            candidates = update_candidates(sources(db))
            generation = store.meta(db, 'generation')
        return _preview(data, comic, candidates, rule_guard(store, generation))

    @app.post(base + '/rules/import', name=family+'_rule_import')
    def apply(data: Apply):
        # 提交时重新校验对象与重复关系，不信任客户端的预览结果。
        with store.transaction(data.generation) as db:
            current = sources(db)
            candidates = update_candidates(current)
            known, updated = set(candidates), set()
            builtin_only = {identity(s) for k, s in current.items() if k in builtin}
            builtin_only.difference_update(identity(s) for k, s in current.items() if k not in builtin)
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
                store_rule(db, store.root, src, family, key)
                known.add(site)
                builtin_only.discard(site)
                saved.append(src['id'])
            return dict(saved=saved,skipped=skipped)

    @app.post(base + '/rules/export', name=family+'_rule_export')
    def export(data: Keys):
        with store.read() as db:
            selected = set(data.ids)
            return [public_rule(src) for key,src in sources(db).items() if key in selected and shareable(src) is not None]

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
                    if data.enabled:
                        policy.enable(db, src, family, explicit=data.adult_confirmed and len(data.ids) == 1)
                    else:
                        policy.revoke(db, family, key)
                    src['enabled'] = data.enabled
                if not src['enabled'] or data.allow_download is False:
                    pause(db, key, comic)
                db.execute(f'UPDATE {table} SET data=? WHERE id=?', (dumps(src),key))
        return rows()

    @app.post(base + '/rules/order', name=family+'_rule_order')
    def reorder(data: Ordered):
        with store.transaction(data.generation) as db:
            if set(sources(db)) != set(data.ids) or len(set(data.ids)) != len(data.ids):
                raise ValueError('来源列表已变化，请重新排序')
            db.executemany(f'UPDATE {table} SET priority=? WHERE id=?', enumerate(data.ids))
        return rows()

    @app.post(base + '/rules/try', name=family+'_rule_try')
    def trial(data: Trial):
        from . import comic_open
        src = rules.normalize(data.rule,comic)
        guard = rule_guard(store, store.generation(), family, src)
        guard()
        result = (comic_open if comic else novel_sources).test(dict(src, _guard=guard), data.query)
        guard()
        return result

    @app.post(base + '/rules/test', name=family+'_rule_test')
    def test(data: Check):
        generation = store.generation()
        with store.read() as db:
            src = sources(db).get(data.source)
            if src:
                policy.permit(db, src, family)
        if not src:
            raise ValueError('该来源已失效')
        if comic:
            from . import comic_open
            result = comic_open.test(comic_network.source(data.source,disabled=True), data.query)
        else:
            result = novel_sources.test(dict(src, _guard=rule_guard(store, generation, family, src, True)), data.query)
        with store.transaction(generation) as db:
            policy.permit(db, src, family)
            if sources(db).get(data.source) != src:
                raise ValueError('规则已更新，请重新检测')
            db.execute('INSERT OR REPLACE INTO source_tests VALUES(?,?,?,?)', (family, data.source, now(), dumps(result)))
        return result
