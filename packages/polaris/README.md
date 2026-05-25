# Polaris

A multi-language code indexing engine. Parses source code with tree-sitter, stores structured data in SQLite, and exposes 13 query methods for navigating symbols, calls, inheritance, and imports.

## What It Does

Given a codebase, Polaris:
1. Walks the directory tree and finds source files by extension
2. Parses each file into an AST using tree-sitter
3. Extracts symbols (functions, classes, methods, fields), call relationships, inheritance hierarchies, and import statements
4. Stores everything in a SQLite database with WAL mode for concurrent reads
5. Provides a `QueryService` with 13 methods to query the index

## File Structure

```
packages/polaris/
├── pyproject.toml
├── README.md
├── src/polaris/
│   ├── __init__.py
│   ├── __main__.py             # python -m polaris entry point
│   ├── cli.py                  # CLI commands: init, index, query, daemon
│   ├── config.py               # PolarisConfig, find_config(), init_config_dir()
│   ├── parsing/
│   │   ├── __init__.py
│   │   ├── base.py             # LanguageIndexer ABC + LanguageRegistry
│   │   ├── grammar_loader.py   # tree-sitter parser factory + language detection
│   │   ├── python_indexer.py   # Python AST indexer
│   │   └── cpp_indexer.py      # C/C++ AST indexer
│   ├── storage/
│   │   ├── __init__.py
│   │   ├── schema.py           # SQLite schema (8 tables, 14 indexes)
│   │   ├── db.py               # PolarisDb (connection, WAL, bulk mode)
│   │   ├── writer.py           # Data records + SymbolWriter (batch inserts)
│   │   └── query.py            # QueryService (13 query methods)
│   └── services/
│       ├── __init__.py
│       └── query_service.py    # PolarisQueryDaemonService (pydaemon bridge)
└── tests/
    ├── test_parsing/
    │   ├── __init__.py
    │   ├── test_python_indexer.py   # 14 tests
    │   └── test_cpp_indexer.py      # 39 tests
    └── test_storage/
        ├── __init__.py
        ├── test_schema.py           # 5 tests
        ├── test_writer.py           # 5 tests
        └── test_query.py            # 13 tests
```

## CLI Usage

```bash
# Initialize .polaris/ config directory in a project
polaris init [path]

# Index all supported source files
polaris index [path]

# Query the index
polaris query get_definition symbol=MyClass
polaris query get_callers function=process
polaris query get_class_methods class_name=Dog
polaris query get_base_classes class_name=Cat
polaris query get_symbols pattern="*Handler*"
polaris query get_file_symbols file=main.py

# Run as daemon (requires pydaemon)
polaris daemon start
polaris daemon status
polaris daemon stop
```

## Data Model

Every indexed file produces a `FileParseResult` containing these records:

### SymbolRecord
Represents any named code entity.

| Field | Type | Description |
|-------|------|-------------|
| `name` | str | Qualified name (e.g. `MyClass::method`, `outer::inner::func`) |
| `kind` | str | `function`, `method`, `class`, `field`, `constructor`, `destructor`, `namespace`, `enum`, `enum class`, `enumerator`, `typedef`, `variable`, `property` |
| `line` | int | Start line (1-based) |
| `col` | int | Start column (0-based) |
| `end_line` | int | End line |
| `parent_name` | str | Enclosing scope (e.g. `MyClass` for `MyClass::method`) |
| `signature` | str | Parameters and return type (e.g. `(int x, int y) -> int`) |
| `access` | str | `public`, `private`, `protected`, or empty |
| `doc_comment` | str | Docstring or comment (Python only currently) |

### InheritanceRecord

| Field | Type | Description |
|-------|------|-------------|
| `derived_name` | str | Child class |
| `base_name` | str | Parent class |
| `access` | str | `public`, `private`, `protected` |

### CallRecord

| Field | Type | Description |
|-------|------|-------------|
| `caller_name` | str | Function making the call |
| `callee_name` | str | Function being called |
| `call_line` | int | Line of the call |
| `callee_expr` | str | Full expression (e.g. `obj.method`, `ns::func`) |

### ImportRecord

| Field | Type | Description |
|-------|------|-------------|
| `module` | str | Module or include path (e.g. `os`, `<vector>`, `myheader.h`) |
| `name` | str | Imported name (e.g. `path` from `from os import path`) |
| `alias` | str | Alias (e.g. `np` from `import numpy as np`) |
| `line` | int | Line number |

## Query Methods

All methods return lists of dicts. Optional filters use SQL LIKE patterns.

| Method | Required Params | Optional Params | What It Returns |
|--------|----------------|-----------------|-----------------|
| `get_index_status` | — | — | File count, symbol count, languages |
| `get_definition` | `symbol` | `language` | Where a symbol is defined |
| `get_class_methods` | `class_name` | `filter`, `language` | Methods in a class |
| `get_class_fields` | `class_name` | `filter`, `language` | Fields in a class |
| `get_callers` | `function` | `file_filter`, `language` | Who calls this function |
| `get_callees` | `function` | `filter`, `language` | What this function calls |
| `get_implementations` | `method` | `class_filter`, `language` | All implementations of a method name |
| `get_base_classes` | `class_name` | `language` | Parent classes |
| `get_derived_classes` | `class_name` | `filter`, `language` | Subclasses |
| `get_symbols` | `pattern` | `language` | Wildcard symbol search |
| `get_importers` | `module` | `filter`, `language` | Files that import a module |
| `get_file_symbols` | `file` | `filter` | All symbols in a file |
| `get_file_imports` | `file` | `filter` | All imports in a file |

## Language Indexers

### Adding a New Language

Every indexer extends `LanguageIndexer` (in `parsing/base.py`):

```python
from polaris.parsing.base import LanguageIndexer
from polaris.storage.writer import FileParseResult, FileRecord, SymbolRecord

class MyLangIndexer(LanguageIndexer):
    @property
    def language_name(self) -> str:
        return "mylang"

    @property
    def file_extensions(self) -> list[str]:
        return [".ml"]

    def index_file(self, filepath: str, source: bytes, tree: Any) -> FileParseResult:
        result = FileParseResult(
            file=FileRecord(path=filepath, language="mylang", size=len(source))
        )
        # Walk tree.root_node, append to result.symbols, result.calls, etc.
        return result
```

Then register it in `cli.py`:

```python
from polaris.parsing.mylang_indexer import MyLangIndexer

def _build_registry() -> LanguageRegistry:
    registry = LanguageRegistry()
    registry.register(PythonIndexer())
    registry.register(CppIndexer())
    registry.register(MyLangIndexer())  # Add here
    return registry
```

And add the extension mapping in `grammar_loader.py`'s `detect_language()`.

### Python Indexer (`python_indexer.py`)

Handles: functions, classes, methods, nested classes, imports (`import`, `from...import`, aliases, wildcards), function calls, method calls, decorators (`@property`, `@staticmethod`, `@classmethod`), docstrings.

Qualified names use dots: `OuterClass.InnerClass.method`

### C++ Indexer (`cpp_indexer.py`)

Handles: functions, classes, structs, methods (in-class and out-of-line), constructors, destructors, operator overloads, templates (class and function), namespaces (nested), enums (`enum` and `enum class`), enumerators, fields (plain, pointer, reference, array), typedefs, using aliases, `#include` (system and local), function calls, method calls, qualified calls (`ns::func`), `new` expressions, access specifiers (`public`/`private`/`protected`), `extern "C"`, global variables.

Qualified names use `::`: `outer::inner::MyClass::method`

## SQLite Database

Stored at `.polaris/index.db` inside the project root.

### Tables

| Table | Purpose |
|-------|---------|
| `metadata` | Key-value store (schema version) |
| `files` | Indexed files with path, language, mtime, size, content_hash |
| `symbols` | All code symbols with qualified names, kinds, locations |
| `inheritance` | Base-derived class relationships |
| `calls` | Caller-callee function call edges |
| `imports` | Import/include statements |
| `embeddings` | Reserved for semantic search (Phase 9) |
| `parse_errors` | Syntax errors found during parsing |

### Performance

- **WAL mode** for concurrent reads during indexing
- **Bulk mode** drops indexes before batch writes, recreates after
- Foreign keys with CASCADE delete (removing a file removes all its data)

## Configuration

Config lives at `.polaris/config.json`:

```json
{
  "languages": ["python", "cpp"],
  "max_file_size_bytes": 5242880,
  "ignore_dirs": [".git", "node_modules", "__pycache__", "build", "dist"]
}
```

Default ignore dirs: `.git`, `.svn`, `.hg`, `node_modules`, `__pycache__`, `.tox`, `venv`, `.venv`, `env`, `.env`, `build`, `dist`, `target`, `.polaris`, `out`, `bin`, `obj`

Max file size: 5 MB

## Dependencies

- `pydaemon` (sibling package, pure stdlib)
- `tree-sitter==0.21.3`
- `tree-sitter-languages>=1.10`
- `click>=8.0`
- `watchdog>=3.0`

## Tests

```bash
cd packages/polaris
python -m pytest tests/ -v   # 76 tests, <1 second
```
