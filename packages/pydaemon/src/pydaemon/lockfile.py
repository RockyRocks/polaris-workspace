"""PID + port lockfile management.

Lockfile format (JSON): {"pid": <int>, "port": <int>, "started": <iso-timestamp>}
Stale lockfiles (dead PIDs) are auto-cleaned.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass
class LockInfo:
    pid: int
    port: int
    started: str


def _is_pid_alive(pid: int) -> bool:
    if os.name == "nt":
        import ctypes
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if handle:
            kernel32.CloseHandle(handle)
            return True
        return False
    else:
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True


class Lockfile:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    @property
    def path(self) -> Path:
        return self._path

    def read(self) -> LockInfo | None:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return LockInfo(pid=data["pid"], port=data["port"], started=data["started"])
        except (FileNotFoundError, json.JSONDecodeError, KeyError):
            return None

    def is_stale(self) -> bool:
        info = self.read()
        if info is None:
            return True
        return not _is_pid_alive(info.pid)

    def acquire(self, port: int) -> LockInfo:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if self._path.exists() and not self.is_stale():
            existing = self.read()
            raise RuntimeError(
                f"Daemon already running (pid={existing.pid}, port={existing.port})"  # type: ignore
            )
        info = LockInfo(
            pid=os.getpid(),
            port=port,
            started=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        )
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps({"pid": info.pid, "port": info.port, "started": info.started}),
            encoding="utf-8",
        )
        tmp.replace(self._path)
        return info

    def release(self) -> None:
        try:
            info = self.read()
            if info and info.pid == os.getpid():
                self._path.unlink(missing_ok=True)
        except OSError:
            pass

    def clean_stale(self) -> bool:
        if self._path.exists() and self.is_stale():
            try:
                self._path.unlink(missing_ok=True)
                return True
            except OSError:
                pass
        return False
