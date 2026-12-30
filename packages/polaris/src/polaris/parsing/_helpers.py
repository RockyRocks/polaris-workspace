"""Shared utilities for language indexers."""

from __future__ import annotations

from typing import Any

from polaris.storage.writer import ParseErrorRecord


def node_text(node: Any, source: bytes) -> str:
    return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def find_child(node: Any, child_type: str) -> Any | None:
    for child in node.children:
        if child.type == child_type:
            return child
    return None


def find_children(node: Any, child_type: str) -> list[Any]:
    return [c for c in node.children if c.type == child_type]


def qualify(scope: str, name: str, sep: str = ".") -> str:
    return f"{scope}{sep}{name}" if scope else name


def make_error(node: Any, source: bytes) -> ParseErrorRecord:
    snippet = node_text(node, source)[:80]
    return ParseErrorRecord(
        line=node.start_point[0] + 1,
        col=node.start_point[1],
        snippet=snippet,
    )
