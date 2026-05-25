"""Tests for the JavaScript indexer (TypeScriptIndexer subclass)."""

import pytest
from polaris.parsing.typescript_indexer import JavaScriptIndexer
from polaris.parsing.grammar_loader import parse_source


@pytest.fixture
def indexer():
    return JavaScriptIndexer()


def _index(indexer, code: str):
    source = code.encode("utf-8")
    tree = parse_source("javascript", source)
    return indexer.index_file("test.js", source, tree)


class TestJavaScript:
    def test_language_name(self, indexer):
        assert indexer.language_name == "javascript"

    def test_extensions(self, indexer):
        assert ".js" in indexer.file_extensions
        assert ".jsx" in indexer.file_extensions

    def test_function(self, indexer):
        code = 'function hello() {}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "hello")
        assert sym.kind == "function"
        assert result.file.language == "javascript"

    def test_class(self, indexer):
        code = 'class Dog {\n    bark() {}\n}\n'
        result = _index(indexer, code)
        names = [s.name for s in result.symbols]
        assert "Dog" in names
        assert "Dog.bark" in names

    def test_import(self, indexer):
        code = "const fs = require('fs');\n"
        result = _index(indexer, code)
        assert result.file.language == "javascript"
