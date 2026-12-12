"""漫画容器只读解析。仅按条目读取字节，原始文件名绝不作为解压目标。

@author why
"""
import ctypes as ct
import ctypes.util
from functools import lru_cache
import os
from pathlib import PurePosixPath
import stat
import threading
import time
from zipfile import BadZipFile, ZipFile

MAX_PAGE = 64 * 1024**2
MAX_ENTRIES = 50000
MAX_UNPACKED = 32 * 1024**3
MAX_XML = 512 * 1024
IMAGES = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp'}
ARCHIVES = {'.zip': 'zip', '.cbz': 'zip', '.7z': '7z', '.cb7': '7z', '.rar': 'rar', '.cbr': 'rar'}
UNSUPPORTED = '压缩包加密、损坏或版本不支持，请先在本机解压后导入图片目录'


def checked_name(name):
    parts = name.replace('\\', '/').split('/')
    if not name or '\0' in name or ':' in name or '..' in parts or not parts[0] or len(name) > 2048:
        raise ValueError('压缩包包含不安全的路径')
    return PurePosixPath(*parts)


@lru_cache(maxsize=1)
def _lib():
    # 使用系统路径加载 Windows 随附的 libarchive，禁止在用户漫画目录搜索 DLL。
    name = 'archiveint.dll' if os.name == 'nt' else ct.util.find_library('archive')
    ptr, integer = ct.c_void_p, ct.c_int
    try:
        if not name:
            raise OSError
        lib = ct.CDLL(name, winmode=0x800 if os.name == 'nt' else None)
        signatures = {
            'archive_read_new': (ptr,), 'archive_read_free': (integer, ptr),
            'archive_read_support_format_rar': (integer, ptr),
            'archive_read_support_format_rar5': (integer, ptr),
            'archive_read_support_format_7zip': (integer, ptr),
            'archive_read_open_filename_w': (integer, ptr, ct.c_wchar_p, ct.c_size_t),
            'archive_read_next_header': (integer, ptr, ct.POINTER(ptr)),
            'archive_entry_pathname_w': (ct.c_wchar_p, ptr),
            'archive_entry_filetype': (ct.c_uint, ptr),
            'archive_entry_size': (ct.c_int64, ptr),
            'archive_entry_is_encrypted': (integer, ptr),
            'archive_entry_hardlink_w': (ct.c_wchar_p, ptr),
            'archive_read_data': (ct.c_ssize_t, ptr, ptr, ct.c_size_t),
        }
        for symbol, (result, *args) in signatures.items():
            func = getattr(lib, symbol)
            func.restype, func.argtypes = result, args
        return lib
    except (AttributeError, OSError) as exc:
        raise ValueError('系统缺少 RAR/7Z 解码支持，请先解压后导入图片目录') from exc


def _read(lib, handle, size):
    data = bytearray()
    buf = ct.create_string_buffer(128 * 1024)
    while True:
        n = lib.archive_read_data(handle, buf, len(buf))
        if n < 0 or len(data) + n > size:
            raise ValueError(UNSUPPORTED)
        if not n:
            break
        data.extend(buf.raw[:n])
    if len(data) != size:
        raise ValueError(UNSUPPORTED)
    return bytes(data)


def _native_entries(path, kind):
    lib = _lib()
    handle = lib.archive_read_new()
    if not handle:
        raise ValueError('无法初始化压缩包读取器')
    try:
        if kind == '7z':
            lib.archive_read_support_format_7zip(handle)
        else:
            lib.archive_read_support_format_rar(handle)
            lib.archive_read_support_format_rar5(handle)
        if lib.archive_read_open_filename_w(handle, str(path), 128 * 1024) < 0:
            raise ValueError(UNSUPPORTED)
        entry = ct.c_void_p()
        while True:
            status = lib.archive_read_next_header(handle, ct.byref(entry))
            if status == 1:
                break
            if status < 0 or not entry or lib.archive_entry_is_encrypted(entry):
                raise ValueError(UNSUPPORTED)
            mode = lib.archive_entry_filetype(entry)
            if stat.S_ISDIR(mode):
                continue
            if not stat.S_ISREG(mode) or lib.archive_entry_hardlink_w(entry):
                raise ValueError('压缩包不支持链接或设备文件')
            name = lib.archive_entry_pathname_w(entry)
            size = lib.archive_entry_size(entry)
            yield name, size, lambda: _read(lib, handle, size)
    finally:
        lib.archive_read_free(handle)


def _zip_entries(path):
    try:
        with ZipFile(path) as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                if info.flag_bits & 1:
                    raise ValueError(UNSUPPORTED)
                if stat.S_ISLNK(info.external_attr >> 16):
                    raise ValueError('压缩包包含链接文件')
                yield info.filename, info.file_size, lambda: archive.read(info)
    except (BadZipFile, NotImplementedError, RuntimeError) as exc:
        raise ValueError(UNSUPPORTED) from exc


def _entries(path, kind):
    total, seen, start = 0, set(), time.monotonic()
    entries = _zip_entries(path) if kind == 'zip' else _native_entries(path, kind)
    try:
        for name, size, read in entries:
            if not name or size < 0 or name in seen:
                raise ValueError('压缩包存在重复或无效条目')
            item = checked_name(name)
            total += size
            seen.add(name)
            if len(seen) > MAX_ENTRIES or total > MAX_UNPACKED or time.monotonic() - start > 180:
                raise ValueError('压缩包过大或解析超时，请拆分为较小的分话文件')
            if '__MACOSX' in item.parts or item.name.startswith('._'):
                continue
            ext = item.suffix.lower()
            if ext in ARCHIVES:
                raise ValueError('首版不支持压缩包内嵌压缩包，请解压外层后重新导入')
            if ext in IMAGES or item.name.lower() == 'comicinfo.xml':
                if size <= 0 or size > (MAX_PAGE if ext in IMAGES else MAX_XML):
                    raise ValueError(f'{item.name} 为空或超过大小限制')
                yield name, item, size, read
    finally:
        entries.close()


def list_archive(path, kind):
    groups, metadata = {}, {}
    for name, item, _, read in _entries(path, kind):
        if item.suffix.lower() in IMAGES:
            groups.setdefault(item.parent, []).append(name)
        else:
            metadata[item.parent] = read()
    if not groups:
        raise ValueError('压缩包中没有可阅读的图片')
    return groups, metadata


# 固实压缩包的后续页面依赖前面的数据，顺序读取时保留小段预读，按文件状态隔离。
_prefetch = {}
_prefetch_lock = threading.Lock()


def archive_page(path, kind, name):
    checked_name(name)
    if kind == 'zip':
        try:
            with ZipFile(path) as archive:
                info = archive.getinfo(name)
                if not 0 < info.file_size <= MAX_PAGE:
                    raise ValueError('漫画页面大小无效')
                return archive.read(info)
        except (KeyError, BadZipFile, NotImplementedError, RuntimeError) as exc:
            raise ValueError(UNSUPPORTED) from exc
    stamp = path.stat()
    key = path, stamp.st_size, stamp.st_mtime_ns
    with _prefetch_lock:
        if (key, name) in _prefetch:
            return _prefetch[key, name]
        _prefetch.clear()
        remaining = 24 * 1024**2
        for member, item, size, read in _entries(path, kind):
            if item.suffix.lower() not in IMAGES or (member != name and not _prefetch):
                continue
            if _prefetch and (size > remaining or len(_prefetch) >= 10):
                break
            _prefetch[key, member] = read()
            remaining -= size
        if (key, name) in _prefetch:
            return _prefetch[key, name]
        raise ValueError('压缩包内容已经变化，请重新扫描')
