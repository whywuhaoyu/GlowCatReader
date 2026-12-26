"""在全新的演示目录检查发行包内的本机服务和前端。"""
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener
from io import BytesIO
from zipfile import ZipFile
import argparse
import json
import os
import socket
import subprocess
import sys
import time

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'backend'), str(ROOT / 'scripts')]

from demo import populate

APP = 'GlowCatReader'
HTTP = build_opener(ProxyHandler({}))


def epub_sample(folder: Path):
    """同一个资源在首章出现十二次。坏章后放置可检索的 UTF-16 末章。"""
    from PIL import Image
    image = BytesIO()
    Image.new('RGB', (800, 960), '#ddeeff').save(image, 'PNG')
    with ZipFile(folder / '图册.epub', 'x') as archive:
        archive.writestr('mimetype', 'application/epub+zip')
        archive.writestr('META-INF/container.xml', '<container><rootfile full-path="book.opf"/></container>')
        manifest = ''.join(f'<item id="c{i}" href="{i}.xhtml" media-type="application/xhtml+xml"/>' for i in range(3))
        spine = ''.join(f'<itemref idref="c{i}"/>' for i in range(3))
        archive.writestr('book.opf', f'<package><manifest>{manifest}</manifest><spine>{spine}</spine></package>')
        archive.writestr('0.xhtml', '<p><img src="image.png"/></p>\n' * 12)
        archive.writestr('image.png', image.getvalue())
        archive.writestr('1.xhtml', b'<p>\xff</p>')
        archive.writestr('2.xhtml', '<h1>最后一篇</h1><p>夏日长风</p>'.encode('utf-16'))


def reader_sample(folder: Path):
    body = '猫' * 199_998 + '春夏秋冬'
    (folder / '长行.txt').write_bytes(body.encode())
    with ZipFile(folder / '分节.epub', 'x') as archive:
        archive.writestr('mimetype', 'application/epub+zip')
        archive.writestr('META-INF/container.xml', '<container><rootfile full-path="book.opf"/></container>')
        archive.writestr('book.opf', '<package><manifest>'
                         '<item id="n" href="toc.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
                         '<item id="c" href="0.xhtml" media-type="application/xhtml+xml"/>'
                         '</manifest><spine><itemref idref="c"/></spine></package>')
        archive.writestr('toc.xhtml', '<html xmlns:epub="http://www.idpf.org/2007/ops"><nav epub:type="toc">'
                         '<ol><li><a href="0.xhtml">春雨</a><ol><li><a href="0.xhtml#雪">冬雪</a></li></ol></li></ol>'
                         '</nav></html>')
        archive.writestr('0.xhtml', '<h1>第一节</h1><p><a href="#雪">去冬雪</a></p>' + '<p>一行😺</p>\r\n' * 45 +
                         '<aside id="雪"><p>目标</p><table><tr><th colspan="2">日程</th></tr>'
                         '<tr><td>上</td><td>下</td></tr></table></aside>' + '<p>轮廓</p>' * 50)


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

    def launch(folder, demo=False, recovery=False, continuity=False, comic=False, reader=False):
        if demo:
            folder.mkdir(exist_ok=False)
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
            info = query('/api/bootstrap')
            if not info.get('generation') or Path(info['data_root']).resolve() != folder.resolve():
                raise RuntimeError('启动书库与本次独立测试目录不一致')
            assets = stage / 'backend' / '_internal' / 'inkdesk' / 'web' / 'assets'
            workers = list(assets.glob('pdf.worker*.mjs'))
            if len(workers) != 1:
                raise RuntimeError('发行包必须包含一个 PDF.js 阅读模块')
            with HTTP.open(origin + '/assets/' + workers[0].name, timeout=8) as module:
                if module.headers.get_content_type() != 'text/javascript' or module.read() != workers[0].read_bytes():
                    raise RuntimeError('阅读模块响应类型或文件内容不正确')
            if demo:
                # 示例书库必须由当前发行包创建，避免源码中的新内置来源混入旧包。
                examples = folder / 'examples'
                examples.mkdir()
                with httpx.Client(base_url=origin, headers={'Origin': origin}, trust_env=False, timeout=30) as client:
                    populate(client, examples)
            if continuity:
                epub_sample(folder)
            if reader:
                reader_sample(folder)
            if recovery or continuity or comic or reader:
                check_script = ('reader_reliability.cjs' if reader else 'comic_continuity.cjs' if comic else
                                'reading_continuity.cjs' if continuity else 'recovery.cjs')
                subprocess.run(['node', str(ROOT / 'frontend/tests' / check_script), origin, str(folder)],
                               timeout=120, check=True)
            elif demo:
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
    launch(data / 'comic', comic=True)
    launch(data / 'reader', reader=True)
    launch(data / 'demo', True)
    launch(data / 'recovery', demo=True, recovery=True)
    launch(data / 'continuity', demo=True, continuity=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', type=Path)
    parser.add_argument('data', type=Path, help='尚不存在的测试目录')
    options = parser.parse_args()
    check(options.stage, options.data)
