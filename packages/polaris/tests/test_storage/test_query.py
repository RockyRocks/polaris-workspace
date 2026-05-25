"""Tests for QueryService with pre-populated data."""

import pytest
from polaris.storage.db import PolarisDb
from polaris.storage.query import QueryService
from polaris.storage.writer import (
    CallRecord,
    FileParseResult,
    FileRecord,
    ImportRecord,
    InheritanceRecord,
    SymbolRecord,
    SymbolWriter,
)


@pytest.fixture
def populated_db(tmp_path):
    db = PolarisDb(str(tmp_path / "test.db"))
    db.open()
    writer = SymbolWriter(db)

    writer.write_file_result(FileParseResult(
        file=FileRecord(path="app.py", language="python", mtime=1000.0, size=500),
        symbols=[
            SymbolRecord(name="Animal", kind="class", line=1),
            SymbolRecord(name="Animal.speak", kind="method", line=3, parent_name="Animal",
                         signature="(self)"),
            SymbolRecord(name="Animal.name", kind="field", line=2, parent_name="Animal"),
            SymbolRecord(name="Dog", kind="class", line=10),
            SymbolRecord(name="Dog.speak", kind="method", line=12, parent_name="Dog",
                         signature="(self)"),
            SymbolRecord(name="main", kind="function", line=20, signature="()"),
        ],
        inheritance=[
            InheritanceRecord(derived_name="Dog", base_name="Animal"),
        ],
        calls=[
            CallRecord(caller_name="main", callee_name="Dog.speak", call_line=21),
            CallRecord(caller_name="Dog.speak", callee_name="print", call_line=13),
        ],
        imports=[
            ImportRecord(module="os", name="path", line=1),
            ImportRecord(module="sys", line=2),
        ],
    ))

    writer.write_file_result(FileParseResult(
        file=FileRecord(path="utils.py", language="python", mtime=1000.0, size=200),
        symbols=[
            SymbolRecord(name="helper", kind="function", line=1, signature="(x)"),
        ],
        calls=[
            CallRecord(caller_name="helper", callee_name="print", call_line=2),
        ],
        imports=[
            ImportRecord(module="os", line=1),
        ],
    ))

    yield db, QueryService(db)
    db.close()


def test_get_index_status(populated_db):
    db, qs = populated_db
    status = qs.get_index_status()
    assert status["files"] == 2
    assert status["symbols"] == 7
    assert "python" in status["languages"]


def test_get_definition(populated_db):
    _, qs = populated_db
    defs = qs.get_definition("Animal")
    assert len(defs) == 1
    assert defs[0]["kind"] == "class"
    assert defs[0]["path"] == "app.py"


def test_get_class_methods(populated_db):
    _, qs = populated_db
    methods = qs.get_class_methods("Animal")
    assert len(methods) == 1
    assert methods[0]["name"] == "Animal.speak"


def test_get_class_fields(populated_db):
    _, qs = populated_db
    fields = qs.get_class_fields("Animal")
    assert len(fields) == 1
    assert fields[0]["name"] == "Animal.name"


def test_get_callers(populated_db):
    _, qs = populated_db
    callers = qs.get_callers("print")
    assert len(callers) == 2
    caller_names = {c["caller_name"] for c in callers}
    assert "Dog.speak" in caller_names
    assert "helper" in caller_names


def test_get_callees(populated_db):
    _, qs = populated_db
    callees = qs.get_callees("main")
    assert len(callees) == 1
    assert callees[0]["callee_name"] == "Dog.speak"


def test_get_base_classes(populated_db):
    _, qs = populated_db
    bases = qs.get_base_classes("Dog")
    assert len(bases) == 1
    assert bases[0]["base_name"] == "Animal"


def test_get_derived_classes(populated_db):
    _, qs = populated_db
    derived = qs.get_derived_classes("Animal")
    assert len(derived) == 1
    assert derived[0]["derived_name"] == "Dog"


def test_get_symbols_wildcard(populated_db):
    _, qs = populated_db
    results = qs.get_symbols("Dog*")
    names = {r["name"] for r in results}
    assert "Dog" in names
    assert "Dog.speak" in names


def test_get_implementations(populated_db):
    _, qs = populated_db
    impls = qs.get_implementations("speak")
    assert len(impls) == 2
    parents = {i["parent_name"] for i in impls}
    assert "Animal" in parents
    assert "Dog" in parents


def test_get_importers(populated_db):
    _, qs = populated_db
    importers = qs.get_importers("os")
    assert len(importers) == 2


def test_get_file_symbols(populated_db):
    _, qs = populated_db
    syms = qs.get_file_symbols("app.py")
    assert len(syms) == 6


def test_get_file_imports(populated_db):
    _, qs = populated_db
    imps = qs.get_file_imports("app.py")
    assert len(imps) == 2
