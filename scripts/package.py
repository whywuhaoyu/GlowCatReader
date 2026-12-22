"""从已验收的 Windows 目录创建便携包、文件清单和校验值。"""
from hashlib import file_digest, sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
import argparse
import json
import os
import re
import subprocess
import tomllib

if __package__:
    from .build_record import verify
else:
    from build_record import verify

ROOT = Path(__file__).resolve().parents[1]
APP = 'GlowCatReader'
SERVER = APP.lower() + '-server.exe'
# 只允许发行程序的固定入口。禁止把安装后的数据目录重新压成发行包。
ENTRIES = {f'{APP}.exe', f'backend/{SERVER}', 'LICENSE', 'third-party/README.md',
           'third-party/Rust.txt', 'third-party/Frontend.txt', 'third-party/Python.txt'}
NESTED = {'base_library.zip', 'certifi/cacert.pem'}
REJECT = re.compile(r'(?i)\.(env|log|pem|key|token|pdb|sqlite\d*|db|zip|bak|deskpack|learncourse|docx|epub|cbz|cbr|pdf|mp4|webm|cmd|bat|ps1|exe)$')
PRIVATE = re.compile(rb'(?i)github_pat_[a-z0-9_]{35}|gh[pousr]_[a-z0-9]{32}|-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----')


# 锁定的 Windows CPython 3.12 官方 wheel 包含上游构建机的 Cargo 源码路径。
# 仅当文件名和原始二进制摘要完全匹配时，允许上游路径与 CI 账号的目录重合。
CORE = 'backend/_internal/pydantic_core/_pydantic_core.cp312-win_amd64.pyd'
CORE_SHA256 = '28fd1266fb9946fe61775505a13c0bf803f6932b51b306a0032687393d9a558b'


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, encoding='utf-8').strip()


def sha(path):
    with path.open('rb') as f:
        return file_digest(f, 'sha256').hexdigest()


def files_for_release(stage):
    if (stage / APP).is_dir() or not (stage / 'backend' / '_internal').is_dir():
        raise ValueError('指定的目录必须是 scripts/build.ps1 输出的程序目录')
    for name in ENTRIES:
        if not (stage / name).is_file():
            raise ValueError(f'缺少必要文件 {name}')
        if not name.endswith('.exe'):
            source = ROOT / ('docs' if name.startswith('third-party/') else '') / name
            if sha(source) != sha(stage / name):
                raise ValueError('声明文件已更新，需要重新打包')
    runtime = stage / 'backend' / '_internal'
    prefixes = [os.getenv('USERPROFILE'), str(ROOT), os.getenv('CARGO_HOME')]
    private = [s.lower().encode(charset) for s in prefixes if s and len(s) > 6 for charset in ('utf-8', 'utf-16le')]
    result = {}
    for file in sorted(stage.rglob('*')):
        name = file.relative_to(stage).as_posix()
        if file.is_symlink() or file.is_junction() or not file.resolve().is_relative_to(stage):
            raise ValueError('目录中出现了外部链接')
        if file.is_dir():
            continue
        if name not in ENTRIES:
            if not file.is_relative_to(runtime):
                raise ValueError('程序目录包含额外文件 ' + name)
            rel = file.relative_to(runtime).as_posix()
            if REJECT.search(rel) and rel not in NESTED:
                raise ValueError('发现不在发行范围内的文件 ' + name)
            if file.suffix in ('.lib', '.dylib', '.h', '.pxd', '.pxi', '.pyx'):
                continue
        if '__pycache__' in file.parts or any(part.startswith('.') for part in file.relative_to(stage).parts):
            raise ValueError('存在隐藏文件或运行缓存 ' + name)
        original = file.read_bytes()
        digest = sha256(original).hexdigest()
        content = original.lower()
        upstream_core = name == CORE and digest == CORE_SHA256
        if PRIVATE.search(content) or (not upstream_core and any(p in content for p in private)):
            raise ValueError('需要复核本机路径或凭据 ' + name)
        result[name] = {'bytes': len(original), 'sha256': digest}
    return result


def build_install_helper(directory, files):
    """安装事务只使用由已复读的 ZIP 生成的固定清单，不在客户机解析外部脚本。"""
    host = f'{APP}.exe'
    if host not in files or f'backend/{SERVER}' not in files:
        raise ValueError('安装目录缺少程序入口')
    digest = sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    names = [host, *sorted(set(files) - {host})]
    if any('\n' in name or '\r' in name for name in names):
        raise ValueError('安装程序不接受换行文件名')
    listing = directory / 'program-files.txt'
    with listing.open('x', encoding='utf-8', newline='\n') as handle:
        handle.write('\n'.join([digest, *names]) + '\n')
    helper = directory / 'install-files.exe'
    subprocess.run(['rustc', '--edition=2021', '-C', 'opt-level=s', '-C', 'strip=symbols',
                    '--remap-path-prefix', f'{ROOT}=PROJECT', str(ROOT / 'scripts/install_files.rs'),
                    '-o', str(helper)], check=True, env={**os.environ, 'GLOWCAT_INSTALL_LIST': str(listing)})
    return helper


def package(stage, output, makensis=None):
    if git('status', '--porcelain'):
        raise ValueError('请从干净检出目录构建')
    desktop = json.loads((ROOT / 'desktop/tauri.conf.json').read_text(encoding='utf-8'))
    version = desktop['version']
    rust = tomllib.loads((ROOT / 'desktop/Cargo.toml').read_text(encoding='utf-8'))
    frontend = json.loads((ROOT / 'frontend/package.json').read_text(encoding='utf-8'))
    if (desktop['productName'] != rust['package']['description'] or
            desktop['identifier'] != 'io.github.whywuhaoyu.inkdesk' or
            not version == rust['package']['version'] == frontend['version']):
        raise ValueError('产品名称或版本不一致')
    tag = 'v' + version
    template = f'{APP}-{tag}'
    stage = stage.resolve(strict=True)
    commit = verify(stage, git('rev-parse', 'HEAD'))
    files = files_for_release(stage)
    output = output.resolve()
    if output.is_relative_to(stage):
        raise ValueError('输出目录不能位于待打包目录中')
    output.mkdir(parents=True, exist_ok=False)
    bundle = output / f'{template}-windows-x64.zip'
    manifest = output / f'{template}-manifest.json'
    with ZipFile(bundle, 'x', compression=ZIP_DEFLATED, compresslevel=7) as z:
        for name in files:
            z.write(stage / name, f'{APP}/{name}')
    with ZipFile(bundle) as z:
        for name, expected in files.items():
            with z.open(f'{APP}/{name}') as handle:
                if file_digest(handle, 'sha256').hexdigest() != expected['sha256']:
                    raise ValueError('压缩后文件校验不一致 ' + name)
    meta = dict(product=APP, version=version, tag=tag, platform='windows-x64',
                commit=commit, archive=bundle.name,
                bytes=bundle.stat().st_size, sha256=sha(bundle), files=files)
    artifacts = [bundle]
    if makensis:
        # 直接使用已校验的 ZIP 内容，排除开发目录、编译缓存和未分发的依赖文件。
        payload = stage.parent / (template + '-setup-input')
        payload.mkdir()
        with ZipFile(bundle) as z:
            z.extractall(payload)
        if files_for_release(payload / APP) != files:
            raise ValueError('安装器输入与已验收清单不一致')
        helper = build_install_helper(payload, files)
        setup = output / f'{template}-windows-x64-setup.exe'
        subprocess.run([str(makensis.resolve(strict=True)), '/V2', '/INPUTCHARSET', 'UTF8',
                        f'/DVERSION={version}', f'/DPAYLOAD={payload / APP}', f'/DINSTALL_HELPER={helper}', f'/DOUTPUT={setup}',
                        str(ROOT / 'scripts' / 'installer.nsi')], check=True)
        meta['installer'] = {'name': setup.name, 'bytes': setup.stat().st_size, 'sha256': sha(setup)}
        artifacts.append(setup)
    manifest.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    sums = output / f'{template}-SHA256SUMS.txt'
    sums.write_text(''.join(f'{sha(f)}  {f.name}\n' for f in [*artifacts, manifest]), encoding='utf-8', newline='\n')
    print(template, len(files), '个文件', bundle.stat().st_size, '字节', meta['sha256'])


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('stage', type=Path, help='编译生成的完整程序目录')
    cli.add_argument('output', type=Path, help='尚不存在的输出目录')
    cli.add_argument('--makensis', type=Path, help='NSIS 3 的 makensis.exe 路径，指定后同时生成 Windows 安装程序')
    args = cli.parse_args()
    package(args.stage, args.output, args.makensis)
