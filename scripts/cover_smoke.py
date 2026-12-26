"""用新建的演示库和已构建的前端验证封面工坊，不启动桌面客户端。"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
import time

import uvicorn
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))

from demo import populate
from inkdesk.app import create_app


def check(frontend: Path, data: Path):
    frontend = frontend.resolve(strict=True)
    if not (frontend / 'index.html').is_file() or not (frontend / 'assets').is_dir():
        raise ValueError('需要已完成构建的前端目录')
    data = data.resolve()
    data.mkdir(parents=True, exist_ok=False)
    examples = data / 'examples'
    examples.mkdir()
    scratch = data / 'temp'
    scratch.mkdir()
    tempfile.tempdir = str(scratch)
    env = {**os.environ, 'TEMP': str(scratch), 'TMP': str(scratch), 'TMPDIR': str(scratch)}
    with TestClient(create_app(data)) as client:
        populate(client, examples)
    service = uvicorn.Server(uvicorn.Config(
        create_app(data, frontend), host='127.0.0.1', port=0, access_log=False, log_level='warning'))
    thread = Thread(target=service.run, name='cover-smoke')
    thread.start()
    try:
        deadline = time.monotonic() + 30
        while not service.started:
            if not thread.is_alive() or time.monotonic() >= deadline:
                raise RuntimeError('独立封面测试服务未能启动')
            time.sleep(.05)
        port = service.servers[0].sockets[0].getsockname()[1]
        subprocess.run(['node', str(ROOT / 'frontend/tests/cover_workshop.cjs'),
                        f'http://127.0.0.1:{port}', str(data)], check=True, env=env)
    finally:
        service.should_exit = True
        thread.join()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('frontend', type=Path, help='包含 index.html 和 assets 的前端构建目录')
    parser.add_argument('data', type=Path, help='本轮验收专用的新目录，已存在就拒绝运行')
    args = parser.parse_args()
    check(args.frontend, args.data)
