"""Tests for the Go tree-sitter indexer."""

import pytest
from polaris.parsing.go_indexer import GoIndexer
from polaris.parsing.grammar_loader import parse_source


@pytest.fixture
def indexer():
    return GoIndexer()


def _index(indexer, code: str):
    source = code.encode("utf-8")
    tree = parse_source("go", source)
    return indexer.index_file("test.go", source, tree)


# ------------------------------------------------------------------
# Package
# ------------------------------------------------------------------

class TestPackage:
    def test_package_declaration(self, indexer):
        result = _index(indexer, 'package main\n')
        sym = next(s for s in result.symbols if s.name == "main")
        assert sym.kind == "package"


# ------------------------------------------------------------------
# Functions
# ------------------------------------------------------------------

class TestFunctions:
    def test_simple_function(self, indexer):
        code = 'package main\n\nfunc hello() {}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "hello")
        assert sym.kind == "function"
        assert sym.line == 3

    def test_function_with_params(self, indexer):
        code = 'package main\n\nfunc add(x int, y int) int { return x + y }\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "add")
        assert "x int" in sym.signature
        assert "y int" in sym.signature

    def test_function_return_type(self, indexer):
        code = 'package main\n\nfunc compute(x int) (int, error) { return 0, nil }\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "compute")
        assert "int" in sym.signature

    def test_exported_function(self, indexer):
        code = 'package main\n\nfunc Exported() {}\nfunc unexported() {}\n'
        result = _index(indexer, code)
        exp = next(s for s in result.symbols if s.name == "Exported")
        unexp = next(s for s in result.symbols if s.name == "unexported")
        assert exp.access == "public"
        assert unexp.access == "package"


# ------------------------------------------------------------------
# Methods
# ------------------------------------------------------------------

class TestMethods:
    def test_method_with_pointer_receiver(self, indexer):
        code = (
            'package main\n\n'
            'type Dog struct {}\n\n'
            'func (d *Dog) Speak() string { return "" }\n'
        )
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Dog.Speak")
        assert sym.kind == "method"
        assert sym.parent_name == "Dog"

    def test_method_with_value_receiver(self, indexer):
        code = (
            'package main\n\n'
            'type Cat struct {}\n\n'
            'func (c Cat) Meow() {}\n'
        )
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Cat.Meow")
        assert sym.kind == "method"
        assert sym.parent_name == "Cat"

    def test_method_calls_in_body(self, indexer):
        code = (
            'package main\n\n'
            'type Dog struct {}\n\n'
            'func (d *Dog) Run() {\n'
            '    fmt.Println("run")\n'
            '}\n'
        )
        result = _index(indexer, code)
        calls = [c for c in result.calls if c.caller_name == "Dog.Run"]
        assert len(calls) >= 1


# ------------------------------------------------------------------
# Structs
# ------------------------------------------------------------------

class TestStructs:
    def test_simple_struct(self, indexer):
        code = 'package main\n\ntype Point struct {\n    X int\n    Y int\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Point")
        assert sym.kind == "struct"

    def test_struct_fields(self, indexer):
        code = 'package main\n\ntype Dog struct {\n    Name string\n    Age  int\n}\n'
        result = _index(indexer, code)
        fields = [s for s in result.symbols if s.kind == "field"]
        names = [f.name for f in fields]
        assert "Dog.Name" in names
        assert "Dog.Age" in names

    def test_struct_embedding(self, indexer):
        code = (
            'package main\n\n'
            'type Animal struct {}\n\n'
            'type Dog struct {\n'
            '    Animal\n'
            '    Name string\n'
            '}\n'
        )
        result = _index(indexer, code)
        inh = [i for i in result.inheritance if i.derived_name == "Dog"]
        assert any(i.base_name == "Animal" for i in inh)

    def test_pointer_embedding(self, indexer):
        code = (
            'package main\n\n'
            'type Logger struct {}\n\n'
            'type Service struct {\n'
            '    *Logger\n'
            '    Name string\n'
            '}\n'
        )
        result = _index(indexer, code)
        inh = [i for i in result.inheritance if i.derived_name == "Service"]
        assert any(i.base_name == "Logger" for i in inh)


# ------------------------------------------------------------------
# Interfaces
# ------------------------------------------------------------------

class TestInterfaces:
    def test_simple_interface(self, indexer):
        code = (
            'package main\n\n'
            'type Stringer interface {\n'
            '    String() string\n'
            '}\n'
        )
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Stringer")
        assert sym.kind == "interface"

    def test_interface_methods(self, indexer):
        code = (
            'package main\n\n'
            'type Animal interface {\n'
            '    Speak() string\n'
            '    Move(x int, y int)\n'
            '}\n'
        )
        result = _index(indexer, code)
        methods = [s for s in result.symbols if s.parent_name == "Animal" and s.kind == "method"]
        names = [m.name for m in methods]
        assert "Animal.Speak" in names
        assert "Animal.Move" in names

    def test_embedded_interface(self, indexer):
        code = (
            'package main\n\n'
            'type Reader interface {\n'
            '    Read() int\n'
            '}\n\n'
            'type ReadWriter interface {\n'
            '    Reader\n'
            '    Write(data string)\n'
            '}\n'
        )
        result = _index(indexer, code)
        inh = [i for i in result.inheritance if i.derived_name == "ReadWriter"]
        assert any(i.base_name == "Reader" for i in inh)


# ------------------------------------------------------------------
# Imports
# ------------------------------------------------------------------

class TestImports:
    def test_single_import(self, indexer):
        code = 'package main\n\nimport "fmt"\n'
        result = _index(indexer, code)
        assert any(i.module == "fmt" for i in result.imports)

    def test_grouped_imports(self, indexer):
        code = 'package main\n\nimport (\n    "fmt"\n    "os"\n)\n'
        result = _index(indexer, code)
        modules = [i.module for i in result.imports]
        assert "fmt" in modules
        assert "os" in modules

    def test_aliased_import(self, indexer):
        code = 'package main\n\nimport fp "path/filepath"\n'
        result = _index(indexer, code)
        imp = next(i for i in result.imports if i.module == "path/filepath")
        assert imp.alias == "fp"

    def test_multiple_imports_count(self, indexer):
        code = 'package main\n\nimport (\n    "fmt"\n    "os"\n    "io"\n)\n'
        result = _index(indexer, code)
        assert len(result.imports) == 3


# ------------------------------------------------------------------
# Type aliases
# ------------------------------------------------------------------

class TestTypeAliases:
    def test_type_alias(self, indexer):
        code = 'package main\n\ntype MyInt int\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "MyInt")
        assert sym.kind == "type_alias"

    def test_type_alias_from_struct(self, indexer):
        code = 'package main\n\ntype StringSlice []string\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "StringSlice")
        assert sym.kind == "type_alias"


# ------------------------------------------------------------------
# Variables and constants
# ------------------------------------------------------------------

class TestVarsAndConsts:
    def test_var_declaration(self, indexer):
        code = 'package main\n\nvar GlobalVar = 42\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "GlobalVar")
        assert sym.kind == "variable"

    def test_const_declaration(self, indexer):
        code = 'package main\n\nconst MaxSize = 100\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "MaxSize")
        assert sym.kind == "constant"

    def test_const_block(self, indexer):
        code = (
            'package main\n\n'
            'const (\n'
            '    A = iota\n'
            '    B\n'
            '    C\n'
            ')\n'
        )
        result = _index(indexer, code)
        names = [s.name for s in result.symbols if s.kind == "constant"]
        assert "A" in names
        assert "B" in names
        assert "C" in names

    def test_var_block(self, indexer):
        code = (
            'package main\n\n'
            'var (\n'
            '    X = 1\n'
            '    Y = 2\n'
            ')\n'
        )
        result = _index(indexer, code)
        names = [s.name for s in result.symbols if s.kind == "variable"]
        assert "X" in names
        assert "Y" in names


# ------------------------------------------------------------------
# Calls
# ------------------------------------------------------------------

class TestCalls:
    def test_simple_call(self, indexer):
        code = 'package main\n\nfunc caller() {\n    helper()\n}\n'
        result = _index(indexer, code)
        calls = [c for c in result.calls if c.callee_name == "helper"]
        assert len(calls) >= 1
        assert calls[0].caller_name == "caller"

    def test_method_call(self, indexer):
        code = 'package main\n\nfunc process() {\n    obj.Method(1)\n}\n'
        result = _index(indexer, code)
        calls = [c for c in result.calls if c.callee_name == "Method"]
        assert len(calls) >= 1
        assert "obj.Method" in calls[0].callee_expr

    def test_qualified_call(self, indexer):
        code = 'package main\n\nfunc run() {\n    fmt.Println("hi")\n}\n'
        result = _index(indexer, code)
        calls = [c for c in result.calls if c.callee_name == "Println"]
        assert len(calls) >= 1
        assert "fmt.Println" in calls[0].callee_expr


# ------------------------------------------------------------------
# Complex / integration
# ------------------------------------------------------------------

class TestComplex:
    def test_full_file(self, indexer):
        code = (
            'package mylib\n\n'
            'import (\n'
            '    "fmt"\n'
            '    "strings"\n'
            ')\n\n'
            'type Animal interface {\n'
            '    Speak() string\n'
            '}\n\n'
            'type Dog struct {\n'
            '    Name string\n'
            '    Age  int\n'
            '}\n\n'
            'func (d *Dog) Speak() string {\n'
            '    fmt.Println(d.Name)\n'
            '    return strings.ToUpper(d.Name)\n'
            '}\n\n'
            'func NewDog(name string) *Dog {\n'
            '    return &Dog{Name: name}\n'
            '}\n\n'
            'const DefaultName = "Rex"\n\n'
            'var Count = 0\n'
        )
        result = _index(indexer, code)

        assert len(result.imports) == 2

        names = [s.name for s in result.symbols]
        assert "mylib" in names
        assert "Animal" in names
        assert "Animal.Speak" in names
        assert "Dog" in names
        assert "Dog.Name" in names
        assert "Dog.Age" in names
        assert "Dog.Speak" in names
        assert "NewDog" in names
        assert "DefaultName" in names
        assert "Count" in names

        assert any(c.callee_name == "Println" for c in result.calls)
        assert any(c.callee_name == "ToUpper" for c in result.calls)
