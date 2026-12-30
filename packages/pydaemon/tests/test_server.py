"""Tests for DaemonServer lifecycle and request dispatch."""

import asyncio
from typing import Any

import pytest

from pydaemon.client import DaemonClient
from pydaemon.config import DaemonConfig
from pydaemon.server import DaemonServer
from pydaemon.service import IDaemonService


class EchoService(IDaemonService):
    @property
    def namespace(self) -> str:
        return "echo"

    async def handle(self, method: str, params: dict[str, Any]) -> Any:
        if method == "say":
            return {"echoed": params.get("message", "")}
        if method == "fail":
            raise ValueError("intentional failure")
        return {"method": method, "params": params}

    async def start(self) -> None:
        self.started = True

    async def stop(self) -> None:
        self.stopped = True


@pytest.fixture
async def server_and_port(tmp_path):
    config = DaemonConfig(grace_period_seconds=0, log_level="DEBUG")
    server = DaemonServer(root=str(tmp_path), config_dir=".test-daemon", config=config)
    echo = EchoService()
    server.register(echo)
    port = await server.start(port=0)

    yield server, port, echo

    await server.shutdown()


@pytest.mark.asyncio
async def test_server_starts_and_responds_to_ping(server_and_port):
    server, port, echo = server_and_port
    assert port > 0
    assert echo.started

    client = DaemonClient("127.0.0.1", port)
    await client.connect()
    assert await client.ping()
    await client.close()


@pytest.mark.asyncio
async def test_service_dispatch(server_and_port):
    server, port, _ = server_and_port
    client = DaemonClient("127.0.0.1", port)
    await client.connect()

    result = await client.call("echo.say", {"message": "hello"})
    assert result == {"echoed": "hello"}
    await client.close()


@pytest.mark.asyncio
async def test_daemon_status(server_and_port):
    server, port, _ = server_and_port
    client = DaemonClient("127.0.0.1", port)
    await client.connect()

    result = await client.call("daemon.status")
    assert "pid" in result
    assert "uptime_seconds" in result
    assert result["request_count"] >= 1
    await client.close()


@pytest.mark.asyncio
async def test_daemon_list_services(server_and_port):
    server, port, _ = server_and_port
    client = DaemonClient("127.0.0.1", port)
    await client.connect()

    result = await client.call("daemon.list_services")
    assert any(s["namespace"] == "echo" for s in result)
    await client.close()


@pytest.mark.asyncio
async def test_unknown_method_returns_error(server_and_port):
    server, port, _ = server_and_port
    client = DaemonClient("127.0.0.1", port)
    await client.connect()

    with pytest.raises(RuntimeError, match="Unknown method"):
        await client.call("nonexistent.method")
    await client.close()


@pytest.mark.asyncio
async def test_service_error_returns_internal_error(server_and_port):
    server, port, _ = server_and_port
    client = DaemonClient("127.0.0.1", port)
    await client.connect()

    with pytest.raises(RuntimeError, match="intentional failure"):
        await client.call("echo.fail")
    await client.close()


@pytest.mark.asyncio
async def test_multiple_clients(server_and_port):
    server, port, _ = server_and_port

    async def make_call(msg: str) -> str:
        client = DaemonClient("127.0.0.1", port)
        await client.connect()
        result = await client.call("echo.say", {"message": msg})
        await client.close()
        return result["echoed"]

    results = await asyncio.gather(
        make_call("a"), make_call("b"), make_call("c")
    )
    assert sorted(results) == ["a", "b", "c"]
