"""What the system says about a process: when it was started, and its command line.

Asked of the kernel, never of `ps`: on macOS that is setuid root, and a sandbox such as nono runs no setuid program.
Each answer is empty when the system cannot say, or there is no such process."""

from __future__ import annotations

import ctypes
import os
import struct
import sys
import time
from pathlib import Path

PROC = Path("/proc")  # Linux
CTL_KERN, KERN_PROC, KERN_PROC_PID, KERN_PROCARGS2 = 1, 14, 1, 49  # macOS, <sys/sysctl.h>


def _linux_started(pid: int) -> int | None:
    # "pid (name) state ...": the name may hold anything, so count from its end; the start, field 22, is in ticks since boot
    ticks = int((PROC / str(pid) / "stat").read_bytes().rpartition(b")")[2].split()[19])
    boot = next(int(ln.split()[1]) for ln in (PROC / "stat").read_text().splitlines() if ln.startswith("btime "))
    return boot + ticks // os.sysconf("SC_CLK_TCK")


def _linux_argv(pid: int) -> list[bytes]:
    return (PROC / str(pid) / "cmdline").read_bytes().removesuffix(b"\0").split(b"\0")


def _sysctl(*mib: int) -> bytes:
    libc = ctypes.CDLL(None, use_errno=True)
    name, size = (ctypes.c_int * len(mib))(*mib), ctypes.c_size_t(0)
    if libc.sysctl(name, len(mib), None, ctypes.byref(size), None, 0):
        raise OSError(ctypes.get_errno(), "sysctl")
    said = ctypes.create_string_buffer(size.value)
    if libc.sysctl(name, len(mib), said, ctypes.byref(size), None, 0):
        raise OSError(ctypes.get_errno(), "sysctl")
    return said.raw[:size.value]


def _mac_started(pid: int) -> int | None:
    said = _sysctl(CTL_KERN, KERN_PROC, KERN_PROC_PID, pid)  # a struct kinfo_proc, which begins with the start's seconds
    return struct.unpack_from("l", said)[0] if said else None


def _mac_argv(pid: int) -> list[bytes]:
    # argc, the program's path, zeros up to a boundary, then the arguments and after them the environment
    said = _sysctl(CTL_KERN, KERN_PROCARGS2, pid)
    (argc,), rest = struct.unpack_from("i", said), said[struct.calcsize("i"):]
    return rest.partition(b"\0")[2].lstrip(b"\0").split(b"\0")[:argc]


_started, _argv = (_mac_started, _mac_argv) if sys.platform == "darwin" else (_linux_started, _linux_argv)


def started_of(pid: int) -> str:
    """When the process was started, in UTC and written as `ps -o lstart=` does: `Fri Jan  1 12:00:00 2027`."""
    try:
        at = _started(pid)
    except (OSError, ValueError, IndexError, StopIteration, struct.error):
        return ""
    return "" if at is None else time.strftime("%a %b %e %H:%M:%S %Y", time.gmtime(at))


def args_of(pid: int) -> str:
    """The command line, its words separated by a space."""
    try:
        return b" ".join(_argv(pid)).decode(errors="surrogateescape").strip()
    except (OSError, struct.error):
        return ""
