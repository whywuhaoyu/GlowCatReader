"""作品组织、候选依赖和确认保存在 meta，正文复用现有 Markdown 笔记。"""
import hashlib
import json
import re
from fastapi import HTTPException
from . import writing_models as w
from . import workbench_models as m
from .store import dumps, now, uid


def _hash(value):
    return hashlib.sha256(dumps(value).encode('utf-8')).hexdigest()


def _changed(dependencies, current):
    return any(current.get(key) != value for key, value in dependencies.items())


def _character_identities(cards):
    return sorted(({name: card[name] for name in ('id', 'name', 'aliases')} for card in cards), key=lambda card: card['id'])


def _preparation(value):
    return {field: value.get(field, '' if field in ('goal', 'setting') else [])
            for field in w.PreparationData.model_fields}


def _selected_characters(plan, cards):
    if plan and plan.get('exclude_characters'):
        return []
    if plan and plan['character_ids']:
        return plan['character_ids']
    return [card['id'] for card in cards]


def _merge_preparation(before, candidate):
    merged = dict(before)
    for field in ('goal', 'setting'):
        if candidate[field].strip():
            merged[field] = candidate[field]
    for field, identity in [('character_cards', 'id'), ('chapter_plans', 'chapter_id')]:
        # 按原顺序保留未提及的条目。空字段不能隐式清除已经填写的资料。
        entries = {item[identity]: item for item in before[field]}
        for proposal in candidate[field]:
            key = proposal[identity]
            if key not in entries:
                entries[key] = proposal
                continue
            item = dict(entries[key])
            for name, value in proposal.items():
                if name == 'character_ids':
                    item[name] = list(dict.fromkeys([*item.get(name, []), *value]))
                    if item[name]:
                        item.pop('exclude_characters', None)
                elif name == 'exclude_characters':
                    # 清除既有引用范围需在预览中明确选择替换。
                    continue
                elif value.strip():
                    item[name] = value
            entries[key] = item
        merged[field] = list(entries.values())
    return merged


class WritingWorkspace:
    def _writing_project(self, db, key):
        value = self.store.meta(db, 'writing_project:' + key)
        if not value or value.get('id') != key:
            raise HTTPException(404, '作品不存在。')
        return value

    @staticmethod
    def _writing_rows(db, value, body_for=None):
        # 目录顺序由作品记录决定。核对状态只需要版本，正文保存只读回改动的一章。
        notes = [entry['note_id'] for entry in value['chapters']]
        rows = db.execute("SELECT m.id,m.title,m.updated_at,n.revision,"
                          "CASE WHEN ? IS NULL OR m.id=? THEN n.body ELSE '' END AS body "
                          "FROM materials m JOIN material_notes n ON n.material_id=m.id "
                          "WHERE m.removed=0 AND m.id IN (SELECT value FROM json_each(?))",
                          (body_for, body_for, dumps(notes)))
        return {row['id']: row for row in rows}

    def _writing_state(self, db, key, *, body_for=None):
        value = self._writing_project(db, key)
        rows = self._writing_rows(db, value, body_for)
        chapters = []
        for entry in value['chapters']:
            row = rows.get(entry['note_id'])
            if row:
                chapters.append(dict(entry, title=row['title'], body=row['body'], revision=row['revision'], updated_at=row['updated_at']))
        project = w.Project.model_validate({k: v for k, v in dict(value, chapters=chapters).items() if k != 'context_note_id'}).model_dump()
        chapter_ids = {chapter['id'] for chapter in chapters}
        for fact in project['facts']:
            if fact['chapter_id'] not in chapter_ids:
                fact['stale'] = True
        versions = {'profile:' + name: _hash(project[name]) for name in ('title', 'goal', 'setting', 'characters', 'outline', 'use_legacy_reference')}
        versions['chapters'] = _hash([{'id': c['id'], 'title': c['title']} for c in chapters])
        for chapter in chapters:
            versions['chapter:' + chapter['id']] = str(chapter['revision'])
            versions['plan:' + chapter['id']] = _hash(None)
        for card in project['character_cards']:
            versions['character:' + card['id']] = _hash(card)
        plans = {plan['chapter_id']: plan for plan in project['chapter_plans']}
        for plan in plans.values():
            versions['plan:' + plan['chapter_id']] = _hash(plan)
        for reference in project['references']:
            versions['reference:' + reference['id']] = _hash(reference)
        versions['characters:all'] = _hash([c['id'] for c in project['character_cards']])
        versions['characters:identities'] = _hash(_character_identities(project['character_cards']))
        versions['plans:all'] = _hash([p['chapter_id'] for p in project['chapter_plans']])
        versions['references:enabled'] = _hash([r['id'] for r in project['references'] if r['enabled']])
        for chapter in chapters:
            selected = _selected_characters(plans.get(chapter['id']), project['character_cards'])
            versions['characters:' + chapter['id']] = _hash(selected)
            if not plans.get(chapter['id']):
                versions['identities:' + chapter['id']] = versions['characters:identities']
            else:
                ids = set(selected)
                versions['identities:' + chapter['id']] = _hash(_character_identities(
                    [card for card in project['character_cards'] if card['id'] in ids]))
        character_ids = {card['id'] for card in project['character_cards']}
        # 依序解析依赖，前章失效沿已使用的记忆传到后章，绝不修改正文。
        for chapter in project['chapters']:
            for fact in project['facts']:
                if fact['chapter_id'] != chapter['id']:
                    continue
                superseded = bool(fact['confirmation_id'] and
                    (not chapter['confirmation'] or chapter['confirmation']['id'] != fact['confirmation_id']))
                missing_person = bool(fact['character_id'] and fact['character_id'] not in character_ids)
                fact['stale'] = (superseded or missing_person or fact['chapter_revision'] != chapter['revision']
                                 or _changed(fact['dependencies'], versions))
                if not fact['stale']:
                    versions['memory:' + fact['id']] = _hash({k: v for k, v in fact.items() if k != 'stale'})
            for field in ('review', 'confirmation'):
                record = chapter[field]
                if record:
                    record['stale'] = record['chapter_revision'] != chapter['revision'] or _changed(record['dependencies'], versions)
            confirmation = chapter['confirmation']
            if confirmation and not confirmation['stale']:
                versions['confirmation:' + chapter['id']] = _hash({k: v for k, v in confirmation.items() if k != 'stale'})
        return project, versions

    def writing_detail(self, key, db=None):
        if db is None:
            with self.store.transaction() as connection:
                return self.writing_detail(key, connection)
        project = self._writing_state(db, key)[0]
        project['can_undo_preparation'] = self._preparation_undo_snapshot(db, project) is not None
        return project

    def writing_task_stale(self, question, db=None, state=None):
        if db is None:
            with self.store.read() as connection:
                return self.writing_task_stale(question, connection, state=state)
        if not question.get('writing_project_id'):
            return False, ''
        try:
            project, versions = state if state is not None else self._writing_state(db, question['writing_project_id'], body_for='')
        except HTTPException:
            return True, '作品已不存在。'
        if question.get('task_kind') == 'writing_preparation' and project['revision'] != question.get('writing_project_revision'):
            return True, '作品版本已变化，请重新生成准备建议。'
        dependencies = question.get('writing_dependencies') or {}
        if dependencies:
            stale = _changed(dependencies, versions)
        else:
            chapter = next((c for c in project['chapters'] if c['id'] == question.get('writing_chapter_id')), None)
            stale = not chapter or chapter['revision'] != question.get('writing_chapter_revision') or project['revision'] != question.get('writing_project_revision')
        return stale, '所用正文或资料已变化，请保留候选并重新核对。' if stale else ''

    def writing_questions(self, key, chapter_id=''):
        with self.store.read() as db:
            value = self._writing_project(db, key)
            if chapter_id:
                self._writing_chapter(value, chapter_id)
            state = self._writing_state(db, key, body_for='')
            rows = db.execute('SELECT data FROM workbench_questions WHERE json_extract(data,\'$.writing_project_id\')=? '
                              'AND json_extract(data,\'$.writing_chapter_id\')=? ORDER BY created_at DESC,id DESC LIMIT 50', (key, chapter_id))
            result = []
            for row in rows:
                question = m.Question.model_validate_json(row[0]).model_dump()
                question['writing_stale'], question['writing_stale_reason'] = self.writing_task_stale(question, db, state=state)
                result.append(question)
            return list(reversed(result))

    def writing_delete(self, key, generation):
        with self.store.transaction(generation) as db:
            value = self._writing_project(db, key)
            note_ids = [c['note_id'] for c in value.get('chapters', []) if c.get('note_id')]
            if value.get('context_note_id'):
                note_ids.append(value['context_note_id'])
            for note_id in note_ids:
                db.execute('UPDATE materials SET removed=1,updated_at=? WHERE id=?', (now(), note_id))
            db.execute('DELETE FROM meta WHERE key IN (?,?)', ('writing_project:' + key, 'writing_preparation_undo:' + key))
            db.execute('DELETE FROM meta WHERE key LIKE ?', ('writing_draft:' + key + ':%',))
            return {'deleted': True, 'project_id': key}

    def writing_chapter_delete(self, key, chapter_id, generation):
        with self.store.transaction(generation) as db:
            value = self._writing_project(db, key)
            target = self._writing_chapter(value, chapter_id)
            value['chapters'] = [c for c in value['chapters'] if c['id'] != chapter_id]
            value['chapter_plans'] = [p for p in value.get('chapter_plans', []) if p['chapter_id'] != chapter_id]
            value['facts'] = [f for f in value.get('facts', []) if f.get('chapter_id') != chapter_id]
            if target.get('note_id'):
                db.execute('UPDATE materials SET removed=1,updated_at=? WHERE id=?', (now(), target['note_id']))
            db.execute('DELETE FROM meta WHERE key=?', ('writing_draft:' + key + ':' + chapter_id,))
            self._writing_save(db, value)
            return self.writing_detail(key, db)

    def writing_projects(self, catalog=False):
        with self.store.read() as db:
            result = []
            for row in db.execute("SELECT value FROM meta WHERE key LIKE 'writing_project:%' "
                                  "ORDER BY json_extract(value,'$.updated_at') DESC"):
                value = json.loads(row[0])
                summary = {name: value[name] for name in ('id', 'title', 'goal', 'setting', 'updated_at', 'revision')}
                summary['chapter_count'] = len(value['chapters'])
                if catalog:
                    notes = self._writing_rows(db, value)
                    chapters = []
                    for entry in value['chapters']:
                        note = notes.get(entry['note_id'])
                        if note:
                            # 字数按非空白 Unicode 码点统计，扩展汉字计一字。光标仍按 UTF-16 定位。
                            words = len(re.sub(r'[\s\ufeff]+', '', note['body']))
                            chapters.append(dict(id=entry['id'], title=note['title'], updated_at=note['updated_at'], words=words))
                    summary.update(chapters=chapters, chapter_count=len(chapters))
                result.append(summary)
            return result

    def _writing_repeat(self, db, request_id, payload):
        fingerprint = self._fingerprint(payload)
        old = self.store.meta(db, 'writing_request:' + request_id)
        if old:
            if old['fingerprint'] != fingerprint:
                raise HTTPException(409, '操作标识已用于其他内容，请重新发起。')
            return fingerprint, old['result']
        return fingerprint, None

    def _writing_remember(self, db, request_id, fingerprint, result):
        self.store.set_meta(db, 'writing_request:' + request_id, {'fingerprint': fingerprint, 'result': result})

    def _writing_save(self, db, value):
        value.update(revision=value['revision'] + 1, updated_at=now())
        self.store.set_meta(db, 'writing_project:' + value['id'], value)

    @staticmethod
    def _writing_check_structure(value, *, allow_new_chapters=False, existing_characters=()):
        cards, plans = value.get('character_cards', []), value.get('chapter_plans', [])
        ids = {c['id'] for c in cards}
        if len(ids) != len(cards) or len({p['chapter_id'] for p in plans}) != len(plans):
            raise ValueError('人物或章纲标识重复，请保留每项独立标识。')
        ids.update(existing_characters)
        chapters = {c['id'] for c in value.get('chapters', [])}
        for plan in plans:
            if plan['chapter_id'] == 'profile' or any(char in plan['chapter_id'] for char in '/\\'):
                raise ValueError('章纲标识不能使用保留名称或路径分隔符。')
            if not allow_new_chapters and plan['chapter_id'] not in chapters:
                raise ValueError('章纲必须关联本部作品中已建立的章节。')
            if plan.get('exclude_characters') and plan['character_ids']:
                raise ValueError('已选择不引用人物，请先清空出场人物。')
            if not set(plan['character_ids']) <= ids or len(set(plan['character_ids'])) != len(plan['character_ids']):
                raise ValueError('章纲中的出场人物不存在或重复。')

    def writing_create(self, request):
        with self.store.transaction(request.generation) as db:
            fingerprint, old = self._writing_repeat(db, request.request_id, ['create', request.model_dump()])
            if old:
                return self.writing_detail(old['id'], db)
            if not request.title.strip():
                raise ValueError('请输入作品名称。')
            key, stamp = uid(), now()
            context = self._put_note(db, request.title.strip() + ' · 作品资料', '作品资料尚未用于生成。')
            value = {'id': key, 'title': request.title.strip(), 'goal': request.goal, 'setting': request.setting,
                     'characters': request.characters, 'outline': request.outline, 'facts': [], 'chapters': [],
                     'character_cards': [], 'chapter_plans': [], 'references': [], 'use_legacy_reference': False,
                     'context_note_id': context['material']['id'], 'revision': 0, 'created_at': stamp, 'updated_at': stamp}
            self.store.set_meta(db, 'writing_project:' + key, value)
            self._writing_remember(db, request.request_id, fingerprint, {'id': key})
            return self.writing_detail(key, db)

    def writing_update(self, key, request):
        with self.store.transaction(request.generation) as db:
            fingerprint, old = self._writing_repeat(db, request.request_id, ['update', key, request.model_dump()])
            if old:
                return self.writing_detail(key, db)
            value = self._writing_project(db, key)
            if value['revision'] != request.expected_revision:
                raise HTTPException(409, '作品资料已变化，请保留编辑内容并重新核对。')
            if not request.title.strip():
                raise ValueError('请输入作品名称。')
            value.update(title=request.title.strip(), goal=request.goal, setting=request.setting,
                         characters=request.characters, outline=request.outline)
            for field in ('character_cards', 'chapter_plans', 'use_legacy_reference'):
                data = getattr(request, field)
                if data is not None:
                    value[field] = [item.model_dump() for item in data] if isinstance(data, list) else data
            self._writing_check_structure(value)
            self._writing_save(db, value)
            self._writing_remember(db, request.request_id, fingerprint, {'id': key})
            return self.writing_detail(key, db)

    @staticmethod
    def _writing_chapter(value, chapter_id):
        chapter = next((v for v in value['chapters'] if v['id'] == chapter_id), None)
        if not chapter:
            raise HTTPException(404, '章节不存在。')
        return chapter

    def writing_chapter_create(self, key, request):
        with self.store.transaction(request.generation) as db:
            fingerprint, old = self._writing_repeat(db, request.request_id, ['chapter', key, request.model_dump()])
            if old:
                return self.writing_detail(key, db)
            value = self._writing_project(db, key)
            if value['revision'] != request.expected_revision:
                raise HTTPException(409, '作品已变化，请刷新后新增章节。')
            if not request.title.strip():
                raise ValueError('请输入章节名称。')
            note = self._put_note(db, request.title.strip(), request.body)
            value['chapters'].append({'id': uid(), 'note_id': note['material']['id']})
            self._writing_save(db, value)
            self._writing_remember(db, request.request_id, fingerprint, {'id': key})
            return self.writing_detail(key, db)

    def _writing_replace(self, db, chapter, expected, title, body):
        if not title.strip():
            raise ValueError('请输入章节名称。')
        row = db.execute('SELECT n.*,m.title FROM material_notes n JOIN materials m ON m.id=n.material_id '
                         'WHERE material_id=? AND m.removed=0', (chapter['note_id'],)).fetchone()
        if not row or row['revision'] != expected:
            raise HTTPException(409, '章节已变化，请保留当前文字并重新核对。')
        self._snapshot(db, self.materials.detail(chapter['note_id'], db), dict(row))
        db.execute('UPDATE material_notes SET body=?,revision=revision+1 WHERE material_id=?', (body, chapter['note_id']))
        db.execute('UPDATE materials SET title=?,updated_at=? WHERE id=?', (title.strip(), now(), chapter['note_id']))

        return row['title']

    def _writing_revision_content(self, db, row):
        item = {'revision': row['revision'], 'body': ''}
        try:
            document, path = self.materials.managed_document(db, row['document_id'])
            raw = path.read_bytes()
            if not document['sha256']:
                item['error'] = '原件缺少校验记录，内容未验证。'
            elif hashlib.sha256(raw).hexdigest() != document['sha256']:
                item['error'] = '原件与保存时的内容不一致，请核对备份。'
            else:
                item['body'] = raw.decode('utf-8')
        except UnicodeDecodeError:
            item['error'] = '历史正文不是有效的 UTF-8 文本。'
        except (FileNotFoundError, ValueError):
            item['error'] = '历史原件不存在或路径无效，请核对备份。'
        except OSError:
            item['error'] = '历史原件无法读取，请核对访问权限和备份。'
        return item

    def writing_revisions(self, key, chapter_id):
        # 旧客户端只读最近 50 份完整正文，保留其数据结构与逐条校验。
        with self.store.read() as db:
            chapter = self._writing_chapter(self._writing_project(db, key), chapter_id)
            rows = db.execute('SELECT revision,document_id FROM note_snapshots WHERE material_id=? ORDER BY revision DESC LIMIT 50',
                              (chapter['note_id'],))
            return [self._writing_revision_content(db, row) for row in rows]

    def writing_revision_page(self, key, chapter_id, before_revision=None):
        with self.store.read() as db:
            note_id = self._writing_chapter(self._writing_project(db, key), chapter_id)['note_id']
            total = db.execute('SELECT count(*) FROM note_snapshots WHERE material_id=?', (note_id,)).fetchone()[0]
            rows = db.execute('SELECT revision,document_id FROM note_snapshots WHERE material_id=? '
                              'AND (? IS NULL OR revision<?) ORDER BY revision DESC LIMIT 51',
                              (note_id, before_revision, before_revision)).fetchall()
            items = []
            for row in rows[:50]:
                item = self._writing_revision_content(db, row)
                item['preview'] = item.pop('body')[:65]
                items.append(item)
            return dict(items=items, total=total, has_more=len(rows) > 50)

    def writing_revision(self, key, chapter_id, revision):
        with self.store.read() as db:
            note_id = self._writing_chapter(self._writing_project(db, key), chapter_id)['note_id']
            row = db.execute('SELECT revision,document_id FROM note_snapshots WHERE material_id=? AND revision=?',
                             (note_id, revision)).fetchone()
            if not row:
                raise HTTPException(404, '该章节没有此修订，请重新打开历史。')
            return self._writing_revision_content(db, row)

    def _rename_matching_plan(self, db, value, chapter_id, previous, current):
        if previous == current:
            return
        # 手工指定的计划名保留。撤回准备建议时同样不能还原已改名的正式章节。
        def matching_plan(data):
            return next((p for p in data.get('chapter_plans', [])
                         if p['chapter_id'] == chapter_id and p.get('title') == previous), None)

        plan = matching_plan(value)
        before = self._preparation_undo_snapshot(db, value)
        if plan:
            plan['title'] = current
        if before is not None:
            prior = matching_plan(before)
            if prior:
                prior['title'] = current
            self.store.set_meta(db, 'writing_preparation_undo:' + value['id'], {'before': before, 'after': _hash(_preparation(value))})

    def writing_chapter_update(self, key, chapter_id, request):
        with self.store.transaction(request.generation) as db:
            value = self._writing_project(db, key)
            chapter = self._writing_chapter(value, chapter_id)
            old = None
            if request.request_id:
                fingerprint, old = self._writing_repeat(db, request.request_id, ['save-chapter', key, chapter_id, request.model_dump()])
            if not old:
                previous = self._writing_replace(db, chapter, request.expected_revision, request.title, request.body)
                self._rename_matching_plan(db, value, chapter_id, previous, request.title.strip())
                self._writing_save(db, value)
                if request.request_id:
                    self._writing_remember(db, request.request_id, fingerprint, {'id': key, 'saved_revision': request.expected_revision + 1})
            project, _ = self._writing_state(db, key, body_for=chapter['note_id'])
            saved = self._writing_chapter(project, chapter_id)
            plan = next((p for p in project['chapter_plans'] if p['chapter_id'] == chapter_id), None)
            return dict(project_id=key, revision=project['revision'], updated_at=project['updated_at'],
                        saved_revision=old['saved_revision'] if old else saved['revision'], chapter=saved,
                        plan_title=plan['title'] if plan else None,
                        can_undo_preparation=self._preparation_undo_snapshot(db, project) is not None,
                        stale_reviews=[c['id'] for c in project['chapters'] if c['review'] and c['review']['stale']],
                        stale_confirmations=[c['id'] for c in project['chapters'] if c['confirmation'] and c['confirmation']['stale']],
                        stale_facts=[f['id'] for f in project['facts'] if f['stale']])

    def _writing_context(self, db, key, chapter_id='', *, facts_only=False):
        project, versions = self._writing_state(db, key)
        chapter = self._writing_chapter(project, chapter_id) if chapter_id else None
        dependencies, parts, warnings = {}, [], []
        def use(name):
            if name in versions:
                dependencies[name] = versions[name]
        if chapter:
            use('chapter:' + chapter_id)
        plan = next((p for p in project['chapter_plans'] if p['chapter_id'] == chapter_id), None)
        selected = set(_selected_characters(plan, project['character_cards']))
        cards = [c for c in project['character_cards'] if c['id'] in selected]
        if facts_only:
            use('identities:' + chapter_id)
            identities = {'character_identities': _character_identities(cards)}
            return {'dependencies': dependencies, 'context': dumps(identities), 'body': chapter['body'],
                    'chapter_revision': chapter['revision'], 'warnings': []}
        for name in ('title', 'goal', 'setting'):
            use('profile:' + name)
        parts.extend(['作品：' + project['title'], '用户保存的故事方向：\n' + project['goal'], '用户保存的世界与设定：\n' + project['setting']])
        if chapter:
            parts.append('本章：' + chapter['title'])
            use('plan:' + chapter_id)
            use('characters:' + chapter_id)
            if plan:
                if plan['title'] and plan['title'] != chapter['title']:
                    parts.append('计划标题：' + plan['title'] + '（正式章名以本章为准）')
                parts.append('本章计划（尚未发生，不是已确认事实）：\n' + dumps(plan))
        else:
            use('chapters')
            use('characters:all')
            use('plans:all')
            for item in project['chapter_plans']:
                use('plan:' + item['chapter_id'])
            parts.append('现有章节与稳定标识：\n' + dumps([{'chapter_id': c['id'], 'title': c['title']} for c in project['chapters']]))
            parts.append('原章纲（未来计划）：\n' + dumps(project['chapter_plans']))
        for card in cards:
            use('character:' + card['id'])
        parts.append('相关人物卡（秘密不等于每个人已知，严格遵守知情范围）：\n' + dumps(cards))
        use('profile:use_legacy_reference')
        if project['use_legacy_reference']:
            for name in ('characters', 'outline'):
                use('profile:' + name)
            parts.append('用户明确选用的旧文本参考（不是自动确认的设定或事实）：\n人物原文：' + project['characters'] + '\n章纲原文：' + project['outline'])
        use('references:enabled')
        for reference in project['references']:
            if reference['enabled']:
                use('reference:' + reference['id'])
                parts.append('外部创作参考（仅参考，不是本作设定；保留来源）：\n' + dumps(reference))
        prior_ids = set()
        for index, item in enumerate(project['chapters']):
            if chapter and item['id'] == chapter_id:
                break
            prior_ids.add(item['id'])
            if chapter:
                confirmation = item['confirmation']
                if confirmation and not confirmation['stale']:
                    use('confirmation:' + item['id'])
                    if not any(f['chapter_id'] == item['id'] and f['kind'] == 'summary' and not f['stale'] for f in project['facts']):
                        use('chapter:' + item['id'])
                        parts.append('前章已人工确认正文（尚无有效摘要，完整前情来源，不自动新增事实）：\n'
                                     + item['title'] + '\n' + item['body'])
                    elif index + 1 < len(project['chapters']) and project['chapters'][index + 1]['id'] == chapter_id:
                        # 摘要保留事件，紧邻前章的有限原文保留结尾动作、对话和场景停点（按字符切分避免劈裂多字节汉字）。
                        use('chapter:' + item['id'])
                        ending = item['body'][-800:]
                        parts.append('紧邻前章已确认的结尾原文（最多800字，仅用于衔接，不新增事实）：\n'
                                     + item['title'] + '\n' + ending)
                elif item['body'].strip():
                    warnings.append(item['title'] + ' 尚未确认或需要复查，未把正文自动当作有效前情。')
        memories = [f for f in project['facts'] if f['chapter_id'] in prior_ids and not f['stale']]
        for fact in memories:
            use('memory:' + fact['id'])
            for dep, version in fact['dependencies'].items():
                dependencies[dep] = version
            use('chapter:' + fact['chapter_id'])
        parts.append('前章已确认且依赖有效的摘要、人物状态、事件和伏笔：\n' + dumps(memories))
        if any(f['stale'] and f['chapter_id'] in prior_ids for f in project['facts']):
            warnings.append('已排除来源或依据过期的前情资料，请复查原章节。')
        return {'dependencies': dependencies, 'context': '\n\n'.join(parts), 'body': chapter['body'] if chapter else '',
                'chapter_revision': chapter['revision'] if chapter else 0, 'warnings': warnings}

    def writing_context(self, key, chapter_id):
        with self.store.transaction() as db:
            return self._writing_context(db, key, chapter_id)

    def writing_generate(self, key, chapter_id, request):
        return self._writing_generate_task(key, chapter_id, request, request.kind)

    def writing_preparation_generate(self, key, request):
        return self._writing_generate_task(key, '', request, 'preparation')

    def _writing_generate_task(self, key, chapter_id, request, kind):
        with self.store.transaction(request.generation) as db:
            fingerprint, old = self._writing_repeat(db, request.request_id, ['generate', key, chapter_id, request.model_dump()])
            if old:
                return self.question(old['question_id'], db)
            value = self._writing_project(db, key)
            context = self._writing_context(db, key, chapter_id, facts_only=kind == 'facts')
            if chapter_id:
                if context['chapter_revision'] != request.expected_revision or value['revision'] != request.project_revision:
                    raise HTTPException(409, '作品或正文已变化，请保存后重新生成。')
                if kind in ('facts', 'review', 'rewrite') and not context['body'].strip():
                    raise ValueError('请先写入并保存本章正文。')
            elif value['revision'] != request.expected_revision:
                raise HTTPException(409, '准备资料已变化，请保存后重新生成。')
            snapshot = context['context'] + '\n\n' + context['body']
            version = hashlib.sha256(snapshot.encode('utf-8')).hexdigest()
            context_id = value['context_note_id']
        default = {'preparation': '根据现有故事方向提出人物卡和前三章章纲建议；保留已提供的稳定标识，只输出结构化候选，不自动确认。',
                   'review': '逐项检查本章因果、时间、人物动机、知情范围、设定冲突与重复，给出原文及依据。',
                   'facts': '从本章提取摘要、人物状态、事件和伏笔，给出逐字依据，不把计划当成事实。',
                   'rewrite': '保留本章事实与人物动机，润色本章正文，输出独立候选。', 'draft': '根据本章规划与有效前情写一章原创草稿。'}
        task = m.QuestionWrite(generation=request.generation, request_id='writing:' + hashlib.sha256(request.request_id.encode('utf-8')).hexdigest(),
            version=version, question=request.instruction.strip() or default[kind], scope='chapter', page=1,
            assistant_mode='fiction', task_kind='writing_' + ('draft' if kind == 'rewrite' else kind),
            resume_question_id=request.resume_question_id,
            continue_question_id=getattr(request, 'continue_question_id', None),
            continue_reviewed_revision=getattr(request, 'continue_reviewed_revision', None))
        result = self.ask(context_id, task, _writing_context={'writing_project_id': key, 'writing_chapter_id': chapter_id,
            'writing_chapter_revision': context['chapter_revision'] if chapter_id else None, 'writing_project_revision': value['revision'],
            'writing_operation': kind if kind in ('draft', 'rewrite') else '',
            'writing_context': context['context'], 'writing_body': context['body'], 'writing_dependencies': context['dependencies']})
        with self.store.transaction(request.generation) as db:
            self._writing_remember(db, request.request_id, fingerprint, {'id': key, 'question_id': result['id']})
        return result

    @staticmethod
    def _writing_json(output):
        text = output.strip()
        if text.startswith('```') and text.endswith('```'):
            text = re.sub(r'^```(?:json)?\s*', '', text, count=1)[:-3].strip()
        return json.loads(text)

    def writing_fact_candidates(self, question, output):
        body = question.get('writing_body', '')
        if not body:
            with self.store.transaction() as db:
                chapter = self._writing_chapter(self.writing_detail(question['writing_project_id'], db), question['writing_chapter_id'])
                if chapter['revision'] != question['writing_chapter_revision']:
                    raise ValueError('旧任务没有原文快照且本章已修改，请重新提取。')
                body = chapter['body']
        try:
            facts = self._writing_json(output)['facts']
            if not isinstance(facts, list) or len(facts) > 20:
                raise ValueError()
            result = []
            for item in facts:
                fact = w.FactEdit.model_validate(dict(item, id=uid()))
                if not fact.text.strip() or not fact.quote.strip() or fact.quote not in body:
                    raise ValueError()
                result.append(fact.model_dump())
            return result
        except (ValueError, KeyError, TypeError) as error:
            raise ValueError('资料候选格式不完整或没有准确原文依据，已有输出保留。') from error

    def writing_parse_result(self, question, output, *, source=None):
        try:
            if question['task_kind'] == 'writing_facts':
                return {'fact_candidates': self.writing_fact_candidates(question, output)}
            data = self._writing_json(output)
            if question['task_kind'] == 'writing_preparation':
                data = data.get('preparation', data)
                if not isinstance(data, dict):
                    raise ValueError()
                for plan in data.get('chapter_plans', []):
                    if isinstance(plan, dict) and not plan.get('chapter_id'):
                        plan['chapter_id'] = uid()
                candidate = w.PreparationResult.model_validate(data)
                # 只认生成时实际提供的人物。局部章纲可以沿用未再次列出的人物卡。
                characters = {key.removeprefix('character:') for key in question.get('writing_dependencies', {})
                              if key.startswith('character:')}
                self._writing_check_structure(candidate.model_dump(), allow_new_chapters=True,
                                              existing_characters=characters)
                return {'preparation_candidate': candidate.model_dump()}
            if question['task_kind'] == 'writing_review':
                findings = data.get('review_findings', data.get('findings'))
                if not isinstance(findings, list) or len(findings) > 100:
                    raise ValueError()
                result = []
                for item in findings:
                    finding = w.ReviewFinding.model_validate(dict(item, id=uid(), resolution='pending'))
                    text = source['quote'] if source else question['writing_body']
                    index = text.find(finding.quote)
                    if index < 0 or not finding.quote.strip() or not finding.evidence.strip():
                        raise ValueError()
                    # 只信本机核对过的范围，模型给出的数字和旧版字符索引都不能当 DOM 偏移。
                    finding.chapter_revision = question.get('writing_chapter_revision')
                    finding.end_offset = None
                    finding.offset = 0
                    if text.find(finding.quote, index + 1) == -1:
                        finding.offset = (source['offset'] if source else 0) + len(text[:index].encode('utf-16-le')) // 2
                        finding.end_offset = finding.offset + len(finding.quote.encode('utf-16-le')) // 2
                    result.append(finding.model_dump())
                return {'review_findings': result}
            raise ValueError()
        except (ValueError, KeyError, TypeError) as error:
            raise ValueError('结构化结果不完整或没有准确原文依据，原始输出已保留，请人工处理。') from error

    def _writing_candidate(self, db, key, chapter_id, question_id, kind):
        question = self.question(question_id, db)
        if (question.get('writing_project_id') != key or question.get('writing_chapter_id') != chapter_id
                or question['task_kind'] != kind):
            raise HTTPException(409, '候选不属于当前作品或章节。')
        stale, reason = self.writing_task_stale(question, db)
        if stale:
            raise HTTPException(409, reason)
        return question

    def writing_preparation_apply(self, key, request):
        with self.store.transaction(request.generation) as db:
            payload = request.model_dump(exclude=set() if request.replace_missing else {'replace_missing'})
            fingerprint, old = self._writing_repeat(db, request.request_id, ['preparation-apply', key, payload])
            if old:
                return self.writing_detail(key, db)
            value = self._writing_project(db, key)
            question = self._writing_candidate(db, key, '', request.question_id, 'writing_preparation')
            if value['revision'] != request.expected_revision or question['status'] != 'completed' or not question.get('preparation_candidate'):
                raise HTTPException(409, '准备候选或资料已变化，请重新预览。')
            candidate = request.candidate.model_dump()
            # 旧作品允许省略可选字段，字典顺序也可能不同。按正式资料模型规范化后再合并和记录撤回依据。
            before = w.PreparationData.model_validate(_preparation(value)).model_dump()
            available = () if request.replace_missing else (c['id'] for c in before['character_cards'])
            self._writing_check_structure(candidate, allow_new_chapters=True, existing_characters=available)
            if not request.replace_missing:
                candidate = _merge_preparation(before, candidate)
            if len(candidate['character_cards']) > 100 or len(candidate['chapter_plans']) > 1000:
                raise ValueError('合并后超过作品的 100 张人物卡或 1000 条章纲上限，请先精简候选。')
            existing = {c['id'] for c in value['chapters']}
            # 只有用户采用后才建立候选提出的新章节，准备任务本身不制造假章节。
            for plan in candidate['chapter_plans']:
                if plan['chapter_id'] not in existing:
                    title = plan['title'].strip()
                    if not title:
                        raise ValueError('新章节章纲需要填写章节名称。')
                    note = self._put_note(db, title, '')
                    value['chapters'].append({'id': plan['chapter_id'], 'note_id': note['material']['id']})
                    existing.add(plan['chapter_id'])
            value.update(candidate)
            self._writing_check_structure(value)
            if before != candidate:
                self.store.set_meta(db, 'writing_preparation_undo:' + key, {'before': before, 'after': _hash(candidate)})
                self._writing_save(db, value)
            self._writing_remember(db, request.request_id, fingerprint, {'id': key})
            return self.writing_detail(key, db)

    def _preparation_undo_snapshot(self, db, project):
        record = self.store.meta(db, 'writing_preparation_undo:' + project['id'])
        if not isinstance(record, dict) or record.get('after') != _hash(_preparation(project)):
            return None
        try:
            before = w.PreparationData.model_validate(record['before']).model_dump()
            self._writing_check_structure(dict(before, chapters=project['chapters']))
        except (KeyError, ValueError):
            # 例如作者后来已删除原章纲所属章节，此时不能恢复悬空引用。
            return None
        return before

    def writing_preparation_undo(self, key, request):
        with self.store.transaction(request.generation) as db:
            fingerprint, old = self._writing_repeat(db, request.request_id, ['preparation-undo', key, request.model_dump()])
            if old:
                return self.writing_detail(key, db)
            value = self._writing_project(db, key)
            before = self._preparation_undo_snapshot(db, value)
            if before is None or value['revision'] != request.expected_revision:
                raise HTTPException(409, '作品资料已变化或没有可撤回的准备建议，请重新核对。')
            # 撤回仅限四项准备资料，保留新增章节及其后续正文。
            value.update(before)
            self._writing_save(db, value)
            db.execute('DELETE FROM meta WHERE key=?', ('writing_preparation_undo:' + key,))
            self._writing_remember(db, request.request_id, fingerprint, {'id': key})
            return self.writing_detail(key, db)

    def _writing_selected_facts(self, question, request, chapter, project):
        selected = set(request.selected_ids)
        if len(selected) != len(request.selected_ids):
            raise ValueError('资料候选不能重复选择。')
        candidates = [f for f in question['fact_candidates'] if f['id'] in selected]
        if len(candidates) != len(selected):
            raise ValueError('请选择有效的资料候选。')
        edits = {edit.id: edit.model_dump() for edit in request.edited_facts}
        if len(edits) != len(request.edited_facts) or not set(edits) <= selected:
            raise ValueError('只能修改本次选中的资料候选。')
        candidates = [edits.get(f['id'], f) for f in candidates]
        card_ids = {card['id'] for card in project.get('character_cards', [])}
        for item in candidates:
            if not item['text'].strip() or not item['quote'].strip() or item['quote'] not in chapter['body']:
                raise ValueError('资料变化需保留本章正文中的准确引文。')
            if item.get('character_id') and item['character_id'] not in card_ids:
                raise ValueError('人物状态需要关联本部作品中的人物。')
        return candidates

    def writing_apply(self, key, chapter_id, request, *, facts=False):
        with self.store.transaction(request.generation) as db:
            fingerprint, old = self._writing_repeat(db, request.request_id, ['apply-facts' if facts else 'apply-draft', key, chapter_id, request.model_dump()])
            if old:
                return self.writing_detail(key, db)
            value = self._writing_project(db, key)
            chapter = self._writing_chapter(self.writing_detail(key, db), chapter_id)
            question = self._writing_candidate(db, key, chapter_id, request.question_id, 'writing_facts' if facts else 'writing_draft')
            if chapter['revision'] != request.expected_revision:
                raise HTTPException(409, '正文已变化，请重新预览候选。')
            if facts:
                if question.get('pipeline_revision', '').startswith('writing-'):
                    raise HTTPException(409, '请在本章确认中选择并保存资料变化，正文确认与资料写回需要一起完成。')
                if question['status'] != 'completed':
                    raise ValueError('请先获得完整资料候选。')
                candidates = self._writing_selected_facts(question, request, chapter, value)
                known = {f['id'] for f in value['facts']}
                value['facts'].extend(dict(f, chapter_id=chapter_id, chapter_revision=chapter['revision'],
                    dependencies=question.get('writing_dependencies', {})) for f in candidates if f['id'] not in known)
            else:
                if question['status'] != 'completed' and not (question['status'] in ('failed', 'cancelled', 'interrupted') and question.get('reviewed_text')):
                    raise ValueError('请先将已停止的部分输出保存为人工候选，再采用。')
                if request.expected_reviewed_revision is not None and request.expected_reviewed_revision != question.get('reviewed_revision', 0):
                    raise HTTPException(409, '人工候选已修改，请重新预览。')
                if question.get('reviewed_text') and request.expected_reviewed_revision is None:
                    raise HTTPException(409, '采用人工候选前请核对当前候选版本。')
                body = question.get('reviewed_text') or question['text']
                if not body.strip():
                    raise ValueError('候选正文为空，不能采用。')
                self._writing_replace(db, chapter, request.expected_revision, chapter['title'], body)
            self._writing_save(db, value)
            self._writing_remember(db, request.request_id, fingerprint, {'id': key})
            return self.writing_detail(key, db)

    def _writing_check_basis(self, db, key, chapter_id, request):
        context = self._writing_context(db, key, chapter_id)
        if context['chapter_revision'] != request.expected_revision or context['dependencies'] != request.dependencies:
            raise HTTPException(409, '正文或确认依据已变化，请保留选择并重新预览。')
        if not context['body'].strip():
            raise ValueError('本章正文为空，请先写作并保存。')
        return context

    def writing_review(self, key, chapter_id, request):
        with self.store.transaction(request.generation) as db:
            fingerprint, old = self._writing_repeat(db, request.request_id, ['review', key, chapter_id, request.model_dump()])
            if old:
                return self.writing_detail(key, db)
            context = self._writing_check_basis(db, key, chapter_id, request)
            if request.question_id:
                question = self.question(request.question_id, db)
                if question.get('writing_project_id') != key or question.get('writing_chapter_id') != chapter_id or question['task_kind'] != 'writing_review' or question['status'] != 'completed':
                    raise ValueError('请选择本章已完成的审阅建议。')
                # 改正文后可逐条核对旧意见，但人工记录绑定新正文，不改旧 AI 任务。
                expected_ids = {f['id'] for f in question['review_findings']}
                decisions = {d.finding_id for d in request.decisions}
                if decisions != expected_ids or len(decisions) != len(request.decisions):
                    raise ValueError('请逐条标记已修改、忽略或保留疑问，再完成人工审阅。')
            elif request.decisions:
                raise ValueError('建议处置需要关联本章审阅任务。')
            value = self._writing_project(db, key)
            entry = self._writing_chapter(value, chapter_id)
            entry['review'] = {'chapter_revision': request.expected_revision, 'dependencies': context['dependencies'],
                'question_id': request.question_id, 'decisions': [d.model_dump() for d in request.decisions], 'reviewed_at': now()}
            self._writing_save(db, value)
            self._writing_remember(db, request.request_id, fingerprint, {'id': key})
            return self.writing_detail(key, db)

    def writing_confirm(self, key, chapter_id, request):
        with self.store.transaction(request.generation) as db:
            fingerprint, old = self._writing_repeat(db, request.request_id, ['confirm', key, chapter_id, request.model_dump()])
            if old:
                return self.writing_detail(key, db)
            context = self._writing_check_basis(db, key, chapter_id, request)
            project = self.writing_detail(key, db)
            chapter = self._writing_chapter(project, chapter_id)
            review = chapter['review']
            if not review or review['stale'] or review['chapter_revision'] != chapter['revision']:
                raise HTTPException(409, '请先人工审阅当前正文，再确认本章。')
            candidates = []
            if request.question_id:
                question = self._writing_candidate(db, key, chapter_id, request.question_id, 'writing_facts')
                if question['status'] != 'completed':
                    raise ValueError('资料候选未完成，请先人工处理。')
                candidates = self._writing_selected_facts(question, request, chapter, project)
            elif request.selected_ids or request.edited_facts:
                raise ValueError('选择资料变化时必须提供对应的本章候选。')
            prior = chapter['confirmation']
            if review['dependencies'] != context['dependencies']:
                raise HTTPException(409, '审阅后前情或依据发生变化，请重新人工审阅再确认。')
            if (not candidates and prior and not prior['stale']
                    and prior['reviewed_at'] == review['reviewed_at']
                    and prior['dependencies'] == context['dependencies']):
                # 同一份审阅、正文与依据可复用确认。新审阅不能跳过新增的已确认前情。
                self._writing_remember(db, request.request_id, fingerprint, {'id': key})
                return project
            value = self._writing_project(db, key)
            entry = self._writing_chapter(value, chapter_id)
            # 仅刷新正文确认时，既有事实保留原始来源和依赖，按其自身版本判断是否有效。
            preserve = not candidates and prior and prior['chapter_revision'] == chapter['revision']
            confirmation_id, stamp = prior['id'] if preserve else uid(), now()
            known = {f['id']: f for f in value['facts']}
            for fact in candidates:
                known[fact['id']] = dict(fact, chapter_id=chapter_id, chapter_revision=chapter['revision'],
                    dependencies=context['dependencies'], confirmation_id=confirmation_id)
            value['facts'] = list(known.values())
            entry['confirmation'] = {'id': confirmation_id, 'chapter_revision': chapter['revision'],
                'dependencies': context['dependencies'], 'memory_ids': prior['memory_ids'] if preserve else [f['id'] for f in candidates],
                'reviewed_at': review['reviewed_at'], 'confirmed_at': stamp}
            self._writing_save(db, value)
            self._writing_remember(db, request.request_id, fingerprint, {'id': key})
            return self.writing_detail(key, db)

    def writing_reference(self, key, request):
        # 已存参考是当时明确选用的快照；停用/重新启用不要求原分析仍是当前修订。
        with self.store.transaction(request.generation) as db:
            fingerprint, old = self._writing_repeat(db, request.request_id, ['reference', key, request.model_dump()])
            if old:
                return self.writing_detail(key, db)
            value = self._writing_project(db, key)
            reference = request.reference.model_dump()
            existing = next((item for item in value.get('references', []) if item['id'] == reference['id']), None)
            if existing and {k: v for k, v in existing.items() if k != 'enabled'} == {k: v for k, v in reference.items() if k != 'enabled'}:
                if value['revision'] != request.expected_revision:
                    raise HTTPException(409, '作品已变化，请重新选择参考。')
                existing['enabled'] = reference['enabled']
                self._writing_save(db, value)
                self._writing_remember(db, request.request_id, fingerprint, {'id': key})
                return self.writing_detail(key, db)
        if request.reference.kind == 'excerpt':
            if not self.books or request.reference.page is None or not request.reference.quote.strip():
                raise ValueError('摘录参考需要原文和来源章节。')
            with self.store.transaction(request.generation) as connection:
                book = dict(self.books.row(connection, request.reference.book_id))
            if book['format'] == 'pdf':
                pages = list(self._extract_pdf(self.books.file(book['id']), request.reference.page))
                source_text = pages[0][1] if pages else ''
            else:
                source_text = self.books.chapter(book['id'], request.reference.page - 1)['text']
            quote = request.reference.quote
            if re.sub(r'\s+', '', quote) not in re.sub(r'\s+', '', source_text):
                raise ValueError('摘录与所选来源章节不一致，请重新选择原文。')
            start, end = request.reference.offset, request.reference.end_offset
            if start is not None or end is not None:
                if start is None or end is None or end <= start:
                    raise ValueError('摘录范围不完整，请重新选择原文。')
        with self.store.transaction(request.generation) as db:
            fingerprint, old = self._writing_repeat(db, request.request_id, ['reference', key, request.model_dump()])
            if old:
                return self.writing_detail(key, db)
            value = self._writing_project(db, key)
            if value['revision'] != request.expected_revision:
                raise HTTPException(409, '作品已变化，请重新选择参考。')
            reference = request.reference.model_dump()
            if reference['kind'] == 'legacy':
                if reference['book_id'] or reference['question_id']:
                    raise ValueError('旧资料参考不能伪装成外部书籍来源。')
            else:
                row = db.execute("SELECT sha256 FROM books WHERE id=? AND json_extract(data,'$.removed_at') IS NULL", (reference['book_id'],)).fetchone()
                if not row or row['sha256'] != reference['version']:
                    raise HTTPException(409, '参考书籍或版本已变化，请重新选择。')
                if reference['kind'] == 'analysis':
                    row = db.execute('SELECT data FROM book_workbench_questions WHERE id=? AND book_id=?',
                                     (reference['question_id'], reference['book_id'])).fetchone()
                    question = m.Question.model_validate_json(row[0]).model_dump() if row else None
                    if not question or question['version'] != reference['version'] or question['status'] != 'completed':
                        raise ValueError('请选择这本书已完成的分析结果。')
                    if reference['text'] != (question.get('reviewed_text') or question['text']):
                        raise HTTPException(409, '分析结果已变化，请重新选择当前内容。')
                elif not reference['quote'].strip() or reference['page'] is None:
                    raise ValueError('摘录参考需要原文和来源章节。')
            if not reference['text'].strip() and not reference['quote'].strip():
                raise ValueError('参考内容不能为空。')
            references = value.setdefault('references', [])
            if reference['kind'] == 'excerpt' and 'offset' in reference:
                fields = ('kind', 'book_id', 'version', 'page', 'offset', 'end_offset', 'quote')
                duplicate = next((r for r in references if r['id'] != reference['id'] and
                                  all(r.get(field) == reference[field] for field in fields)), None)
                if duplicate:
                    if reference['enabled'] and not duplicate['enabled']:
                        duplicate['enabled'] = True
                        self._writing_save(db, value)
                    self._writing_remember(db, request.request_id, fingerprint, {'id': key})
                    return self.writing_detail(key, db)
            existing = next((r for r in references if r['id'] == reference['id']), None)
            reference['created_at'] = existing['created_at'] if existing else now()
            if existing:
                references[references.index(existing)] = reference
            else:
                references.append(reference)
            self._writing_save(db, value)
            self._writing_remember(db, request.request_id, fingerprint, {'id': key})
            return self.writing_detail(key, db)

    def writing_draft(self, key, object_id, request=None):
        generation = request.generation if request else None
        with self.store.transaction(generation) as db:
            project = self._writing_state(db, key, body_for='')[0]
            revision = project['revision'] if object_id == 'profile' else self._writing_chapter(project, object_id)['revision']
            meta_key = 'writing_draft:' + key + ':' + object_id
            saved = self.store.meta(db, meta_key)
            if request:
                if saved and saved['saved_at'] != request.expected_saved_at:
                    # 请求成功但响应丢失时允许相同内容回读，不覆盖别的编辑窗口。
                    if saved['content'] == request.content.model_dump() and saved['base_revision'] == request.base_revision and saved['dismissed'] == request.dismissed and saved['generation'] == request.generation:
                        return dict(saved, conflicts=saved['base_revision'] != revision)
                    raise HTTPException(409, '恢复草稿已在其他窗口更新，请先预览现有草稿。')
                if not saved and request.expected_saved_at:
                    raise HTTPException(409, '恢复草稿身份已变化，请重新打开。')
                saved = {'project_id': key, 'object_id': object_id, 'generation': request.generation,
                    'base_revision': request.base_revision, 'content': request.content.model_dump(), 'saved_at': now(), 'dismissed': request.dismissed}
                self.store.set_meta(db, meta_key, saved)
            if not saved:
                return None
            return dict(saved, conflicts=saved['base_revision'] != revision or saved['generation'] != self.store.meta(db, 'generation'))

    def writing_export(self, key, format='md', chapter_id=''):
        if format not in ('md', 'txt'):
            raise ValueError('导出格式只支持 Markdown 和 TXT。')
        with self.store.transaction() as db:
            project = self.writing_detail(key, db)
            chapters = [self._writing_chapter(project, chapter_id)] if chapter_id else project['chapters']
            if not chapters:
                raise ValueError('作品暂无章节，请先保存正文。')
            unconfirmed = [c['title'] for c in chapters if not c['confirmation'] or c['confirmation']['stale']]
            parts = [('# ' if format == 'md' else '') + project['title']]
            for chapter in chapters:
                parts.append(('## ' if format == 'md' else '') + chapter['title'] + '\n\n' + chapter['body'])
            name = project['title'] + (' - ' + chapters[0]['title'] if chapter_id else '')
            name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name).strip(' .')[:160] or '原创作品'
            return {'filename': name + '.' + format, 'content': '\n\n'.join(parts) + '\n', 'format': format, 'unconfirmed': unconfirmed}
