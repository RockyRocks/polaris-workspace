"""DaemonClient: thin async TCP client for JSON-RPC communication."""

from __future__ import annotations

import asyncio
import itertools
from typing import Any

from pydaemon.protocol import (
    JsonRpcRequest,
    read_message,
    write_message,
)


class DaemonClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 0) -> None:
        self._host = host
        self._port = port
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._id_counter = itertools.count(1)
        self._connected = False

    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def port(self) -> int:
        return self._port

    async def connect(self, host: str | None = None, port: int | None = None) -> None:
        h = host or self._host
        p = port or self._port
        self._reader, self._writer = await asyncio.open_connection(h, p)
        self._host = h
        self._port = p
        self._connected = True

    async def call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        if not self._connected or self._writer is None or self._reader is None:
            raise RuntimeError("Not connected. Call connect() first.")

        req_id = next(self._id_counter)
        request = JsonRpcRequest(method=method, params=params or {}, id=req_id)
        await write_message(self._writer, request.to_dict())
        response = await read_message(self._reader)

        if "error" in response and response["error"] is not None:
            err = response["error"]
            raise RuntimeError(f"RPC error {err.get('code')}: {err.get('message')}")

        return response.get("result")

    async def ping(self) -> bool:
        try:
            result = await self.call("daemon.ping")
            return result.get("pong", False) if isinstance(result, dict) else False
        except Exception:
            return False

    async def close(self) -> None:
        if self._writer:
            self._writer.close()
            try:
                await self._writer.wait_closed()
            except Exception:
                pass
        self._connected = False
        self._reader = None
        self._writer = None

    async def __aenter__(self) -> DaemonClient:
        if not self._connected:
            await self.connect()
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()
