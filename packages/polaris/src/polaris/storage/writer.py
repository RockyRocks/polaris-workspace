"""Batch inserts for parsed data into the SQLite database."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field

from polaris.storage.db import PolarisDb


@dataclass
class FileRecord:
    path: str
    language: str
    mtime: float = 0.0
    size: int = 0
    content_hash: str = ""


@dataclass
class SymbolRecord:
    name: str
    kind: str
    line: int
    col: int = 0
    end_line: int = 0
    parent_name: str = ""
    signature: str = ""
    access: str = ""
    doc_comment: str = ""


@dataclass
class InheritanceRecord:
    derived_name: str
    base_name: str
    access: str = "public"


@dataclass
class CallRecord:
    caller_name: str
    callee_name: str
    caller_line: int = 0
    call_line: int = 0
    call_col: int = 0
    callee_expr: str = ""


@dataclass
class ImportRecord:
    module: str
    name: str = ""
    alias: str = ""
    line: int = 0


@dataclass
class ParseErrorRecord:
    line: int
    col: int = 0
    snippet: str = ""


@dataclass
class FileParseResult:
    file: FileRecord
    symbols: list[SymbolRecord] = field(default_factory=list)
    inheritance: list[InheritanceRecord] = field(default_factory=list)
    calls: list[CallRecord] = field(default_factory=list)
    imports: list[ImportRecord] = field(default_factory=list)
    errors: list[ParseErrorRecord] = field(default_factory=list)


class SymbolWriter:
    def __init__(self, db: PolarisDb) -> None:
        self._db = db

    def write_file_result(self, result: FileParseResult) -> int:
        conn = self._db.connection
        fr = result.file

        existing = conn.execute(
            "SELECT id FROM files WHERE path=?", (fr.path,)
        ).fetchone()
        if existing:
            self._db.delete_file_data(existing[0])

        cursor = conn.execute(
            "INSERT INTO files (path, mtime, size, language, content_hash) VALUES (?, ?, ?, ?, ?)",
            (fr.path, fr.mtime, fr.size, fr.language, fr.content_hash),
        )
        file_id = cursor.lastrowid

        if result.symbols:
            conn.executemany(
                "INSERT INTO symbols (file_id, name, kind, line, col, end_line, parent_name, signature, access, doc_comment) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (file_id, s.name, s.kind, s.line, s.col, s.end_line,
                     s.parent_name, s.signature, s.access, s.doc_comment)
                    for s in result.symbols
                ],
            )

        if result.inheritance:
            conn.executemany(
                "INSERT INTO inheritance (file_id, derived_name, base_name, access) VALUES (?, ?, ?, ?)",
                [(file_id, i.derived_name, i.base_name, i.access) for i in result.inheritance],
            )

        if result.calls:
            conn.executemany(
                "INSERT INTO calls (file_id, caller_name, callee_name, caller_line, call_line, call_col, callee_expr) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (file_id, c.caller_name, c.callee_name, c.caller_line,
                     c.call_line, c.call_col, c.callee_expr)
                    for c in result.calls
                ],
            )

        if result.imports:
            conn.executemany(
                "INSERT INTO imports (file_id, module, name, alias, line) VALUES (?, ?, ?, ?, ?)",
                [(file_id, i.module, i.name, i.alias, i.line) for i in result.imports],
            )

        if result.errors:
            conn.executemany(
                "INSERT INTO parse_errors (file_id, line, col, snippet) VALUES (?, ?, ?, ?)",
                [(file_id, e.line, e.col, e.snippet) for e in result.errors],
            )

        conn.commit()
        return file_id

    def write_batch(self, results: list[FileParseResult]) -> list[int]:
        ids = []
        with self._db.bulk_mode():
            for result in results:
                fid = self.write_file_result(result)
                ids.append(fid)
        return ids


def compute_content_hash(filepath: str) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()[:16]
