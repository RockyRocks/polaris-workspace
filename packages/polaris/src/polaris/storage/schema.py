"""SQLite schema creation and versioning."""

from __future__ import annotations

import sqlite3

SCHEMA_VERSION = 1

TABLES_SQL = """
CREATE TABLE IF NOT EXISTS metadata (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS files (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    path         TEXT NOT NULL UNIQUE,
    mtime        REAL NOT NULL,
    size         INTEGER NOT NULL,
    language     TEXT NOT NULL,
    content_hash TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS symbols (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id     INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    kind        TEXT NOT NULL,
    line        INTEGER NOT NULL,
    col         INTEGER NOT NULL DEFAULT 0,
    end_line    INTEGER NOT NULL DEFAULT 0,
    parent_name TEXT NOT NULL DEFAULT '',
    signature   TEXT NOT NULL DEFAULT '',
    access      TEXT NOT NULL DEFAULT '',
    doc_comment TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS inheritance (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id      INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    derived_name TEXT NOT NULL,
    base_name    TEXT NOT NULL,
    access       TEXT NOT NULL DEFAULT 'public'
);

CREATE TABLE IF NOT EXISTS calls (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id     INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    caller_name TEXT NOT NULL,
    callee_name TEXT NOT NULL,
    caller_line INTEGER NOT NULL DEFAULT 0,
    call_line   INTEGER NOT NULL DEFAULT 0,
    call_col    INTEGER NOT NULL DEFAULT 0,
    callee_expr TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS imports (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id   INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    module    TEXT NOT NULL,
    name      TEXT NOT NULL DEFAULT '',
    alias     TEXT NOT NULL DEFAULT '',
    line      INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS embeddings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id     INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    symbol_id   INTEGER REFERENCES symbols(id) ON DELETE CASCADE,
    chunk_text  TEXT NOT NULL,
    chunk_start INTEGER NOT NULL DEFAULT 0,
    chunk_end   INTEGER NOT NULL DEFAULT 0,
    embedding   BLOB,
    model_name  TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS parse_errors (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    line    INTEGER NOT NULL,
    col     INTEGER NOT NULL DEFAULT 0,
    snippet TEXT NOT NULL DEFAULT ''
);
"""

INDEXES_SQL = """
CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(name);
CREATE INDEX IF NOT EXISTS idx_symbols_kind ON symbols(kind);
CREATE INDEX IF NOT EXISTS idx_symbols_file ON symbols(file_id);
CREATE INDEX IF NOT EXISTS idx_symbols_parent ON symbols(parent_name);
CREATE INDEX IF NOT EXISTS idx_inheritance_derived ON inheritance(derived_name);
CREATE INDEX IF NOT EXISTS idx_inheritance_base ON inheritance(base_name);
CREATE INDEX IF NOT EXISTS idx_calls_caller ON calls(caller_name);
CREATE INDEX IF NOT EXISTS idx_calls_callee ON calls(callee_name);
CREATE INDEX IF NOT EXISTS idx_imports_module ON imports(module);
CREATE INDEX IF NOT EXISTS idx_imports_file ON imports(file_id);
CREATE INDEX IF NOT EXISTS idx_embeddings_file ON embeddings(file_id);
CREATE INDEX IF NOT EXISTS idx_embeddings_symbol ON embeddings(symbol_id);
CREATE INDEX IF NOT EXISTS idx_files_path ON files(path);
CREATE INDEX IF NOT EXISTS idx_files_language ON files(language);
"""


def create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(TABLES_SQL)
    conn.execute(
        "INSERT OR REPLACE INTO metadata (key, value) VALUES (?, ?)",
        ("schema_version", str(SCHEMA_VERSION)),
    )
    conn.commit()


def create_indexes(conn: sqlite3.Connection) -> None:
    conn.executescript(INDEXES_SQL)
    conn.commit()


def drop_indexes(conn: sqlite3.Connection) -> None:
    cursor = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%'"
    )
    for (name,) in cursor.fetchall():
        conn.execute(f"DROP INDEX IF EXISTS {name}")
    conn.commit()


def get_schema_version(conn: sqlite3.Connection) -> int:
    try:
        row = conn.execute(
            "SELECT value FROM metadata WHERE key='schema_version'"
        ).fetchone()
        return int(row[0]) if row else 0
    except sqlite3.OperationalError:
        return 0
