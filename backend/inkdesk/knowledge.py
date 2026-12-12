"""InkDesk 原生学习资料的关键词检索；引用始终保留本机身份和版本。"""
import hashlib
import json
import re
from pathlib import Path
from fastapi import HTTPException
from .store import dumps, uid


LOCAL_KNOWLEDGE_ID = 'inkdesk:learning:v1'

# 仅移除明确的提问、格式指令和虚词二元片段，不按单个“以/与/和”等字过滤领域词。
_QUERY_STOP_WORDS = frozenset({
    '什么', '为何', '如何', '哪些', '哪个', '多少', '几个', '几种', '是谁', '谁是', '怎样', '怎么',
    '是否', '有何', '有什', '是什', '为什', '能否', '可否', '一下', '请问', '请按', '请用', '请根',
    '请引', '请列', '请说', '请解', '引用', '引文', '资料', '原文', '内容', '根据', '列出', '说明',
    '解释', '分析', '总结', '概述', '比较', '分别', '不要', '不能', '不得', '可以', '需要', '要求',
    '即可', '回答', '补写', '补充', '细节', '来源', '标明', '标注', '两份', '份资', '笔记',
    '人是', '别是', '的是', '是的', '的处', '的时', '的细', '外的', '时的', '以外', '料以',
    '料中', '料的', '文中', '中的', '用两', '写资', '要补', '里的',
    '的', '了', '是', '吗', '呢',
    'what', 'who', 'when', 'where', 'why', 'how', 'which', 'please', 'explain', 'describe', 'summarize',
    'the', 'and', 'are', 'was', 'were', 'with', 'from', 'this', 'that', 'these', 'those', 'about',
})


def inventory(workbench, db):
    excluded = {row[0] for row in db.execute(
        "SELECT DISTINCT note_id FROM workbench_note_links WHERE "
        "COALESCE(json_extract(source,'$.question_id'),'')<>'' OR json_extract(source,'$.system')='DeepTutor'")}
    for row in db.execute("SELECT value FROM meta WHERE key LIKE 'writing_project:%'"):
        project = json.loads(row[0])
        excluded.add(project.get('context_note_id'))
        excluded.update(chapter['note_id'] for chapter in project.get('chapters', []))
    items, seen_files = [], set()
    for row in db.execute("SELECT id,kind,title,document_id FROM materials WHERE removed=0 AND kind IN ('note','document') ORDER BY id"):
        if row['id'] in excluded:
            continue
        if row['kind'] == 'note':
            note = db.execute('SELECT body FROM material_notes WHERE material_id=?', (row['id'],)).fetchone()
            if not note or not note['body'].strip():
                continue
            version = hashlib.sha256(note['body'].encode('utf-8')).hexdigest()
            file_format = 'note'
        else:
            document = db.execute('SELECT path,sha256 FROM documents WHERE id=?', (row['document_id'],)).fetchone()
            if not document or Path(document['path']).suffix.lower() != '.pdf' or document['sha256'] in seen_files:
                continue
            version, file_format = document['sha256'], 'pdf'
            seen_files.add(version)
        items.append({'material_id': row['id'], 'book_id': '', 'title': row['title'], 'version': version, 'format': file_format})
    for row in db.execute("SELECT id,title,sha256,format,data FROM books WHERE json_extract(data,'$.removed_at') IS NULL ORDER BY id"):
        if json.loads(row['data']).get('assistant_mode') != 'study' or row['sha256'] in seen_files:
            continue
        if row['format'] not in ('txt', 'epub', 'pdf'):
            continue
        seen_files.add(row['sha256'])
        items.append({'material_id': '', 'book_id': row['id'], 'title': row['title'], 'version': row['sha256'], 'format': row['format']})
    fingerprint = hashlib.sha256(dumps(items).encode('utf-8')).hexdigest()
    return items, fingerprint


def _pages(workbench, item, generation):
    if item['book_id']:
        key = item['book_id']
        if not workbench.book_source_integrity(key, item['version'])['verified']:
            raise HTTPException(409, '知识库中的书籍已变化或不可用，请重新核对学习资料。')
        book = workbench.books.detail(key)
        if item['format'] == 'pdf':
            yield from workbench._extract_pdf(workbench.books.file(key))
        elif item['format'] == 'txt':
            from .books import text_contents, text_chapters
            text, _ = text_contents(workbench.books.file(key), book['encoding'])
            for index, (_, text) in enumerate(text_chapters(text), 1):
                yield index, text
        else:
            for index in range(len(book['chapters'])):
                yield index + 1, workbench.books.chapter(key, index)['text']
        if not workbench.book_source_integrity(key, item['version'])['verified']:
            raise HTTPException(409, '检索期间书籍已变化，请重新发起。')
    else:
        with workbench.store.transaction(generation) as db:
            _, _, _, note, file = workbench._material(db, item['material_id'], item['version'])
        if note:
            yield 1, note['body']
        else:
            if not workbench.material_source_integrity(item['material_id'], item['version'])['verified']:
                raise HTTPException(409, '知识库PDF原件已变化，请重新导入后检索。')
            yield from workbench._extract_pdf(file)
            if not workbench.material_source_integrity(item['material_id'], item['version'])['verified']:
                raise HTTPException(409, '检索期间PDF原件已变化，请重新发起。')


def retrieve(workbench, question, generation, cancellation):
    if question['knowledge_base_id'] != LOCAL_KNOWLEDGE_ID:
        raise ValueError('这条旧知识库记录只保留历史，请选择“全部学习资料”重新提问。')
    with workbench.store.transaction(generation) as db:
        items, fingerprint = inventory(workbench, db)
    if fingerprint != question['knowledge_version']:
        raise HTTPException(409, '知识库资料已变化，请重新发起；旧回答和引用仍保留。')
    terms = set(re.findall(r'[a-zA-Z0-9_]{2,}', question['question'].lower()))
    for word in re.findall(r'[\u4e00-\u9fff]+', question['question']):
        if len(word) == 1:
            terms.add(word)
        terms.update(word[index:index + 2] for index in range(len(word) - 1))
    terms.difference_update(_QUERY_STOP_WORDS)
    if not terms:
        raise ValueError('请输入需要检索的具体知识点或关键词。')
    best, sequence, pages_scanned = [], 0, 0
    for item in items:
        for page, text in _pages(workbench, item, generation):
            pages_scanned += 1
            if cancellation.is_set() or workbench.closed.is_set():
                raise ValueError('已停止知识库检索。')
            # 保留固定数量最佳片段，逐页扫描，不把整个资料集合拼入提示。
            offset, previous_start = 0, 0
            for start in range(0, len(text), 800):
                if cancellation.is_set() or workbench.closed.is_set():
                    raise ValueError('已停止知识库检索。')
                offset += len(text[previous_start:start].encode('utf-16-le')) // 2
                previous_start = start
                part = text[start:start + 1000]
                score = sum(1 for term in terms if term in part.lower())
                if not part.strip() or not score:
                    continue
                sequence += 1
                source = dict(item, id=uid(), kind='knowledge', knowledge_base_id=LOCAL_KNOWLEDGE_ID,
                              page=page, location_unit='chapter' if item['format'] in ('txt', 'epub') else 'position' if item['format'] == 'note' else 'page',
                              offset=offset, quote=part)
                source.pop('format')
                best.append((score, sequence, source))
                best.sort(key=lambda entry: (-entry[0], entry[1]))
                # 每份资料最多保留两个片段，避免长篇占满跨资料检索结果。
                kept, counts = [], {}
                for entry in best:
                    identity = entry[2]['book_id'] or entry[2]['material_id']
                    if counts.get(identity, 0) < 2:
                        kept.append(entry)
                        counts[identity] = counts.get(identity, 0) + 1
                    if len(kept) == 6:
                        break
                best = kept
    with workbench.store.transaction(generation) as db:
        if inventory(workbench, db)[1] != fingerprint:
            raise HTTPException(409, '检索期间学习资料已变化，请重新发起。')
    if not best:
        raise ValueError('全部学习资料中没有找到相关文字片段。请改用具体关键词；扫描PDF需先准备可提取文字。')
    # 六段是上限；弱片段不为凑数进入引用。单词短查询的最佳分为一时仍可命中。
    minimum_score = max(1, (best[0][0] * 2 + 4) // 5)
    sources = [entry[2] for entry in best if entry[0] >= minimum_score]
    detail = '已检索%d份资料、%d页或章节，选取%d段关键词相关原文；回答仅覆盖所列引用，不代表通读全部资料。' % (len(items), pages_scanned, len(sources))
    return sources, detail
