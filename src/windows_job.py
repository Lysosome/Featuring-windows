"""Windows job object, so ending a conversion also ends the processes it started."""
import ctypes
from ctypes import wintypes

KILL_ON_CLOSE = 0x2000
EXTENDED_LIMITS = 9


class _Basic(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD)]


class _Extended(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _Basic),
                ("IoInfo", ctypes.c_uint64 * 6),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t)]


_api = ctypes.WinDLL("kernel32", use_last_error=True)
_api.CreateJobObjectW.restype = wintypes.HANDLE
_api.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
_api.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
_api.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
_api.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]


class Job:
    """Windows closes the handle when this process ends, however it ends, which kills the job."""

    def __init__(self):
        self.handle = _api.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = _Extended()
        limits.BasicLimitInformation.LimitFlags = KILL_ON_CLOSE
        if not _api.SetInformationJobObject(self.handle, EXTENDED_LIMITS,
                                            ctypes.byref(limits), ctypes.sizeof(limits)):
            raise ctypes.WinError(ctypes.get_last_error())

    def add(self, process):
        if not _api.AssignProcessToJobObject(self.handle, int(process._handle)):
            raise ctypes.WinError(ctypes.get_last_error())

    def terminate(self):
        _api.TerminateJobObject(self.handle, 130)
