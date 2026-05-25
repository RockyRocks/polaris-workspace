"""QueryService: 13 base query methods for code navigation."""

from __future__ import annotations

import sqlite3
from typing import Any

from polaris.storage.db import PolarisDb


class QueryService:
    def __init__(self, db: PolarisDb) -> None:
        self._db = db

    def _conn(self) -> sqlite3.Connection:
        return self._db.connection

    def get_index_status(self) -> dict[str, Any]:
        c = self._conn()
        file_count = c.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        symbol_count = c.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
        languages = [
            row[0] for row in
            c.execute("SELECT DISTINCT language FROM files ORDER BY language").fetchall()
        ]
        return {
            "files": file_count,
            "symbols": symbol_count,
            "languages": languages,
        }

    def get_definition(
        self, symbol: str, language: str | None = None
    ) -> list[dict[str, Any]]:
        sql = """
            SELECT s.name, s.kind, s.line, s.col, s.end_line,
                   s.parent_name, s.signature, s.access, s.doc_comment,
                   f.path, f.language
            FROM symbols s JOIN files f ON s.file_id = f.id
            WHERE s.name = ?
        """
        params: list[Any] = [symbol]
        if language:
            sql += " AND f.language = ?"
            params.append(language)
        return [dict(row) for row in self._conn().execute(sql, params).fetchall()]

    def get_class_methods(
        self, class_name: str, filter_: str | None = None, language: str | None = None
    ) -> list[dict[str, Any]]:
        sql = """
            SELECT s.name, s.kind, s.line, s.signature, s.access, s.doc_comment,
                   f.path, f.language
            FROM symbols s JOIN files f ON s.file_id = f.id
            WHERE s.parent_name = ? AND s.kind IN ('method', 'function', 'property')
        """
        params: list[Any] = [class_name]
        if filter_:
            sql += " AND s.name LIKE ?"
            params.append(f"%{filter_}%")
        if language:
            sql += " AND f.language = ?"
            params.append(language)
        sql += " ORDER BY s.line"
        return [dict(row) for row in self._conn().execute(sql, params).fetchall()]

    def get_class_fields(
        self, class_name: str, filter_: str | None = None, language: str | None = None
    ) -> list[dict[str, Any]]:
        sql = """
            SELECT s.name, s.kind, s.line, s.signature, s.access,
                   f.path, f.language
            FROM symbols s JOIN files f ON s.file_id = f.id
            WHERE s.parent_name = ? AND s.kind IN ('field', 'variable', 'attribute')
        """
        params: list[Any] = [class_name]
        if filter_:
            sql += " AND s.name LIKE ?"
            params.append(f"%{filter_}%")
        if language:
            sql += " AND f.language = ?"
            params.append(language)
        sql += " ORDER BY s.line"
        return [dict(row) for row in self._conn().execute(sql, params).fetchall()]

    def get_callers(
        self, function: str, file_filter: str | None = None, language: str | None = None
    ) -> list[dict[str, Any]]:
        sql = """
            SELECT c.caller_name, c.call_line, c.call_col, c.callee_expr,
                   f.path, f.language
            FROM calls c JOIN files f ON c.file_id = f.id
            WHERE c.callee_name = ?
        """
        params: list[Any] = [function]
        if file_filter:
            sql += " AND f.path LIKE ?"
            params.append(f"%{file_filter}%")
        if language:
            sql += " AND f.language = ?"
            params.append(language)
        sql += " ORDER BY f.path, c.call_line"
        return [dict(row) for row in self._conn().execute(sql, params).fetchall()]

    def get_callees(
        self, function: str, filter_: str | None = None, language: str | None = None
    ) -> list[dict[str, Any]]:
        sql = """
            SELECT c.callee_name, c.call_line, c.call_col, c.callee_expr,
                   f.path, f.language
            FROM calls c JOIN files f ON c.file_id = f.id
            WHERE c.caller_name = ?
        """
        params: list[Any] = [function]
        if filter_:
            sql += " AND c.callee_name LIKE ?"
            params.append(f"%{filter_}%")
        if language:
            sql += " AND f.language = ?"
            params.append(language)
        sql += " ORDER BY c.call_line"
        return [dict(row) for row in self._conn().execute(sql, params).fetchall()]

    def get_implementations(
        self, method: str, class_filter: str | None = None, language: str | None = None
    ) -> list[dict[str, Any]]:
        sql = """
            SELECT s.name, s.kind, s.line, s.signature, s.parent_name,
                   f.path, f.language
            FROM symbols s JOIN files f ON s.file_id = f.id
            WHERE s.name LIKE ? AND s.kind IN ('method', 'function')
        """
        params: list[Any] = [f"%.{method}"]
        if class_filter:
            sql += " AND s.parent_name LIKE ?"
            params.append(f"%{class_filter}%")
        if language:
            sql += " AND f.language = ?"
            params.append(language)
        return [dict(row) for row in self._conn().execute(sql, params).fetchall()]

    def get_base_classes(
        self, class_name: str, language: str | None = None
    ) -> list[dict[str, Any]]:
        sql = """
            SELECT i.base_name, i.access, f.path, f.language
            FROM inheritance i JOIN files f ON i.file_id = f.id
            WHERE i.derived_name = ?
        """
        params: list[Any] = [class_name]
        if language:
            sql += " AND f.language = ?"
            params.append(language)
        return [dict(row) for row in self._conn().execute(sql, params).fetchall()]

    def get_derived_classes(
        self, class_name: str, filter_: str | None = None, language: str | None = None
    ) -> list[dict[str, Any]]:
        sql = """
            SELECT i.derived_name, i.access, f.path, f.language
            FROM inheritance i JOIN files f ON i.file_id = f.id
            WHERE i.base_name = ?
        """
        params: list[Any] = [class_name]
        if filter_:
            sql += " AND i.derived_name LIKE ?"
            params.append(f"%{filter_}%")
        if language:
            sql += " AND f.language = ?"
            params.append(language)
        return [dict(row) for row in self._conn().execute(sql, params).fetchall()]

    def get_symbols(
        self, pattern: str, language: str | None = None
    ) -> list[dict[str, Any]]:
        sql = """
            SELECT s.name, s.kind, s.line, s.parent_name, s.signature,
                   f.path, f.language
            FROM symbols s JOIN files f ON s.file_id = f.id
            WHERE s.name LIKE ?
        """
        params: list[Any] = [pattern.replace("*", "%")]
        if language:
            sql += " AND f.language = ?"
            params.append(language)
        sql += " ORDER BY s.name, f.path"
        return [dict(row) for row in self._conn().execute(sql, params).fetchall()]

    def get_importers(
        self, module: str, filter_: str | None = None, language: str | None = None
    ) -> list[dict[str, Any]]:
        sql = """
            SELECT i.module, i.name, i.alias, i.line, f.path, f.language
            FROM imports i JOIN files f ON i.file_id = f.id
            WHERE i.module = ?
        """
        params: list[Any] = [module]
        if filter_:
            sql += " AND i.name LIKE ?"
            params.append(f"%{filter_}%")
        if language:
            sql += " AND f.language = ?"
            params.append(language)
        sql += " ORDER BY f.path, i.line"
        return [dict(row) for row in self._conn().execute(sql, params).fetchall()]

    def get_file_symbols(
        self, file: str, filter_: str | None = None
    ) -> list[dict[str, Any]]:
        sql = """
            SELECT s.name, s.kind, s.line, s.col, s.end_line, s.parent_name,
                   s.signature, s.access, s.doc_comment
            FROM symbols s JOIN files f ON s.file_id = f.id
            WHERE f.path = ?
        """
        params: list[Any] = [file]
        if filter_:
            sql += " AND s.name LIKE ?"
            params.append(f"%{filter_}%")
        sql += " ORDER BY s.line"
        return [dict(row) for row in self._conn().execute(sql, params).fetchall()]

    def get_file_imports(
        self, file: str, filter_: str | None = None
    ) -> list[dict[str, Any]]:
        sql = """
            SELECT i.module, i.name, i.alias, i.line
            FROM imports i JOIN files f ON i.file_id = f.id
            WHERE f.path = ?
        """
        params: list[Any] = [file]
        if filter_:
            sql += " AND (i.module LIKE ? OR i.name LIKE ?)"
            params.extend([f"%{filter_}%", f"%{filter_}%"])
        sql += " ORDER BY i.line"
        return [dict(row) for row in self._conn().execute(sql, params).fetchall()]
