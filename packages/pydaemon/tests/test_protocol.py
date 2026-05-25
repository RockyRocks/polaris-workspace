"""Tests for JSON-RPC 2.0 protocol framing."""

import asyncio
import json
import struct

import pytest

from pydaemon.protocol import (
    HEADER_SIZE,
    JsonRpcRequest,
    JsonRpcResponse,
    encode_message,
    read_message,
    write_message,
)


class TestJsonRpcRequest:
    def test_to_dict_minimal(self):
        req = JsonRpcRequest(method="test.hello")
        d = req.to_dict()
        assert d == {"jsonrpc": "2.0", "method": "test.hello"}

    def test_to_dict_with_params_and_id(self):
        req = JsonRpcRequest(method="test.hello", params={"name": "world"}, id=1)
        d = req.to_dict()
        assert d == {
            "jsonrpc": "2.0",
            "method": "test.hello",
            "params": {"name": "world"},
            "id": 1,
        }


class TestJsonRpcResponse:
    def test_success_response(self):
        resp = JsonRpcResponse(id=1, result={"ok": True})
        d = resp.to_dict()
        assert d == {"jsonrpc": "2.0", "id": 1, "result": {"ok": True}}

    def test_error_response(self):
        resp = JsonRpcResponse(id=1, error={"code": -32600, "message": "Invalid"})
        d = resp.to_dict()
        assert d["error"]["code"] == -32600
        assert "result" not in d


class TestEncoding:
    def test_encode_decode_roundtrip(self):
        msg = {"jsonrpc": "2.0", "method": "test", "id": 1}
        data = encode_message(msg)
        assert len(data) > HEADER_SIZE
        (length,) = struct.unpack("!I", data[:HEADER_SIZE])
        payload = data[HEADER_SIZE:]
        assert len(payload) == length
        assert json.loads(payload) == msg


@pytest.mark.asyncio
async def test_read_write_message_roundtrip():
    msg = {"jsonrpc": "2.0", "method": "daemon.ping", "id": 42}

    reader = asyncio.StreamReader()
    data = encode_message(msg)
    reader.feed_data(data)
    reader.feed_eof()

    decoded = await read_message(reader)
    assert decoded == msg


@pytest.mark.asyncio
async def test_write_message_to_stream():
    msg = {"jsonrpc": "2.0", "result": {"pong": True}, "id": 1}

    transport = asyncio.get_event_loop().create_future()

    class FakeTransport:
        def __init__(self):
            self.data = bytearray()

        def write(self, d):
            self.data.extend(d)

        def is_closing(self):
            return False

        def get_extra_info(self, key, default=None):
            return default

    fake = FakeTransport()
    protocol = asyncio.StreamReaderProtocol(asyncio.StreamReader())
    writer = asyncio.StreamWriter(fake, protocol, asyncio.StreamReader(), asyncio.get_event_loop())

    await write_message(writer, msg)

    (length,) = struct.unpack("!I", bytes(fake.data[:HEADER_SIZE]))
    payload = json.loads(fake.data[HEADER_SIZE:].decode("utf-8"))
    assert payload == msg
