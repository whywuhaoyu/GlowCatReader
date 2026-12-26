"""恢复切换前校验 JSON 业务记录及所有已引用的本地附件。"""
import json
from pathlib import PurePosixPath
from uuid import UUID


def require(condition, message):
    if not condition:
        raise ValueError('备份业务校验失败：' + message)


def canonical_uuid(value):
    if not isinstance(value, str):
        return False
    try:
        return str(UUID(value)) == value
    except ValueError:
        return False


def validate_database(db, directory):
    documents = {}

    require(db.execute("SELECT value FROM meta WHERE key='product'").fetchone()[0] == json.dumps('InkDesk'), '备份属于其他应用')

    def attachment(path):
        require(isinstance(path, str) and path.startswith('assets/'), '附件必须位于 assets 目录')
        parts = path.split('/')
        require('\\' not in path and ':' not in path and all(p and p not in ['.', '..'] for p in parts), '附件路径无效')
        target = directory.joinpath(*PurePosixPath(path).parts).resolve()
        require(target.is_relative_to((directory / 'assets').resolve()) and target.is_file(), '缺少附件 ' + path)

    from .material_validation import validate_materials
    validate_materials(db, directory)
    for key, path, pages in db.execute('SELECT id,path,pages FROM documents'):
        attachment(path)
        require(type(pages) is int and pages >= 0 and (pages > 0 if path.lower().endswith('.pdf') else pages == 0), '文档页数无效')
        documents[key] = (pages, directory / path)

    from .workbench_validation import validate_workbench
    validate_workbench(db)
    from .books_validation import validate_books
    validate_books(db, directory, require)
    from .online_schema import validate as validate_online
    validate_online(db)
