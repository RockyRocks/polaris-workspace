"""Tests for SymbolWriter batch inserts."""

import os
import pytest
from polaris.storage.db import PolarisDb
from polaris.storage.writer import (
    CallRecord,
    FileParseResult,
    FileRecord,
    ImportRecord,
    InheritanceRecord,
    ParseErrorRecord,
    SymbolRecord,
    SymbolWriter,
)


@pytest.fixture
def db(tmp_path):
    db_path = str(tmp_path / "test.db")
    pdb = PolarisDb(db_path)
    pdb.open()
    yield pdb
    pdb.close()


@pytest.fixture
def writer(db):
    return SymbolWriter(db)


def _make_result() -> FileParseResult:
    return FileParseResult(
        file=FileRecord(path="test.py", language="python", mtime=1000.0, size=500),
        symbols=[
            SymbolRecord(name="MyClass", kind="class", line=1, col=0),
            SymbolRecord(name="my_func", kind="function", line=10, col=0, parent_name="MyClass"),
        ],
        inheritance=[
            InheritanceRecord(derived_name="MyClass", base_name="Base"),
        ],
        calls=[
            CallRecord(caller_name="my_func", callee_name="helper", call_line=12),
        ],
        imports=[
            ImportRecord(module="os", name="path", line=1),
        ],
        errors=[
            ParseErrorRecord(line=99, col=5, snippet="syntax error"),
        ],
    )


def test_write_file_result(writer, db):
    result = _make_result()
    file_id = writer.write_file_result(result)
    assert file_id > 0

    row = db.execute("SELECT * FROM files WHERE id=?", (file_id,)).fetchone()
    assert row["path"] == "test.py"
    assert row["language"] == "python"

    symbols = db.execute("SELECT * FROM symbols WHERE file_id=?", (file_id,)).fetchall()
    assert len(symbols) == 2

    inh = db.execute("SELECT * FROM inheritance WHERE file_id=?", (file_id,)).fetchall()
    assert len(inh) == 1

    calls = db.execute("SELECT * FROM calls WHERE file_id=?", (file_id,)).fetchall()
    assert len(calls) == 1

    imports = db.execute("SELECT * FROM imports WHERE file_id=?", (file_id,)).fetchall()
    assert len(imports) == 1

    errors = db.execute("SELECT * FROM parse_errors WHERE file_id=?", (file_id,)).fetchall()
    assert len(errors) == 1


def test_write_overwrites_existing_file(writer, db):
    result1 = _make_result()
    fid1 = writer.write_file_result(result1)

    result2 = FileParseResult(
        file=FileRecord(path="test.py", language="python", mtime=2000.0, size=600),
        symbols=[SymbolRecord(name="NewFunc", kind="function", line=1, col=0)],
    )
    fid2 = writer.write_file_result(result2)

    files = db.execute("SELECT * FROM files").fetchall()
    assert len(files) == 1

    symbols = db.execute("SELECT * FROM symbols").fetchall()
    assert len(symbols) == 1
    assert symbols[0]["name"] == "NewFunc"


def test_write_batch(writer, db):
    results = [
        FileParseResult(
            file=FileRecord(path=f"file{i}.py", language="python", mtime=1000.0, size=100),
            symbols=[SymbolRecord(name=f"func{i}", kind="function", line=1, col=0)],
        )
        for i in range(5)
    ]
    ids = writer.write_batch(results)
    assert len(ids) == 5

    total = db.execute("SELECT COUNT(*) FROM files").fetchone()[0]
    assert total == 5


def test_delete_file_data(writer, db):
    result = _make_result()
    fid = writer.write_file_result(result)

    db.delete_file_data(fid)

    assert db.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM symbols").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM calls").fetchone()[0] == 0


def test_clear_all(writer, db):
    writer.write_batch([
        FileParseResult(
            file=FileRecord(path=f"f{i}.py", language="python", mtime=1000.0, size=10),
            symbols=[SymbolRecord(name=f"s{i}", kind="function", line=1, col=0)],
        )
        for i in range(3)
    ])
    db.clear_all()
    assert db.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM symbols").fetchone()[0] == 0
