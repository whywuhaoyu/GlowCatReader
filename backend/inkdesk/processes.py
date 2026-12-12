"""本应用子进程树的 Windows Job Object；仅回收自己创建的进程。"""
import ctypes
from ctypes import wintypes as w
import subprocess
import threading
import time


class BasicLimit(ctypes.Structure):
    _fields_ = [('per_process', ctypes.c_int64), ('per_job', ctypes.c_int64), ('flags', w.DWORD),
                ('min_working', ctypes.c_size_t), ('max_working', ctypes.c_size_t), ('active', w.DWORD),
                ('affinity', ctypes.c_size_t), ('priority', w.DWORD), ('scheduling', w.DWORD)]


class IoCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in ['read_ops', 'write_ops', 'other_ops', 'read_bytes', 'write_bytes', 'other_bytes']]


class ExtendedLimit(ctypes.Structure):
    _fields_ = [('basic', BasicLimit), ('io', IoCounters), ('process_memory', ctypes.c_size_t),
                ('job_memory', ctypes.c_size_t), ('peak_process', ctypes.c_size_t), ('peak_job', ctypes.c_size_t)]


class BasicAccounting(ctypes.Structure):
    _fields_ = [(name, ctypes.c_int64) for name in ['user_time', 'kernel_time', 'period_user_time', 'period_kernel_time']] + [
        (name, w.DWORD) for name in ['page_faults', 'total_processes', 'active_processes', 'terminated_processes']]


class OwnedProcess:
    def __init__(self, arguments, **kwargs):
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.kernel.CreateJobObjectW.restype = w.HANDLE
        self.kernel.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
        self.kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        self.kernel.TerminateJobObject.argtypes = [w.HANDLE, w.UINT]
        self.kernel.QueryInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
        self.kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        self.kernel.OpenProcess.restype = w.HANDLE
        self.kernel.IsProcessInJob.argtypes = [w.HANDLE, w.HANDLE, ctypes.POINTER(w.BOOL)]
        self.kernel.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
        self.kernel.CloseHandle.argtypes = [w.HANDLE]
        self.lock = threading.Lock()
        self._exit_handles = {}
        self.job = self.kernel.CreateJobObjectW(None, None)
        limits = ExtendedLimit()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not self.job or not self.kernel.SetInformationJobObject(self.job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            raise OSError('无法建立本应用子进程回收边界')
        self.process = subprocess.Popen(arguments, creationflags=subprocess.CREATE_NO_WINDOW | 0x4, **kwargs)
        if not self.kernel.AssignProcessToJobObject(self.job, int(self.process._handle)):
            self.process.terminate()
            self.process.wait()
            self.close()
            raise OSError('无法管理本应用子进程，已停止启动')
        ntdll = ctypes.WinDLL('ntdll')
        ntdll.NtResumeProcess.argtypes = [w.HANDLE]
        if ntdll.NtResumeProcess(int(self.process._handle)) != 0:
            self.close()
            raise OSError('无法继续启动本应用子进程')

    @property
    def returncode(self):
        return self.process.returncode

    def poll(self):
        return self.process.poll()

    def wait(self, timeout=None):
        return self.process.wait(timeout=timeout)

    def terminate(self):
        with self.lock:
            if self.job:
                self.kernel.TerminateJobObject(self.job, 1)

    def terminate_and_wait(self, timeout=10):
        """等待本 Job 内全部进程退出；失败保留句柄，调用者可重试释放。"""
        deadline = time.monotonic() + timeout
        with self.lock:
            if not self.job:
                raise OSError('本应用子进程回收边界已关闭，无法确认资源释放')
            self._capture_exit_handles(deadline)
            if not self.kernel.TerminateJobObject(self.job, 1):
                raise OSError('无法停止本应用的子进程')
        while True:
            with self.lock:
                if not self.job:
                    raise OSError('本应用子进程回收边界已关闭，无法确认资源释放')
                accounting = BasicAccounting()
                if not self.kernel.QueryInformationJobObject(self.job, 1, ctypes.byref(accounting), ctypes.sizeof(accounting), None):
                    raise OSError('无法确认本应用的子进程是否已退出')
                self._capture_exit_handles(deadline)
                if accounting.active_processes == 0:
                    for handle in self._exit_handles.values():
                        result = self.kernel.WaitForSingleObject(handle, max(0, int((deadline - time.monotonic()) * 1000)))
                        if result == 258:
                            raise subprocess.TimeoutExpired(self.process.args, timeout)
                        if result != 0:
                            raise OSError('等待本应用的子进程退出失败')
                    self.process.wait(timeout=max(0, deadline - time.monotonic()))
                    for handle in self._exit_handles.values():
                        self.kernel.CloseHandle(handle)
                    self._exit_handles.clear()
                    self.kernel.CloseHandle(self.job)
                    self.job = None
                    return
            if time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(self.process.args, timeout)
            time.sleep(.05)

    def _capture_exit_handles(self, deadline):
        capacity = 16
        while True:
            class ProcessIds(ctypes.Structure):
                _fields_ = [('assigned', w.DWORD), ('count', w.DWORD), ('ids', ctypes.c_size_t * capacity)]
            members = ProcessIds()
            if self.kernel.QueryInformationJobObject(self.job, 3, ctypes.byref(members), ctypes.sizeof(members), None):
                break
            if ctypes.get_last_error() != 234 or time.monotonic() >= deadline:
                raise OSError('无法读取本应用的子进程列表')
            capacity = max(capacity * 2, members.assigned)
        for pid in members.ids[:members.count]:
            if pid in self._exit_handles:
                continue
            handle = self.kernel.OpenProcess(0x00101000, False, pid)
            if not handle:
                if ctypes.get_last_error() == 87:
                    continue  # 枚举后已经退出，进程对象也已释放。
                raise OSError('无法等待本应用的子进程退出')
            belongs = w.BOOL()
            if not self.kernel.IsProcessInJob(handle, self.job, ctypes.byref(belongs)):
                self.kernel.CloseHandle(handle)
                raise OSError('无法核对本应用的子进程归属')
            if belongs.value:
                self._exit_handles[pid] = handle
            else:
                self.kernel.CloseHandle(handle)

    def close(self):
        with self.lock:
            if self.job:
                self.kernel.CloseHandle(self.job)
                self.job = None
            for handle in self._exit_handles.values():
                self.kernel.CloseHandle(handle)
            self._exit_handles.clear()

    def __del__(self):
        self.close()
