"""Tests for DaemonConnector auto-start behavior."""

import asyncio
import os
from typing import Any

import pytest

from pydaemon.client import DaemonClient
from pydaemon.config import DaemonConfig
from pydaemon.lockfile import Lockfile
from pydaemon.server import DaemonServer
from pydaemon.service import IDaemonService


class PingService(IDaemonService):
    @property
    def namespace(self) -> str:
        return "test"

    async def handle(self, method: str, params: dict[str, Any]) -> Any:
        return {"ok": True}


@pytest.mark.asyncio
async def test_connector_connects_to_running_server(tmp_path):
    config = DaemonConfig(grace_period_seconds=0, log_level="DEBUG")
    config_dir = ".test-connector"
    server = DaemonServer(root=str(tmp_path), config_dir=config_dir, config=config)
    server.register(PingService())
    port = await server.start(port=0)

    try:
        lockfile_path = os.path.join(str(tmp_path), config_dir, config.lockfile_name)
        lockfile = Lockfile(lockfile_path)
        info = lockfile.read()
        assert info is not None
        assert info.port == port

        client = DaemonClient("127.0.0.1", port)
        await client.connect()
        assert await client.ping()

        result = await client.call("test.handle", {})
        assert result == {"ok": True}
        await client.close()
    finally:
        await server.shutdown()


@pytest.mark.asyncio
async def test_lockfile_lifecycle(tmp_path):
    config = DaemonConfig(grace_period_seconds=0)
    config_dir = ".test-lock"
    server = DaemonServer(root=str(tmp_path), config_dir=config_dir, config=config)
    server.register(PingService())
    port = await server.start(port=0)

    lockfile_path = os.path.join(str(tmp_path), config_dir, config.lockfile_name)
    lockfile = Lockfile(lockfile_path)

    info = lockfile.read()
    assert info is not None
    assert info.pid == os.getpid()
    assert info.port == port
    assert not lockfile.is_stale()

    await server.shutdown()
    assert not os.path.exists(lockfile_path)
