"""从本机文件中提取可核对的书名和作者建议。"""
import re
from pathlib import Path


_PREFIX = re.compile(r'^(?:https?://)?(?:[a-z0-9_-]+\.)+[a-z]{2,}(?:/\S*?)?\s*[@＠|｜]\s*', re.I)
_SITE = re.compile(r'(?:\[|【|\()\s*(?:搜书吧|搜书网|书香门第|(?:www\.)?[a-z0-9_-]+\.[a-z]{2,})\s*(?:\]|】|\))', re.I)
_AUTHOR = re.compile(r'作\s*者名?\s*[:：]\s*([^\s()（）【】\[\]《》]{1,80})')
_VERSION = re.compile(r'(?:第[零〇一二三四五六七八九十百千万两0-9]+[卷部册]|\d+\s*[-－—~～至_]\s*\d+|精校|增订|修订|完结|番外|全本)')


def clean_title(value):
    text = _SITE.sub('', _PREFIX.sub('', value)).strip()
    text = _AUTHOR.sub('', text).strip()
    text = re.sub(r'^《([^》]+)》', r'\1', text)
    return re.sub(r'\s+', ' ', text).strip()


def suggest(row, filename, file_title, file_author):
    """手工标题优先；从 TXT/PDF 取到短标题时不能丢掉文件名中的卷次和版本。"""
    original = Path(filename).stem
    current = row['title'].strip()
    title, author = current, row['author'].strip()
    sources = []
    if not current or current == original:
        cleaned = clean_title(original)
        if file_title and not _VERSION.search(cleaned):
            title = clean_title(file_title)
            sources.append('正文书名' if row['format'] == 'txt' else '文件元数据')
        else:
            title = cleaned
            if title != current:
                sources.append('文件名')
    if not author or author == '作者未知':
        match = _AUTHOR.search(original)
        if file_author:
            author = file_author.strip()
            sources.append('正文作者' if row['format'] == 'txt' else '文件元数据')
        elif match:
            author = match.group(1)
            sources.append('文件名作者')
    return {'title': title if 0 < len(title) <= 200 else current,
            'author': author if len(author) <= 200 else row['author'],
            'source': '、'.join(dict.fromkeys(sources)) or '保留已有信息'}


def txt_metadata(file, encoding):
    with file.open('r', encoding=encoding or 'utf-8-sig', errors='replace') as handle:
        header = handle.read(4096)
    title = author = ''
    for raw in header.splitlines()[:30]:
        line = raw.strip().lstrip('\ufeff')
        if re.match(r'^第[零〇一二三四五六七八九十百千万两0-9]+[章节回]', line):
            break
        match = re.match(r'^(?:书名|作品名称|作品名)\s*[:：]\s*(.{1,200})$', line)
        if match and not title:
            title = match.group(1)
        elif line.startswith('《') and not title:
            match = re.match(r'^《([^》]{1,200})》(?:\s*作者\s*[:：].*)?$', line)
            if match:
                title = match.group(1)
        if line.startswith(('作者', '作 者', '《', '书名')) and not author:
            match = _AUTHOR.search(line)
            if match:
                author = match.group(1)
    return title, author
