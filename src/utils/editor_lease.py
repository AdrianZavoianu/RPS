"""Editor lease on a data root: standalone starts share it, a SAS project session holds it alone.

The OS releases the lock with its process, so a crashed editor never leaves a data root busy.
"""

from __future__ import annotations

from pathlib import Path
import sys

LEASE_FILE = ".rps-editor.lock"


class EditorBusy(RuntimeError):
    """Another RPS editor holds the data root in a conflicting mode."""


def _lock(handle, exclusive: bool) -> None:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        import msvcrt

        class Overlapped(ctypes.Structure):
            _fields_ = [
                ("Internal", ctypes.c_void_p),
                ("InternalHigh", ctypes.c_void_p),
                ("Offset", wintypes.DWORD),
                ("OffsetHigh", wintypes.DWORD),
                ("hEvent", wintypes.HANDLE),
            ]

        lock_file = ctypes.WinDLL("kernel32", use_last_error=True).LockFileEx
        lock_file.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.POINTER(Overlapped),
        ]
        lock_file.restype = wintypes.BOOL
        fail_immediately, exclusive_lock = 0x1, 0x2
        flags = fail_immediately | (exclusive_lock if exclusive else 0)
        overlapped = Overlapped()
        if not lock_file(msvcrt.get_osfhandle(handle.fileno()), flags, 0, 1, 0, overlapped):
            code = ctypes.get_last_error()
            if code == 33:  # ERROR_LOCK_VIOLATION
                raise BlockingIOError(code, "lock held")
            raise ctypes.WinError(code)
    else:
        import fcntl

        fcntl.flock(handle, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)


class EditorLease:
    """Held until `release` or process exit."""

    def __init__(self, data_root: Path, *, exclusive: bool):
        root = Path(data_root).resolve(strict=True)
        self.path = root / LEASE_FILE
        self.exclusive = exclusive
        self._handle = self.path.open("a+b")
        try:
            _lock(self._handle, exclusive)
        except BlockingIOError:
            self._handle.close()
            if exclusive:
                message = f"Busy - owner unknown: another RPS editor has the data root {root} open"
            else:
                message = f"A SAS project session has the RPS data root {root} open; close it first"
            raise EditorBusy(message) from None

    def release(self) -> None:
        if not self._handle.closed:
            self._handle.close()
