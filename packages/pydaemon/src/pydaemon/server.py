"""DaemonServer: asyncio TCP server with service registry and built-in health endpoints."""

from __future__ import annotations

import asyncio
import os
import time
from typing import Any

from pydaemon.config import DaemonConfig
from pydaemon.lifecycle import GracePeriod, install_signal_handlers
from pydaemon.lockfile import Lockfile
from pydaemon.logging import get_logger, setup_logging
from pydaemon.protocol import (
    INTERNAL_ERROR,
    METHOD_NOT_FOUND,
    JsonRpcError,
    JsonRpcResponse,
    read_message,
    write_message,
)
from pydaemon.service import IDaemonService, ServiceRegistry

log = get_logger("server")


class DaemonServer:
    def __init__(
        self,
        root: str,
        config_dir: str = ".polaris",
        config: DaemonConfig | None = None,
    ) -> None:
        self._root = os.path.abspath(root)
        self._config_dir = os.path.join(self._root, config_dir)
        self._config = config or DaemonConfig()
        self._registry = ServiceRegistry()
        self._server: asyncio.Server | None = None
        self._grace_period: GracePeriod | None = None
        self._lockfile: Lockfile | None = None
        self._started_at: float = 0
        self._request_count = 0
        self._shutting_down = False

    @property
    def registry(self) -> ServiceRegistry:
        return self._registry

    @property
    def port(self) -> int:
        if self._server and self._server.sockets:
            return self._server.sockets[0].getsockname()[1]
        return 0

    def register(self, service: IDaemonService) -> None:
        self._registry.register(service)

    async def start(self, port: int | None = None) -> int:
        setup_logging(self._config.log_level, "pydaemon")

        resolved_port = port or self._config.compute_port(self._root)
        lockfile_path = os.path.join(self._config_dir, self._config.lockfile_name)
        self._lockfile = Lockfile(lockfile_path)
        self._lockfile.clean_stale()

        for svc in self._registry._services.values():
            await svc.start()
            log.info("Started service: %s", svc.namespace)

        self._grace_period = GracePeriod(
            self._config.grace_period_seconds, self.shutdown
        )

        bind_port = resolved_port
        for attempt in range(10):
            try:
                self._server = await asyncio.start_server(
                    self._handle_client, self._config.host, bind_port
                )
                break
            except OSError:
                bind_port = resolved_port + attempt + 1
                if bind_port > self._config.port_range[1]:
                    bind_port = self._config.port_range[0]
        else:
            raise RuntimeError(f"Could not bind to any port near {resolved_port}")

        actual_port = self._server.sockets[0].getsockname()[1]
        self._lockfile.acquire(actual_port)
        self._started_at = time.time()

        try:
            install_signal_handlers(self.shutdown)
        except Exception:
            pass

        log.info("Daemon listening on %s:%d (root=%s)", self._config.host, actual_port, self._root)
        self._grace_period._start_timer()
        return actual_port

    async def serve_forever(self) -> None:
        if self._server is None:
            raise RuntimeError("Server not started. Call start() first.")
        async with self._server:
            await self._server.serve_forever()

    async def shutdown(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True
        log.info("Shutting down daemon...")

        for svc in self._registry._services.values():
            try:
                await svc.stop()
            except Exception:
                log.exception("Error stopping service %s", svc.namespace)

        if self._server:
            self._server.close()
            await self._server.wait_closed()

        if self._lockfile:
            self._lockfile.release()

        log.info("Daemon stopped.")

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        peer = writer.get_extra_info("peername")
        log.debug("Client connected: %s", peer)
        if self._grace_period:
            self._grace_period.client_connected()

        try:
            while True:
                try:
                    msg = await read_message(reader)
                except (asyncio.IncompleteReadError, ConnectionResetError):
                    break

                response = await self._dispatch(msg)
                if response is not None:
                    await write_message(writer, response)
        except Exception:
            log.exception("Error handling client %s", peer)
        finally:
            log.debug("Client disconnected: %s", peer)
            if self._grace_period:
                self._grace_period.client_disconnected()
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    async def _dispatch(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        req_id = msg.get("id")
        method = msg.get("method", "")
        params = msg.get("params", {})
        self._request_count += 1

        try:
            service, local_method = self._registry.resolve(method)
        except KeyError:
            if method.startswith("daemon."):
                result = self._handle_builtin(method.split(".", 1)[1])
                return JsonRpcResponse(id=req_id, result=result).to_dict()
            return JsonRpcResponse(
                id=req_id,
                error={"code": METHOD_NOT_FOUND, "message": f"Unknown method: {method}"},
            ).to_dict()

        if service is None:
            result = self._handle_builtin(local_method)
            return JsonRpcResponse(id=req_id, result=result).to_dict()

        try:
            result = await service.handle(local_method, params)
            return JsonRpcResponse(id=req_id, result=result).to_dict()
        except JsonRpcError as e:
            return JsonRpcResponse(id=req_id, error=e.to_dict()).to_dict()
        except Exception as e:
            log.exception("Error in %s.%s", service.namespace, local_method)
            return JsonRpcResponse(
                id=req_id,
                error={"code": INTERNAL_ERROR, "message": str(e)},
            ).to_dict()

    def _handle_builtin(self, method: str) -> Any:
        if method == "ping":
            return {"pong": True}
        if method == "status":
            return {
                "pid": os.getpid(),
                "root": self._root,
                "uptime_seconds": round(time.time() - self._started_at, 1),
                "request_count": self._request_count,
                "active_clients": (
                    self._grace_period.active_clients if self._grace_period else 0
                ),
                "services": self._registry.list_services(),
            }
        if method == "list_services":
            return self._registry.list_services()
        raise JsonRpcError(METHOD_NOT_FOUND, f"Unknown daemon method: {method}")
