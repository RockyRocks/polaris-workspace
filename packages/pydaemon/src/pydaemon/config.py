"""Base daemon configuration."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field


@dataclass
class DaemonConfig:
    host: str = "127.0.0.1"
    port: int = 0
    port_range: tuple[int, int] = (49152, 65535)
    grace_period_seconds: float = 60.0
    log_level: str = "INFO"
    lockfile_name: str = "daemon.lock"

    def compute_port(self, project_root: str) -> int:
        """Deterministic port from project root hash, within the configured range."""
        if self.port > 0:
            return self.port
        digest = hashlib.sha256(project_root.encode("utf-8")).digest()
        value = int.from_bytes(digest[:4], "big")
        lo, hi = self.port_range
        return lo + (value % (hi - lo))
