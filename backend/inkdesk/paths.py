"""可移植本机路径解析：优先读取环境变量，默认回退到用户本机应用数据目录。"""
import os
from pathlib import Path
import shutil


def default_data_dir() -> Path:
    configured = os.environ.get('INKDESK_DATA', '').strip()
    if configured:
        return Path(configured).expanduser()
    if os.name == 'nt':
        base = os.environ.get('LOCALAPPDATA', '').strip()
        if base:
            return Path(base) / 'InkDesk'
    xdg = os.environ.get('XDG_DATA_HOME', '').strip()
    if xdg:
        return Path(xdg) / 'InkDesk'
    return Path.home() / '.local' / 'share' / 'InkDesk'


def default_models_dir(data_root: Path | None = None) -> Path:
    configured = os.environ.get('INKDESK_MODELS', '').strip()
    if configured:
        return Path(configured).expanduser()
    return (Path(data_root) if data_root else default_data_dir()) / 'models'


def default_ollama_models_dir(data_root: Path | None = None) -> Path:
    for key in ('INKDESK_OLLAMA_MODELS', 'OLLAMA_MODELS'):
        configured = os.environ.get(key, '').strip()
        if configured:
            return Path(configured).expanduser()
    local_candidate = default_models_dir(data_root) / 'ollama'
    if local_candidate.is_dir():
        return local_candidate
    user_ollama = Path.home() / '.ollama' / 'models'
    if user_ollama.is_dir():
        return user_ollama
    return local_candidate


def default_ollama_executable(data_root: Path | None = None) -> Path:
    configured = os.environ.get('INKDESK_OLLAMA_BIN', '').strip()
    if configured:
        candidate = Path(configured).expanduser()
        return candidate / ('ollama.exe' if os.name == 'nt' else 'ollama') if candidate.is_dir() else candidate
    managed = (Path(data_root) if data_root else default_data_dir()) / 'runtime' / 'ollama' / ('ollama.exe' if os.name == 'nt' else 'ollama')
    if managed.is_file():
        return managed
    discovered = shutil.which('ollama')
    if discovered:
        return Path(discovered)
    return managed


def default_speech_dir(data_root: Path | None = None) -> Path:
    configured = os.environ.get('INKDESK_SPEECH_MODEL', '').strip()
    if configured:
        return Path(configured).expanduser()
    return default_models_dir(data_root) / 'speech'


def default_tts_dir(data_root: Path | None = None) -> Path:
    configured = os.environ.get('INKDESK_TTS_MODEL', '').strip()
    if configured:
        return Path(configured).expanduser()
    return default_models_dir(data_root) / 'tts' / 'kokoro-v1_1'


def default_deeptutor_home(data_root: Path | None = None) -> Path:
    configured = os.environ.get('INKDESK_DEEPTUTOR_DATA', '').strip()
    if configured:
        return Path(configured).expanduser()
    return (Path(data_root) if data_root else default_data_dir()) / 'integrations' / 'deeptutor'


def default_deeptutor_installation(data_root: Path | None = None) -> Path:
    configured = os.environ.get('INKDESK_DEEPTUTOR_DIR', '').strip()
    if configured:
        return Path(configured).expanduser()
    return (Path(data_root) if data_root else default_data_dir()) / 'runtime' / 'deeptutor'
