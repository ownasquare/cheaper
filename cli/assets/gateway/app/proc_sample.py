"""Memory, CPU and start time of one process, read from the system without starting a program.

Contract: specs/002-feature-evaluation/contracts/machine.md, "Recorder". Stdlib only.

`sample(pid)` returns {"memory_mb": float|None, "cpu_s": float|None}; `started(pid)` returns the start time in whole
seconds since 1970, or None. A figure that cannot be read is None, never 0. `MEASURE` says what `memory_mb` is.

  macOS    proc_pid_rusage (footprint, CPU) and proc_pidinfo (start time), from libproc
  Linux    /proc/<pid>/stat and statm (resident less shared), /proc/stat for the boot time
  Windows  GetProcessMemoryInfo (private bytes) and GetProcessTimes

Arguments of a process are never read.
"""
from __future__ import annotations

import ctypes
import os
import sys
from typing import Optional

MB = 1024 * 1024
MEASURE = {"darwin": "footprint", "linux": "resident_less_shared", "win32": "private_bytes"}.get(sys.platform)


def _nothing() -> dict:
    return {"memory_mb": None, "cpu_s": None}


def _valid(pid) -> bool:
    return isinstance(pid, int) and not isinstance(pid, bool) and pid > 0


# ------------------------------------------------------------------ macOS

class _RUsage(ctypes.Structure):          # struct rusage_info_v0, <sys/resource.h>
    _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [(n, ctypes.c_uint64) for n in (
        "user_time", "system_time", "pkg_idle_wkups", "interrupt_wkups", "pageins", "wired_size", "resident_size",
        "phys_footprint", "start_abstime", "exit_abstime")]


class _BSDInfo(ctypes.Structure):         # struct proc_bsdinfo, <sys/proc_info.h>
    _fields_ = [(n, ctypes.c_uint32) for n in (
        "flags", "status", "xstatus", "pid", "ppid", "uid", "gid", "ruid", "rgid", "svuid", "svgid", "rfu")] + [
        ("comm", ctypes.c_char * 16), ("name", ctypes.c_char * 32)] + [(n, ctypes.c_uint32) for n in (
            "nfiles", "pgid", "pjobc", "tdev", "tpgid")] + [("nice", ctypes.c_int32),
                                                             ("start_sec", ctypes.c_uint64), ("start_usec", ctypes.c_uint64)]


class _Darwin:
    PROC_PIDTBSDINFO = 3

    def __init__(self) -> None:
        self.lib = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
        system = ctypes.CDLL("/usr/lib/libSystem.B.dylib")

        class Timebase(ctypes.Structure):
            _fields_ = [("numer", ctypes.c_uint32), ("denom", ctypes.c_uint32)]

        tb = Timebase()
        system.mach_timebase_info(ctypes.byref(tb))
        self.ns_per_tick = tb.numer / tb.denom           # CPU times come in mach units, not nanoseconds
        self.lib.proc_pidinfo.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int]
        self.lib.proc_pid_rusage.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p]

    def sample(self, pid: int) -> dict:
        ru = _RUsage()
        if self.lib.proc_pid_rusage(pid, 0, ctypes.byref(ru)) != 0:
            return _nothing()
        return {"memory_mb": ru.phys_footprint / MB if ru.phys_footprint else None,
                "cpu_s": (ru.user_time + ru.system_time) * self.ns_per_tick / 1e9}

    def started(self, pid: int) -> Optional[int]:
        info = _BSDInfo()
        size = ctypes.sizeof(info)
        if self.lib.proc_pidinfo(pid, self.PROC_PIDTBSDINFO, 0, ctypes.byref(info), size) != size:
            return None
        return int(info.start_sec) or None


# ------------------------------------------------------------------ Linux

class _Linux:
    def __init__(self, proc_root: str = "/proc", ticks: Optional[int] = None, page: Optional[int] = None) -> None:
        self.root = proc_root
        self.ticks = ticks or os.sysconf("SC_CLK_TCK")
        self.page = page or os.sysconf("SC_PAGE_SIZE")

    def _read(self, *parts) -> Optional[str]:
        try:
            with open(os.path.join(self.root, *parts), "r", encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except OSError:
            return None

    def _stat(self, pid: int) -> Optional[list]:
        """The fields after the name, which may hold spaces and brackets: index 0 is the state."""
        text = self._read(str(pid), "stat")
        return text[text.rfind(")") + 1:].split() if text and ")" in text else None

    def sample(self, pid: int) -> dict:
        out = _nothing()
        stat = self._stat(pid)
        try:
            out["cpu_s"] = (int(stat[11]) + int(stat[12])) / self.ticks
        except (TypeError, IndexError, ValueError):
            pass
        statm = (self._read(str(pid), "statm") or "").split()
        try:
            pages = int(statm[1]) - int(statm[2])
            out["memory_mb"] = pages * self.page / MB if pages > 0 else None
        except (IndexError, ValueError):
            pass
        return out

    def started(self, pid: int) -> Optional[int]:
        stat = self._stat(pid)
        boot = next((ln.split()[1] for ln in (self._read("stat") or "").splitlines() if ln.startswith("btime ")), None)
        try:
            return int(int(boot) + int(stat[19]) / self.ticks)
        except (TypeError, IndexError, ValueError):
            return None


# ------------------------------------------------------------------ Windows

class _WindowsAPI:
    """The four system calls. Replaced by a made-up one in tests; not run on Windows by anyone yet."""
    QUERY_LIMITED = 0x1000

    def __init__(self) -> None:
        from ctypes import wintypes

        class Counters(ctypes.Structure):          # PROCESS_MEMORY_COUNTERS_EX
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [(n, ctypes.c_size_t) for n in (
                "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage", "PrivateUsage")]

        self.Counters, self.wt = Counters, wintypes
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.psapi = ctypes.WinDLL("psapi", use_last_error=True)
        self.kernel32.OpenProcess.restype = wintypes.HANDLE
        self.kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.c_void_p] * 4
        self.psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]

    def open(self, pid: int):
        return self.kernel32.OpenProcess(self.QUERY_LIMITED, False, pid) or None

    def private_bytes(self, handle) -> Optional[int]:
        c = self.Counters()
        c.cb = ctypes.sizeof(c)
        return int(c.PrivateUsage) if self.psapi.GetProcessMemoryInfo(handle, ctypes.byref(c), c.cb) else None

    def times(self, handle):
        """(creation, kernel, user) in 100 ns units, the creation since 1601; or None."""
        ft = [self.wt.FILETIME() for _ in range(4)]
        if not self.kernel32.GetProcessTimes(handle, *[ctypes.byref(f) for f in ft]):
            return None
        value = [(f.dwHighDateTime << 32) | f.dwLowDateTime for f in ft]
        return value[0], value[2], value[3]

    def close(self, handle) -> None:
        self.kernel32.CloseHandle(handle)


class _Windows:
    EPOCH_1601 = 11644473600

    def __init__(self, api=None) -> None:
        self.api = api or _WindowsAPI()

    def _read(self, pid: int):
        handle = self.api.open(pid)
        if not handle:
            return None, None
        try:
            return self.api.private_bytes(handle), self.api.times(handle)
        finally:
            self.api.close(handle)

    def sample(self, pid: int) -> dict:
        private, times = self._read(pid)
        return {"memory_mb": private / MB if private else None,
                "cpu_s": (times[1] + times[2]) / 1e7 if times else None}

    def started(self, pid: int) -> Optional[int]:
        times = self._read(pid)[1]
        return int(times[0] / 1e7 - self.EPOCH_1601) if times and times[0] else None


# ------------------------------------------------------------------ the two calls

_backend = None


def _system():
    """The reader of this computer, made on first use so an import loads no library. None where there is none."""
    global _backend
    if _backend is None:
        make = {"darwin": _Darwin, "linux": _Linux, "win32": _Windows}.get(sys.platform)
        _backend = make() if make else False
    return _backend or None


def sample(pid: int) -> dict:
    try:
        reader = _system()
        return reader.sample(pid) if reader and _valid(pid) else _nothing()
    except Exception:
        return _nothing()


def started(pid: int) -> Optional[int]:
    try:
        reader = _system()
        return reader.started(pid) if reader and _valid(pid) else None
    except Exception:
        return None
