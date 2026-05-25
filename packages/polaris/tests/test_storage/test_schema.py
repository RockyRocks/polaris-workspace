"""Tests for SQLite schema creation and versioning."""

import sqlite3
import pytest
from polaris.storage.schema import (
    SCHEMA_VERSION,
    create_schema,
    create_indexes,
    drop_indexes,
    get_schema_version,
)


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    yield c
    c.close()


def test_create_schema_creates_all_tables(conn):
    create_schema(conn)
    tables = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    }
    expected = {"metadata", "files", "symbols", "inheritance", "calls", "imports", "embeddings", "parse_errors"}
    assert expected.issubset(tables)


def test_schema_version_set(conn):
    create_schema(conn)
    assert get_schema_version(conn) == SCHEMA_VERSION


def test_schema_version_on_empty_db(conn):
    assert get_schema_version(conn) == 0


def test_create_and_drop_indexes(conn):
    create_schema(conn)
    create_indexes(conn)
    indexes = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%'"
    ).fetchall()
    assert len(indexes) > 0

    drop_indexes(conn)
    indexes = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%'"
    ).fetchall()
    assert len(indexes) == 0


def test_schema_idempotent(conn):
    create_schema(conn)
    create_schema(conn)
    assert get_schema_version(conn) == SCHEMA_VERSION
