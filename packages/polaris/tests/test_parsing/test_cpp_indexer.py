"""Tests for the C++ tree-sitter indexer."""

import pytest
from polaris.parsing.cpp_indexer import CppIndexer
from polaris.parsing.grammar_loader import parse_source


@pytest.fixture
def indexer():
    return CppIndexer()


def _index(indexer, code: str):
    source = code.encode("utf-8")
    tree = parse_source("cpp", source)
    return indexer.index_file("test.cpp", source, tree)


# ------------------------------------------------------------------
# Includes
# ------------------------------------------------------------------

class TestIncludes:
    def test_system_include(self, indexer):
        result = _index(indexer, '#include <iostream>\n')
        assert any(i.module == "<iostream>" for i in result.imports)

    def test_local_include(self, indexer):
        result = _index(indexer, '#include "myheader.h"\n')
        assert any(i.module == "myheader.h" for i in result.imports)

    def test_multiple_includes(self, indexer):
        code = '#include <vector>\n#include <string>\n#include "local.h"\n'
        result = _index(indexer, code)
        assert len(result.imports) == 3


# ------------------------------------------------------------------
# Namespaces
# ------------------------------------------------------------------

class TestNamespaces:
    def test_simple_namespace(self, indexer):
        code = 'namespace ns {\nvoid func() {}\n}\n'
        result = _index(indexer, code)
        names = [s.name for s in result.symbols]
        assert "ns" in names
        assert "ns::func" in names
        ns_sym = next(s for s in result.symbols if s.name == "ns")
        assert ns_sym.kind == "namespace"

    def test_nested_namespaces(self, indexer):
        code = 'namespace outer {\nnamespace inner {\nvoid f() {}\n}\n}\n'
        result = _index(indexer, code)
        names = [s.name for s in result.symbols]
        assert "outer" in names
        assert "outer::inner" in names
        assert "outer::inner::f" in names


# ------------------------------------------------------------------
# Free functions
# ------------------------------------------------------------------

class TestFreeFunctions:
    def test_simple_function(self, indexer):
        code = 'void hello() {}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "hello")
        assert sym.kind == "function"
        assert sym.line == 1

    def test_function_with_params(self, indexer):
        code = 'int add(int a, int b) { return a + b; }\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "add")
        assert "int a" in sym.signature
        assert "int b" in sym.signature

    def test_function_return_type(self, indexer):
        code = 'double compute(int x) { return 0.0; }\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "compute")
        assert "-> double" in sym.signature

    def test_function_in_namespace(self, indexer):
        code = 'namespace ns {\nint helper(int x) { return x; }\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "ns::helper")
        assert sym.kind == "function"
        assert sym.parent_name == "ns"


# ------------------------------------------------------------------
# Classes and structs
# ------------------------------------------------------------------

class TestClasses:
    def test_class_definition(self, indexer):
        code = 'class Dog {\npublic:\n    void bark() {}\n};\n'
        result = _index(indexer, code)
        names = [s.name for s in result.symbols]
        assert "Dog" in names
        assert "Dog::bark" in names
        cls = next(s for s in result.symbols if s.name == "Dog")
        assert cls.kind == "class"

    def test_struct_definition(self, indexer):
        code = 'struct Point {\n    int x;\n    int y;\n};\n'
        result = _index(indexer, code)
        cls = next(s for s in result.symbols if s.name == "Point")
        assert cls.kind == "class"
        fields = [s for s in result.symbols if s.kind == "field"]
        field_names = [s.name for s in fields]
        assert "Point::x" in field_names
        assert "Point::y" in field_names

    def test_class_inheritance(self, indexer):
        code = 'class Cat : public Animal, private Pet {};\n'
        result = _index(indexer, code)
        bases = [(i.base_name, i.access) for i in result.inheritance]
        assert ("Animal", "public") in bases
        assert ("Pet", "private") in bases
        assert result.inheritance[0].derived_name == "Cat"

    def test_template_base_class(self, indexer):
        code = 'class MyVec : public std::vector<int> {};\n'
        result = _index(indexer, code)
        assert len(result.inheritance) >= 1

    def test_nested_class(self, indexer):
        code = 'class Outer {\npublic:\n    class Inner {\n    public:\n        void method() {}\n    };\n};\n'
        result = _index(indexer, code)
        names = [s.name for s in result.symbols]
        assert "Outer" in names
        assert "Outer::Inner" in names
        assert "Outer::Inner::method" in names

    def test_access_specifiers(self, indexer):
        code = (
            'class Foo {\n'
            'public:\n'
            '    void pub_method() {}\n'
            'private:\n'
            '    int priv_field;\n'
            'protected:\n'
            '    void prot_method() {}\n'
            '};\n'
        )
        result = _index(indexer, code)
        pub = next(s for s in result.symbols if s.name == "Foo::pub_method")
        assert pub.access == "public"
        priv = next(s for s in result.symbols if s.name == "Foo::priv_field")
        assert priv.access == "private"
        prot = next(s for s in result.symbols if s.name == "Foo::prot_method")
        assert prot.access == "protected"

    def test_default_access_class_vs_struct(self, indexer):
        class_code = 'class C {\n    int x;\n};\n'
        struct_code = 'struct S {\n    int x;\n};\n'
        c_result = _index(indexer, class_code)
        s_result = _index(indexer, struct_code)
        c_field = next(s for s in c_result.symbols if s.name == "C::x")
        s_field = next(s for s in s_result.symbols if s.name == "S::x")
        assert c_field.access == "private"
        assert s_field.access == "public"


# ------------------------------------------------------------------
# Constructors, destructors, operators
# ------------------------------------------------------------------

class TestSpecialMembers:
    def test_constructor(self, indexer):
        code = 'class Foo {\npublic:\n    Foo(int x) {}\n};\n'
        result = _index(indexer, code)
        ctor = next(s for s in result.symbols if "Foo::Foo" in s.name and s.kind == "constructor")
        assert ctor.kind == "constructor"

    def test_destructor(self, indexer):
        code = 'class Foo {\npublic:\n    ~Foo() {}\n};\n'
        result = _index(indexer, code)
        dtor = next(s for s in result.symbols if "~Foo" in s.name)
        assert dtor.kind == "destructor"

    def test_operator_overload(self, indexer):
        code = 'class Foo {\npublic:\n    int operator+(const Foo& other) { return 0; }\n};\n'
        result = _index(indexer, code)
        op = next(s for s in result.symbols if "operator" in s.name)
        assert op.kind == "method"

    def test_constructor_declaration(self, indexer):
        code = 'class Foo {\npublic:\n    explicit Foo(int x);\n};\n'
        result = _index(indexer, code)
        ctor = next(s for s in result.symbols if "Foo::Foo" in s.name)
        assert ctor.kind == "constructor"


# ------------------------------------------------------------------
# Templates
# ------------------------------------------------------------------

class TestTemplates:
    def test_template_class(self, indexer):
        code = 'template<typename T>\nclass Container {\npublic:\n    void add(T item) {}\n};\n'
        result = _index(indexer, code)
        names = [s.name for s in result.symbols]
        assert "Container" in names
        assert "Container::add" in names

    def test_template_function(self, indexer):
        code = 'template<typename T>\nT identity(T x) { return x; }\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "identity")
        assert sym.kind == "function"

    def test_template_method(self, indexer):
        code = (
            'class Foo {\npublic:\n'
            '    template<typename U>\n'
            '    U convert() { return U(); }\n'
            '};\n'
        )
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if "convert" in s.name)
        assert sym.kind == "method"
        assert sym.parent_name == "Foo"


# ------------------------------------------------------------------
# Enums
# ------------------------------------------------------------------

class TestEnums:
    def test_c_style_enum(self, indexer):
        code = 'enum Color { RED, GREEN, BLUE };\n'
        result = _index(indexer, code)
        enum_sym = next(s for s in result.symbols if s.name == "Color")
        assert enum_sym.kind == "enum"
        enumerators = [s for s in result.symbols if s.kind == "enumerator"]
        enames = [s.name for s in enumerators]
        assert "Color::RED" in enames
        assert "Color::GREEN" in enames
        assert "Color::BLUE" in enames

    def test_enum_class(self, indexer):
        code = 'enum class Direction { UP, DOWN, LEFT, RIGHT };\n'
        result = _index(indexer, code)
        enum_sym = next(s for s in result.symbols if s.name == "Direction")
        assert enum_sym.kind == "enum class"

    def test_nested_enum(self, indexer):
        code = 'class Foo {\npublic:\n    enum State { ON, OFF };\n};\n'
        result = _index(indexer, code)
        enum_sym = next(s for s in result.symbols if s.name == "Foo::State")
        assert enum_sym.kind == "enum"
        assert "Foo::State::ON" in [s.name for s in result.symbols]


# ------------------------------------------------------------------
# Typedefs and using aliases
# ------------------------------------------------------------------

class TestTypedefs:
    def test_typedef(self, indexer):
        code = 'typedef int MyInt;\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "MyInt")
        assert sym.kind == "typedef"

    def test_using_alias(self, indexer):
        code = 'using MyDouble = double;\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "MyDouble")
        assert sym.kind == "typedef"


# ------------------------------------------------------------------
# Function calls
# ------------------------------------------------------------------

class TestCalls:
    def test_simple_call(self, indexer):
        code = 'void caller() {\n    func();\n}\n'
        result = _index(indexer, code)
        calls = [c for c in result.calls if c.callee_name == "func"]
        assert len(calls) >= 1
        assert calls[0].caller_name == "caller"

    def test_method_call(self, indexer):
        code = 'void process() {\n    obj.method(1);\n}\n'
        result = _index(indexer, code)
        calls = [c for c in result.calls if c.callee_name == "method"]
        assert len(calls) >= 1
        assert calls[0].callee_expr == "obj.method"

    def test_qualified_call(self, indexer):
        code = 'void caller() {\n    std::cout << "hi";\n    ns::helper(1);\n}\n'
        result = _index(indexer, code)
        calls = [c for c in result.calls if "helper" in c.callee_name]
        assert len(calls) >= 1

    def test_new_expression(self, indexer):
        code = 'void caller() {\n    auto p = new Thing();\n}\n'
        result = _index(indexer, code)
        calls = [c for c in result.calls if c.callee_name == "Thing"]
        assert len(calls) >= 1
        assert "new" in calls[0].callee_expr


# ------------------------------------------------------------------
# Fields and variables
# ------------------------------------------------------------------

class TestFields:
    def test_class_fields(self, indexer):
        code = 'class Foo {\npublic:\n    int x;\n    double y;\n};\n'
        result = _index(indexer, code)
        fields = [s for s in result.symbols if s.kind == "field"]
        names = [f.name for f in fields]
        assert "Foo::x" in names
        assert "Foo::y" in names

    def test_pointer_field(self, indexer):
        code = 'class Foo {\n    int* ptr;\n};\n'
        result = _index(indexer, code)
        fields = [s for s in result.symbols if s.kind == "field"]
        assert any("ptr" in f.name for f in fields)

    def test_reference_field(self, indexer):
        code = 'class Foo {\n    const std::string& name_;\n};\n'
        result = _index(indexer, code)
        fields = [s for s in result.symbols if s.kind == "field"]
        assert any("name_" in f.name for f in fields)

    def test_global_variable(self, indexer):
        code = 'int global_var = 42;\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "global_var")
        assert sym.kind == "variable"


# ------------------------------------------------------------------
# Out-of-line definitions
# ------------------------------------------------------------------

class TestOutOfLine:
    def test_out_of_line_method(self, indexer):
        code = (
            'class Foo {\n'
            'public:\n'
            '    void method();\n'
            '};\n'
            'void Foo::method() {\n'
            '    helper();\n'
            '}\n'
        )
        result = _index(indexer, code)
        methods = [s for s in result.symbols if "method" in s.name]
        assert len(methods) >= 1
        defined = [s for s in methods if s.kind == "method"]
        assert any("Foo" in s.parent_name for s in defined)


# ------------------------------------------------------------------
# Extern "C"
# ------------------------------------------------------------------

class TestExternC:
    def test_extern_c_function(self, indexer):
        code = 'extern "C" void c_func();\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "c_func")
        assert sym.kind == "function" or sym.kind == "method"


# ------------------------------------------------------------------
# Complex / integration
# ------------------------------------------------------------------

class TestComplex:
    def test_full_file(self, indexer):
        code = (
            '#include <vector>\n'
            '#include "utils.h"\n'
            '\n'
            'namespace mylib {\n'
            '\n'
            'template<typename T>\n'
            'class Container {\n'
            'public:\n'
            '    Container() {}\n'
            '    ~Container() {}\n'
            '    void add(T item) {\n'
            '        data.push_back(item);\n'
            '    }\n'
            '    int size() const { return data.size(); }\n'
            'private:\n'
            '    std::vector<T> data;\n'
            '};\n'
            '\n'
            'class Derived : public Container<int> {\n'
            'public:\n'
            '    void process() {\n'
            '        add(42);\n'
            '    }\n'
            '};\n'
            '\n'
            'enum class Status { OK, ERROR };\n'
            '\n'
            'void helper() {\n'
            '    Derived d;\n'
            '    d.process();\n'
            '}\n'
            '\n'
            '} // namespace mylib\n'
        )
        result = _index(indexer, code)

        assert len(result.imports) == 2

        names = [s.name for s in result.symbols]
        assert "mylib" in names
        assert "mylib::Container" in names
        assert "mylib::Container::Container" in names
        assert "mylib::Container::~Container" in names
        assert "mylib::Container::add" in names
        assert "mylib::Container::size" in names
        assert "mylib::Derived" in names
        assert "mylib::Derived::process" in names
        assert "mylib::Status" in names
        assert "mylib::helper" in names

        assert any(i.derived_name == "mylib::Derived" for i in result.inheritance)

        assert any(c.callee_name == "process" for c in result.calls)
