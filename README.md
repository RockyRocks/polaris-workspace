# Polaris Workspace

A monorepo for **Polaris**, a multi-language code indexing server that parses source code into a queryable SQLite database. Built on **pydaemon**, a reusable async TCP daemon framework.

## Packages

| Package | Path | Purpose |
|---------|------|---------|
| **pydaemon** | `packages/pydaemon/` | Standalone async TCP daemon framework (zero external deps) |
| **polaris** | `packages/polaris/` | Code indexer that uses tree-sitter to parse source files and stores symbols, calls, inheritance, and imports in SQLite |

## Quick Start

```bash
# Use Python 3.10+
pip install -e packages/pydaemon
pip install -e packages/polaris

# Initialize a project
cd /path/to/your/codebase
polaris init

# Index the codebase
polaris index

# Query symbols
polaris query get_definition symbol=MyClass
polaris query get_callers function=main
polaris query get_base_classes class_name=Dog
```

## Project Structure

```
polaris-workspace/
├── README.md                      # This file
├── docs/
│   └── architecture.md            # Full architecture reference (LLM-friendly)
├── packages/
│   ├── pydaemon/                  # Async TCP daemon framework
│   │   ├── README.md
│   │   ├── pyproject.toml
│   │   ├── src/pydaemon/          # Source code
│   │   └── tests/                 # 20 tests
│   └── polaris/                   # Code indexing engine
│       ├── README.md
│       ├── pyproject.toml
│       ├── src/polaris/           # Source code
│       └── tests/                 # 76 tests
```

## Supported Languages

| Language | Indexer | Extensions | Status |
|----------|---------|------------|--------|
| Python | `PythonIndexer` | `.py`, `.pyi` | Done |
| C/C++ | `CppIndexer` | `.cpp`, `.cxx`, `.cc`, `.c`, `.h`, `.hpp`, `.hxx`, `.hh`, `.inl` | Done |
| TypeScript | planned | `.ts`, `.tsx`, `.js`, `.jsx` | Phase 5 |
| Go | planned | `.go` | Phase 5 |
| Rust | planned | `.rs` | Phase 5 |
| Java | planned | `.java` | Phase 5 |

## Tests

```bash
# Run all tests
cd packages/pydaemon && python -m pytest tests/ -v    # 20 tests
cd packages/polaris  && python -m pytest tests/ -v    # 76 tests
```

## How It Works (Summary)

1. **Parse** - tree-sitter parses source files into ASTs
2. **Index** - Language-specific indexers walk the AST and extract symbols, calls, inheritance, and imports
3. **Store** - Results are written to SQLite (WAL mode) via `SymbolWriter`
4. **Query** - `QueryService` provides 13 query methods (definitions, callers, callees, base/derived classes, etc.)
5. **Serve** - pydaemon runs a TCP server exposing queries via JSON-RPC 2.0

See [docs/architecture.md](docs/architecture.md) for the full technical reference.
