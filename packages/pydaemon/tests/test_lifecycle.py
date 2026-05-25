"""Tests for grace-period shutdown and lifecycle management."""

import asyncio
from typing import Any
from unittest.mock import AsyncMock

import pytest

from pydaemon.lifecycle import GracePeriod


@pytest.mark.asyncio
async def test_grace_period_triggers_shutdown():
    shutdown_called = asyncio.Event()

    async def on_shutdown():
        shutdown_called.set()

    gp = GracePeriod(seconds=0.1, shutdown_callback=on_shutdown)

    gp.client_connected()
    gp.client_disconnected()

    await asyncio.wait_for(shutdown_called.wait(), timeout=2.0)
    assert shutdown_called.is_set()


@pytest.mark.asyncio
async def test_grace_period_cancelled_by_reconnect():
    shutdown_mock = AsyncMock()
    gp = GracePeriod(seconds=0.3, shutdown_callback=shutdown_mock)

    gp.client_connected()
    gp.client_disconnected()
    await asyncio.sleep(0.1)
    gp.client_connected()
    await asyncio.sleep(0.4)

    shutdown_mock.assert_not_called()
    gp.client_disconnected()


@pytest.mark.asyncio
async def test_grace_period_no_timer_when_disabled():
    shutdown_mock = AsyncMock()
    gp = GracePeriod(seconds=0, shutdown_callback=shutdown_mock)

    gp.client_connected()
    gp.client_disconnected()
    await asyncio.sleep(0.2)

    shutdown_mock.assert_not_called()


@pytest.mark.asyncio
async def test_grace_period_tracks_client_count():
    gp = GracePeriod(seconds=60, shutdown_callback=AsyncMock())

    assert gp.active_clients == 0
    gp.client_connected()
    gp.client_connected()
    assert gp.active_clients == 2
    gp.client_disconnected()
    assert gp.active_clients == 1
    gp.client_disconnected()
    assert gp.active_clients == 0
