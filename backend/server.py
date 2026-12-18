"""打包程序入口：绑定成功后才初始化数据库。"""
import argparse
import ctypes
import logging
import os
from pathlib import Path
import socket
import threading
import time
import tempfile
import uvicorn
from inkdesk.app import create_app
from inkdesk.paths import default_data_dir


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', default=str(default_data_dir()))
    parser.add_argument('--port', type=int, default=int(os.environ.get('INKDESK_PORT', '18772')))
    parser.add_argument('--parent', type=int, default=0)
    parser.add_argument('--frontend')
    args = parser.parse_args()
    data_root = Path(args.data).expanduser().resolve()
    temporary = data_root / 'runtime' / 'temp'
    temporary.mkdir(parents=True, exist_ok=True)
    os.environ.update(TEMP=str(temporary), TMP=str(temporary), TMPDIR=str(temporary))
    tempfile.tempdir = str(temporary)
    args.data = str(data_root)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        sock.bind(('127.0.0.1', args.port))
    except OSError:
        raise SystemExit(f'本机端口 {args.port} 已占用，未操作其他程序')
    actual_port = sock.getsockname()[1]
    app = create_app(args.data, args.frontend)
    logging.basicConfig(filename=str(Path(args.data) / 'logs' / 'application.log'), encoding='utf-8', level=logging.INFO,
                        format='%(asctime)s %(levelname)s %(message)s')
    # HTTP 客户端的 INFO 日志会包含搜索词、作品地址或个人服务器参数。
    logging.getLogger('httpx').setLevel(logging.WARNING)
    logging.getLogger('httpcore').setLevel(logging.WARNING)
    # Windows 选择 Selector 循环，避免视频连接取消后 Proactor 清理异常阻塞正常退出。
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=actual_port, log_config=None, access_log=False,
                                         loop='asyncio:SelectorEventLoop' if os.name == 'nt' else 'auto'))
    parent_handle = None
    if args.parent:
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        parent_handle = kernel.OpenProcess(0x00100000, False, args.parent)
        if not parent_handle:
            raise SystemExit('无法关联桌面主进程，未启动后台服务')
    def watch():
        while not app.state.shutdown.wait(.4):
            if parent_handle and kernel.WaitForSingleObject(parent_handle, 0) == 0:
                break
        server.should_exit = True
    threading.Thread(target=watch, daemon=True).start()
    server.run(sockets=[sock])


if __name__ == '__main__':
    main()
