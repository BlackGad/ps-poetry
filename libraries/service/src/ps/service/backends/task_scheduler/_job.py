import ctypes
import sys
from ctypes import wintypes
from time import monotonic, sleep

TERMINATE_AND_QUERY = 0x0008 | 0x0004
KILL_ON_JOB_CLOSE = 0x2000
BASIC_ACCOUNTING = 1
EXTENDED_LIMITS = 9
FILE_NOT_FOUND = 2
EXIT_SECONDS = 5


class _Accounting(ctypes.Structure):
    _fields_ = [("times", ctypes.c_int64 * 4), ("page_faults", wintypes.DWORD), ("total", wintypes.DWORD), ("active", wintypes.DWORD), ("terminated", wintypes.DWORD)]


class _Limits(ctypes.Structure):
    _fields_ = [
        ("times", ctypes.c_int64 * 2),
        ("flags", wintypes.DWORD),
        ("working_set", ctypes.c_size_t * 2),
        ("active_processes", wintypes.DWORD),
        ("affinity", ctypes.c_size_t),
        ("classes", wintypes.DWORD * 2),
        ("io_counters", ctypes.c_uint64 * 6),
        ("memory", ctypes.c_size_t * 4),
    ]


if sys.platform == "win32":
    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel.OpenJobObjectW.restype = wintypes.HANDLE
    _kernel.GetCurrentProcess.restype = wintypes.HANDLE

    def _check(result: int) -> int:
        if not result:
            raise ctypes.WinError(ctypes.get_last_error())
        return result

    def _job_name(service: str) -> str:
        size = wintypes.DWORD(257)
        user = ctypes.create_unicode_buffer(size.value)
        _check(ctypes.WinDLL("advapi32", use_last_error=True).GetUserNameW(user, ctypes.byref(size)))
        return f"Global\\ps-service.{user.value}.{service}"

    def join_job(service: str) -> None:
        # The handle stays open on purpose. Windows ends every process in the job when this process exits.
        job = wintypes.HANDLE(_check(_kernel.CreateJobObjectW(None, _job_name(service))))
        limits = _Limits(flags=KILL_ON_JOB_CLOSE)
        _check(_kernel.SetInformationJobObject(job, EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)))
        _check(_kernel.AssignProcessToJobObject(job, wintypes.HANDLE(_kernel.GetCurrentProcess())))

    def _active_processes(job: wintypes.HANDLE) -> int:
        accounting = _Accounting()
        _check(_kernel.QueryInformationJobObject(job, BASIC_ACCOUNTING, ctypes.byref(accounting), ctypes.sizeof(accounting), None))
        return accounting.active

    def end_job(service: str) -> None:
        handle = _kernel.OpenJobObjectW(TERMINATE_AND_QUERY, False, _job_name(service))
        if not handle and ctypes.get_last_error() == FILE_NOT_FOUND:
            return
        job = wintypes.HANDLE(_check(handle))
        try:
            _check(_kernel.TerminateJobObject(job, 1))
            deadline = monotonic() + EXIT_SECONDS
            while _active_processes(job) > 0:
                if monotonic() > deadline:
                    raise TimeoutError(f"{service} did not exit in time")
                sleep(0.05)
        finally:
            _kernel.CloseHandle(job)

else:

    def join_job(service: str) -> None:
        raise OSError(f"Cannot supervise {service} on {sys.platform}")

    def end_job(service: str) -> None:
        raise OSError(f"Cannot stop {service} on {sys.platform}")
