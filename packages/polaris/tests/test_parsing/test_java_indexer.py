"""Tests for the Java tree-sitter indexer."""

import pytest
from polaris.parsing.java_indexer import JavaIndexer
from polaris.parsing.grammar_loader import parse_source


@pytest.fixture
def indexer():
    return JavaIndexer()


def _index(indexer, code: str):
    source = code.encode("utf-8")
    tree = parse_source("java", source)
    return indexer.index_file("Test.java", source, tree)


# ------------------------------------------------------------------
# Classes
# ------------------------------------------------------------------

class TestClasses:
    def test_simple_class(self, indexer):
        code = 'class Dog {}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Dog")
        assert sym.kind == "class"

    def test_class_with_methods(self, indexer):
        code = (
            'class Dog {\n'
            '    void bark() {}\n'
            '    String name() { return ""; }\n'
            '}\n'
        )
        result = _index(indexer, code)
        names = [s.name for s in result.symbols]
        assert "Dog" in names
        assert "Dog.bark" in names
        assert "Dog.name" in names

    def test_inner_class(self, indexer):
        code = (
            'class Outer {\n'
            '    class Inner {\n'
            '        void method() {}\n'
            '    }\n'
            '}\n'
        )
        result = _index(indexer, code)
        names = [s.name for s in result.symbols]
        assert "Outer" in names
        assert "Outer.Inner" in names
        assert "Outer.Inner.method" in names

    def test_abstract_class(self, indexer):
        code = 'abstract class Shape {\n    abstract void draw();\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Shape")
        assert sym.kind == "class"


# ------------------------------------------------------------------
# Interfaces
# ------------------------------------------------------------------

class TestInterfaces:
    def test_simple_interface(self, indexer):
        code = 'interface Speakable {\n    String speak();\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Speakable")
        assert sym.kind == "interface"

    def test_interface_with_methods(self, indexer):
        code = (
            'interface Animal {\n'
            '    String speak();\n'
            '    void move();\n'
            '}\n'
        )
        result = _index(indexer, code)
        methods = [s for s in result.symbols if s.parent_name == "Animal"]
        names = [m.name for m in methods]
        assert "Animal.speak" in names
        assert "Animal.move" in names

    def test_interface_default_method(self, indexer):
        code = (
            'interface Greeter {\n'
            '    default void greet() {}\n'
            '}\n'
        )
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Greeter.greet")
        assert sym.kind == "method"


# ------------------------------------------------------------------
# Inheritance
# ------------------------------------------------------------------

class TestInheritance:
    def test_extends(self, indexer):
        code = 'class Dog extends Animal {}\n'
        result = _index(indexer, code)
        inh = [i for i in result.inheritance if i.derived_name == "Dog"]
        assert any(i.base_name == "Animal" and i.access == "extends" for i in inh)

    def test_implements_single(self, indexer):
        code = 'class Dog implements Speakable {}\n'
        result = _index(indexer, code)
        inh = [i for i in result.inheritance if i.derived_name == "Dog"]
        assert any(i.base_name == "Speakable" and i.access == "implements" for i in inh)

    def test_implements_multiple(self, indexer):
        code = 'class Dog implements Speakable, Serializable {}\n'
        result = _index(indexer, code)
        inh = [i for i in result.inheritance if i.derived_name == "Dog"]
        bases = [i.base_name for i in inh]
        assert "Speakable" in bases
        assert "Serializable" in bases

    def test_extends_and_implements(self, indexer):
        code = 'class Dog extends Animal implements Speakable {}\n'
        result = _index(indexer, code)
        inh = [i for i in result.inheritance if i.derived_name == "Dog"]
        assert any(i.base_name == "Animal" and i.access == "extends" for i in inh)
        assert any(i.base_name == "Speakable" and i.access == "implements" for i in inh)


# ------------------------------------------------------------------
# Methods
# ------------------------------------------------------------------

class TestMethods:
    def test_instance_method(self, indexer):
        code = 'class Foo {\n    void process() {}\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Foo.process")
        assert sym.kind == "method"

    def test_static_method(self, indexer):
        code = 'class Foo {\n    static void helper() {}\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Foo.helper")
        assert sym.kind == "function"

    def test_method_with_params(self, indexer):
        code = 'class Foo {\n    int add(int a, int b) { return a + b; }\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Foo.add")
        assert "int a" in sym.signature
        assert "int b" in sym.signature

    def test_method_return_type(self, indexer):
        code = 'class Foo {\n    String getName() { return ""; }\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Foo.getName")
        assert "String" in sym.signature


# ------------------------------------------------------------------
# Constructors
# ------------------------------------------------------------------

class TestConstructors:
    def test_simple_constructor(self, indexer):
        code = 'class Dog {\n    Dog() {}\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Dog.Dog")
        assert sym.kind == "constructor"

    def test_parameterized_constructor(self, indexer):
        code = 'class Dog {\n    Dog(String name, int age) {}\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Dog.Dog")
        assert sym.kind == "constructor"
        assert "String name" in sym.signature


# ------------------------------------------------------------------
# Fields
# ------------------------------------------------------------------

class TestFields:
    def test_instance_field(self, indexer):
        code = 'class Foo {\n    String name;\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Foo.name")
        assert sym.kind == "field"

    def test_field_with_access(self, indexer):
        code = 'class Foo {\n    private int count;\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Foo.count")
        assert sym.access == "private"

    def test_multiple_fields(self, indexer):
        code = (
            'class Foo {\n'
            '    String name;\n'
            '    int age;\n'
            '}\n'
        )
        result = _index(indexer, code)
        fields = [s for s in result.symbols if s.kind == "field"]
        names = [f.name for f in fields]
        assert "Foo.name" in names
        assert "Foo.age" in names


# ------------------------------------------------------------------
# Enums
# ------------------------------------------------------------------

class TestEnums:
    def test_simple_enum(self, indexer):
        code = 'enum Color { RED, GREEN, BLUE }\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Color")
        assert sym.kind == "enum"

    def test_enum_constants(self, indexer):
        code = 'enum Color { RED, GREEN, BLUE }\n'
        result = _index(indexer, code)
        names = [s.name for s in result.symbols if s.kind == "field"]
        assert "Color.RED" in names
        assert "Color.GREEN" in names
        assert "Color.BLUE" in names

    def test_enum_with_methods(self, indexer):
        code = (
            'enum Status {\n'
            '    OK, ERROR;\n'
            '    String label() { return ""; }\n'
            '}\n'
        )
        result = _index(indexer, code)
        assert any(s.name == "Status.label" for s in result.symbols)


# ------------------------------------------------------------------
# Imports
# ------------------------------------------------------------------

class TestImports:
    def test_single_import(self, indexer):
        code = 'import java.util.List;\nclass Foo {}\n'
        result = _index(indexer, code)
        imp = next(i for i in result.imports if i.name == "List")
        assert imp.module == "java.util"

    def test_wildcard_import(self, indexer):
        code = 'import java.util.*;\nclass Foo {}\n'
        result = _index(indexer, code)
        imp = next(i for i in result.imports if i.name == "*")
        assert "java.util" in imp.module

    def test_static_import(self, indexer):
        code = 'import static java.lang.Math.PI;\nclass Foo {}\n'
        result = _index(indexer, code)
        imp = next(i for i in result.imports if i.name == "PI")
        assert imp.alias == "static"


# ------------------------------------------------------------------
# Access modifiers
# ------------------------------------------------------------------

class TestAccessModifiers:
    def test_public_method(self, indexer):
        code = 'class Foo {\n    public void pub() {}\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Foo.pub")
        assert sym.access == "public"

    def test_private_field(self, indexer):
        code = 'class Foo {\n    private int x;\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Foo.x")
        assert sym.access == "private"

    def test_protected_method(self, indexer):
        code = 'class Foo {\n    protected void prot() {}\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Foo.prot")
        assert sym.access == "protected"

    def test_package_private(self, indexer):
        code = 'class Foo {\n    void pkg() {}\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Foo.pkg")
        assert sym.access == "package"


# ------------------------------------------------------------------
# Calls
# ------------------------------------------------------------------

class TestCalls:
    def test_method_invocation(self, indexer):
        code = 'class Foo {\n    void run() {\n        helper();\n    }\n}\n'
        result = _index(indexer, code)
        calls = [c for c in result.calls if c.callee_name == "helper"]
        assert len(calls) >= 1

    def test_object_method_call(self, indexer):
        code = 'class Foo {\n    void run() {\n        obj.process(1);\n    }\n}\n'
        result = _index(indexer, code)
        calls = [c for c in result.calls if c.callee_name == "process"]
        assert len(calls) >= 1
        assert "obj.process" in calls[0].callee_expr

    def test_new_expression(self, indexer):
        code = 'class Foo {\n    void run() {\n        Dog d = new Dog();\n    }\n}\n'
        result = _index(indexer, code)
        calls = [c for c in result.calls if c.callee_name == "Dog"]
        assert len(calls) >= 1
        assert "new" in calls[0].callee_expr

    def test_static_method_call(self, indexer):
        code = 'class Foo {\n    void run() {\n        Math.abs(-1);\n    }\n}\n'
        result = _index(indexer, code)
        calls = [c for c in result.calls if c.callee_name == "abs"]
        assert len(calls) >= 1


# ------------------------------------------------------------------
# Complex / integration
# ------------------------------------------------------------------

class TestComplex:
    def test_full_file(self, indexer):
        code = (
            'import java.util.List;\n'
            'import java.util.Map;\n\n'
            'public class Dog extends Animal implements Speakable {\n'
            '    private String name;\n'
            '    public int age;\n\n'
            '    public Dog(String name) {\n'
            '        this.name = name;\n'
            '    }\n\n'
            '    public String speak() {\n'
            '        System.out.println(name);\n'
            '        return name;\n'
            '    }\n\n'
            '    public static Dog create(String name) {\n'
            '        return new Dog(name);\n'
            '    }\n\n'
            '    public enum Color {\n'
            '        RED, GREEN, BLUE\n'
            '    }\n'
            '}\n'
        )
        result = _index(indexer, code)

        assert len(result.imports) == 2

        names = [s.name for s in result.symbols]
        assert "Dog" in names
        assert "Dog.name" in names
        assert "Dog.age" in names
        assert "Dog.Dog" in names
        assert "Dog.speak" in names
        assert "Dog.create" in names
        assert "Dog.Color" in names
        assert "Dog.Color.RED" in names

        inh = result.inheritance
        assert any(i.base_name == "Animal" for i in inh)
        assert any(i.base_name == "Speakable" for i in inh)

        assert any(c.callee_name == "println" for c in result.calls)
        assert any(c.callee_name == "Dog" for c in result.calls)
