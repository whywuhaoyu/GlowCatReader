"""来源能力和内容分级。显示偏好不能放宽来源声明的成人限制。"""
import json
import re
from . import comic_net_sources, novel_sources, source_rules

RATINGS = ('general', 'teen', 'adult', 'unknown')
PRIVACY_KEY = 'inkdesk.privacy'
_PRIVACY_FLAGS = {'localOnly', 'showAdult', 'search', 'discovery', 'random', 'home', 'recent',
                  'history', 'notifications', 'separate', 'allowGroups', 'saveHistory'}
_WORK_FLAGS = {'private', 'hideTitle', 'hideCover', 'hideRecent'}


def valid_privacy(data):
    """允许旧版只保存部分开关，已保存的字段必须可被阅读界面完整识别。"""
    def flags(item, choices, extra):
        return isinstance(item, dict) and all(
            key in extra or key in choices and isinstance(value, bool) for key, value in item.items()
        )

    def valid_id(key):
        return key not in ('__proto__', 'constructor', 'prototype') and re.fullmatch(r'[\w.:-]{1,180}', key, re.ASCII)

    if not flags(data, _PRIVACY_FLAGS, ('covers', 'ratings', 'works')) or data.get('covers', 'hide') not in ('hide', 'blur', 'show'):
        return False
    ratings, works = data.get('ratings', {}), data.get('works', {})
    return isinstance(ratings, dict) and isinstance(works, dict) and all(
        valid_id(key) and rating in RATINGS for key, rating in ratings.items()
    ) and all(
        valid_id(key) and flags(rule, _WORK_FLAGS, ('rating',)) and rule.get('rating', 'unknown') in RATINGS
        for key, rule in works.items()
    )


def read_privacy(raw):
    try:
        data = json.loads(raw)
        if valid_privacy(data):
            return data
    except (TypeError, ValueError, RecursionError):
        pass
    return None


def settings(db):
    row = db.execute('SELECT CAST(value AS BLOB) FROM user_preferences WHERE key=?', (PRIVACY_KEY,)).fetchone()
    if not row:
        return {}
    data = read_privacy(row[0])
    # 不能识别之前的隐私选择时，先停止读者未主动恢复的外部请求。
    return data if data is not None else {'localOnly': True}


def mapping(data, key):
    value = data.get(key)
    return value if isinstance(value, dict) else {}


def metadata(src, family, prefs=None):
    module = comic_net_sources if family == 'comic' else novel_sources
    key = src.get('id', '')
    configured = getattr(module, 'SOURCE_METADATA', {}).get(key, {})
    spec = src.get('rules', {}) if src.get('kind') == 'legado' else src
    declared = configured.get('rating', spec.get('glowRating', 'unknown'))
    rating = mapping(prefs or {}, 'ratings').get(family + ':' + key, declared)
    if declared == 'adult' or rating not in RATINGS:
        rating = declared
    genres = configured.get('genres', spec.get('glowGenres', []))
    language = configured.get('language', spec.get('glowLanguage', src.get('language', '未标注')))
    pattern = spec.get('searchUrl', '')
    paged = configured.get('paged', bool(re.search(r'\{\{\s*page\s*\}\}', pattern)))
    kind = src.get('kind')
    mode = 'fixed' if kind == 'direct' else 'search'
    if (kind in ('opds', 'webdav') or kind == 'legado' and not source_rules.takes_keyword(pattern)
            or kind == 'site' and '{query}' not in src.get('rules', {}).get('search', '').partition('#')[0]):
        mode = 'catalog'
    discovery = configured.get('discovery', mode)
    return dict(rating=rating, declared_rating=declared, language=language, genres=genres, paged=paged,
                discovery=discovery, categories=configured.get('categories', [r['name'] for r in spec.get('glowExplore', [])]))


def require_network(db):
    prefs = settings(db)
    if prefs.get('localOnly') is True:
        raise ValueError('已开启仅本地阅读，请在内容与隐私中允许联网后重试')
    return prefs


def confirmed(db, family, key):
    return bool(db.execute('SELECT 1 FROM source_consents WHERE family=? AND id=?', (family, key)).fetchone())


def restricted_work(db, family, key):
    if not key or not isinstance(key, str):
        return False
    if family == 'comic':
        row = db.execute("SELECT json_extract(item,'$.rating') FROM comic_subscriptions WHERE comic_id=?", (key,)).fetchone()
    else:
        row = db.execute('SELECT rating FROM online_books WHERE id=?', (key,)).fetchone()
    return bool(row and row[0] == 'adult')


def permit(db, src, family, *, purpose='read', work=''):
    prefs = require_network(db)
    meta = metadata(src, family, prefs)
    adult = meta['rating'] == 'adult'
    if adult and not confirmed(db, family, src.get('id', '')):
        raise ValueError('该来源需要在来源中心单独确认启用')
    item = mapping(mapping(prefs, 'works'), work)
    if adult or item.get('rating') == 'adult' or restricted_work(db, family, work):
        if prefs.get('showAdult') is not True:
            raise ValueError('当前内容分级设置不允许访问')
        if purpose in ('search', 'discovery', 'random') and prefs.get(purpose) is not True:
            raise ValueError('当前内容分级不参与本次检索')
        if purpose == 'cover' and prefs.get('covers') not in ('blur', 'show'):
            raise ValueError('已隐藏此封面')
    if purpose == 'cover' and item.get('hideCover'):
        raise ValueError('已隐藏此封面')
    return meta


def visible_result(item, info, prefs, purpose, key='', headers=None):
    work = mapping(mapping(prefs, 'works'), key)
    # 保留原检索响应结构，不把被隐藏的作品名、标识及条数交给界面。
    if headers is not None and (work.get('hideTitle') or work.get('private')):
        headers['X-GlowCat-History'] = 'omit'
    if info['rating'] == 'adult' or item.get('rating') == 'adult' or work.get('rating') == 'adult':
        if headers is not None and not headers.get('X-GlowCat-History'):
            headers['X-GlowCat-History'] = 'restricted'
        item['rating'] = 'adult'
    elif work.get('rating') in RATINGS:
        item['rating'] = work['rating']
    elif item.get('rating') not in RATINGS:
        item['rating'] = info['rating']
    item.setdefault('language', info['language'])
    item.setdefault('genres', info['genres'])
    if item['rating'] == 'adult':
        if prefs.get('showAdult') is not True or purpose != 'private' and prefs.get(purpose) is not True:
            return False
        if prefs.get('covers') not in ('blur', 'show'):
            item.pop('cover_url', None)
            item.pop('cover', None)
    if work.get('hideCover'):
        item.pop('cover_url', None)
        item.pop('cover', None)
    return purpose == 'private' or not (work.get('private') or work.get('hideTitle'))


def enable(db, src, family, *, explicit=False):
    if metadata(src, family, settings(db))['rating'] != 'adult':
        return
    if not explicit or require_network(db).get('showAdult') is not True:
        raise ValueError('成人向来源仅可在允许显示后逐个确认，不能批量启用')
    db.execute('INSERT OR IGNORE INTO source_consents VALUES(?,?)', (family, src['id']))


def revoke(db, family, key):
    db.execute('DELETE FROM source_consents WHERE family=? AND id=?', (family, key))
