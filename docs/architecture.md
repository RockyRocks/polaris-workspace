# Polaris Architecture Reference

> This document is designed to give an LLM or developer full context on the Polaris codebase in a single read. Every file, interface, schema, and data flow is documented here.

## Overview

Polaris is a **multi-language code indexer** that:
1. Parses source files into ASTs using **tree-sitter**
2. Extracts structured data (symbols, calls, inheritance, imports) via language-specific indexers
3. Stores everything in **SQLite** (WAL mode)
4. Exposes **13 query methods** via a `QueryService`
5. Optionally runs as a **TCP daemon** (via pydaemon) speaking JSON-RPC 2.0

It lives in a monorepo with two Python packages:
- **pydaemon** — generic async TCP daemon framework (zero deps)
- **polaris** — the indexing engine (depends on pydaemon + tree-sitter)

---

## Package: pydaemon

**Location:** `packages/pydaemon/`
**Dependencies:** None (pure Python stdlib)
**Purpose:** Reusable async TCP server with service registration, lockfile management, and auto-shutdown.

### Files

| File | Purpose |
|------|---------|
| `src/pydaemon/__init__.py` | Exports: `IDaemonService`, `ServiceRegistry`, `DaemonServer`, `DaemonClient`, `DaemonConnector`, `DaemonConfig` |
| `src/pydaemon/protocol.py` | JSON-RPC 2.0 message framing. `encode_message(data) -> bytes`, `read_message(reader) -> dict`, `write_message(writer, data)`. Uses 4-byte big-endian length prefix. Max 16 MB. Dataclasses: `JsonRpcRequest`, `JsonRpcResponse`, `JsonRpcError`. |
| `src/pydaemon/service.py` | `IDaemonService` ABC with: `namespace` property, `handle(method, params)` async method, `start()`, `stop()`. `ServiceRegistry` stores services by namespace, resolves `"namespace.method"` to `(service, method)`. |
| `src/pydaemon/server.py` | `DaemonServer` — asyncio TCP server. Registers services, handles connections, dispatches JSON-RPC calls. Built-in methods: `daemon.ping`, `daemon.status`, `daemon.list_services`. Tries up to 10 ports if computed port is taken. Manages lockfile. |
| `src/pydaemon/client.py` | `DaemonClient` — async TCP client. `call(method, params) -> result`. Auto-incrementing request IDs. Context manager (`async with`). |
| `src/pydaemon/connector.py` | `DaemonConnector.connect()` — static method. Reads lockfile to find running daemon. If none, spawns a new daemon process (detached on Windows). Polls until ready. |
| `src/pydaemon/lockfile.py` | JSON lockfile with `pid`, `port`, `started`. Stale detection via OS process check (`ctypes.windll.kernel32.OpenProcess` on Windows, `os.kill(pid, 0)` on Unix). Atomic write via temp file + rename. |
| `src/pydaemon/lifecycle.py` | `GracePeriod` — starts countdown when last client disconnects, cancels when new client connects. `install_signal_handlers` for SIGINT/SIGTERM. |
| `src/pydaemon/config.py` | `DaemonConfig` dataclass. `compute_port(root)` uses SHA256 of project root → deterministic port in range 49152–65535. |
| `src/pydaemon/logging.py` | `setup_logging(level)`, `get_logger(name)`. Structured format with timestamps. |

### Protocol Wire Format

```
┌──────────────────┬──────────────────────────────┐
│ 4 bytes (uint32) │ UTF-8 JSON payload           │
│ message length   │ (JSON-RPC 2.0 request/resp)  │
└──────────────────┴──────────────────────────────┘
```

### JSON-RPC Error Codes

| Code | Meaning |
|------|---------|
| -32700 | Parse error |
| -32600 | Invalid request |
| -32601 | Method not found |
| -32602 | Invalid params |
| -32603 | Internal error |

### Tests (20)

| File | Count | What It Tests |
|------|-------|---------------|
| `test_protocol.py` | 7 | Encode/decode roundtrips, request/response serialization |
| `test_server.py` | 7 | Ping, service dispatch, status, list_services, unknown method, service error, concurrent clients |
| `test_connector.py` | 2 | Connect to running server, lockfile acquire/release |
| `test_lifecycle.py` | 4 | Grace period trigger, cancel, disabled, client count tracking |

---

## Package: polaris

**Location:** `packages/polaris/`
**Dependencies:** `pydaemon`, `tree-sitter==0.21.3`, `tree-sitter-languages>=1.10`, `click>=8.0`, `watchdog>=3.0`
**Purpose:** Multi-language code indexer with SQLite storage and query API.

### Files

| File | Purpose |
|------|---------|
| `src/polaris/__init__.py` | Package marker |
| `src/polaris/__main__.py` | Entry point for `python -m polaris` |
| `src/polaris/cli.py` | CLI with 4 commands: `init`, `index`, `query`, `daemon`. `_build_registry()` registers all language indexers. |
| `src/polaris/config.py` | `PolarisConfig` dataclass. `find_config()` walks up from cwd looking for `.polaris/config.json`. `init_config_dir()` creates it. |

#### Parsing Layer

| File | Purpose |
|------|---------|
| `src/polaris/parsing/base.py` | `LanguageIndexer` ABC: `language_name`, `file_extensions`, `index_file(filepath, source, tree) -> FileParseResult`. `LanguageRegistry`: register/lookup indexers by name or extension. |
| `src/polaris/parsing/grammar_loader.py` | `get_parser(language) -> Parser`, `parse_source(language, source) -> Tree`, `detect_language(extension) -> str`. Maps extensions to tree-sitter language names. |
| `src/polaris/parsing/python_indexer.py` | **PythonIndexer** — walks Python AST. Handles: `function_definition`, `class_definition`, `decorated_definition`, `import_statement`, `import_from_statement`, `call`. Extracts decorators, docstrings. Qualified names use `.` separator. |
| `src/polaris/parsing/cpp_indexer.py` | **CppIndexer** — walks C++ AST. Handles: `preproc_include`, `namespace_definition`, `class_specifier`, `struct_specifier`, `function_definition`, `template_declaration`, `enum_specifier`, `type_definition`, `alias_declaration`, `declaration`, `linkage_specification`. Tracks access specifiers. Qualified names use `::` separator. |

#### Storage Layer

| File | Purpose |
|------|---------|
| `src/polaris/storage/schema.py` | SQL DDL for 8 tables + 14 indexes. `create_schema(conn)`, `create_indexes(conn)`, `drop_indexes(conn)`, `get_schema_version(conn)`. |
| `src/polaris/storage/db.py` | `PolarisDb` — SQLite wrapper. WAL mode, foreign keys, `bulk_mode()` context manager (drops indexes → batch writes → recreates indexes). `delete_file_data(file_id)`, `clear_all()`. |
| `src/polaris/storage/writer.py` | Data record dataclasses + `SymbolWriter`. `write_file_result(result)` inserts/replaces all data for one file. `write_batch(results)` wraps multiple in bulk mode. `compute_content_hash(filepath)`. |
| `src/polaris/storage/query.py` | `QueryService` — 13 read-only query methods against the SQLite database. All return `list[dict]` or `dict`. |

#### Services Layer

| File | Purpose |
|------|---------|
| `src/polaris/services/query_service.py` | `PolarisQueryDaemonService(IDaemonService)` — namespace `"polaris"`. DISPATCH_MAP routes 13 method names to QueryService calls. Bridge between pydaemon and polaris. |

### Data Flow

```
Source File (.py, .cpp, .h, ...)
    │
    ▼
grammar_loader.parse_source(language, source_bytes)
    │
    ▼
tree-sitter AST (Tree object)
    │
    ▼
LanguageIndexer.index_file(filepath, source, tree)
    │  (PythonIndexer or CppIndexer walks the AST)
    ▼
FileParseResult
    ├── FileRecord       (path, language, size, mtime, hash)
    ├── SymbolRecord[]   (functions, classes, methods, fields, ...)
    ├── InheritanceRecord[] (base/derived relationships)
    ├── CallRecord[]     (caller → callee edges)
    ├── ImportRecord[]   (import/include statements)
    └── ParseErrorRecord[] (syntax errors)
    │
    ▼
SymbolWriter.write_file_result(result)
    │  (INSERT INTO symbols, calls, inheritance, imports, ...)
    ▼
SQLite Database (.polaris/index.db)
    │
    ▼
QueryService.get_definition("MyClass")
    │  (SELECT ... FROM symbols JOIN files ...)
    ▼
[{"name": "MyClass", "kind": "class", "line": 10, "path": "main.cpp", ...}]
```

### SQLite Schema (8 Tables)

```sql
-- Key-value metadata (schema version)
metadata(key TEXT PK, value TEXT)

-- Indexed source files
files(id INTEGER PK, path TEXT UNIQUE, mtime REAL, size INT, language TEXT, content_hash TEXT)

-- Code symbols (functions, classes, methods, fields, etc.)
symbols(id INTEGER PK, file_id INT FK, name TEXT, kind TEXT, line INT, col INT,
        end_line INT, parent_name TEXT, signature TEXT, access TEXT, doc_comment TEXT)

-- Class inheritance relationships
inheritance(id INTEGER PK, file_id INT FK, derived_name TEXT, base_name TEXT, access TEXT)

-- Function call edges
calls(id INTEGER PK, file_id INT FK, caller_name TEXT, callee_name TEXT,
      caller_line INT, call_line INT, call_col INT, callee_expr TEXT)

-- Import/include statements
imports(id INTEGER PK, file_id INT FK, module TEXT, name TEXT, alias TEXT, line INT)

-- Semantic embeddings (reserved for Phase 9)
embeddings(id INTEGER PK, file_id INT FK, symbol_id INT FK,
           chunk_text TEXT, chunk_start INT, chunk_end INT, embedding BLOB, model_name TEXT)

-- Syntax errors found during parsing
parse_errors(id INTEGER PK, file_id INT FK, line INT, col INT, snippet TEXT)
```

All `file_id` foreign keys CASCADE on delete — removing a file removes all its data.

**Indexes:** `idx_symbols_name`, `idx_symbols_kind`, `idx_symbols_file`, `idx_symbols_parent`, `idx_inheritance_derived`, `idx_inheritance_base`, `idx_calls_caller`, `idx_calls_callee`, `idx_imports_module`, `idx_imports_file`, `idx_embeddings_file`, `idx_embeddings_symbol`, `idx_files_path`, `idx_files_language`

### QueryService Methods (13)

| # | Method | Required | Optional | Returns |
|---|--------|----------|----------|---------|
| 1 | `get_index_status()` | — | — | `{files: int, symbols: int, languages: [str]}` |
| 2 | `get_definition(symbol)` | `symbol` | `language` | Symbol definitions with file path |
| 3 | `get_class_methods(class_name)` | `class_name` | `filter_`, `language` | Methods/functions in a class |
| 4 | `get_class_fields(class_name)` | `class_name` | `filter_`, `language` | Fields/variables in a class |
| 5 | `get_callers(function)` | `function` | `file_filter`, `language` | All callers of a function |
| 6 | `get_callees(function)` | `function` | `filter_`, `language` | All functions called by a function |
| 7 | `get_implementations(method)` | `method` | `class_filter`, `language` | All implementations of a method name |
| 8 | `get_base_classes(class_name)` | `class_name` | `language` | Parent classes |
| 9 | `get_derived_classes(class_name)` | `class_name` | `filter_`, `language` | Subclasses |
| 10 | `get_symbols(pattern)` | `pattern` | `language` | Wildcard search (`*` → SQL `%`) |
| 11 | `get_importers(module)` | `module` | `filter_`, `language` | Files importing a module |
| 12 | `get_file_symbols(file)` | `file` | `filter_` | All symbols in a file |
| 13 | `get_file_imports(file)` | `file` | `filter_` | All imports in a file |

### Symbol Kinds by Language

**Python:** `function`, `method`, `class`, `property`

**C++:** `function`, `method`, `class`, `field`, `constructor`, `destructor`, `namespace`, `enum`, `enum class`, `enumerator`, `typedef`, `variable`

### Qualified Name Conventions

- **Python:** dot-separated — `OuterClass.InnerClass.method`
- **C++:** double-colon-separated — `outer::inner::MyClass::method`

### Config Defaults

```
languages:        ["cpp", "python", "typescript", "go", "rust", "java"]
ignore_dirs:      [".git", ".svn", ".hg", "node_modules", "__pycache__", ".tox",
                   "venv", ".venv", "env", ".env", "build", "dist", "target",
                   ".polaris", "out", "bin", "obj"]
max_file_size:    5 MB
db location:      .polaris/index.db
config location:  .polaris/config.json
```

**Extension → Language mapping:**

| Language | Extensions |
|----------|-----------|
| `python` | `.py`, `.pyi` |
| `cpp` | `.cpp`, `.cxx`, `.cc`, `.c`, `.h`, `.hpp`, `.hxx`, `.hh`, `.inl` |
| `typescript` | `.ts`, `.tsx`, `.js`, `.jsx` |
| `go` | `.go` |
| `rust` | `.rs` |
| `java` | `.java` |

### Daemon Integration

`PolarisQueryDaemonService` bridges polaris queries to pydaemon:

```
Client → TCP → DaemonServer → ServiceRegistry
                                    │
                         resolve("polaris.get_definition")
                                    │
                                    ▼
                    PolarisQueryDaemonService.handle("get_definition", params)
                                    │
                                    ▼
                         QueryService.get_definition(params["symbol"])
                                    │
                                    ▼
                              SQLite query → result dict
```

Daemon methods are called as `polaris.<method_name>`, e.g. `polaris.get_callers`.

### Tests (76)

| File | Count | What It Tests |
|------|-------|---------------|
| `test_python_indexer.py` | 14 | Functions, classes, imports, calls, decorators |
| `test_cpp_indexer.py` | 39 | Includes, namespaces, classes, structs, inheritance, constructors, destructors, operators, templates, enums, typedefs, calls, fields, out-of-line defs, extern C, integration |
| `test_schema.py` | 5 | Table creation, version, indexes, idempotency |
| `test_writer.py` | 5 | Write, overwrite, batch, delete, clear |
| `test_query.py` | 13 | One test per query method |

---

## How to Add a New Language Indexer

1. **Create** `src/polaris/parsing/<lang>_indexer.py`
2. **Extend** `LanguageIndexer` — implement `language_name`, `file_extensions`, `index_file()`
3. **Walk** the tree-sitter AST — `tree.root_node` gives you the root, each node has `.type`, `.children`, `.child_by_field_name()`, `.start_point`, `.end_point`, `.start_byte`, `.end_byte`
4. **Populate** `FileParseResult` with `SymbolRecord`, `CallRecord`, `InheritanceRecord`, `ImportRecord`
5. **Register** in `cli.py`'s `_build_registry()`
6. **Add extension mapping** in `grammar_loader.py`'s `detect_language()`
7. **Write tests** in `tests/test_parsing/test_<lang>_indexer.py`

tree-sitter node API cheat sheet:
```python
node.type           # "function_definition", "class_specifier", etc.
node.children       # List of child nodes
node.child_by_field_name("name")  # Named field access
node.start_point    # (row, col) tuple, 0-based
node.end_point      # (row, col) tuple, 0-based
node.start_byte     # Byte offset in source
node.end_byte       # Byte offset in source
source[node.start_byte:node.end_byte].decode("utf-8")  # Get node text
```

---

## Build Status

| Phase | Description | Status |
|-------|-------------|--------|
| 1 | pydaemon framework | Done (20 tests) |
| 2 | Polaris storage + query layer | Done (23 tests) |
| 3 | Python indexer | Done (14 tests) |
| 4 | C++ indexer | Done (39 tests) |
| 5 | TypeScript, Go, Rust, Java indexers | Next |
| 6 | Indexing pipeline + file watching | Planned |
| 7 | Standalone stdio MCP server | Planned |
| 8 | MCP_Open bridge script plugin | Planned |
| 9 | Embeddings + semantic search | Planned |
| 10 | Transitive analysis (call graph, impact) | Planned |

**Total tests:** 96 (20 pydaemon + 76 polaris)
