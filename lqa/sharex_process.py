"""Own one bundled ShareX process per Windows session."""
import ctypes
import subprocess
from ctypes import wintypes


JOB_NAME = r"Local\LQAHelper.ShareX"
ERROR_ALREADY_EXISTS = 183
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x0008
JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK = 0x1000
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
PROC_THREAD_ATTRIBUTE_JOB_LIST = 0x0002000D
EXTENDED_STARTUPINFO_PRESENT = 0x00080000
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 258


class JobBasicLimits(ctypes.Structure):
    _fields_ = [
        ("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
        ("flags", wintypes.DWORD), ("working_min", ctypes.c_size_t), ("working_max", ctypes.c_size_t),
        ("active_processes", wintypes.DWORD), ("affinity", ctypes.c_size_t),
        ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD),
    ]


class JobLimits(ctypes.Structure):
    _fields_ = [("basic", JobBasicLimits), ("io_counters", ctypes.c_uint64 * 6),
                ("memory_limits", ctypes.c_size_t * 4)]


class StartupInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("reserved", wintypes.LPWSTR), ("desktop", wintypes.LPWSTR),
        ("title", wintypes.LPWSTR), ("x", wintypes.DWORD), ("y", wintypes.DWORD),
        ("width", wintypes.DWORD), ("height", wintypes.DWORD), ("columns", wintypes.DWORD),
        ("rows", wintypes.DWORD), ("fill", wintypes.DWORD), ("flags", wintypes.DWORD),
        ("show_window", wintypes.WORD), ("reserved_size", wintypes.WORD), ("reserved_data", wintypes.LPVOID),
        ("stdin", wintypes.HANDLE), ("stdout", wintypes.HANDLE), ("stderr", wintypes.HANDLE),
    ]


class StartupInfoEx(ctypes.Structure):
    _fields_ = [("startup", StartupInfo), ("attributes", wintypes.LPVOID)]


class ProcessInfo(ctypes.Structure):
    _fields_ = [("process", wintypes.HANDLE), ("thread", wintypes.HANDLE),
                ("pid", wintypes.DWORD), ("thread_id", wintypes.DWORD)]


class ShareXJob:
    def __init__(self):
        kernel = self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        ctypes.set_last_error(0)
        job = kernel.CreateJobObjectW(None, JOB_NAME)
        error = ctypes.get_last_error()
        if not job:
            raise ctypes.WinError(error)
        self.handle = wintypes.HANDLE(job)
        self.process = None
        if error == ERROR_ALREADY_EXISTS:
            kernel.CloseHandle(self.handle)
            raise OSError("另一个 LQA Helper 工作台正在使用 ShareX。请在那边选择「截屏设置 → 退出工作台」，再回到这里保存截屏设置。")
        limits = JobLimits()
        # The preview relay and any browser it opens can complete outside this job.
        limits.basic.flags = (JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK
                              | JOB_OBJECT_LIMIT_ACTIVE_PROCESS)
        limits.basic.active_processes = 1
        if not kernel.SetInformationJobObject(self.handle, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                                              ctypes.byref(limits), ctypes.sizeof(limits)):
            error = ctypes.get_last_error()
            kernel.CloseHandle(self.handle)
            raise ctypes.WinError(error)

    @property
    def running(self):
        return self.process is not None and self.kernel.WaitForSingleObject(self.process, 0) == WAIT_TIMEOUT

    def launch(self, executable, flags):
        kernel = self.kernel
        size = ctypes.c_size_t()
        kernel.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
        storage = ctypes.create_string_buffer(size.value)
        if not kernel.InitializeProcThreadAttributeList(storage, 1, 0, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            # Assign the job in CreateProcessW so even a launcher crash during startup cannot orphan ShareX.
            jobs = (wintypes.HANDLE * 1)(self.handle.value)
            if not kernel.UpdateProcThreadAttribute(storage, 0, ctypes.c_size_t(PROC_THREAD_ATTRIBUTE_JOB_LIST),
                                                     jobs, ctypes.c_size_t(ctypes.sizeof(jobs)), None, None):
                raise ctypes.WinError(ctypes.get_last_error())
            startup = StartupInfoEx()
            startup.startup.size = ctypes.sizeof(startup)
            startup.attributes = ctypes.addressof(storage)
            info = ProcessInfo()
            command = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(executable), *flags]))
            if not kernel.CreateProcessW(str(executable), command, None, None, False, EXTENDED_STARTUPINFO_PRESENT,
                                         None, str(executable.parent), ctypes.byref(startup), ctypes.byref(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            self.process = wintypes.HANDLE(info.process)
            kernel.CloseHandle(wintypes.HANDLE(info.thread))
        finally:
            kernel.DeleteProcThreadAttributeList(storage)

    def stop(self):
        if self.process is None:
            return
        if self.running:
            if not self.kernel.TerminateProcess(self.process, 0):
                error = ctypes.get_last_error()
                if self.running:
                    raise ctypes.WinError(error)
            if self.kernel.WaitForSingleObject(self.process, 8000) != WAIT_OBJECT_0:
                raise OSError("等待 ShareX 退出超时，请稍后重试。")
        self.kernel.CloseHandle(self.process)
        self.process = None

    def close(self):
        try:
            self.stop()
        finally:
            self.kernel.CloseHandle(self.handle)
            if self.process is not None:
                self.kernel.CloseHandle(self.process)
                self.process = None
