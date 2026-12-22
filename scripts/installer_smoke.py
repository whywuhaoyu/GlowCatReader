"""在专用新目录检查 NSIS 静默安装、拒绝异常目标、占用失败与中断恢复。"""
import argparse
import ctypes
from ctypes import wintypes as wt
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

from package import APP, ROOT, SERVER, sha

HOST = APP + '.exe'
SERVICE = 'backend/' + SERVER
WORK = '.glowcat-upgrade-v1'


def verify(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def local(path):
    path = path.absolute()
    verify(path == path.resolve() and not any(p.is_symlink() or p.is_junction()
                                              for p in (path, *path.parents)), '测试路径不能经过目录联接或符号链接')
    return path


def run(manifest, work, qa_root=None):
    base = local(qa_root or ROOT / 'build')
    manifest, work = local(manifest), local(work)
    verify(os.name == 'nt' and (base == ROOT / 'build' or any(
        p.lower() in ('.qa', 'qa') for p in base.parts)), '需要 Windows 独立构建或验收目录')
    verify(manifest.is_relative_to(base) and work.is_relative_to(base) and not work.exists()
           and work.parent.is_dir() and len(str(work)) < 190, '需要同一根目录下的清单和新测试目录')
    meta = json.loads(manifest.read_bytes())
    files = meta['files']
    info = meta['installer']
    setup = local(manifest.parent / info['name'])
    verify(meta['product'] == APP and setup.parent == manifest.parent and setup.suffix == '.exe'
           and sha(setup) == info['sha256'], '安装器与清单不一致')
    verify(HOST in files and SERVICE in files and all(not Path(k).anchor and '..' not in Path(k).parts
                                                      for k in files), '受管文件清单不完整')
    work.mkdir()
    tmp = work / 'temp'
    tmp.mkdir()
    target = work / '中文路径 升级'

    def install(directory, *, success):
        verify(local(directory).parent == work, '未授权的安装位置')
        # NSIS 的 /D= 必须放在末尾且不带引号，含空格的路径同样适用。
        result = subprocess.run(f'"{setup}" /S /D={directory}', executable=str(setup), cwd=work,
                                env={**os.environ, 'TEMP': str(tmp), 'TMP': str(tmp)},
                                creationflags=subprocess.CREATE_NO_WINDOW, timeout=150)
        verify((result.returncode == 0) == success, '安装器退出状态不符合预期')

    def snapshot():
        return {p.relative_to(target).as_posix(): sha(local(p)) for p in target.rglob('*') if p.is_file()}

    expected = {name: entry['sha256'] for name, entry in files.items()}
    install(target, success=True)
    verify(snapshot() == expected and not (target / WORK).exists(), '新装与清单不一致')
    extras = ('inkdesk.env', '独立图书.txt', 'backend/自留资料.dat')
    for name in extras:
        with (target / name).open('xb') as handle:
            handle.write(b'local test fixture')
        expected[name] = sha(target / name)

    for name in (HOST, SERVICE):
        (target / name).write_bytes(b'previous version')
    before = snapshot()
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID, wt.DWORD, wt.DWORD, wt.HANDLE]
    kernel.CreateFileW.restype = wt.HANDLE
    kernel.CloseHandle.argtypes = [wt.HANDLE]
    lock = kernel.CreateFileW(str(target / SERVICE), 0x80000000, 1, None, 3, 0, None)
    verify(lock and lock != ctypes.c_void_p(-1).value, '未能构造占用场景')
    try:
        install(target, success=False)
    finally:
        kernel.CloseHandle(lock)
    verify(snapshot() == before, '预检失败后旧版已改变')
    install(target, success=True)
    verify(snapshot() == expected, '升级后程序或自留文件不一致')

    # 模拟已移走旧入口、替换第一个依赖后断电。只构造样本，不强退进程。
    tx = target / WORK
    tx.mkdir()
    names = [HOST, *sorted(set(files) - {HOST})]
    digest = sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    (tx / 'owner').write_bytes(('\n'.join([digest, *names]) + '\n').encode())
    (tx / 'switching').touch()
    for i, name in enumerate(names):
        if i != 1:
            (tx / f'{i}.new').write_bytes((target / name).read_bytes())
        if i <= 1:
            (tx / f'{i}.old').write_bytes(b'previous version')
    # 安装目标的旧入口暂缺，原文件仍在本次测试目录内。
    (target / HOST).rename(work / 'original-entry.bin')
    install(target, success=True)
    verify(snapshot() == expected and not tx.exists(), '中断后重新安装未完整恢复')

    invalid = work / '不完整旧目录'
    invalid.mkdir()
    (invalid / HOST).write_bytes(b'unknown')
    install(invalid, success=False)
    verify(list(invalid.iterdir()) == [invalid / HOST] and (invalid / HOST).read_bytes() == b'unknown',
           '异常目录被改写')
    print('静默新装、中文路径、占用拒绝、原位升级、断点恢复及异常目录检查通过',
          len(files), meta['commit'], info['sha256'])
    print('未验证交互安装及真实开始菜单，须另在一次性 Windows 用户下核对。')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('manifest', type=Path)
    cli.add_argument('work', type=Path)
    cli.add_argument('--qa-root', type=Path)
    run(**vars(cli.parse_args()))
