"""正式打包只接受本目录完整构建并核对过的程序文件。构建记录不放入分发目录。"""
import argparse
from hashlib import file_digest
import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def identity():
    try:
        def git(*args):
            return subprocess.check_output(['git', '--no-optional-locks', *args], cwd=ROOT,
                                           encoding='utf-8', stderr=subprocess.DEVNULL).strip()
        if Path(git('rev-parse', '--show-toplevel')).resolve() != ROOT:
            return None
        return dict(commit=git('rev-parse', 'HEAD'), clean=not git('status', '--porcelain'))
    except (OSError, subprocess.CalledProcessError):
        return None  # 源码副本可以本地使用，不能声明来自正式提交。


def fingerprints(stage):
    files = {}
    for path in sorted(stage.rglob('*')):
        if path.is_symlink() or path.is_junction() or not path.resolve().is_relative_to(stage):
            raise ValueError('构建目录存在链接，请重新构建')
        if path.is_file():
            with path.open('rb') as source:
                files[path.relative_to(stage).as_posix()] = file_digest(source, 'sha256').hexdigest()
    return files


def registry(stage):
    return stage.with_name(stage.name + '.build.json')


def record(stage, *, begin, skipped=False):
    location = registry(stage)
    if begin:
        data = dict(source=identity(), skipped=skipped)
        mode = 'x'
    else:
        data = json.loads(location.read_bytes())
        if 'files' in data:
            raise ValueError('构建已经结束，请勿复用记录')
        data.update(files=fingerprints(stage), finished=identity())
        mode = 'w'
    with location.open(mode, encoding='utf-8', newline='\n') as output:
        json.dump(data, output, ensure_ascii=False, indent=2)
        output.write('\n')


def verify(stage, commit):
    location = registry(stage)
    if not location.is_file() or location.is_symlink() or not stage.is_dir():
        raise ValueError('缺少可信构建记录，请从目标提交完整重建')
    data = json.loads(location.read_bytes())
    expected = dict(commit=commit, clean=True)
    if (data.get('source') != expected or data.get('finished') != expected
            or data.get('skipped') is not False or data.get('files') != fingerprints(stage)):
        raise ValueError('构建来源、步骤或程序文件与当前提交不一致，请完整重建')
    return expected['commit']


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('stage', type=Path)
    cli.add_argument('phase', choices=('begin', 'finish'))
    cli.add_argument('--skipped', action='store_true')
    args = cli.parse_args()
    record(args.stage.resolve(strict=True), begin=args.phase == 'begin', skipped=args.skipped)
