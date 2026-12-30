"""Python language indexer using tree-sitter."""

from __future__ import annotations

import os
from typing import Any

from polaris.parsing.base import LanguageIndexer
from polaris.storage.writer import (
    CallRecord,
    FileParseResult,
    FileRecord,
    ImportRecord,
    InheritanceRecord,
    ParseErrorRecord,
    SymbolRecord,
)


class PythonIndexer(LanguageIndexer):
    @property
    def language_name(self) -> str:
        return "python"

    @property
    def file_extensions(self) -> list[str]:
        return [".py", ".pyi"]

    def index_file(self, filepath: str, source: bytes, tree: Any) -> FileParseResult:
        result = FileParseResult(
            file=FileRecord(
                path=filepath,
                language="python",
                mtime=0.0,
                size=len(source),
            )
        )
        self._walk(tree.root_node, source, result, parent_name="")
        return result

    def _walk(
        self,
        node: Any,
        source: bytes,
        result: FileParseResult,
        parent_name: str,
    ) -> None:
        if node.type == "ERROR":
            result.errors.append(ParseErrorRecord(
                line=node.start_point[0] + 1,
                col=node.start_point[1],
                snippet=source[node.start_byte:node.end_byte][:100].decode("utf-8", errors="replace"),
            ))

        if node.type == "decorated_definition":
            self._handle_decorated(node, source, result, parent_name)
        elif node.type == "function_definition":
            self._handle_function(node, source, result, parent_name)
        elif node.type == "class_definition":
            self._handle_class(node, source, result, parent_name)
        elif node.type == "import_statement":
            self._handle_import(node, source, result)
        elif node.type == "import_from_statement":
            self._handle_from_import(node, source, result)
        elif node.type == "call":
            self._handle_call(node, source, result, parent_name)
        else:
            for child in node.children:
                self._walk(child, source, result, parent_name)

    def _handle_decorated(
        self, node: Any, source: bytes, result: FileParseResult, parent_name: str
    ) -> None:
        """Handle decorated_definition by extracting decorators and delegating to the inner definition."""
        decorators: list[str] = []
        inner = None
        for child in node.children:
            if child.type == "decorator":
                for sub in child.children:
                    if sub.type == "identifier":
                        decorators.append(self._node_text(sub, source))
                    elif sub.type == "attribute":
                        decorators.append(self._node_text(sub, source))
            elif child.type == "function_definition":
                inner = child
            elif child.type == "class_definition":
                inner = child
        if inner is not None:
            if inner.type == "function_definition":
                self._handle_function(inner, source, result, parent_name, decorators)
            elif inner.type == "class_definition":
                self._handle_class(inner, source, result, parent_name)

    def _handle_function(
        self, node: Any, source: bytes, result: FileParseResult, parent_name: str,
        decorators: list[str] | None = None,
    ) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = self._node_text(name_node, source)
        qualified = f"{parent_name}.{name}" if parent_name else name

        params_node = node.child_by_field_name("parameters")
        signature = self._node_text(params_node, source) if params_node else "()"

        return_node = node.child_by_field_name("return_type")
        if return_node:
            signature += f" -> {self._node_text(return_node, source)}"

        doc = self._extract_docstring(node, source)

        if decorators is None:
            decorators = self._get_decorators(node, source)
        kind = "method" if parent_name else "function"
        if any(d in ("staticmethod", "classmethod") for d in decorators):
            kind = "method"
        if any(d == "property" for d in decorators):
            kind = "property"

        result.symbols.append(SymbolRecord(
            name=qualified,
            kind=kind,
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=parent_name,
            signature=signature,
            doc_comment=doc,
        ))

        body = node.child_by_field_name("body")
        if body:
            for child in body.children:
                self._walk(child, source, result, parent_name=qualified)

    def _handle_class(
        self, node: Any, source: bytes, result: FileParseResult, parent_name: str
    ) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = self._node_text(name_node, source)
        qualified = f"{parent_name}.{name}" if parent_name else name

        superclasses = node.child_by_field_name("superclasses")
        bases: list[str] = []
        if superclasses:
            for child in superclasses.children:
                if child.type in ("identifier", "attribute"):
                    base = self._node_text(child, source)
                    bases.append(base)

        doc = self._extract_docstring(node, source)

        result.symbols.append(SymbolRecord(
            name=qualified,
            kind="class",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=parent_name,
            signature=f"({', '.join(bases)})" if bases else "",
            doc_comment=doc,
        ))

        for base in bases:
            result.inheritance.append(InheritanceRecord(
                derived_name=qualified,
                base_name=base,
            ))

        body = node.child_by_field_name("body")
        if body:
            for child in body.children:
                self._walk(child, source, result, parent_name=qualified)

    def _handle_import(self, node: Any, source: bytes, result: FileParseResult) -> None:
        for child in node.children:
            if child.type == "dotted_name":
                module = self._node_text(child, source)
                result.imports.append(ImportRecord(
                    module=module,
                    line=node.start_point[0] + 1,
                ))
            elif child.type == "aliased_import":
                name_node = child.child_by_field_name("name")
                alias_node = child.child_by_field_name("alias")
                if name_node:
                    module = self._node_text(name_node, source)
                    alias = self._node_text(alias_node, source) if alias_node else ""
                    result.imports.append(ImportRecord(
                        module=module,
                        alias=alias,
                        line=node.start_point[0] + 1,
                    ))

    def _handle_from_import(self, node: Any, source: bytes, result: FileParseResult) -> None:
        module_node = node.child_by_field_name("module_name")
        module = self._node_text(module_node, source) if module_node else ""

        for child in node.children:
            if child.type == "dotted_name" and child != module_node:
                name = self._node_text(child, source)
                result.imports.append(ImportRecord(
                    module=module,
                    name=name,
                    line=node.start_point[0] + 1,
                ))
            elif child.type == "aliased_import":
                name_node = child.child_by_field_name("name")
                alias_node = child.child_by_field_name("alias")
                if name_node:
                    result.imports.append(ImportRecord(
                        module=module,
                        name=self._node_text(name_node, source),
                        alias=self._node_text(alias_node, source) if alias_node else "",
                        line=node.start_point[0] + 1,
                    ))
            elif child.type == "wildcard_import":
                result.imports.append(ImportRecord(
                    module=module,
                    name="*",
                    line=node.start_point[0] + 1,
                ))

    def _handle_call(
        self, node: Any, source: bytes, result: FileParseResult, parent_name: str
    ) -> None:
        func_node = node.child_by_field_name("function")
        if not func_node:
            for child in node.children:
                self._walk(child, source, result, parent_name)
            return

        callee_expr = self._node_text(func_node, source)
        if func_node.type == "identifier":
            callee_name = callee_expr
        elif func_node.type == "attribute":
            attr = func_node.child_by_field_name("attribute")
            callee_name = self._node_text(attr, source) if attr else callee_expr
        else:
            callee_name = callee_expr

        if parent_name:
            result.calls.append(CallRecord(
                caller_name=parent_name,
                callee_name=callee_name,
                caller_line=node.start_point[0] + 1,
                call_line=node.start_point[0] + 1,
                call_col=node.start_point[1],
                callee_expr=callee_expr,
            ))

        args_node = node.child_by_field_name("arguments")
        if args_node:
            for child in args_node.children:
                self._walk(child, source, result, parent_name)

    def _extract_docstring(self, node: Any, source: bytes) -> str:
        body = node.child_by_field_name("body")
        if not body or not body.children:
            return ""
        first = body.children[0]
        if first.type == "expression_statement" and first.children:
            expr = first.children[0]
            if expr.type == "string":
                text = self._node_text(expr, source)
                return text.strip("\"'").strip()
        return ""

    def _get_decorators(self, node: Any, source: bytes) -> list[str]:
        decorators: list[str] = []
        for child in node.children:
            if child.type == "decorator":
                for sub in child.children:
                    if sub.type == "identifier":
                        decorators.append(self._node_text(sub, source))
                    elif sub.type == "attribute":
                        decorators.append(self._node_text(sub, source))
        return decorators

    @staticmethod
    def _node_text(node: Any, source: bytes) -> str:
        return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")
