"""Tests for the Python tree-sitter indexer."""

import pytest
from polaris.parsing.python_indexer import PythonIndexer
from polaris.parsing.grammar_loader import parse_source


@pytest.fixture
def indexer():
    return PythonIndexer()


def _index(indexer, code: str):
    source = code.encode("utf-8")
    tree = parse_source("python", source)
    return indexer.index_file("test.py", source, tree)


class TestFunctions:
    def test_simple_function(self, indexer):
        result = _index(indexer, 'def hello():\n    pass\n')
        names = [s.name for s in result.symbols]
        assert "hello" in names
        sym = next(s for s in result.symbols if s.name == "hello")
        assert sym.kind == "function"
        assert sym.line == 1

    def test_function_with_params_and_return(self, indexer):
        result = _index(indexer, 'def add(a: int, b: int) -> int:\n    return a + b\n')
        sym = next(s for s in result.symbols if s.name == "add")
        assert "a: int" in sym.signature
        assert "-> int" in sym.signature

    def test_function_with_docstring(self, indexer):
        code = 'def greet(name):\n    """Say hello."""\n    print(name)\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "greet")
        assert "Say hello." in sym.doc_comment


class TestClasses:
    def test_class_definition(self, indexer):
        code = 'class Dog:\n    def bark(self):\n        pass\n'
        result = _index(indexer, code)
        names = [s.name for s in result.symbols]
        assert "Dog" in names
        assert "Dog.bark" in names
        cls = next(s for s in result.symbols if s.name == "Dog")
        assert cls.kind == "class"
        method = next(s for s in result.symbols if s.name == "Dog.bark")
        assert method.kind == "method"
        assert method.parent_name == "Dog"

    def test_class_inheritance(self, indexer):
        code = 'class Cat(Animal, Pet):\n    pass\n'
        result = _index(indexer, code)
        bases = [i.base_name for i in result.inheritance]
        assert "Animal" in bases
        assert "Pet" in bases
        assert result.inheritance[0].derived_name == "Cat"

    def test_nested_class(self, indexer):
        code = 'class Outer:\n    class Inner:\n        def method(self):\n            pass\n'
        result = _index(indexer, code)
        names = [s.name for s in result.symbols]
        assert "Outer" in names
        assert "Outer.Inner" in names
        assert "Outer.Inner.method" in names


class TestImports:
    def test_simple_import(self, indexer):
        result = _index(indexer, 'import os\n')
        assert any(i.module == "os" for i in result.imports)

    def test_from_import(self, indexer):
        result = _index(indexer, 'from os import path\n')
        imp = next(i for i in result.imports if i.module == "os")
        assert imp.name == "path"

    def test_aliased_import(self, indexer):
        result = _index(indexer, 'import numpy as np\n')
        imp = next(i for i in result.imports if i.module == "numpy")
        assert imp.alias == "np"

    def test_from_import_with_alias(self, indexer):
        result = _index(indexer, 'from collections import OrderedDict as OD\n')
        imp = next(i for i in result.imports if i.module == "collections")
        assert imp.name == "OrderedDict"
        assert imp.alias == "OD"


class TestCalls:
    def test_function_call(self, indexer):
        code = 'def main():\n    print("hello")\n'
        result = _index(indexer, code)
        callers = [c for c in result.calls if c.callee_name == "print"]
        assert len(callers) >= 1
        assert callers[0].caller_name == "main"

    def test_method_call(self, indexer):
        code = 'def process():\n    data.append(1)\n'
        result = _index(indexer, code)
        callers = [c for c in result.calls if c.callee_name == "append"]
        assert len(callers) >= 1
        assert callers[0].callee_expr == "data.append"


class TestDecorators:
    def test_property_decorator(self, indexer):
        code = 'class Foo:\n    @property\n    def name(self):\n        return self._name\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if "name" in s.name and s.kind == "property")
        assert sym.kind == "property"

    def test_staticmethod(self, indexer):
        code = 'class Foo:\n    @staticmethod\n    def create():\n        pass\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if "create" in s.name)
        assert sym.kind == "method"
