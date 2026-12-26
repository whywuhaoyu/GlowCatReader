"""以真实书库接口和受控站点验证来源导入。只传入新目录，不连接真实站点或现有书库。"""
import argparse
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
import time
from unittest.mock import patch
from urllib.parse import urlsplit

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))

from inkdesk.app import create_app
from test_online import RULE, PAGE


def fixture(source, url, *args, **kwargs):
    target = urlsplit(url)
    if target.hostname == 'books.example.org' and target.path in PAGE:
        value = PAGE[target.path]
        return value if isinstance(value, bytes) else value.encode()
    if target.hostname == 'catalog.example.org':
        if target.path in ('/one', '/two'):
            name = '小岛' if target.path == '/one' else '松林'
            return json.dumps([dict(RULE, bookSourceName=name, searchUrl=target.path+'?q={{key}}')]).encode()
        if target.path == '/slow':
            time.sleep(.7)
            return b'[]'
    raise ValueError('受控样本没有相应页面')


def check(frontend, run):
    frontend = frontend.resolve(strict=True)
    if not (frontend / 'index.html').is_file() or not (frontend / 'assets').is_dir():
        raise ValueError('请指定 Vite 构建后的前端目录')
    run = run.resolve()
    run.mkdir(parents=True, exist_ok=False)
    tmp = run / 'tmp'
    tmp.mkdir()
    tempfile.tempdir = str(tmp)
    env = {**os.environ, 'TEMP': str(tmp), 'TMP': str(tmp), 'TMPDIR': str(tmp)}
    with patch('inkdesk.comic_net_sources.request', side_effect=fixture):
        service = uvicorn.Server(uvicorn.Config(
            create_app(run / 'library', frontend), host='127.0.0.1', port=0,
            access_log=False, log_level='warning', timeout_graceful_shutdown=10))

        def serve():
            # 只使用本地 TCP。Windows 下以选择器循环处理取消预览时关闭的浏览器连接。
            with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
                runner.run(service.serve())

        thread = Thread(target=serve, name='rule-import')
        thread.start()
        try:
            deadline = time.monotonic()+30
            while not service.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError('隔离服务无法就绪')
                time.sleep(.05)
            port = service.servers[0].sockets[0].getsockname()[1]
            subprocess.run(['node', str(ROOT / 'frontend/tests/rule_import.cjs'),
                            f'http://127.0.0.1:{port}', str(run)], check=True, env=env)
        finally:
            service.should_exit = True
            thread.join()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('frontend', type=Path)
    parser.add_argument('run', type=Path)
    args = parser.parse_args()
    check(args.frontend, args.run)
