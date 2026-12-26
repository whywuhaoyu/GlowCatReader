"""仅在读者订阅后读取公开 JSON。检查、对照与采用是三个独立操作。"""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, Field

from . import comic_net_sources as net, source_import, source_policy, source_rules as rules
from .store import dumps, now, uid


class Write(BaseModel):
    generation: str = Field(min_length=1, max_length=100)


class Feed(Write):
    id: str = ''
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default='', max_length=320)
    url: str = Field(min_length=1, max_length=4096)
    frequency: Literal['manual', 'daily', 'weekly'] = 'manual'
    paused: bool = False


class Command(Write):
    id: str


class Choose(Command):
    revision: str
    keys: list[str] = Field(min_length=1, max_length=rules.MAX_RULES)


def create_tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS source_feeds(
        id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL, url TEXT NOT NULL UNIQUE,
        frequency TEXT NOT NULL, paused INTEGER NOT NULL, checked TEXT DEFAULT '', updated TEXT DEFAULT '',
        error TEXT DEFAULT '', snapshot TEXT DEFAULT '[]', previous TEXT DEFAULT '[]')""")
    db.execute("""CREATE TABLE IF NOT EXISTS source_feed_links(
        feed TEXT NOT NULL REFERENCES source_feeds(id), remote TEXT NOT NULL, family TEXT NOT NULL,
        source TEXT NOT NULL, accepted TEXT NOT NULL, PRIMARY KEY(feed,remote), UNIQUE(family,source))""")


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def get(db, key):
    row = db.execute('SELECT * FROM source_feeds WHERE id=?', (key,)).fetchone()
    if not row:
        raise ValueError('订阅已解除，请刷新后再试')
    return dict(row)


def due(row):
    days = {'daily': 1, 'weekly': 7}.get(row['frequency'])
    if not days or row['paused']:
        return False
    if not row['checked']:
        return True
    try:
        return (datetime.now(timezone.utc)-datetime.fromisoformat(row['checked'])).total_seconds() >= days*86400
    except (TypeError, ValueError):
        return False


def decode(raw):
    try:
        data = json.loads(raw.lstrip('\ufeff') if isinstance(raw,str) else raw)
    except (ValueError, UnicodeError, RecursionError):
        raise ValueError('订阅未返回可识别的 JSON，已保留上次检查结果') from None
    if isinstance(data, dict) and 'sources' in data:
        data = data['sources']
    if isinstance(data, dict) and ('bookSourceUrl' in data or 'kind' in data):
        data = [data]
    if not isinstance(data, list) or len(data) > rules.MAX_RULES:
        raise ValueError('请提供最多 500 项的公开规则列表或 sources 目录')
    return data


def snapshot(raw):
    rows, seen, rejected = [], set(), {}
    for index, obj in enumerate(decode(raw), 1):
        item = obj if isinstance(obj, dict) else {}
        comic = str(item.get('bookSourceType')) == '2' or item.get('kind') in ('direct','site','webdav','opds')
        family = 'comic' if comic else 'novel'
        remote = ''
        try:
            explicit = item.get('glowId')
            if explicit is not None and (not isinstance(explicit, str) or not re.fullmatch(r'[\w.-]{1,96}',explicit)):
                raise ValueError('订阅条目标识 glowId 无效')
            if explicit:
                remote = fingerprint(('id', explicit))
            local = rules.normalize(item, comic)
            rule = source_import.public_rule(local)
            remote = remote or fingerprint((family, source_import.identity(local)))
            if remote in seen:
                raise ValueError('订阅内有重复条目，请核对来源标识')
            seen.add(remote)
            warnings = source_import.compatibility(item, local)
            rows.append(dict(key=remote, family=family, name=local['name'], rule=rule,
                             rating=source_policy.metadata(local, family)['rating'], warnings=warnings))
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as error:
            # 拒绝的远端内容不落库。仅保存安全提示，防止登录字段或脚本进入备份。
            row = dict(key='invalid-'+str(index), family=family, name='第 '+str(index)+' 条',
                       error=str(error)[:160] if type(error) is ValueError else '规则结构不完整')
            if item.get('glowRating') == 'adult':
                row['rating'] = 'adult'
            rows.append(row)
            if remote:
                rejected.setdefault(remote, row)
    # 仍在订阅中的同一标识如暂时无法识别，不要误报移除。重号时优先保留有效条目。
    for key, row in rejected.items():
        if key not in seen:
            row['key'] = key
    return rows


def _preview(key, value):
    """只展示阅读能力、站点域名与静态字段。规则地址中的查询参数不进入差异预览。"""
    if not value:
        return '未设置'
    if key in ('bookSourceUrl', 'url'):
        return urlsplit(value).hostname
    if key == 'glowRating':
        return {'adult':'成人向', 'teen':'青少年', 'general':'一般', 'unknown':'未明确'}.get(value, '未明确')
    if key == 'searchUrl':
        return ('站内检索' if rules.takes_keyword(value) else '目录筛选') + ('与翻页' if re.search(r'\{\{\s*page\s*\}\}', value) else '')
    if key == 'glowExplore':
        return '、'.join(row['name'] for row in value)[:400]
    if key in ('imageDomains', 'domains', 'glowGenres') and isinstance(value, list):
        return '、'.join(value)[:400]
    if isinstance(value, dict):
        return '、'.join(sorted(value))[:300]
    return str(value)[:120]


def diff(old, new, family, other):
    pairs = []
    if family != other or old.get('kind') != new.get('kind'):
        def kind(entry, media):
            return ('漫画' if media == 'comic' else '小说') + ' · ' + entry.get('kind', '阅读 3')
        pairs.append(dict(label='内容类型', before=kind(old, family), after=kind(new, other)))
    for key, label in [('bookSourceUrl','站点地址'),('url','站点地址'),('imageDomains','图片域名'),
                       ('domains','访问范围'),('glowRating','内容分级'),('searchUrl','搜索入口'),
                       ('glowExplore','分类发现'),('ruleSearch','检索规则'),('ruleExplore','分类规则'),
                       ('ruleBookInfo','详情'),('ruleToc','章节目录'),('ruleContent','正文或图片'),
                       ('rules','提取规则'),('bookSourceName','名称'),('name','名称'),
                       ('glowGenres','题材'),('glowLanguage','语言')]:
        if old.get(key) == new.get(key) or any(p['label'] == label for p in pairs):
            continue
        before, after = _preview(key, old.get(key)), _preview(key, new.get(key))
        if before == after:
            # 对相同字段下的提取逻辑只展示有变化的字段，避免泄露规则参数。
            left, right = old.get(key), new.get(key)
            if isinstance(left, dict) and isinstance(right, dict):
                fields = '、'.join(k for k in sorted(left.keys() | right.keys()) if left.get(k) != right.get(k))
                before, after = '原提取方式', '已调整 ' + fields[:240]
            else:
                after += '（配置变更）'
        pairs.append(dict(label=label, before=before, after=after))
    return pairs


def review(db, root, feed):
    rows = json.loads(feed['snapshot'])
    previous = {r['key']:r for r in json.loads(feed['previous']) if 'rule' in r}
    prefs = source_policy.settings(db)
    links = {r['remote']:dict(r) for r in db.execute('SELECT * FROM source_feed_links WHERE feed=?', (feed['id'],))}
    known, revisions = {}, {}
    for family, table in [('novel','novel_sources'), ('comic','comic_sources')]:
        records = {k:json.loads(data) for k,data in db.execute(f'SELECT id,data FROM {table}')}
        known[family] = records
        revisions[family] = fingerprint(records)
    current = {r['key'] for r in rows}
    names = Counter(r['name'] for r in rows)
    by_name = {}
    for key, link in links.items():
        old = json.loads(link['accepted'])
        by_name.setdefault(old.get('bookSourceName') or old.get('name'), []).append(key)
    changes = []
    for item in rows:
        record = {k:v for k,v in item.items() if k not in ('rule','warnings')}
        key, family = item['key'], item['family']
        if 'error' not in item:
            # 旧版保存的快照可能含有已不再接受的空规则。仅阻止该项，不影响其他条目。
            rule = item['rule']
            try:
                src = rules.normalize(rule, family == 'comic')
            except ValueError:
                record['error'] = '上次检查的规则需要重新核对，请重新检查订阅'
        if 'error' in record:
            link = links.get(key)
            if link:
                existing = known[link['family']].get(link['source'])
                if (json.loads(link['accepted']).get('glowRating') == 'adult' or
                        existing and source_policy.metadata(existing, link['family'], prefs)['rating'] == 'adult'):
                    record['rating'] = 'adult'
            elif previous.get(key, {}).get('rating') == 'adult':
                record['rating'] = 'adult'
            changes.append(dict(record, status='rejected', changes=[]))
            continue
        status, fields = 'new', []
        record['host'] = urlsplit(src['url']).hostname
        # 同名仅用于提示可能的变更，不能用作自动覆盖的依据。
        match = by_name.get(item['name'], [])
        prior = match[0] if len(match) == names[item['name']] == 1 and match[0] not in current else None
        link = links.get(key) or links.get(prior)
        if link:
            old = json.loads(link['accepted'])
            pairs = diff(old, rule, link['family'], family)
            record['comparison'] = pairs
            fields = [pair['label'] for pair in pairs]
            record['previous_host'] = urlsplit(old.get('bookSourceUrl') or old.get('url')).hostname
            existing = known.get(link['family'],{}).get(link['source'])
            # 已关联来源的原分级和本机分级都参与预览，远端降级不能重新显示私密条目。
            if old.get('glowRating') == 'adult' or (
                    existing and source_policy.metadata(existing, link['family'], prefs)['rating'] == 'adult'):
                record['rating'] = 'adult'
            if key != link['remote'] or family != link['family'] or not existing:
                status = 'copy'
            else:
                try:
                    owned = (str(UUID(link['source'])) == link['source']
                             and not (family == 'comic' and net.credential_path(root, existing).is_file())
                             and source_import.public_rule(existing) == old)
                except (TypeError,ValueError):
                    owned = False
                if not owned:
                    status = 'edited'
                elif old == rule:
                    status = 'same'
                elif (net.origin(existing['url']) != net.origin(src['url']) or existing['kind'] != src['kind']
                      or src['kind'] == 'direct' and existing['url'] != src['url']):
                    status = 'copy'
                else:
                    status = 'changed'
                    if existing.get('allow_download'):
                        fields.append('将撤回离线授权')
                    if existing.get('enabled'):
                        fields.append('将暂停访问')
                    record['target'] = link['source']
        else:
            if key in previous:
                prior_item = previous[key]
                old = prior_item['rule']
                if prior_item.get('rating') == 'adult':
                    record['rating'] = 'adult'
                pairs = diff(old, rule, prior_item['family'], family)
                if pairs:
                    record['comparison'] = pairs
                    fields = ['上次未采用', *(pair['label'] for pair in pairs)]
                    record['previous_host'] = urlsplit(old.get('bookSourceUrl') or old.get('url')).hostname
            if any(source_import.identity(src) == source_import.identity(other) for other in known[family].values()):
                status = 'duplicate'
        changes.append(dict(record, status=status, changes=fields + item.get('warnings', [])))
    for key in (links.keys() | previous.keys()) - current:
        old = previous.get(key, {})
        if key in links:
            rule = json.loads(links[key]['accepted'])
            old = dict(name=rule.get('bookSourceName') or rule.get('name'), family=links[key]['family'],
                       rating=rule.get('glowRating','unknown'))
            linked = links[key]
            existing = known.get(linked['family'], {}).get(linked['source'])
            if existing and source_policy.metadata(existing, linked['family'], prefs)['rating'] == 'adult':
                old['rating'] = 'adult'
        changes.append(dict(key=key,name=old['name'],family=old['family'],rating=old.get('rating','unknown'),
                            status='removed',changes=['原有来源和资料均保留']))
    changes.sort(key=lambda r: r['key'] if r['status']=='removed' else '')
    if prefs.get('showAdult') is not True:
        changes = [row for row in changes if row.get('rating') != 'adult']
    return dict(revision=fingerprint((feed, revisions, changes)), items=changes)


def register(app, store):
    base = '/api/source-feeds'

    @app.get(base)
    def listing():
        with store.read() as db:
            return [dict(r, due=due(r), paused=bool(r['paused'])) for r in db.execute("""
                SELECT id,name,description,url,frequency,paused,checked,updated,error,
                  json_array_length(snapshot) AS count,
                  (SELECT count(*) FROM source_feed_links WHERE feed=f.id) AS linked
                FROM source_feeds f ORDER BY f.rowid""")]

    @app.post(base+'/save')
    def save(data: Feed):
        url = rules.public_url(data.url)
        if not data.name.strip():
            raise ValueError('请先填写订阅名称')
        with store.transaction(data.generation) as db:
            if data.id and get(db, data.id)['url'] != url:
                raise ValueError('更换订阅地址请单独创建，原有来源可保留')
            if db.execute('SELECT 1 FROM source_feeds WHERE url=? AND id!=?', (url, data.id)).fetchone():
                raise ValueError('已订阅这个地址')
            key = data.id or uid()
            db.execute("""INSERT INTO source_feeds(id,name,description,url,frequency,paused) VALUES(?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET name=excluded.name,description=excluded.description,
                frequency=excluded.frequency,paused=excluded.paused""",
                       (key, data.name.strip(), data.description.strip(), url, data.frequency, int(data.paused)))
        return dict(id=key)

    @app.post(base+'/unlink')
    def unlink(data: Command):
        with store.transaction(data.generation) as db:
            get(db,data.id)
            db.execute('DELETE FROM source_feed_links WHERE feed=?', (data.id,))
            db.execute('DELETE FROM source_feeds WHERE id=?', (data.id,))
        return dict(ok=True)

    @app.post(base+'/check')
    def check(data: Command):
        def active(db):
            if store.meta(db,'generation') != data.generation:
                raise ValueError('书库已切换，请重新打开订阅')
            source_policy.require_network(db)
            state = get(db, data.id)
            if state['paused']:
                raise ValueError('订阅已暂停，请先恢复订阅')
            return state

        with store.read() as db:
            saved = active(db)
        url = rules.public_url(saved['url'])

        def guard():
            with store.read() as db:
                if active(db) != saved:
                    raise ValueError('订阅已变化，请重新检查')

        try:
            content = net.request({'url':url, '_guard':guard},url,rules.MAX_IMPORT)
            rows = snapshot(content)
            error = ''
        except Exception as exc:
            error = str(exc)[:160] if type(exc) is ValueError else '连接或解析失败，请检查订阅地址和网络'
        with store.transaction(data.generation) as db:
            if active(db) != saved:
                raise ValueError('订阅已变化，请刷新后重试')
            if not error:
                db.execute("""UPDATE source_feeds SET previous=snapshot,snapshot=?,updated=?,checked=?,error=''
                           WHERE id=?""", (dumps(rows),now(),now(),data.id))
            else:
                db.execute('UPDATE source_feeds SET checked=?,error=? WHERE id=?',(now(),error,data.id))
        if error:
            raise ValueError(error)
        return dict(count=len(rows))

    @app.post(base+'/review')
    def inspect(data: Command):
        with store.transaction(data.generation) as db:
            return review(db, store.root, get(db,data.id))

    @app.post(base+'/apply')
    def apply(data: Choose):
        with store.transaction(data.generation) as db:
            feed = get(db,data.id)
            if feed['paused'] or feed['error']:
                raise ValueError('请先恢复订阅并成功检查更新')
            diff_result = review(db, store.root, feed)
            if diff_result['revision'] != data.revision:
                raise ValueError('来源或订阅有变化，请重新核对更新')
            rows = {r['key']:r for r in json.loads(feed['snapshot'])}
            details = {r['key']:r for r in diff_result['items']}
            saved = []
            for key in dict.fromkeys(data.keys):
                detail = details.get(key)
                if not detail or detail['status'] not in ('new','changed','copy','duplicate'):
                    raise ValueError('包含不可更新的来源，请重新核对')
                item = rows[key]
                family, rule = item['family'], item['rule']
                src = rules.normalize(rule, family == 'comic')
                target = detail.get('target')
                # 仅同一已关联来源可原位更新。跨站、类型变化及重复项只能另存。
                source_import.store_rule(db, store.root, src, family, target)
                db.execute("""INSERT INTO source_feed_links(feed,remote,family,source,accepted) VALUES(?,?,?,?,?)
                    ON CONFLICT(feed,remote) DO UPDATE SET family=excluded.family,
                    source=excluded.source,accepted=excluded.accepted""", (data.id,key,family,src['id'],dumps(rule)))
                saved.append(family+':'+src['id'])
        return dict(saved=saved)
