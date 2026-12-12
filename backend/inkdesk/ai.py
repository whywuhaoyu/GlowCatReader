"""只向回环地址上的本地 Ollama 发送答案；模型结果绑定单次提交。"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import threading
import time
import httpx
from .paths import default_ollama_executable, default_ollama_models_dir
from .store import dumps, now
from .processes import OwnedProcess
from .jobs import Cancelled

STATUSES = ['covered', 'partial', 'missing', 'incorrect', 'uncertain']


class LocalAi:
    def __init__(self, store, jobs):
        self.store, self.jobs = store, jobs
        self.owned = None
        self.log_handle = None
        self.port = None
        # 运行门禁与任务创建共用锁，所有写回均按 jobs -> store 取得锁。
        self._lock = jobs.lock
        self._release_lock = threading.Lock()
        self._stop_requested = threading.Event()
        self._start_thread = None
        self._stop_thread = None
        self._loading_client = None
        self._enabled = False
        # 助手仅复用推理服务，不隐式开启作答的自动评阅。
        self._assistant_only = False
        self._run_id = 0
        self._ready_at = None
        self._auto_since = None
        self._last_connection_check = 0.0
        settings = self.settings()
        self._model = settings['model']
        self._auto_preference = settings['enabled']
        self._phase = 'disabled'
        self._message = '本机助手未启用'

    def settings(self):
        with self.store.transaction() as db:
            return self.store.meta(db, 'ai')

    def update_settings(self, settings):
        with self._lock:
            with self.store.transaction() as db:
                self.store.set_meta(db, 'ai', settings)
            self._refresh_preference(settings['enabled'])

    def _refresh_preference(self, enabled):
        if enabled != self._auto_preference:
            self._auto_preference = enabled
            self._auto_since = now() if enabled else None

    def automatic_since(self):
        with self._lock:
            self._refresh_preference(self.settings()['enabled'])
            if self._assistant_only or not self.status()['ready'] or not self._auto_preference:
                return None
            return max(self._ready_at, self._auto_since or self._ready_at)

    @staticmethod
    def models(port):
        with httpx.Client(timeout=1.5, trust_env=False, follow_redirects=False) as client:
            response = client.get(f'http://127.0.0.1:{port}/api/tags')
            response.raise_for_status()
            return [m['name'] for m in response.json().get('models', [])
                    if not m.get('remote_host') and not m.get('remote_model') and 'cloud' not in m.get('name', '').lower() and m.get('size', 0) > 1000000]

    def status(self):
        with self._lock:
            disconnected = False
            if self._phase == 'ready':
                if self.owned:
                    disconnected = self.owned.poll() is not None
                elif time.monotonic() - self._last_connection_check >= 2:
                    self._last_connection_check = time.monotonic()
                    try:
                        with socket.create_connection(('127.0.0.1', self.port), timeout=.25):
                            pass
                    except OSError:
                        disconnected = True
            if disconnected:
                self._phase = 'failed'
                self._message = '本机助手服务已断开，请重试启用'
                self._enabled = False
                self._run_id += 1
                self.port = None
                self.jobs.cancel_kinds(('evaluation', 'structure', 'teacher_evaluation'))
            return self._state()

    def _state(self):
        return {'enabled': self._enabled, 'ready': self._enabled and self._phase == 'ready',
                'model': self._model, 'owned': bool(self.owned and self.owned.poll() is None),
                'phase': self._phase, 'message': self._message,
                'port': self.port if self._enabled and self._phase == 'ready' else None}

    def require_ready(self, run_id=None):
        with self._lock:
            status = self.status()
            if run_id is not None and run_id != self._run_id:
                raise Cancelled('本次评阅已停用，请手动重新发起')
            if not status['ready']:
                raise ValueError('请先启用本地 助手，并等待模型就绪')
            return status

    def start_owned_async(self, *, assistant_only=False):
        """仅由手动启用入口调用；探测本地已有服务或启动本应用专用服务。"""
        with self._lock:
            if self.jobs.suspended:
                raise ValueError('正在停止后台任务，请稍后再试')
            if self._phase == 'stopping' or self._start_thread and self._start_thread.is_alive():
                if not assistant_only and self._phase == 'starting':
                    self._assistant_only = False
                return self._state()
            if self.status()['ready']:
                if not assistant_only and self._assistant_only:
                    self._assistant_only = False
                    self._ready_at = now()
                return self._state()
            self._assistant_only = assistant_only
            self._model = self.settings()['model']
            self._enabled = True
            self._run_id += 1
            self._ready_at = None
            self._stop_requested.clear()
            self._phase, self._message = 'starting', '正在连接本机助手服务'
            self.port = None
            self._start_thread = threading.Thread(target=self._start_owned,
                                                  args=(self._model, self._run_id),
                                                  name='inkdesk-ai-start', daemon=True)
            self._start_thread.start()
            return self._state()

    def _update_phase(self, run_id, phase, message):
        with self._lock:
            if self._enabled and run_id == self._run_id and not self._stop_requested.is_set():
                self._phase, self._message = phase, message
                if phase == 'ready':
                    self._ready_at = now()
                    self._last_connection_check = 0.0

    def _release_owned(self):
        """等待本应用启动的整棵进程树释放；绝不结束外部 Ollama。"""
        with self._release_lock:
            with self._lock:
                process, handle = self.owned, self.log_handle
            if process:
                process.terminate_and_wait(timeout=10)
            with self._lock:
                self.owned, self.log_handle, self.port = None, None, None
            if handle:
                handle.close()

    def _start_owned(self, model, run_id):
        try:
            self._release_owned()
            port = None
            for candidate in (11434,):
                if self._stop_requested.is_set():
                    return
                try:
                    if model in self.models(candidate):
                        port = candidate
                        break
                except (httpx.HTTPError, ValueError, KeyError, TypeError):
                    continue
            process = None
            if port is None:
                executable = default_ollama_executable(self.store.root)
                model_root = default_ollama_models_dir(self.store.root)
                # 仅复用本机已存在的模型清单；切换已安装模型不触发下载。
                name, separator, tag = model.rpartition(':')
                if not separator:
                    name, tag = model, 'latest'
                pieces = name.split('/')
                if len(pieces) == 1:
                    pieces.insert(0, 'library')
                if len(pieces) != 2 or any(not re.fullmatch(r'[A-Za-z0-9_.-]+', part)
                        or part in ('.', '..') for part in [*pieces, tag]):
                    raise ValueError('请选择已安装的本机模型名称与版本；未启动下载')
                manifest_root = model_root / 'manifests/registry.ollama.ai'
                manifest = manifest_root.joinpath(*pieces, tag).resolve()
                if not manifest.is_relative_to(manifest_root.resolve()) or not executable.is_file() or not manifest.is_file():
                    raise ValueError('未找到可用的本机 Ollama 服务，或本地模型与运行时不完整。请在模型管理中检查目录；未下载任何模型')
                content = json.loads(manifest.read_text(encoding='utf-8'))
                blob_root = (model_root / 'blobs').resolve()
                for layer in [content['config'], *content['layers']]:
                    digest = layer.get('digest', '')
                    if not isinstance(digest, str) or not re.fullmatch(r'sha256:[0-9a-f]{64}', digest):
                        raise ValueError('本地模型清单校验失败，请检查现有模型文件；未启动下载')
                    blob = (blob_root / digest.replace(':', '-')).resolve()
                    if not blob.is_relative_to(blob_root) or not blob.is_file():
                        raise ValueError('本地模型不完整，请检查现有模型文件；未启动下载')
                with socket.socket() as probe:
                    try:
                        probe.bind(('127.0.0.1', 11572))
                    except OSError as error:
                        raise ValueError('专用端口 11572 已占用，未操作占用它的程序') from error
                environment = os.environ.copy()
                runtime_data = self.store.root / 'runtime' / 'ollama'
                runtime_data.mkdir(parents=True, exist_ok=True)
                runtime_temp = self.store.root / 'runtime' / 'temp'
                runtime_temp.mkdir(parents=True, exist_ok=True)
                environment.update(OLLAMA_HOST='127.0.0.1:11572', OLLAMA_MODELS=str(model_root),
                                   OLLAMA_NO_CLOUD='1', OLLAMA_NUM_PARALLEL='1',
                                   USERPROFILE=str(runtime_data), LOCALAPPDATA=str(runtime_data / 'local'),
                                   APPDATA=str(runtime_data / 'roaming'), OLLAMA_TMPDIR=str(runtime_temp),
                                   TEMP=str(runtime_temp), TMP=str(runtime_temp))
                with self._lock:
                    if self._stop_requested.is_set() or run_id != self._run_id:
                        return
                    handle = (self.store.root / 'logs' / 'ollama.log').open('a', encoding='utf-8')
                    try:
                        process = OwnedProcess([str(executable), 'serve'], env=environment,
                                               stdout=handle, stderr=subprocess.STDOUT)
                    except Exception:
                        handle.close()
                        raise
                    self.log_handle, self.owned = handle, process
                port = 11572
                deadline = time.monotonic() + 45
                while time.monotonic() < deadline:
                    if self._stop_requested.is_set():
                        return
                    if process.poll() is not None:
                        raise ValueError('本机助手服务未能启动，请查看运行日志')
                    try:
                        if model in self.models(port):
                            break
                    except (httpx.HTTPError, ValueError, KeyError, TypeError):
                        pass
                    self._stop_requested.wait(.25)
                else:
                    raise ValueError('本机助手服务启动超时，请重试；练习数据已保留')
            self._update_phase(run_id, 'loading', '正在加载本机助手模型')
            with httpx.Client(timeout=httpx.Timeout(120, connect=3), trust_env=False,
                              follow_redirects=False) as client:
                with self._lock:
                    if self._stop_requested.is_set() or run_id != self._run_id:
                        return
                    self._loading_client = client
                    self.port = port
                response = client.post(f'http://127.0.0.1:{port}/api/generate',
                                       json={'model': model, 'prompt': '', 'stream': False,
                                             'keep_alive': -1 if process else '2m'})
                response.raise_for_status()
            if self._stop_requested.is_set():
                return
            if process and process.poll() is not None:
                raise ValueError('本机助手服务已退出，请重试启用')
            self._update_phase(run_id, 'ready', '本机助手已就绪' if process else '已连接本机现有评阅服务')
        except Exception as error:
            try:
                self._release_owned()
            except Exception as release_error:
                error = ValueError(str(error) + '；评阅资源释放失败：' + str(release_error))
            with self._lock:
                if run_id == self._run_id and not self._stop_requested.is_set():
                    self._enabled = False
                    self._phase, self._message = 'failed', str(error)
        finally:
            with self._lock:
                self._loading_client = None
                if self._start_thread is threading.current_thread():
                    self._start_thread = None

    def disable(self):
        with self._lock:
            if self._phase == 'stopping' or self._phase == 'disabled':
                return self._state()
            self._enabled = False
            self._run_id += 1
            self._ready_at = None
            self._stop_requested.set()
            self._phase, self._message = 'stopping', '正在停止本应用的评阅任务并释放资源'
            items = self.jobs.cancel_kinds(('evaluation', 'structure', 'teacher_evaluation'))
            self._stop_thread = threading.Thread(target=self._finish_stop,
                                                 args=(items, self._start_thread, self._loading_client),
                                                 name='inkdesk-ai-stop', daemon=True)
            self._stop_thread.start()
            return self._state()

    def _finish_stop(self, items, start_thread, loading_client):
        try:
            hooks = [context.cancel_hook for _, context in items if context.cancel_hook]
            if loading_client:
                hooks.append(loading_client.close)
            for hook in hooks:
                try:
                    hook()
                except Exception:
                    pass
            self._release_owned()
            # 等待期间不占用 jobs/store 锁；未退出前持续显示“停用中”。
            if start_thread and start_thread is not threading.current_thread():
                start_thread.join()
            for thread, _ in items:
                if thread is not threading.current_thread():
                    thread.join()
            with self._lock:
                self._phase, self._message = 'disabled', '本机助手未启用'
        except Exception as error:
            with self._lock:
                self._phase, self._message = 'failed', '评阅资源释放失败：' + str(error)
        finally:
            with self._lock:
                if self._stop_thread is threading.current_thread():
                    self._stop_thread = None

    def stop(self):
        self.disable()
        with self._lock:
            thread = self._stop_thread
        if thread and thread is not threading.current_thread():
            thread.join(timeout=15)
            if thread.is_alive():
                raise ValueError('本机助手仍在停止，请稍后再试；已有数据保留')
        with self._lock:
            if self._phase != 'disabled':
                raise ValueError(self._message or '本机助手资源尚未释放，请稍后重试')
