"""Tests for the Rust tree-sitter indexer."""

import pytest
from polaris.parsing.rust_indexer import RustIndexer
from polaris.parsing.grammar_loader import parse_source


@pytest.fixture
def indexer():
    return RustIndexer()


def _index(indexer, code: str):
    source = code.encode("utf-8")
    tree = parse_source("rust", source)
    return indexer.index_file("test.rs", source, tree)


# ------------------------------------------------------------------
# Functions
# ------------------------------------------------------------------

class TestFunctions:
    def test_simple_function(self, indexer):
        code = 'fn hello() {}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "hello")
        assert sym.kind == "function"
        assert sym.line == 1

    def test_function_with_params(self, indexer):
        code = 'fn add(x: i32, y: i32) -> i32 { x + y }\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "add")
        assert "x: i32" in sym.signature
        assert "y: i32" in sym.signature

    def test_function_return_type(self, indexer):
        code = 'fn compute(x: i32) -> f64 { 0.0 }\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "compute")
        assert "f64" in sym.signature

    def test_pub_function(self, indexer):
        code = 'pub fn exported() {}\nfn private_fn() {}\n'
        result = _index(indexer, code)
        exp = next(s for s in result.symbols if s.name == "exported")
        priv = next(s for s in result.symbols if s.name == "private_fn")
        assert exp.access == "pub"
        assert priv.access == "private"

    def test_async_function(self, indexer):
        code = 'async fn fetch() {}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "fetch")
        assert sym.kind == "function"


# ------------------------------------------------------------------
# Structs
# ------------------------------------------------------------------

class TestStructs:
    def test_simple_struct(self, indexer):
        code = 'struct Point {\n    x: f64,\n    y: f64,\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Point")
        assert sym.kind == "struct"

    def test_struct_fields(self, indexer):
        code = 'struct Dog {\n    pub name: String,\n    age: u32,\n}\n'
        result = _index(indexer, code)
        fields = [s for s in result.symbols if s.kind == "field"]
        names = [f.name for f in fields]
        assert "Dog::name" in names
        assert "Dog::age" in names

    def test_struct_field_visibility(self, indexer):
        code = 'struct Foo {\n    pub visible: i32,\n    hidden: i32,\n}\n'
        result = _index(indexer, code)
        vis = next(s for s in result.symbols if s.name == "Foo::visible")
        hid = next(s for s in result.symbols if s.name == "Foo::hidden")
        assert vis.access == "pub"
        assert hid.access == "private"

    def test_unit_struct(self, indexer):
        code = 'struct Unit;\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Unit")
        assert sym.kind == "struct"


# ------------------------------------------------------------------
# Enums
# ------------------------------------------------------------------

class TestEnums:
    def test_simple_enum(self, indexer):
        code = 'enum Color {\n    Red,\n    Green,\n    Blue,\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Color")
        assert sym.kind == "enum"

    def test_enum_variants(self, indexer):
        code = 'enum Color {\n    Red,\n    Green,\n    Blue,\n}\n'
        result = _index(indexer, code)
        variants = [s for s in result.symbols if s.kind == "enumerator"]
        names = [v.name for v in variants]
        assert "Color::Red" in names
        assert "Color::Green" in names
        assert "Color::Blue" in names

    def test_enum_with_data(self, indexer):
        code = 'enum Shape {\n    Circle(f64),\n    Rect(f64, f64),\n}\n'
        result = _index(indexer, code)
        variants = [s for s in result.symbols if s.kind == "enumerator"]
        names = [v.name for v in variants]
        assert "Shape::Circle" in names
        assert "Shape::Rect" in names


# ------------------------------------------------------------------
# Traits
# ------------------------------------------------------------------

class TestTraits:
    def test_simple_trait(self, indexer):
        code = 'trait Animal {\n    fn speak(&self) -> String;\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Animal")
        assert sym.kind == "trait"

    def test_trait_methods(self, indexer):
        code = (
            'trait Animal {\n'
            '    fn speak(&self) -> String;\n'
            '    fn name(&self) -> &str;\n'
            '}\n'
        )
        result = _index(indexer, code)
        methods = [s for s in result.symbols if s.parent_name == "Animal"]
        names = [m.name for m in methods]
        assert "Animal::speak" in names
        assert "Animal::name" in names

    def test_trait_with_default_method(self, indexer):
        code = (
            'trait Greetable {\n'
            '    fn greet(&self) -> String {\n'
            '        String::from("hello")\n'
            '    }\n'
            '}\n'
        )
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Greetable::greet")
        assert sym.kind == "method"


# ------------------------------------------------------------------
# Impl blocks
# ------------------------------------------------------------------

class TestImplBlocks:
    def test_impl_methods(self, indexer):
        code = (
            'struct Dog {}\n\n'
            'impl Dog {\n'
            '    pub fn new() -> Self { Dog {} }\n'
            '    fn bark(&self) {}\n'
            '}\n'
        )
        result = _index(indexer, code)
        names = [s.name for s in result.symbols]
        assert "Dog::new" in names
        assert "Dog::bark" in names
        new = next(s for s in result.symbols if s.name == "Dog::new")
        assert new.kind == "method"
        assert new.parent_name == "Dog"

    def test_impl_trait_for_type(self, indexer):
        code = (
            'struct Dog {}\n'
            'trait Animal {\n'
            '    fn speak(&self);\n'
            '}\n\n'
            'impl Animal for Dog {\n'
            '    fn speak(&self) {}\n'
            '}\n'
        )
        result = _index(indexer, code)
        inh = [i for i in result.inheritance if i.derived_name == "Dog"]
        assert any(i.base_name == "Animal" for i in inh)
        assert any(s.name == "Dog::speak" for s in result.symbols)

    def test_multiple_impls(self, indexer):
        code = (
            'struct Foo {}\n\n'
            'impl Foo {\n'
            '    fn method_a(&self) {}\n'
            '}\n\n'
            'impl Foo {\n'
            '    fn method_b(&self) {}\n'
            '}\n'
        )
        result = _index(indexer, code)
        names = [s.name for s in result.symbols]
        assert "Foo::method_a" in names
        assert "Foo::method_b" in names


# ------------------------------------------------------------------
# Modules
# ------------------------------------------------------------------

class TestModules:
    def test_inline_module(self, indexer):
        code = 'mod utils {\n    pub fn helper() {}\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "utils")
        assert sym.kind == "module"
        assert any(s.name == "utils::helper" for s in result.symbols)

    def test_nested_modules(self, indexer):
        code = (
            'mod outer {\n'
            '    mod inner {\n'
            '        pub fn deep() {}\n'
            '    }\n'
            '}\n'
        )
        result = _index(indexer, code)
        names = [s.name for s in result.symbols]
        assert "outer" in names
        assert "outer::inner" in names
        assert "outer::inner::deep" in names

    def test_mod_declaration_no_body(self, indexer):
        code = 'mod utils;\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "utils")
        assert sym.kind == "module"


# ------------------------------------------------------------------
# Use declarations (imports)
# ------------------------------------------------------------------

class TestUseDeclarations:
    def test_simple_use(self, indexer):
        code = 'use std::collections::HashMap;\n'
        result = _index(indexer, code)
        imp = next(i for i in result.imports if i.name == "HashMap")
        assert imp.module == "std::collections"

    def test_grouped_use(self, indexer):
        code = 'use std::io::{Read, Write};\n'
        result = _index(indexer, code)
        names = [i.name for i in result.imports]
        assert "Read" in names
        assert "Write" in names

    def test_glob_use(self, indexer):
        code = 'use std::io::*;\n'
        result = _index(indexer, code)
        imp = next(i for i in result.imports if i.name == "*")
        assert "std::io" in imp.module

    def test_aliased_use(self, indexer):
        code = 'use std::collections::HashMap as Map;\n'
        result = _index(indexer, code)
        imp = next(i for i in result.imports if i.name == "HashMap")
        assert imp.alias == "Map"


# ------------------------------------------------------------------
# Type aliases, constants, statics
# ------------------------------------------------------------------

class TestTypeAliases:
    def test_type_alias(self, indexer):
        code = 'type MyResult = Result<i32, String>;\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "MyResult")
        assert sym.kind == "type_alias"

class TestConstants:
    def test_const(self, indexer):
        code = 'const MAX: usize = 100;\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "MAX")
        assert sym.kind == "constant"

    def test_static(self, indexer):
        code = 'static GLOBAL: &str = "hello";\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "GLOBAL")
        assert sym.kind == "static"

    def test_const_visibility(self, indexer):
        code = 'pub const PUBLIC: i32 = 1;\nconst PRIVATE: i32 = 2;\n'
        result = _index(indexer, code)
        pub = next(s for s in result.symbols if s.name == "PUBLIC")
        priv = next(s for s in result.symbols if s.name == "PRIVATE")
        assert pub.access == "pub"
        assert priv.access == "private"


# ------------------------------------------------------------------
# Calls
# ------------------------------------------------------------------

class TestCalls:
    def test_function_call(self, indexer):
        code = 'fn caller() {\n    helper();\n}\n'
        result = _index(indexer, code)
        calls = [c for c in result.calls if c.callee_name == "helper"]
        assert len(calls) >= 1

    def test_method_call(self, indexer):
        code = 'fn run() {\n    obj.process();\n}\n'
        result = _index(indexer, code)
        calls = [c for c in result.calls if c.callee_name == "process"]
        assert len(calls) >= 1

    def test_qualified_call(self, indexer):
        code = 'fn run() {\n    String::from("hello");\n}\n'
        result = _index(indexer, code)
        calls = [c for c in result.calls if c.callee_name == "from"]
        assert len(calls) >= 1

    def test_macro_invocation(self, indexer):
        code = 'fn run() {\n    println!("hi");\n}\n'
        result = _index(indexer, code)
        calls = [c for c in result.calls if c.callee_name == "println"]
        assert len(calls) >= 1
        assert "println!" in calls[0].callee_expr


# ------------------------------------------------------------------
# Macro definitions
# ------------------------------------------------------------------

class TestMacros:
    def test_macro_definition(self, indexer):
        code = 'macro_rules! my_macro {\n    () => { 42 };\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "my_macro")
        assert sym.kind == "macro"


# ------------------------------------------------------------------
# Complex / integration
# ------------------------------------------------------------------

class TestComplex:
    def test_full_file(self, indexer):
        code = (
            'use std::collections::HashMap;\n'
            'use std::io::{Read, Write};\n\n'
            'mod utils {\n'
            '    pub fn helper() -> i32 { 42 }\n'
            '}\n\n'
            'pub struct Dog {\n'
            '    pub name: String,\n'
            '    age: u32,\n'
            '}\n\n'
            'pub trait Animal {\n'
            '    fn speak(&self) -> String;\n'
            '}\n\n'
            'impl Dog {\n'
            '    pub fn new(name: String) -> Self {\n'
            '        Dog { name, age: 0 }\n'
            '    }\n'
            '}\n\n'
            'impl Animal for Dog {\n'
            '    fn speak(&self) -> String {\n'
            '        self.name.clone()\n'
            '    }\n'
            '}\n\n'
            'enum Color {\n'
            '    Red,\n'
            '    Green,\n'
            '    Blue,\n'
            '}\n\n'
            'const MAX: usize = 100;\n'
        )
        result = _index(indexer, code)

        assert len(result.imports) >= 3

        names = [s.name for s in result.symbols]
        assert "utils" in names
        assert "utils::helper" in names
        assert "Dog" in names
        assert "Dog::name" in names
        assert "Dog::age" in names
        assert "Animal" in names
        assert "Animal::speak" in names
        assert "Dog::new" in names
        assert "Dog::speak" in names
        assert "Color" in names
        assert "Color::Red" in names
        assert "MAX" in names

        inh = [i for i in result.inheritance if i.derived_name == "Dog"]
        assert any(i.base_name == "Animal" for i in inh)
