"""PolarisDb: WAL mode SQLite wrapper with bulk/serve mode switching."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from typing import Generator

from polaris.storage.schema import (
    SCHEMA_VERSION,
    create_indexes,
    create_schema,
    drop_indexes,
    get_schema_version,
)


class PolarisDb:
    def __init__(self, db_path: str) -> None:
        self._path = db_path
        self._conn: sqlite3.Connection | None = None

    @property
    def path(self) -> str:
        return self._path

    @property
    def connection(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("Database not open. Call open() first.")
        return self._conn

    def open(self) -> None:
        os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
        self._conn = sqlite3.connect(self._path)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.row_factory = sqlite3.Row

        version = get_schema_version(self._conn)
        if version < SCHEMA_VERSION:
            create_schema(self._conn)
            create_indexes(self._conn)

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

    @contextmanager
    def bulk_mode(self) -> Generator[sqlite3.Connection, None, None]:
        """Drop indexes for fast bulk inserts, recreate on exit."""
        conn = self.connection
        drop_indexes(conn)
        conn.execute("PRAGMA synchronous=OFF")
        try:
            yield conn
        finally:
            conn.execute("PRAGMA synchronous=NORMAL")
            create_indexes(conn)

    @contextmanager
    def transaction(self) -> Generator[sqlite3.Connection, None, None]:
        conn = self.connection
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        return self.connection.execute(sql, params)

    def executemany(self, sql: str, params_seq: list[tuple]) -> None:
        self.connection.executemany(sql, params_seq)
        self.connection.commit()

    def delete_file_data(self, file_id: int) -> None:
        conn = self.connection
        for table in ("symbols", "inheritance", "calls", "imports",
                      "embeddings", "parse_errors"):
            conn.execute(f"DELETE FROM {table} WHERE file_id=?", (file_id,))
        conn.execute("DELETE FROM files WHERE id=?", (file_id,))
        conn.commit()

    def clear_all(self) -> None:
        conn = self.connection
        for table in ("embeddings", "parse_errors", "calls", "imports",
                      "inheritance", "symbols", "files"):
            conn.execute(f"DELETE FROM {table}")
        conn.commit()

    def __enter__(self) -> PolarisDb:
        self.open()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
