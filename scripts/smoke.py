"""在全新的演示目录检查发行包内的本机服务和前端。"""
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener
import argparse
import json
import os
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
APP = 'GlowCatReader'
HTTP = build_opener(ProxyHandler({}))


def check(stage: Path, data: Path):
    stage = stage.resolve(strict=True)
    service = stage / 'backend' / (APP.lower() + '-server.exe')
    version = json.loads((ROOT / 'desktop/tauri.conf.json').read_text(encoding='utf-8'))['version']
    if not (stage / (APP + '.exe')).is_file() or not service.is_file():
        raise ValueError('请指定包含桌面程序和 backend 的完整目录')
    with socket.socket() as reservation:
        reservation.bind(('127.0.0.1', 0))
        port = str(reservation.getsockname()[1])
    origin = 'http://127.0.0.1:' + port

    def query(route, value=None):
        request = Request(origin + route, data=json.dumps(value).encode() if value is not None else None,
                          headers={'Content-Type': 'application/json', 'Origin': origin})
        with HTTP.open(request, timeout=8) as resp:
            return json.load(resp)

    def launch(folder, demo=False):
        if demo:
            subprocess.run([sys.executable, str(ROOT / 'scripts/demo.py'), str(folder)], check=True,
                           env={**os.environ, 'PYTHONPATH': str(ROOT / 'backend')})
        cmd = [str(service), '--data', str(folder), '--port', port, '--parent', str(os.getpid())]
        process = subprocess.Popen(cmd, cwd=stage, creationflags=subprocess.CREATE_NO_WINDOW)
        connected = False
        try:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline and process.poll() is None:
                try:
                    health = query('/api/health')
                except OSError:
                    time.sleep(.25)
                    continue
                if health != {'app': 'InkDesk', 'version': version, 'pid': process.pid}:
                    raise RuntimeError('端口响应与测试进程不匹配')
                connected = True
                break
            if not connected:
                raise RuntimeError('本机服务启动超时或已退出')
            assert query('/api/bootstrap')['generation']
            assets = stage / 'backend' / '_internal' / 'inkdesk' / 'web' / 'assets'
            workers = list(assets.glob('pdf.worker*.mjs'))
            if len(workers) != 1:
                raise RuntimeError('发行包必须包含一个 PDF.js 阅读模块')
            with HTTP.open(origin + '/assets/' + workers[0].name, timeout=8) as module:
                if module.headers.get_content_type() != 'text/javascript' or module.read() != workers[0].read_bytes():
                    raise RuntimeError('阅读模块响应类型或文件内容不正确')
            if demo:
                samples = []
                for number in range(1, 9):
                    source = data / f'短篇 {number}.txt'
                    source.write_text(f'沿着河岸散步。第 {number % 7} 天。', encoding='utf-8')
                    samples.append(str(source))
                subprocess.run(['node', str(ROOT / 'frontend/tests/desktop.cjs'), origin, *samples],
                               timeout=180, check=True)
            else:
                assert not query('/api/books')['items']
            print(APP, '示例场景通过' if demo else '空库启动通过')
        finally:
            if connected and process.poll() is None:
                query('/api/shutdown', {})
                if process.wait(30):
                    raise RuntimeError('本机服务退出异常')

    data = data.resolve()
    data.mkdir(parents=True, exist_ok=False)
    launch(data / 'empty')
    launch(data / 'demo', True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', type=Path)
    parser.add_argument('data', type=Path, help='尚不存在的测试目录')
    options = parser.parse_args()
    check(options.stage, options.data)
