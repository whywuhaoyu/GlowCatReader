"""在隔离 Windows 桌面上核对候选包的书页、整窗官网标签、点击归属及正常退出。"""
import argparse
import ctypes as c
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
HTTP = build_opener(ProxyHandler({}))


def require(value, reason):
    if not value:
        raise RuntimeError(reason)


def safe_path(path, exists=True):
    raw = Path(path).absolute()
    resolved = raw.resolve(strict=exists)
    require(raw == resolved and not any(p.is_symlink() or (hasattr(p, 'is_junction') and p.is_junction())
                                        for p in (raw, *raw.parents)),
            '路径包含联接或符号链接，无法核实验收范围')
    return resolved


def check_paths(stage, work, qa_root=None):
    base = safe_path(qa_root or ROOT / 'build')
    require(base == ROOT / 'build' or any(p.lower() in ('qa', '.qa') for p in base.parts),
            '仅接受构建目录或明确指定的隔离验收根目录')
    stage, work = safe_path(stage), safe_path(work, False)
    require(stage != base and stage.is_relative_to(base) and work.is_relative_to(base)
            and not work.is_relative_to(stage) and not work.exists() and work.parent.is_dir(),
            '必须指定同一验收根目录下的候选包和全新独立工作目录')
    require(not (stage / 'inkdesk.env').exists(), '验收副本中不应包含本机运行配置')
    for path in (stage / 'GlowCatReader.exe', stage / 'backend' / 'glowcatreader-server.exe'):
        require(safe_path(path).is_file(), '候选包缺少桌面程序或后台服务')
    return stage, work


class ProcessEntry(c.Structure):
    _fields_ = [('size', w.DWORD), ('usage', w.DWORD), ('pid', w.DWORD), ('heap', c.c_size_t),
                ('module', w.DWORD), ('threads', w.DWORD), ('parent', w.DWORD), ('priority', w.LONG),
                ('flags', w.DWORD), ('name', w.WCHAR * 260)]


def reader_processes():
    # 使用 Windows 的进程快照，只保留验收需要的映像名称及父子关系，不读取命令行。
    kernel = c.WinDLL('kernel32', use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = w.HANDLE
    handle = kernel.CreateToolhelp32Snapshot(2, 0)
    require(handle not in (None, w.HANDLE(-1).value), '无法确认客户端进程')
    result = {}
    try:
        entry = ProcessEntry()
        entry.size = c.sizeof(entry)
        ok = kernel.Process32FirstW(w.HANDLE(handle), c.byref(entry))
        require(ok, '无法读取进程快照')
        while ok:
            name = entry.name.lower()
            if name in ('inkdesk.exe', 'glowcatreader.exe', 'glowcatreader-server.exe', 'msedgewebview2.exe'):
                result[entry.pid] = (entry.parent, name)
            ok = kernel.Process32NextW(w.HANDLE(handle), c.byref(entry))
        require(c.get_last_error() == 18, '未能读完进程快照')
        return result
    finally:
        kernel.CloseHandle(w.HANDLE(handle))


def check_idle():
    require(not any(name != 'msedgewebview2.exe' for _, name in reader_processes().values()),
            '检测到已有阅读客户端或服务，已拒绝启动以免触发单实例唤醒')


def listener(pid, expected_port):
    # TCP_TABLE_OWNER_PID_LISTENER。只匹配指定候选进程的 IPv4 回环监听端口。
    table = c.WinDLL('iphlpapi').GetExtendedTcpTable
    size = w.DWORD()
    data = None
    for _ in range(4):
        status = table(data, c.byref(size), False, socket.AF_INET, 3, 0)
        if status != 122:  # ERROR_INSUFFICIENT_BUFFER
            break
        data = c.create_string_buffer(size.value)
    require(status == 0 and data is not None, '无法核对候选监听端口')
    rows = struct.unpack_from('<I', data)[0]
    ports = []
    for i in range(rows):
        _, addr, port, _, _, owner = struct.unpack_from('<I4sIIII', data, 4 + 24*i)
        if owner == pid and addr == socket.inet_aton('127.0.0.1'):
            port = socket.ntohs(port & 0xffff)
            if expected_port == port:
                ports.append(port)
    require(len(ports) <= 1, '不能确认唯一的候选监听端口')
    return ports[0] if ports else None


def available_port():
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


def child_info(parent, expected_port):
    children = [pid for pid, pair in reader_processes().items() if pair == (parent, 'glowcatreader-server.exe')]
    require(len(children) <= 1, '候选服务不唯一')
    if children:
        # 仅查询给本次实例预选的服务端口，排除 asyncio 初始化期间的临时监听。
        port = listener(children[0], expected_port)
        if port:
            return children[0], port
    return None


def endpoint(data, pid):
    root = safe_path(data / 'runtime/webview')
    ports = list(root.rglob('DevToolsActivePort'))
    require(len(ports) == 1 and safe_path(ports[0]).is_relative_to(root), '无法确认独立的 WebView2 会话')
    port, key = ports[0].read_text(encoding='utf8').splitlines()[:2]
    require(port.isdecimal() and 0 < int(port) < 65536 and re.fullmatch('/devtools/browser/[0-9a-f-]+', key),
            '会话入口异常')
    require(any(pair == (pid, 'msedgewebview2.exe') and listener(child, int(port))
                for child, pair in reader_processes().items()), '调试端口不属于当前候选窗口')
    return 'ws://127.0.0.1:' + port + key


def check_hosted_desktop(stage):
    require(os.getenv('GITHUB_ACTIONS') == 'true' and os.getenv('RUNNER_ENVIRONMENT') == 'github-hosted'
            and Path(os.getenv('GITHUB_WORKSPACE', '')).is_absolute()
            and Path(os.environ['GITHUB_WORKSPACE']).resolve() == ROOT and stage.is_relative_to(ROOT / 'build'),
            '只有 GitHub 托管的独占虚拟机可使用其默认桌面')


# 本机始终新建独立桌面。托管虚拟机复用该作业的桌面，仍只对本次进程的窗口操作。
H, D, B, S, I = w.HANDLE, w.DWORD, w.BOOL, w.LPWSTR, c.c_int


class Startup(c.Structure):
    _fields_ = [('cb', D), ('reserved', S), ('desktop', S), ('title', S),
                ('layout', D * 8), ('show', w.WORD), ('reserved2', w.WORD),
                ('extra', H), ('stdin', H), ('stdout', H), ('stderr', H)]


class Process(c.Structure):
    _fields_ = [('handle', H), ('thread', H), ('pid', D), ('tid', D)]


class NativeWindow:
    def __init__(self, hosted=False):
        self.user, self.kernel, self.gdi = (c.WinDLL(name, use_last_error=True)
                                            for name in ('user32', 'kernel32', 'gdi32'))
        self.cb = c.WINFUNCTYPE(B, H, w.LPARAM)
        self.name = 'GlowCatNative_' + uuid4().hex
        self.proc = Process()
        self.hwnd = self.child = None
        self.fn('SetThreadDpiAwarenessContext', H, H)(-4)
        self.hosted = hosted
        self.runner = None
        if hosted:
            tid = self.fn('GetCurrentThreadId', D)()
            self.desktop = self.fn('GetThreadDesktop', H, D)(tid)
        else:
            self.desktop = self.fn('CreateDesktopW', H, S, S, H, D, D, H)(self.name, None, None, 0, 0xc7, None)
        require(self.desktop, '无法建立隔离桌面，原生验收未执行')

    def fn(self, name, result, *args):
        call = getattr(self.user, name, None) or getattr(self.kernel, name, None) or getattr(self.gdi, name)
        call.argtypes, call.restype = args, result
        return call

    def launch(self, exe, env):
        if self.hosted:
            self.runner = subprocess.Popen([str(exe)], cwd=exe.parent, env=env, stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            self.proc.pid = self.runner.pid
            self.proc.handle = self.fn('OpenProcess', H, D, B, D)(0x101000, False, self.proc.pid)
            require(self.proc.handle, '无法绑定托管桌面的候选进程')
            self.check_image(self.proc.handle, exe)
            return
        info = Startup()
        info.cb, info.desktop = c.sizeof(info), self.name
        block = c.create_unicode_buffer('\0'.join(f'{k}={v}' for k, v in sorted(env.items(), key=lambda kv:kv[0].upper()))+'\0\0')
        create = self.fn('CreateProcessW', B, S, S, H, H, B, D, H, S, c.POINTER(Startup), c.POINTER(Process))
        command = c.create_unicode_buffer('"'+str(exe)+'"')
        require(create(str(exe), command, None, None, False, 0x08000400, block, str(exe.parent),
                       c.byref(info), c.byref(self.proc)), '候选程序启动失败')
        self.fn('CloseHandle', B, H)(self.proc.thread)
        self.check_image(self.proc.handle, exe)

    def check_image(self, handle, expected):
        path = c.create_unicode_buffer(32768)
        size = D(len(path))
        query = self.fn('QueryFullProcessImageNameW', B, H, D, S, c.POINTER(D))
        require(query(handle, 0, path, c.byref(size)) and Path(path.value) == expected, '进程映像与候选包不符')

    def pid(self, hwnd):
        pid = D()
        self.fn('GetWindowThreadProcessId', D, H, c.POINTER(D))(hwnd, c.byref(pid))
        return pid.value

    def name_of(self, hwnd):
        name = c.create_unicode_buffer(128)
        self.fn('GetClassNameW', I, H, S, I)(hwnd, name, len(name))
        return name.value

    def window(self):
        handles = []
        @self.cb
        def collect(hwnd, _):
            if self.pid(hwnd) == self.proc.pid and self.fn('IsWindowVisible', B, H)(hwnd) and self.name_of(hwnd)=='Tauri Window':
                title = c.create_unicode_buffer(64)
                self.fn('GetWindowTextW', I, H, S, I)(hwnd, title, len(title))
                if title.value == '光猫阅读':
                    handles.append(hwnd)
            return True
        self.fn('EnumDesktopWindows', B, H, self.cb, w.LPARAM)(self.desktop, collect, 0)
        require(len(handles) <= 1, '候选主窗口不唯一')
        return handles[0] if handles else None

    def verify(self):
        require(self.hwnd and self.hwnd == self.window() and self.wait(self.proc.handle, 0) == 258
                and self.child and self.wait(self.child, 0) == 258, '隔离窗口或候选服务已失效')

    def wait(self, handle, timeout):
        return self.fn('WaitForSingleObject', D, H, D)(handle, timeout)

    def close(self):
        try:
            if self.proc.handle:
                if self.wait(self.proc.handle, 0) == 258:
                    target = self.window()
                    if target and self.pid(target) == self.proc.pid:
                        self.fn('PostMessageW', B, H, I, w.WPARAM, w.LPARAM)(target, 0x0010, 0, 0)
                rc = D()
                require(self.wait(self.proc.handle, 25000) == 0, '候选主窗口未在 25 秒内退出，请保留该轮专用目录')
                require(self.fn('GetExitCodeProcess', B, H, c.POINTER(D))(self.proc.handle, c.byref(rc)),
                        '无法读取候选主进程退出码')
                require(not rc.value, f'候选主进程异常退出，退出码 0x{rc.value:08X}，请保留该轮专用目录')
                if self.child:
                    require(self.wait(self.child, 10000) == 0, '候选子服务仍在运行，请保留该轮专用目录')
                print('已核对本次主进程及已绑定子服务的退出状态。')
        finally:
            for handle in (self.child, self.proc.handle):
                if handle:
                    self.fn('CloseHandle', B, H)(handle)
            if not self.hosted:
                self.fn('CloseDesktop', B, H)(self.desktop)
            elif self.runner:
                if self.runner.poll():
                    # 不公开原始 stderr、路径、调试地址或进程参数。
                    try:
                        _, raw = self.runner.communicate(timeout=2)
                        report_panic(raw)
                    except subprocess.TimeoutExpired:
                        pass
                self.runner.stderr.close()

    def point(self, node, x, y):
        point = w.POINT(x, y)
        self.fn('MapWindowPoints', I, H, H, c.POINTER(w.POINT), I)(self.hwnd, node, c.byref(point), 1)
        return point

    def hit(self, x, y):
        node, chain = self.hwnd, []
        for _ in range(12):
            child = self.fn('ChildWindowFromPointEx', H, H, w.POINT, w.UINT)(node, self.point(node,x,y), 7)
            if not child or child == node:
                break
            chain.append(child)
            node = child
        return chain

    def capture(self, width, height, points):
        dc = self.fn('GetDC', H, H)(self.hwnd)
        mem = self.fn('CreateCompatibleDC', H, H)(dc)
        bitmap = self.fn('CreateCompatibleBitmap', H, H, I, I)(dc, width, height)
        try:
            require(dc and mem and bitmap, '无法分配隔离窗口截图')
            select = self.fn('SelectObject', H, H, H)
            old = select(mem, bitmap)
            ok = self.fn('PrintWindow', B, H, H, w.UINT)(self.hwnd, mem, 3)
            select(mem, old)
            require(ok, '隔离窗口无法整窗捕获')
            size = width * height * 4
            pixels = c.create_string_buffer(size)
            header = (D*10)(40, width, -height, 0x00200001, 0, size, 0, 0, 0, 0)
            read = self.fn('GetDIBits', I, H, H, w.UINT, w.UINT, H, H, w.UINT)
            require(read(mem, bitmap, 0, height, pixels, header, 0) == height, '整窗图像不完整')
            return [list(pixels[4*(y*width+x):4*(y*width+x)+3][::-1]) for x,y in points]
        finally:
            self.fn('DeleteObject', B, H)(bitmap)
            self.fn('DeleteDC', B, H)(mem)
            self.fn('ReleaseDC', I, H, H)(self.hwnd, dc)

    def probe(self, command):
        self.verify()
        action = command['action']
        rc = w.RECT()
        require(self.fn('GetClientRect', B, H, c.POINTER(w.RECT))(self.hwnd, c.byref(rc)), '无法读取窗口大小')
        width, height = rc.right, rc.bottom
        if action == 'resize':
            require(self.fn('GetWindowRect', B, H, c.POINTER(w.RECT))(self.hwnd, c.byref(rc)), '窗口尺寸不可用')
            new_width, new_height = rc.right-rc.left-136, rc.bottom-rc.top-84
            if 'clientWidth' in command:
                requested = command['clientWidth']
                require(type(requested) is int and 830 <= requested <= 8192, '隔离窗口宽度无效')
                new_width, new_height = rc.right-rc.left+requested-width, rc.bottom-rc.top
            require(self.fn('SetWindowPos', B, H, H, I, I, I, I, D)(self.hwnd, None, 0, 0, new_width,
                    new_height, 0x16), '隔离窗口缩放失败')
            return True
        if action == 'shelf':
            require(all(self.name_of(h).lower() != 'static' for h in self.hit(width//2, height//2)),
                    '官网宿主仍遮挡书架')
            return True
        x, y, dx, dy = command['bounds']
        require(all(type(n) is int for n in (x,y,dx,dy)) and x>=0 and y>8 and dx>30 and dy>30 and
                x+dx<=width+2 and y+dy<=height+2, '页面坐标超出隔离窗口')
        points = [(x+dx*i//4, y+dy*j//4) for i,j in ((1,1),(3,1),(1,3),(3,3))]
        center = (x+dx//2,y+dy//2)
        chain = self.hit(*center)
        layer = next((h for h in chain if self.name_of(h).lower()=='static' and self.pid(h)==self.proc.pid), None)
        require(layer and all(layer in self.hit(*point) for point in [(x+8,y+8),(x+dx-9,y+dy-9),*points])
                and layer not in self.hit(center[0],y-8), '官网宿主被遮挡或挡住了工具栏')
        if action == 'pixels':
            return self.capture(width, height, points)
        require(action == 'click' and command['target'] in ('Chrome_WidgetWin_1','Chrome_RenderWidgetHostHWND',
                'Chrome_WidgetWin_0'), '不支持该窗口操作')
        child = next((h for h in chain if self.name_of(h)==command['target']), None)
        if not child:
            return False
        require(self.fn('IsChild', B, H, H)(layer,child) and self.hwnd == self.window(), '点击目标不属于隔离宿主')
        point = self.point(child,*center)
        position = (point.x & 65535) | ((point.y & 65535) << 16)
        post = self.fn('PostMessageW', B, H, I, w.WPARAM, w.LPARAM)
        return all(post(child,msg,wp,position) for msg,wp in ((512,0),(513,1),(514,0)))


def report_panic(raw):
    text = raw.decode('utf-8', errors='replace')
    location = re.search(r'([a-zA-Z0-9_]+\.rs:\d+:\d+)', text)
    codes = re.findall(r'\b0x[0-9A-Fa-f]{8}\b', text)
    if location or codes:
        print('原生错误位置', location[1] if location else '未知', *codes[:3], flush=True)


def service_ready(window, stage, store, expected_port):
    deadline = time.monotonic() + 70
    exe = stage / 'backend' / 'glowcatreader-server.exe'
    child = None
    while time.monotonic() < deadline:
        require(window.wait(window.proc.handle, 0) == 258, '隔离程序已提前退出')
        if not child:
            child = child_info(window.proc.pid, expected_port)
            if child:
                pid, port = child
                window.child = window.fn('OpenProcess', H, D, B, D)(0x101000, False, pid)
                require(window.child, '无法绑定候选子服务')
                window.check_image(window.child, exe)
                origin = f'http://127.0.0.1:{port}'
        window.hwnd = window.window()
        if child and window.hwnd:
            window.verify()
            try:
                with HTTP.open(origin + '/api/health', timeout=1) as response:
                    health = json.load(response)
            except (URLError, TimeoutError, ConnectionError):
                time.sleep(0.3)
                continue
            require(health.get('app') == 'InkDesk' and health.get('pid') == pid, '候选服务身份不符')
            with HTTP.open(origin + '/api/bootstrap', timeout=8) as response:
                check_store(json.load(response), store)
            return origin, pid
        time.sleep(0.3)
    raise RuntimeError('隔离程序启动超时')


def check_store(bootstrap, store):
    require(bootstrap.get('generation') and bootstrap.get('data_root')
            and safe_path(bootstrap['data_root']) == store, '服务未连接当前隔离演示库')


def bridge(window, env, config):
    command = ['node', str(ROOT / 'frontend/tests/native_platform.cjs')]
    proc = subprocess.Popen(command, cwd=ROOT, env=env, encoding='utf-8', stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    passed = False
    try:
        # 私有调试入口仅经管道传给当前子进程，不写入参数、日志、截图或报告。
        proc.stdin.write(json.dumps(config) + '\n')
        proc.stdin.flush()
        for line in proc.stdout:
            if line.startswith('@probe '):
                reply = window.probe(json.loads(line[7:]))
                proc.stdin.write(json.dumps(reply) + '\n')
                proc.stdin.flush()
            elif line.startswith(('书页边线 ', '原生检查 ', '原生失败 ')):
                print(line.strip(), flush=True)
            elif line.strip() == '@pass':
                passed = True
    finally:
        proc.stdin.close()
        proc.stdout.close()
        proc.wait(timeout=15)
    require(proc.returncode == 0 and passed, '未完成原生验收，不能据此判为通过')


def run(stage, work, qa_root=None, scale=None, hosted_desktop=False):
    require(os.name == 'nt', '原生窗口验收需要 Windows')
    stage, work = check_paths(stage, work, qa_root)
    if hosted_desktop:
        check_hosted_desktop(stage)
    check_idle()
    work.mkdir()
    store, tmp = work / 'store', work / 'tmp'
    tmp.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith((
        'INKDESK_', 'OLLAMA_', 'PYTHON', 'WEBVIEW2_', 'OPENAI_', 'ANTHROPIC_', 'GOOGLE_API_', 'DEBUG'))}
    env.update(PYTHONPATH=str(ROOT / 'backend'), PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1',
               INKDESK_DATA=str(store), INKDESK_MODELS=str(work / 'models'),
               INKDESK_OLLAMA_MODELS=str(work / 'models/ollama'), TEMP=str(tmp), TMP=str(tmp), TMPDIR=str(tmp))
    demo = subprocess.run([sys.executable, '-B', str(ROOT / 'scripts/demo.py'), str(store)],
                          cwd=ROOT, env=env, capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
    require(demo.returncode == 0 and safe_path(store).is_dir(), '准备演示书架失败')
    env['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = (
        '--disable-background-networking --disable-extensions --disable-gpu --no-first-run --mute-audio '
        '--remote-debugging-port=0 --remote-debugging-address=127.0.0.1 --no-proxy-server '
        '--host-resolver-rules="MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1"'
        + (f' --force-device-scale-factor={scale}' if scale else ''))
    port = available_port()
    env['INKDESK_PORT'] = str(port)
    window = NativeWindow(hosted_desktop)
    try:
        check_idle()
        window.launch(stage / 'GlowCatReader.exe', env)
        origin, pid = service_ready(window, stage, store, port)
        dpi = window.fn('GetDpiForWindow', w.UINT, H)(window.hwnd)
        require(dpi, '无法读取当前窗口 DPI')
        config = dict(ws=endpoint(store, window.proc.pid), origin=origin, pid=pid, store=str(store),
                      systemScale=dpi/96, requestedScale=scale)
        window.verify()
        bridge(window, env, config)
    except Exception as exc:
        # 关闭检查也可能失败，先保留原始阶段。非自定义异常仅输出类型，避免泄露会话入口。
        reason = str(exc) if type(exc) is RuntimeError else type(exc).__name__
        print('原生检查失败 ' + reason, flush=True)
        raise
    finally:
        window.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', type=Path, help='候选包目录')
    parser.add_argument('work', type=Path, help='尚不存在的独立验收目录')
    parser.add_argument('--qa-root', type=Path, help='指定包含候选包和验收目录的 qa 或 .qa 子树')
    parser.add_argument('--hosted-desktop', action='store_true', help='仅限 GitHub 托管虚拟机的交互桌面')
    parser.add_argument('--scale', type=float, choices=(1, 1.25, 1.5), help='仅对候选 WebView2 指定缩放')
    try:
        run(**vars(parser.parse_args()))
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
    except Exception as exc:
        raise SystemExit('原生验收异常，未判定通过（' + type(exc).__name__ + '）。') from None
