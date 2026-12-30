"""Tests for the TypeScript tree-sitter indexer."""

import pytest
from polaris.parsing.typescript_indexer import TypeScriptIndexer
from polaris.parsing.grammar_loader import parse_source


@pytest.fixture
def indexer():
    return TypeScriptIndexer()


def _index(indexer, code: str):
    source = code.encode("utf-8")
    tree = parse_source("typescript", source)
    return indexer.index_file("test.ts", source, tree)


# ------------------------------------------------------------------
# Functions
# ------------------------------------------------------------------

class TestFunctions:
    def test_function_declaration(self, indexer):
        code = 'function hello(): void {}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "hello")
        assert sym.kind == "function"

    def test_arrow_function_const(self, indexer):
        code = 'const greet = (name: string): string => { return name; };\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "greet")
        assert sym.kind == "function"

    def test_function_with_params(self, indexer):
        code = 'function add(x: number, y: number): number { return x + y; }\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "add")
        assert "x" in sym.signature
        assert "y" in sym.signature

    def test_async_function(self, indexer):
        code = 'async function fetchData(): Promise<void> {}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "fetchData")
        assert sym.kind == "function"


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
            '    bark(): void {}\n'
            '    name(): string { return ""; }\n'
            '}\n'
        )
        result = _index(indexer, code)
        names = [s.name for s in result.symbols]
        assert "Dog" in names
        assert "Dog.bark" in names
        assert "Dog.name" in names

    def test_class_with_constructor(self, indexer):
        code = (
            'class Dog {\n'
            '    constructor(name: string) {}\n'
            '}\n'
        )
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Dog.constructor")
        assert sym.kind == "constructor"

    def test_class_with_properties(self, indexer):
        code = (
            'class Dog {\n'
            '    name: string;\n'
            '    age: number;\n'
            '}\n'
        )
        result = _index(indexer, code)
        props = [s for s in result.symbols if s.kind == "property"]
        names = [p.name for p in props]
        assert "Dog.name" in names
        assert "Dog.age" in names


# ------------------------------------------------------------------
# Interfaces
# ------------------------------------------------------------------

class TestInterfaces:
    def test_simple_interface(self, indexer):
        code = 'interface Animal {\n    name: string;\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Animal")
        assert sym.kind == "interface"

    def test_interface_with_methods(self, indexer):
        code = (
            'interface Animal {\n'
            '    speak(): string;\n'
            '    move(): void;\n'
            '}\n'
        )
        result = _index(indexer, code)
        methods = [s for s in result.symbols if s.parent_name == "Animal"]
        names = [m.name for m in methods]
        assert "Animal.speak" in names
        assert "Animal.move" in names

    def test_interface_properties(self, indexer):
        code = 'interface Config {\n    host: string;\n    port: number;\n}\n'
        result = _index(indexer, code)
        props = [s for s in result.symbols if s.parent_name == "Config"]
        names = [p.name for p in props]
        assert "Config.host" in names
        assert "Config.port" in names


# ------------------------------------------------------------------
# Inheritance
# ------------------------------------------------------------------

class TestInheritance:
    def test_extends_class(self, indexer):
        code = 'class Dog extends Animal {}\n'
        result = _index(indexer, code)
        inh = [i for i in result.inheritance if i.derived_name == "Dog"]
        assert any(i.base_name == "Animal" for i in inh)

    def test_implements_interface(self, indexer):
        code = 'class Dog extends Animal implements Speakable {}\n'
        result = _index(indexer, code)
        inh = [i for i in result.inheritance if i.derived_name == "Dog"]
        assert any(i.base_name == "Animal" for i in inh)
        assert any(i.base_name == "Speakable" for i in inh)

    def test_implements_multiple(self, indexer):
        code = 'class Dog implements Speakable, Serializable {}\n'
        result = _index(indexer, code)
        inh = [i for i in result.inheritance if i.derived_name == "Dog"]
        bases = [i.base_name for i in inh]
        assert "Speakable" in bases
        assert "Serializable" in bases


# ------------------------------------------------------------------
# Enums
# ------------------------------------------------------------------

class TestEnums:
    def test_string_enum(self, indexer):
        code = 'enum Color {\n    Red = "RED",\n    Green = "GREEN",\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Color")
        assert sym.kind == "enum"

    def test_enum_members(self, indexer):
        code = 'enum Color {\n    Red = "RED",\n    Green = "GREEN",\n}\n'
        result = _index(indexer, code)
        members = [s for s in result.symbols if s.parent_name == "Color"]
        names = [m.name for m in members]
        assert "Color.Red" in names
        assert "Color.Green" in names


# ------------------------------------------------------------------
# Type aliases
# ------------------------------------------------------------------

class TestTypeAliases:
    def test_simple_type_alias(self, indexer):
        code = 'type ID = string;\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "ID")
        assert sym.kind == "type_alias"

    def test_union_type_alias(self, indexer):
        code = 'type StringOrNumber = string | number;\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "StringOrNumber")
        assert sym.kind == "type_alias"


# ------------------------------------------------------------------
# Imports
# ------------------------------------------------------------------

class TestImports:
    def test_named_import(self, indexer):
        code = "import { Component } from '@angular/core';\n"
        result = _index(indexer, code)
        imp = next(i for i in result.imports if i.name == "Component")
        assert imp.module == "@angular/core"

    def test_default_import(self, indexer):
        code = "import React from 'react';\n"
        result = _index(indexer, code)
        imp = next(i for i in result.imports if i.name == "React")
        assert imp.alias == "default"

    def test_namespace_import(self, indexer):
        code = "import * as fs from 'fs';\n"
        result = _index(indexer, code)
        imp = next(i for i in result.imports if i.name == "*")
        assert imp.alias == "fs"

    def test_multiple_named_imports(self, indexer):
        code = "import { A, B, C } from 'module';\n"
        result = _index(indexer, code)
        names = [i.name for i in result.imports]
        assert "A" in names
        assert "B" in names
        assert "C" in names

    def test_side_effect_import(self, indexer):
        code = "import './styles.css';\n"
        result = _index(indexer, code)
        assert any(i.module == "./styles.css" for i in result.imports)


# ------------------------------------------------------------------
# Exports
# ------------------------------------------------------------------

class TestExports:
    def test_export_function(self, indexer):
        code = 'export function hello(): void {}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "hello")
        assert sym.kind == "function"

    def test_export_class(self, indexer):
        code = 'export class Dog {}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Dog")
        assert sym.kind == "class"

    def test_export_interface(self, indexer):
        code = 'export interface Animal { name: string; }\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Animal")
        assert sym.kind == "interface"


# ------------------------------------------------------------------
# Calls
# ------------------------------------------------------------------

class TestCalls:
    def test_function_call(self, indexer):
        code = 'function caller() {\n    helper();\n}\n'
        result = _index(indexer, code)
        calls = [c for c in result.calls if c.callee_name == "helper"]
        assert len(calls) >= 1

    def test_method_call(self, indexer):
        code = 'function run() {\n    obj.process(1);\n}\n'
        result = _index(indexer, code)
        calls = [c for c in result.calls if c.callee_name == "process"]
        assert len(calls) >= 1

    def test_new_expression(self, indexer):
        code = 'function run() {\n    const d = new Dog("Rex");\n}\n'
        result = _index(indexer, code)
        calls = [c for c in result.calls if c.callee_name == "Dog"]
        assert len(calls) >= 1
        assert "new" in calls[0].callee_expr

    def test_chained_call(self, indexer):
        code = 'function run() {\n    console.log("hi");\n}\n'
        result = _index(indexer, code)
        calls = [c for c in result.calls if c.callee_name == "log"]
        assert len(calls) >= 1


# ------------------------------------------------------------------
# Namespaces
# ------------------------------------------------------------------

class TestNamespaces:
    def test_namespace_declaration(self, indexer):
        code = 'namespace MyApp {\n    export function init(): void {}\n}\n'
        result = _index(indexer, code)
        names = [s.name for s in result.symbols]
        assert "MyApp" in names
        assert "MyApp.init" in names


# ------------------------------------------------------------------
# Access modifiers
# ------------------------------------------------------------------

class TestAccessModifiers:
    def test_private_property(self, indexer):
        code = 'class Foo {\n    private name: string;\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Foo.name")
        assert sym.access == "private"

    def test_public_method(self, indexer):
        code = 'class Foo {\n    public run(): void {}\n}\n'
        result = _index(indexer, code)
        sym = next(s for s in result.symbols if s.name == "Foo.run")
        assert sym.access == "public"


# ------------------------------------------------------------------
# Complex / integration
# ------------------------------------------------------------------

class TestComplex:
    def test_full_file(self, indexer):
        code = (
            "import { Component } from '@angular/core';\n"
            "import * as fs from 'fs';\n\n"
            "export interface Animal {\n"
            "    name: string;\n"
            "    speak(): string;\n"
            "}\n\n"
            "export class Dog extends Animal {\n"
            "    private _name: string;\n\n"
            "    constructor(name: string) {\n"
            "        super();\n"
            "        this._name = name;\n"
            "    }\n\n"
            "    speak(): string {\n"
            "        console.log(this._name);\n"
            "        return this._name;\n"
            "    }\n"
            "}\n\n"
            "enum Color {\n"
            "    Red = 'RED',\n"
            "    Green = 'GREEN',\n"
            "}\n\n"
            "type ID = string;\n\n"
            "const greet = (name: string): string => {\n"
            "    return name;\n"
            "};\n"
        )
        result = _index(indexer, code)

        assert len(result.imports) >= 2

        names = [s.name for s in result.symbols]
        assert "Animal" in names
        assert "Animal.name" in names
        assert "Animal.speak" in names
        assert "Dog" in names
        assert "Dog._name" in names
        assert "Dog.constructor" in names
        assert "Dog.speak" in names
        assert "Color" in names
        assert "Color.Red" in names
        assert "ID" in names
        assert "greet" in names

        assert any(i.derived_name == "Dog" for i in result.inheritance)
        assert any(c.callee_name == "log" for c in result.calls)
