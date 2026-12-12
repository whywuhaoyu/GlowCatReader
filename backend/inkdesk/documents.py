"""非 PDF 原件的规范化预览。保留块序、表格和可提取图片，不猜测答案。"""
import csv
import io
import json
from pathlib import Path
import re
from .store import atomic_json

FORMATS = {'.pdf', '.json', '.zip', '.docx', '.xlsx', '.csv', '.txt', '.md', '.markdown'}
TEXT_TYPES = {'.txt', '.md', '.markdown'}


def read_text(file):
    raw = file.read_bytes()
    try:
        return raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        try:
            return raw.decode('gb18030')
        except UnicodeDecodeError as error:
            raise ValueError('无法识别文本编码，请另存为 UTF-8 后重试') from error


def preview_path(store, document_id):
    # 文档 ID 必须来自数据库，不能作为任意路径使用。
    with store.transaction() as db:
        row = db.execute('SELECT path FROM documents WHERE id=?', (document_id,)).fetchone()
        if not row:
            raise ValueError('原始文档不存在')
    file = (store.directory / row[0]).resolve()
    if not file.is_relative_to(store.directory / 'assets'):
        raise ValueError('原件路径无效')
    return file.parent / 'preview.json'


def load_preview(store, document_id):
    file = preview_path(store, document_id)
    if not file.is_file():
        raise ValueError('原文预览尚未生成，请继续解析任务')
    return validate_preview(json.loads(file.read_text(encoding='utf-8')))


def validate_preview(value):
    """导入、查看与恢复使用同一结构要求，避免可入库却打不开的来源。"""
    def require(condition):
        if not condition:
            raise ValueError('原文预览结构不完整，请检查名称、块序或工作表行数据')
    require(isinstance(value, dict))
    require(value.get('kind') in ('text', 'docx', 'sheet') and isinstance(value.get('name'), str) and bool(value['name']))
    require(isinstance(value.get('blocks'), list) and isinstance(value.get('sheets'), list))
    for index, block in enumerate(value['blocks'], 1):
        require(isinstance(block, dict) and set(block) == {'index','kind','text','rows','images','warning'})
        require(isinstance(block, dict) and type(block.get('index')) is int and block['index'] == index)
        require(block.get('kind') in ('line', 'paragraph', 'table') and isinstance(block.get('text'), str))
        require(isinstance(block.get('rows'), list) and all(isinstance(row, list) and all(isinstance(cell, str) for cell in row) for row in block['rows']))
        require(isinstance(block.get('images'), list) and all(isinstance(image, str) for image in block['images']))
        require(isinstance(block.get('warning'), str))
    sheet_names = set()
    for sheet in value['sheets']:
        require(isinstance(sheet, dict) and isinstance(sheet.get('name'), str) and bool(sheet['name']) and sheet['name'] not in sheet_names)
        sheet_names.add(sheet['name'])
        require(isinstance(sheet.get('rows'), list))
        for index, row in enumerate(sheet['rows'], 1):
            require(isinstance(row, dict) and type(row.get('index')) is int and row['index'] == index)
            require(isinstance(row.get('values'), list) and all(isinstance(cell, str) for cell in row['values']))
            require(isinstance(row.get('warning'), str))
            require(isinstance(row.get('images', []), list) and all(isinstance(image, str) for image in row.get('images', [])))
    require(not value['blocks'] if value['kind'] == 'sheet' else not value['sheets'])
    return value
