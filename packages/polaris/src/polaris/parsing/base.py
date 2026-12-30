"""LanguageIndexer ABC and language registry."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from polaris.storage.writer import FileParseResult


class LanguageIndexer(ABC):
    """Base class for language-specific tree-sitter indexers."""

    @property
    @abstractmethod
    def language_name(self) -> str:
        ...

    @property
    @abstractmethod
    def file_extensions(self) -> list[str]:
        ...

    @abstractmethod
    def index_file(self, filepath: str, source: bytes, tree: Any) -> FileParseResult:
        """Parse a single file and return structured records.

        Args:
            filepath: Relative path of the file.
            source: Raw file bytes.
            tree: tree-sitter Tree object (already parsed).
        """
        ...


class LanguageRegistry:
    """Registry mapping file extensions to language indexers."""

    def __init__(self) -> None:
        self._by_extension: dict[str, LanguageIndexer] = {}
        self._by_name: dict[str, LanguageIndexer] = {}

    def register(self, indexer: LanguageIndexer) -> None:
        self._by_name[indexer.language_name] = indexer
        for ext in indexer.file_extensions:
            self._by_extension[ext] = indexer

    def get_by_extension(self, ext: str) -> LanguageIndexer | None:
        return self._by_extension.get(ext)

    def get_by_name(self, name: str) -> LanguageIndexer | None:
        return self._by_name.get(name)

    @property
    def supported_extensions(self) -> set[str]:
        return set(self._by_extension.keys())

    @property
    def supported_languages(self) -> list[str]:
        return list(self._by_name.keys())
