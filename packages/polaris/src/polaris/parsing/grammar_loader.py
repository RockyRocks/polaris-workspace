"""Lazy tree-sitter grammar loading."""

from __future__ import annotations

from typing import Any

_parsers: dict[str, Any] = {}

LANGUAGE_MAP = {
    "python": "python",
    "cpp": "cpp",
    "typescript": "typescript",
    "javascript": "javascript",
    "go": "go",
    "rust": "rust",
    "java": "java",
}


def get_parser(language: str) -> Any:
    """Get or create a tree-sitter parser for the given language."""
    if language in _parsers:
        return _parsers[language]

    try:
        from tree_sitter_languages import get_language, get_parser as _get_parser
    except ImportError:
        raise ImportError(
            "tree-sitter-languages is required for parsing. "
            "Install with: pip install tree-sitter-languages"
        )

    ts_lang = LANGUAGE_MAP.get(language, language)
    parser = _get_parser(ts_lang)
    _parsers[language] = parser
    return parser


def get_language_obj(language: str) -> Any:
    """Get a tree-sitter Language object."""
    from tree_sitter_languages import get_language
    ts_lang = LANGUAGE_MAP.get(language, language)
    return get_language(ts_lang)


def parse_source(language: str, source: bytes) -> Any:
    """Parse source bytes and return a tree-sitter Tree."""
    parser = get_parser(language)
    return parser.parse(source)


def detect_language(extension: str) -> str | None:
    """Map file extension to language name."""
    ext_map = {
        ".py": "python", ".pyi": "python",
        ".cpp": "cpp", ".cxx": "cpp", ".cc": "cpp", ".c": "cpp",
        ".h": "cpp", ".hpp": "cpp", ".hxx": "cpp", ".hh": "cpp", ".inl": "cpp",
        ".ts": "typescript", ".tsx": "typescript",
        ".js": "javascript", ".jsx": "javascript",
        ".go": "go",
        ".rs": "rust",
        ".java": "java",
    }
    return ext_map.get(extension.lower())
