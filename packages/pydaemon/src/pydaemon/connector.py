"""DaemonConnector: find a running daemon or auto-start one."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path

from pydaemon.client import DaemonClient
from pydaemon.config import DaemonConfig
from pydaemon.lockfile import Lockfile
from pydaemon.logging import get_logger

log = get_logger("connector")


class DaemonConnector:
    """Find an existing daemon via lockfile, or spawn one and connect."""

    @staticmethod
    async def connect(
        root: str,
        config_dir: str = ".polaris",
        config: DaemonConfig | None = None,
        daemon_module: str | None = None,
        start_timeout: float = 10.0,
    ) -> DaemonClient:
        cfg = config or DaemonConfig()
        abs_root = os.path.abspath(root)
        abs_config_dir = os.path.join(abs_root, config_dir)
        lockfile_path = os.path.join(abs_config_dir, cfg.lockfile_name)
        lockfile = Lockfile(lockfile_path)

        client = await DaemonConnector._try_existing(lockfile, cfg)
        if client:
            return client

        lockfile.clean_stale()
        await DaemonConnector._spawn_daemon(abs_root, config_dir, daemon_module)

        client = await DaemonConnector._wait_for_daemon(
            lockfile, cfg, timeout=start_timeout
        )
        if client:
            return client

        raise RuntimeError("Failed to connect to daemon after starting it")

    @staticmethod
    async def _try_existing(lockfile: Lockfile, config: DaemonConfig) -> DaemonClient | None:
        info = lockfile.read()
        if info is None or lockfile.is_stale():
            return None

        client = DaemonClient(config.host, info.port)
        try:
            await client.connect()
            if await client.ping():
                log.debug("Connected to existing daemon on port %d", info.port)
                return client
        except (ConnectionRefusedError, OSError, RuntimeError):
            pass

        await client.close()
        return None

    @staticmethod
    async def _spawn_daemon(
        root: str, config_dir: str, daemon_module: str | None
    ) -> None:
        module = daemon_module or "polaris.cli"
        python = sys.executable
        cmd = [python, "-m", module, "daemon", "start", "--root", root, "--config-dir", config_dir]

        log.info("Spawning daemon: %s", " ".join(cmd))
        kwargs: dict = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if os.name == "nt":
            CREATE_NEW_PROCESS_GROUP = 0x00000200
            DETACHED_PROCESS = 0x00000008
            kwargs["creationflags"] = CREATE_NEW_PROCESS_GROUP | DETACHED_PROCESS
        else:
            kwargs["start_new_session"] = True

        subprocess.Popen(cmd, **kwargs)

    @staticmethod
    async def _wait_for_daemon(
        lockfile: Lockfile,
        config: DaemonConfig,
        timeout: float,
    ) -> DaemonClient | None:
        deadline = asyncio.get_event_loop().time() + timeout
        while asyncio.get_event_loop().time() < deadline:
            info = lockfile.read()
            if info and not lockfile.is_stale():
                client = DaemonClient(config.host, info.port)
                try:
                    await client.connect()
                    if await client.ping():
                        log.info("Connected to newly started daemon on port %d", info.port)
                        return client
                except (ConnectionRefusedError, OSError, RuntimeError):
                    pass
                await client.close()
            await asyncio.sleep(0.25)
        return None
