"""阅读助手的本机与在线推理配置；凭据由 Windows 用户凭据库持有。"""
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
import threading
from uuid import uuid4
from urllib.parse import urlsplit
import httpx


class GenerationError(ValueError):
    """保留可显示的说明与真实结束原因，不把流关闭等同于生成完成。"""
    def __init__(self, message, reason='error', *, status_code=None):
        super().__init__(message)
        self.reason = reason
        self.status_code = status_code


def _stream_events(lines, external):
    """本机按 JSON 行读取。在线按 SSE 事件合并 data 行，也兼容逐行发送的完整对象。"""
    pending = []
    for line in lines:
        if not external:
            if line.strip():
                yield line
            continue
        if not line:
            if pending:
                yield '\n'.join(pending)
                pending.clear()
        elif line.startswith(':') or line.partition(':')[0] in ('event', 'id', 'retry'):
            continue
        elif line.startswith('data:'):
            data = line[5:].lstrip(' ')
            if not data.strip():
                continue
            if pending:
                # 有些兼容服务省略事件分隔空行。仅当上一对象已完整时才提前切开。
                try:
                    json.loads('\n'.join(pending))
                except ValueError:
                    pass
                else:
                    yield '\n'.join(pending)
                    pending.clear()
            pending.append(data)
        elif line.strip() and line != 'data':
            yield line
    if pending:
        yield '\n'.join(pending)


def _stream_part(data, external):
    try:
        part = json.loads(data)
    except (ValueError, RecursionError):
        return None
    if not isinstance(part, dict) or 'error' in part:
        return None
    if external:
        choices = part.get('choices')
        if choices == [] or choices is None:
            return ('', '', False) if 'usage' in part or choices == [] or part.get('type') == 'ping' else None
        if not isinstance(choices, list) or not isinstance(choices[0], dict):
            return None
        choice = choices[0]
        message = choice.get('delta', {})
        reason = choice.get('finish_reason')
        if not reason and 'delta' not in choice:
            return None
    else:
        if 'message' not in part and not part.get('done'):
            return None
        message = part.get('message', {})
        reason = part.get('done_reason') if part.get('done') else ''
    if not isinstance(message, dict):
        return None
    content = message.get('content')
    if content is not None and not isinstance(content, str):
        return None
    return content or '', reason or '', not external and message.get('thinking') is not None


def inference_limits(expected, purpose='answer'):
    """按已验证模型分配窗口，UTF-8字节数作保守上界并预留模板余量。"""
    if expected['model']['location'] == 'external':
        return {'input': 24000, 'output': 1024 if purpose == 'summary' else 4096, 'context': None, 'reserve': 0}
    # 为长文提炼与最终回答分别预留输出空间。
    context = 16384 if expected['model']['name'] in ('qwen3-vl:4b-instruct', 'qwen3:8b') else 8192
    minimum = 2048 if purpose == 'summary' else 1536
    return {'input': context - 768 - minimum, 'output': 2048 if purpose == 'summary' else 4096,
            'context': context, 'reserve': 768}


class _Credential(ctypes.Structure):
    _fields_ = [('Flags', wintypes.DWORD), ('Type', wintypes.DWORD),
                ('TargetName', wintypes.LPWSTR), ('Comment', wintypes.LPWSTR),
                ('LastWritten', wintypes.FILETIME), ('CredentialBlobSize', wintypes.DWORD),
                ('CredentialBlob', ctypes.POINTER(ctypes.c_ubyte)), ('Persist', wintypes.DWORD),
                ('AttributeCount', wintypes.DWORD), ('Attributes', ctypes.c_void_p),
                ('TargetAlias', wintypes.LPWSTR), ('UserName', wintypes.LPWSTR)]


class Credentials:
    def __init__(self, root):
        self.target = 'InkDesk/reading-assistant/' + hashlib.sha256(str(root).encode('utf-8')).hexdigest()

    @staticmethod
    def api():
        if os.name != 'nt':
            raise ValueError('在线模型密钥需要 Windows 凭据管理器。')
        lib = ctypes.WinDLL('Advapi32.dll', use_last_error=True)
        lib.CredReadW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                  ctypes.POINTER(ctypes.POINTER(_Credential)))
        lib.CredReadW.restype = wintypes.BOOL
        lib.CredWriteW.argtypes = (ctypes.POINTER(_Credential), wintypes.DWORD)
        lib.CredWriteW.restype = wintypes.BOOL
        lib.CredDeleteW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD)
        lib.CredDeleteW.restype = wintypes.BOOL
        lib.CredFree.argtypes = (ctypes.c_void_p,)
        return lib

    def read(self):
        lib, ptr = self.api(), ctypes.POINTER(_Credential)()
        if not lib.CredReadW(self.target, 1, 0, ctypes.byref(ptr)):
            if ctypes.get_last_error() == 1168:
                return ''
            raise ValueError('无法读取 Windows 凭据，请检查当前用户权限。')
        try:
            value = ptr.contents
            return ctypes.string_at(value.CredentialBlob, value.CredentialBlobSize).decode('utf-16-le')
        finally:
            lib.CredFree(ptr)

    def write(self, key):
        raw = key.encode('utf-16-le')
        if not raw or len(raw) > 2560:
            raise ValueError('请输入有效的在线模型密钥。')
        buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
        entry = _Credential(Type=1, TargetName=self.target, CredentialBlobSize=len(raw),
                            CredentialBlob=ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)), Persist=2)
        if not self.api().CredWriteW(ctypes.byref(entry), 0):
            raise ValueError('无法保存密钥到 Windows 凭据管理器。')

    def delete(self):
        if not self.api().CredDeleteW(self.target, 1, 0) and ctypes.get_last_error() != 1168:
            raise ValueError('无法删除 Windows 凭据。')


class AssistantEngine:
    def __init__(self, store, ai):
        self.store, self.ai = store, ai
        self.credentials = Credentials(store.root)
        self.enabled = False
        self.clients = {}
        self.local_profiles = {}
        self.lock = threading.RLock()

    def config(self):
        with self.store.read() as db:
            value = self.store.meta(db, 'reading_assistant_config') or {}
        provider = value.get('provider', 'local')
        stored = provider == 'external' and os.name == 'nt' and bool(self.credentials.read())
        detached = stored and bool(value.get('key_pending'))
        return {'provider': provider, 'base_url': value.get('base_url', ''),
                'model': value.get('model', ''), 'revision': value.get('revision', ''),
                'has_key': stored and not detached, 'key_detached': detached}

    def save_config(self, request):
        provider, base, model = request.provider, request.base_url.strip().rstrip('/'), request.model.strip()
        if provider == 'external':
            parsed = urlsplit(base)
            if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
                raise ValueError('请输入有效的在线模型接口地址。')
            if parsed.scheme == 'http' and parsed.hostname not in ('localhost', '127.0.0.1', '::1'):
                raise ValueError('非本机在线模型接口请使用 HTTPS。')
            if any(c.isspace() or c in '\\?#' for c in base) or parsed.path.lower().endswith('/chat/completions'):
                raise ValueError('请填写接口的基础地址，不含查询参数和 /chat/completions。')
            if not model:
                raise ValueError('请输入在线模型名称。')
        with self.lock, self.store.transaction(request.generation) as db:
            before = self.store.meta(db, 'reading_assistant_config') or {}
            request.check_revision(before)
            # 地址与凭据分开写入。第二步中断时，原密钥仍在本机，但新地址不能使用它。
            pending = bool(before.get('key_pending')) or before.get('base_url', '') != base
            if provider == 'external' and request.reuse_key:
                if os.name != 'nt' or not self.credentials.read():
                    raise ValueError('未找到可沿用的密钥，请重新填写。')
                pending = False
            self.store.set_meta(db, 'reading_assistant_config', {
                'provider': provider, 'base_url': base, 'model': model,
                'revision': str(uuid4()), 'key_pending': pending})
            self.store.set_meta(db, 'reading_assistant_consent', '')
        return self.config()

    def consent_token(self, config):
        return hashlib.sha256((config['base_url'] + '\n' + config['model'] + '\n' + config['revision']).encode('utf-8')).hexdigest()

    def status(self, probe=True):
        config = self.config()
        if config['provider'] == 'local':
            state = self.ai.status() if self.ai else {'phase': 'disabled', 'ready': False, 'model': '', 'owned': False}
            phase = ('ready' if state['ready'] else 'starting' if state['phase'] in ('starting', 'loading') else
                     'stopping' if state['phase'] == 'stopping' else 'offline') if self.enabled else 'offline'
            return {'phase': phase, 'message': state.get('message', '请启用本机模型。') if self.enabled else '按需启用阅读助手。',
                    'owned': bool(self.enabled and state['owned']), 'model': {'name': state['model'], 'location': 'local',
                                                       'configured': bool(state['model'])},
                    'consent_required': False, 'consent_key': '', 'instance_id': 'inkdesk-local',
                    'multi_turn': True, 'knowledge_qa': True}
        configured = bool(config['base_url'] and config['model'] and config['has_key'])
        token = self.consent_token(config)
        message = '在线模型已配置。' if configured else '请先配置在线模型和密钥。'
        if config['key_detached']:
            message = '接口地址已更改，请核实已存密钥或填写新密钥。'
        with self.store.transaction() as db:
            consent = self.store.meta(db, 'reading_assistant_consent')
        return {'phase': 'ready' if self.enabled and configured else 'offline',
                'message': message,
                'owned': False, 'model': {'name': config['model'], 'location': 'external', 'configured': configured},
                'consent_required': configured and consent != token, 'consent_key': token,
                'instance_id': 'inkdesk-online:' + token, 'multi_turn': True, 'knowledge_qa': True}

    def require_ready(self, generation=None, cloud=False):
        if generation:
            with self.store.transaction(generation):
                pass
        status = self.status()
        if status['phase'] != 'ready':
            raise ValueError(status['message'])
        if cloud and status['consent_required']:
            raise ValueError('请先确认在线服务及资料发送范围。')
        return status

    def connect(self, generation):
        with self.store.transaction(generation):
            pass
        config = self.config()
        self.local_profiles.clear()
        self.enabled = True
        if config['provider'] == 'local':
            if not self.ai:
                raise ValueError('本机模型不可用。')
            self.ai.start_owned_async(assistant_only=True)
        return self.status()

    def disconnect(self):
        # 本机服务可能正由评阅或背诵使用；断开助手不关闭共享服务。
        self.enabled = False
        return self.status()

    def accept_consent(self, request):
        with self.lock, self.store.lock:
            config = self.config()
            if config['provider'] != 'external' or request.consent_key != self.consent_token(config):
                raise ValueError('在线模型配置已变化，请重新确认。')
            with self.store.transaction(request.generation) as db:
                self.store.set_meta(db, 'reading_assistant_consent', request.consent_key)
        return self.status()

    def stream(self, messages, cancel, expected, *, purpose='answer', structured=False):
        # 对支持字节级分词的模型按字节数保守限制，预留上下文给系统模板与输出。
        limits = inference_limits(expected, purpose)
        estimated_input = sum(len(str(message.get('content', '')).encode('utf-8')) + 32 for message in messages)
        if estimated_input > limits['input']:
            raise ValueError('输入超过本次模型窗口预算，未发送请求；分段与草稿保留，请精简问题、偏好规则或分析范围。')
        output_tokens = limits['output']
        if limits['context']:
            output_tokens = min(output_tokens, limits['context'] - limits['reserve'] - estimated_input)
        thinking_only = False
        # 同一锁内绑定服务、模型、确认修订与密钥快照，不能拿一份配置验证另一份。
        with self.lock:
            config = self.config()
            if config['provider'] == 'external':
                with self.store.lock:
                    config = self.config()
                    if config['provider'] != 'external':
                        raise ValueError('模型配置已变化，请确认后重新发起。')
                    status = self.require_ready(cloud=True)
                    if status['instance_id'] != expected['instance_id'] or status['model'] != expected['model']:
                        raise ValueError('模型配置已变化，请确认后重新发起。')
                    url = config['base_url'] + '/chat/completions'
                    payload = {'model': config['model'], 'stream': True, 'messages': messages,
                               'temperature': .2, 'max_tokens': output_tokens}
                    if structured:
                        payload['response_format'] = {'type': 'json_object'}
                    headers = {'Authorization': 'Bearer ' + self.credentials.read()}
            else:
                status = self.require_ready(cloud=True)
                if status['model']['location'] != 'local' or status['instance_id'] != expected['instance_id'] or status['model'] != expected['model']:
                    raise ValueError('模型配置已变化，请确认后重新发起。')
                state = self.ai.require_ready()
                profile_key = (state['port'], state['model'])
                profile = self.local_profiles.get(profile_key)
        if config['provider'] == 'local' and profile is None:
            # 探测模型架构在锁外执行，避免 /api/show 超时阻塞配置读取与任务取消。
            with httpx.Client(timeout=10, trust_env=False) as probe:
                response = probe.post(f"http://127.0.0.1:{state['port']}/api/show", json={'model': state['model']})
                if not response.is_success:
                    raise ValueError(f'无法核对本机模型的思考模式（HTTP {response.status_code}），请检查模型服务后重新发起。')
                descriptor = response.json()
                info = descriptor.get('model_info', {})
                architecture = str(info.get('general.architecture', '')).lower()
                profile = {'qwen3': architecture in ('qwen3', 'qwen3moe') and 'thinking' in descriptor.get('capabilities', []),
                           'thinking_only': architecture.startswith('qwen3') and str(info.get('general.finetune', '')).lower() == 'thinking'}
            with self.lock:
                self.local_profiles[profile_key] = profile
        if config['provider'] == 'local':
            thinking_only = profile['thinking_only']
            if profile['qwen3'] and not thinking_only:
                # 原版混合Qwen3的官方软切换；只加在请求消息边界，不改保存的选文与来源。
                messages = [dict(message) for message in messages]
                for message in reversed(messages):
                    if message['role'] == 'user':
                        message['content'] += '\n/no_think'
                        break
                estimated_input = sum(len(str(message.get('content', '')).encode('utf-8')) + 32 for message in messages)
                if estimated_input > limits['input']:
                    raise ValueError('输入超过本次模型窗口预算，未发送生成请求；请精简问题后重试。')
                output_tokens = min(limits['output'], limits['context'] - limits['reserve'] - estimated_input)
            url = f"http://127.0.0.1:{state['port']}/api/chat"
            payload = {'model': state['model'], 'stream': True, 'messages': messages,
                       'options': {'num_ctx': limits['context'], 'num_predict': output_tokens, 'temperature': .2, 'repeat_penalty': 1.12}, 'keep_alive': -1 if state['owned'] else '2m'}
            if profile['qwen3'] or thinking_only:
                payload['think'] = thinking_only
            if thinking_only:
                payload['options'].update(temperature=.6, top_p=.95, top_k=20)
            if structured:
                payload['format'] = structured if isinstance(structured, dict) else 'json'
            headers = {}
        is_external = config['provider'] == 'external'
        with httpx.Client(timeout=httpx.Timeout(180, connect=10), follow_redirects=is_external, trust_env=is_external) as client:
            with self.lock:
                if cancel.is_set():
                    return
                self.clients[id(cancel)] = (client, None)
            try:
                with client.stream('POST', url, json=payload, headers=headers) as response:
                    with self.lock:
                        self.clients[id(cancel)] = (client, response)
                    if not response.is_success:
                        # 供应商可在错误正文中回显请求文本；既不读入异常，也不写入任务或日志。
                        code = response.status_code
                        hint = ('认证失败，请核对密钥和访问权限。' if code in (401, 403) else
                                '请求频率受限，请稍后重试。' if code == 429 else
                                '模型服务暂时不可用，请稍后重试。' if code >= 500 else
                                '请检查接口地址、模型名称与请求配置。')
                        raise GenerationError(f'模型服务请求失败（HTTP {code}）。{hint}', status_code=code)
                    completed = False
                    filter_ = _ThinkingFilter()
                    filter_.hidden = thinking_only
                    separate_thinking = False
                    visible_output = False
                    for data in _stream_events(response.iter_lines(), is_external):
                        if cancel.is_set():
                            return
                        if is_external and data.strip() == '[DONE]':
                            break
                        part = _stream_part(data, is_external)
                        if part is None:
                            tail = filter_.finish()
                            if tail:
                                yield tail
                            raise GenerationError('模型返回的内容片段损坏，已有内容保留，请核对后再继续。', 'incomplete')
                        content, finish_reason, thinking = part
                        if thinking and not separate_thinking:
                            separate_thinking = True
                            filter_.hidden = False
                        if content:
                            visible = filter_.feed(content)
                            if visible:
                                visible_output = True
                                yield visible
                        if finish_reason in ('stop', 'end_turn', 'eos'):
                            completed = True
                        elif finish_reason:
                            tail = filter_.finish()
                            if tail:
                                yield tail
                            if finish_reason == 'length':
                                if thinking_only and not visible_output:
                                    raise GenerationError('本机思考模型在输出正文前达到长度上限，未把思考过程当作答案；请缩小范围，或改用非思考型/在线模型。', 'length')
                                raise GenerationError('输出达到模型上限，已有内容保留；可手动继续未完成部分。', 'length')
                            if finish_reason == 'content_filter':
                                raise GenerationError('模型服务中止了本次输出，已有内容保留；请核对服务提示后手动处理。', 'filtered')
                            if finish_reason in ('tool_calls', 'function_call'):
                                raise GenerationError('模型返回了工具调用而非完整正文，已有内容保留；请调整请求后重新生成。', 'tool_call')
                            raise GenerationError('模型未正常结束正文输出，已有内容保留。', 'incomplete')
                    tail = filter_.finish()
                    if tail:
                        yield tail
                    if not completed and not cancel.is_set():
                        raise GenerationError('模型连接中断或未返回正常结束标记，已保留部分结果。', 'network')
            finally:
                with self.lock:
                    self.clients.pop(id(cancel), None)

    def cancel(self, event):
        event.set()
        with self.lock:
            active = self.clients.get(id(event))
        if active:
            client, response = active
            try:
                if response is not None:
                    response.close()
            except Exception:
                pass
            try:
                client.close()
            except Exception:
                pass


class _ThinkingFilter:
    """仅处理协议中明确的推理标签，支持标签跨流片段。"""
    def __init__(self):
        self.buffer = ''
        self.hidden = False

    def feed(self, part):
        self.buffer += part
        output = ''
        while self.buffer:
            tag = '</think>' if self.hidden else '<think>'
            index = self.buffer.lower().find(tag)
            if index >= 0:
                if not self.hidden:
                    output += self.buffer[:index]
                self.buffer = self.buffer[index + len(tag):]
                self.hidden = not self.hidden
                continue
            keep = 0
            for length in range(1, min(len(tag), len(self.buffer) + 1)):
                if self.buffer.lower().endswith(tag[:length]):
                    keep = length
            end = len(self.buffer) - keep
            if not self.hidden:
                output += self.buffer[:end]
            self.buffer = self.buffer[end:]
            break
        return output

    def finish(self):
        value = '' if self.hidden else self.buffer
        self.buffer = ''
        return value
