"""恢复切换前校验分类、独立资料与固定笔记来源。外部视频只校验引用。"""
import hashlib
import json
import math
from datetime import datetime
from pathlib import Path, PurePosixPath, PureWindowsPath


def validate_materials(db, directory=None, *, files=None, open_preview=None):
    """归档预检只读已校验的清单与引用到的预览，最终切换前在解压目录复验。"""
    if directory is not None:
        directory = Path(directory)
    max_preview = 128 * 1024 * 1024

    def require(condition, message):
        if not condition:
            raise ValueError('备份业务校验失败：' + message)

    def text(value):
        return isinstance(value, str) and bool(value.strip())

    def timestamp(value):
        require(isinstance(value, str), '资料时间无效')
        try:
            datetime.fromisoformat(value)
        except ValueError as error:
            raise ValueError('备份业务校验失败：资料时间无效') from error

    def attachment(value):
        require(isinstance(value, str) and value.startswith('assets/'), '资料原件必须位于 assets 目录')
        require('\\' not in value and ':' not in value and all(p and p not in ('.', '..') for p in value.split('/')), '资料附件路径无效')
        if files is not None:
            require(value in files, '缺少资料附件')
            return PurePosixPath(value)
        target = directory.joinpath(*PurePosixPath(value).parts).resolve()
        require(target.is_relative_to((directory / 'assets').resolve()) and target.is_file(), '缺少资料附件 ' + value)
        return target

    categories = {}
    category_domains = {}
    sibling_names = set()
    for key, parent, name, position, created, updated, domain in db.execute('SELECT id,parent_id,name,position,created_at,updated_at,domain FROM categories'):
        require(text(key) and text(name) and name == name.strip(), '分类名称或标识无效')
        require(domain in ('learning', 'books'), '分类用途无效')
        require(type(position) is int and position >= 0, '分类顺序无效')
        require((domain, parent, name) not in sibling_names, '同一父分类下存在重名分类')
        sibling_names.add((domain, parent, name))
        timestamp(created)
        timestamp(updated)
        categories[key] = parent
        category_domains[key] = domain
    for key, parent in categories.items():
        require(parent is None or parent in categories, '父分类不存在')
        require(parent is None or category_domains[parent] == category_domains[key], '父子分类用途不一致')
        seen = {key}
        while parent is not None:
            require(parent not in seen, '分类存在循环关联')
            seen.add(parent)
            require(parent in categories, '父分类不存在')
            parent = categories[parent]

    documents = dict(db.execute('SELECT id,path FROM documents'))
    materials = {}
    titles = {}
    for key, kind, title, category, document, external, format_name, removed, created, updated in db.execute(
            'SELECT id,kind,title,category_id,document_id,external_path,format,removed,created_at,updated_at FROM materials'):
        require(text(key) and text(title), '资料名称或标识无效')
        require(kind in ('document', 'note', 'video'), '资料类型无效')
        require(category is None or category_domains.get(category) == 'learning', '资料分类不存在或不属于学习分类')
        require(document is None or document in documents, f'「{title[:80]}」资料原件不存在')
        require(type(removed) is int and removed in (0, 1), '资料移除状态无效')
        timestamp(created)
        timestamp(updated)
        if kind == 'video':
            require(document is None and text(external) and '\x00' not in external, '视频引用无效')
            require(Path(external).is_absolute() or PureWindowsPath(external).is_absolute(), '视频引用必须为本机绝对路径')
            require(text(format_name) and format_name == format_name.lower() and not format_name.startswith('.'), '视频格式无效')
            # 视频不进入备份，文件失联不应阻断数据库和其他受管资料恢复。
        else:
            require(external is None, '受管资料不能包含外部视频路径')
            if kind == 'document':
                require(document is not None and format_name == 'pdf' and Path(documents[document]).suffix.lower() == '.pdf', '独立文档必须为 PDF 原件')
            else:
                require(format_name in ('markdown', 'text'), '笔记格式无效')
                if document is not None:
                    require(Path(documents[document]).suffix.lower() in ('.txt', '.md', '.markdown'), '笔记导入原件格式无效')
        titles[key] = title[:80]
        materials[key] = (kind, format_name, document)

    previews = set()

    def text_preview(document_id):
        if document_id in previews:
            return
        file = attachment(documents[document_id])
        preview_file = file.parent / 'preview.json'
        if files is None:
            require(preview_file.is_file() and preview_file.resolve() == preview_file, '缺少笔记原文预览')
            size = preview_file.stat().st_size
        else:
            name = preview_file.as_posix()
            require(name in files, '缺少笔记原文预览')
            size = files[name]['size']
        require(0 < size <= max_preview, '笔记原文预览为空或过大')
        from .documents import validate_preview
        with (preview_file.open('rb') if files is None else open_preview(name)) as stream:
            raw = stream.read(size + 1)
        require(len(raw) == size, '笔记原文预览大小发生变化')
        try:
            preview = validate_preview(json.loads(raw.decode('utf-8')))
        except (ValueError, RecursionError) as error:
            raise ValueError('笔记原文预览格式无效') from error
        require(preview['kind'] == 'text', '笔记来源预览类型无效')
        for block in preview['blocks']:
            for image in block['images']:
                attachment(image)
        previews.add(document_id)

    notes = {}
    for key, body, revision, format_name in db.execute('SELECT material_id,body,revision,format FROM material_notes'):
        require(key in materials and materials[key][0] == 'note', '笔记正文所属资料不存在或类型不符')
        require(isinstance(body, str) and type(revision) is int and revision >= 0, '笔记正文或修订号无效')
        require(format_name == materials[key][1], '笔记正文格式与资料不一致')
        notes[key] = revision
    for key, (kind, format_name, document) in materials.items():
        if kind == 'note':
            require(key in notes, '笔记缺少正文记录')
            if document is not None:
                try:
                    text_preview(document)
                except ValueError as error:
                    raise ValueError(f'资料「{titles[key]}」：{error}') from error
    snapshot_documents = set()
    for key, revision, document, digest in db.execute(
            'SELECT s.material_id,s.revision,s.document_id,d.sha256 FROM note_snapshots s '
            'LEFT JOIN documents d ON d.id=s.document_id ORDER BY s.material_id,s.revision'):
        try:
            require(key in notes and type(revision) is int and 0 <= revision <= notes[key], '笔记来源快照修订无效')
            require(document in documents and document not in snapshot_documents, '笔记来源快照原件不存在或被其他修订复用')
            require(Path(documents[document]).suffix.lower() in ('.txt', '.md', '.markdown'), '笔记快照原件格式无效')
            snapshot_documents.add(document)
            text_preview(document)
            # 旧库无摘要时仍可原样迁移，历史详情继续标为未验证，不能用当前文件补写摘要。
            if digest:
                name = documents[document]
                if files is not None:
                    actual = files[name]['sha256']  # 归档清单已逐件核验。
                else:
                    with attachment(name).open('rb') as stream:
                        actual = hashlib.file_digest(stream, 'sha256').hexdigest()
                require(actual == digest, '历史原件与保存时的内容不一致')
        except ValueError as error:
            title = titles.get(key, '原资料缺失')
            raise ValueError(f'资料「{title}」历史修订 {revision}：{error}') from error
    for key, position, duration, updated in db.execute('SELECT material_id,position,duration,updated_at FROM video_progress'):
        require(key in materials and materials[key][0] == 'video', '播放进度所属资料不存在或类型不符')
        require(all(type(value) in (int, float) and math.isfinite(value) and value >= 0 for value in (position, duration)), '视频播放位置或时长无效')
        require(duration == 0 or position <= duration, '视频播放位置超出时长')
        timestamp(updated)
