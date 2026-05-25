"""Grace-period shutdown and signal handling."""

from __future__ import annotations

import asyncio
import signal
from typing import Callable, Awaitable

from pydaemon.logging import get_logger

log = get_logger("lifecycle")


class GracePeriod:
    """Starts a countdown when the last client disconnects.
    Cancels the countdown when a new client connects.
    Calls the shutdown callback when the countdown expires."""

    def __init__(
        self,
        seconds: float,
        shutdown_callback: Callable[[], Awaitable[None]],
    ) -> None:
        self._seconds = seconds
        self._shutdown_callback = shutdown_callback
        self._timer: asyncio.TimerHandle | None = None
        self._task: asyncio.Task[None] | None = None
        self._client_count = 0

    def client_connected(self) -> None:
        self._client_count += 1
        self._cancel_timer()

    def client_disconnected(self) -> None:
        self._client_count = max(0, self._client_count - 1)
        if self._client_count == 0:
            self._start_timer()

    @property
    def active_clients(self) -> int:
        return self._client_count

    def _start_timer(self) -> None:
        self._cancel_timer()
        if self._seconds <= 0:
            return
        log.info("No clients connected. Shutdown in %.0fs", self._seconds)
        loop = asyncio.get_event_loop()
        self._task = loop.create_task(self._countdown())

    def _cancel_timer(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            self._task = None

    async def _countdown(self) -> None:
        try:
            await asyncio.sleep(self._seconds)
            if self._client_count == 0:
                log.info("Grace period expired. Shutting down.")
                await self._shutdown_callback()
        except asyncio.CancelledError:
            log.debug("Grace period cancelled (client reconnected)")


def install_signal_handlers(shutdown_callback: Callable[[], Awaitable[None]]) -> None:
    loop = asyncio.get_event_loop()

    def _handler(sig: signal.Signals) -> None:
        log.info("Received %s, initiating shutdown", sig.name)
        loop.create_task(shutdown_callback())

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _handler, sig)
        except NotImplementedError:
            # Windows doesn't support add_signal_handler for all signals
            pass
