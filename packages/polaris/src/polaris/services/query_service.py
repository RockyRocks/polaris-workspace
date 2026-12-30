"""IDaemonService wrapper for QueryService — exposes code navigation over the daemon."""

from __future__ import annotations

from typing import Any

from pydaemon.service import IDaemonService
from polaris.storage.db import PolarisDb
from polaris.storage.query import QueryService


DISPATCH_MAP = {
    "get_index_status": lambda qs, p: qs.get_index_status(),
    "get_definition": lambda qs, p: qs.get_definition(
        p["symbol"], p.get("language")
    ),
    "get_class_methods": lambda qs, p: qs.get_class_methods(
        p["class_name"], p.get("filter"), p.get("language")
    ),
    "get_class_fields": lambda qs, p: qs.get_class_fields(
        p["class_name"], p.get("filter"), p.get("language")
    ),
    "get_callers": lambda qs, p: qs.get_callers(
        p["function"], p.get("file_filter"), p.get("language")
    ),
    "get_callees": lambda qs, p: qs.get_callees(
        p["function"], p.get("filter"), p.get("language")
    ),
    "get_implementations": lambda qs, p: qs.get_implementations(
        p["method"], p.get("class_filter"), p.get("language")
    ),
    "get_base_classes": lambda qs, p: qs.get_base_classes(
        p["class_name"], p.get("language")
    ),
    "get_derived_classes": lambda qs, p: qs.get_derived_classes(
        p["class_name"], p.get("filter"), p.get("language")
    ),
    "get_symbols": lambda qs, p: qs.get_symbols(
        p["pattern"], p.get("language")
    ),
    "get_importers": lambda qs, p: qs.get_importers(
        p["module"], p.get("filter"), p.get("language")
    ),
    "get_file_symbols": lambda qs, p: qs.get_file_symbols(
        p["file"], p.get("filter")
    ),
    "get_file_imports": lambda qs, p: qs.get_file_imports(
        p["file"], p.get("filter")
    ),
}


class PolarisQueryDaemonService(IDaemonService):
    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        self._db: PolarisDb | None = None
        self._qs: QueryService | None = None

    @property
    def namespace(self) -> str:
        return "polaris"

    async def start(self) -> None:
        self._db = PolarisDb(self._db_path)
        self._db.open()
        self._qs = QueryService(self._db)

    async def stop(self) -> None:
        if self._db:
            self._db.close()

    async def handle(self, method: str, params: dict[str, Any]) -> Any:
        handler = DISPATCH_MAP.get(method)
        if handler is None:
            raise KeyError(f"Unknown polaris method: {method}")
        return handler(self._qs, params)
