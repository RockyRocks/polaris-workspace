# pydaemon

A standalone async TCP daemon framework for Python. Zero external dependencies — pure stdlib (asyncio, json, struct, socket).

## What It Does

pydaemon gives you a ready-made TCP server that:
- Speaks **JSON-RPC 2.0** over length-prefixed TCP
- Registers **services** by namespace and dispatches method calls to them
- Manages a **lockfile** so only one daemon runs per project
- **Auto-shuts down** after a configurable grace period when all clients disconnect
- Computes a **deterministic port** from the project root path (no config needed)

## File Structure

```
packages/pydaemon/
├── pyproject.toml
├── README.md
├── src/pydaemon/
│   ├── __init__.py        # Public exports
│   ├── config.py          # DaemonConfig dataclass
│   ├── protocol.py        # JSON-RPC 2.0 framing (encode/decode/read/write)
│   ├── service.py         # IDaemonService ABC + ServiceRegistry
│   ├── server.py          # DaemonServer (asyncio TCP server)
│   ├── client.py          # DaemonClient (async TCP client)
│   ├── connector.py       # DaemonConnector (find-or-spawn daemon)
│   ├── lockfile.py        # Lockfile (pid, port, stale detection)
│   ├── lifecycle.py       # GracePeriod + signal handlers
│   └── logging.py         # Structured logging setup
└── tests/
    ├── test_protocol.py   # 7 tests - JSON-RPC encode/decode roundtrips
    ├── test_server.py     # 7 tests - ping, dispatch, status, errors, concurrency
    ├── test_connector.py  # 2 tests - connect to running server, lockfile lifecycle
    └── test_lifecycle.py  # 4 tests - grace period trigger/cancel/disable/tracking
```

## Key Concepts

### Services

A service is any class that implements `IDaemonService`:

```python
from pydaemon import IDaemonService

class MyService(IDaemonService):
    @property
    def namespace(self) -> str:
        return "myapp"          # Methods are called as "myapp.method_name"

    async def handle(self, method: str, params: dict) -> Any:
        if method == "greet":
            return {"message": f"Hello, {params['name']}!"}
        raise ValueError(f"Unknown method: {method}")

    async def start(self) -> None:
        pass  # Called when daemon starts

    async def stop(self) -> None:
        pass  # Called when daemon stops
```

### Server

```python
from pydaemon import DaemonServer, DaemonConfig

server = DaemonServer(root="/path/to/project", config=DaemonConfig())
server.register(MyService())

# server.start() returns the port
# server.serve_forever() runs until shutdown
```

### Client

```python
from pydaemon import DaemonClient

async with DaemonClient("127.0.0.1", port) as client:
    result = await client.call("myapp.greet", {"name": "World"})
    # result == {"message": "Hello, World!"}
```

## Protocol: JSON-RPC 2.0 over TCP

Every message is framed as:

```
[4 bytes: length (big-endian uint32)] [UTF-8 JSON payload]
```

**Request:**
```json
{"jsonrpc": "2.0", "method": "myapp.greet", "params": {"name": "World"}, "id": 1}
```

**Response:**
```json
{"jsonrpc": "2.0", "result": {"message": "Hello, World!"}, "id": 1}
```

**Error:**
```json
{"jsonrpc": "2.0", "error": {"code": -32601, "message": "Method not found"}, "id": 1}
```

Max message size: 16 MB.

## Built-in Methods

Every daemon automatically has these:

| Method | Returns |
|--------|---------|
| `daemon.ping` | `{"pong": true}` |
| `daemon.status` | pid, root, uptime, request count, active clients, services |
| `daemon.list_services` | List of registered service namespaces |

## Configuration

| Field | Default | Description |
|-------|---------|-------------|
| `host` | `127.0.0.1` | Bind address |
| `port` | `0` | 0 = compute from project root hash |
| `port_range` | `(49152, 65535)` | Range for computed ports |
| `grace_period_seconds` | `60.0` | Shutdown delay after last client disconnects |
| `log_level` | `INFO` | Logging level |
| `lockfile_name` | `daemon.lock` | Lockfile filename |

## Port Computation

When port is 0, pydaemon computes a deterministic port from SHA256 of the project root path. Same project always gets the same port. If that port is taken, it tries up to 10 sequential ports.

## Tests

```bash
cd packages/pydaemon
python -m pytest tests/ -v   # 20 tests, ~1 second
```
