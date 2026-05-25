"""TypeScript/JavaScript tree-sitter language indexer."""

from __future__ import annotations

from typing import Any

from polaris.parsing.base import LanguageIndexer
from polaris.parsing._helpers import node_text, find_child, find_children, qualify, make_error
from polaris.storage.writer import (
    FileParseResult, FileRecord, SymbolRecord, InheritanceRecord,
    CallRecord, ImportRecord,
)


class TypeScriptIndexer(LanguageIndexer):

    @property
    def language_name(self) -> str:
        return "typescript"

    @property
    def file_extensions(self) -> list[str]:
        return [".ts", ".tsx"]

    def index_file(self, filepath: str, source: bytes, tree: Any) -> FileParseResult:
        result = FileParseResult(
            file=FileRecord(path=filepath, language="typescript", size=len(source))
        )
        self._walk(tree.root_node, source, result, scope="")
        return result

    # ------------------------------------------------------------------
    # Tree walking
    # ------------------------------------------------------------------

    def _walk(self, node: Any, source: bytes, result: FileParseResult,
              scope: str) -> None:
        if node.type == "ERROR":
            result.errors.append(make_error(node, source))
            return

        handler = _DISPATCH.get(node.type)
        if handler:
            handler(self, node, source, result, scope)
        else:
            for child in node.children:
                self._walk(child, source, result, scope)

    # ------------------------------------------------------------------
    # Imports
    # ------------------------------------------------------------------

    def _handle_import(self, node: Any, source: bytes,
                       result: FileParseResult, scope: str) -> None:
        source_node = node.child_by_field_name("source")
        if not source_node:
            return
        module = self._string_value(source_node, source)
        clause = find_child(node, "import_clause")
        if not clause:
            result.imports.append(ImportRecord(
                module=module, line=node.start_point[0] + 1,
            ))
            return

        for child in clause.children:
            if child.type == "identifier":
                result.imports.append(ImportRecord(
                    module=module,
                    name=node_text(child, source),
                    alias="default",
                    line=node.start_point[0] + 1,
                ))
            elif child.type == "named_imports":
                for spec in find_children(child, "import_specifier"):
                    name_node = spec.child_by_field_name("name")
                    alias_node = spec.child_by_field_name("alias")
                    imp_name = node_text(name_node, source) if name_node else ""
                    alias = node_text(alias_node, source) if alias_node else ""
                    result.imports.append(ImportRecord(
                        module=module, name=imp_name, alias=alias,
                        line=node.start_point[0] + 1,
                    ))
            elif child.type == "namespace_import":
                ns_id = find_child(child, "identifier")
                alias = node_text(ns_id, source) if ns_id else ""
                result.imports.append(ImportRecord(
                    module=module, name="*", alias=alias,
                    line=node.start_point[0] + 1,
                ))

    # ------------------------------------------------------------------
    # Exports (unwrap to inner declaration)
    # ------------------------------------------------------------------

    def _handle_export(self, node: Any, source: bytes,
                       result: FileParseResult, scope: str) -> None:
        for child in node.children:
            handler = _DISPATCH.get(child.type)
            if handler:
                handler(self, child, source, result, scope)

    # ------------------------------------------------------------------
    # Functions
    # ------------------------------------------------------------------

    def _handle_function(self, node: Any, source: bytes,
                         result: FileParseResult, scope: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        qname = qualify(scope, name)
        sig = self._build_sig(node, source)

        result.symbols.append(SymbolRecord(
            name=qname, kind="function",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            signature=sig,
        ))

        body = node.child_by_field_name("body")
        if body:
            self._walk_body(body, source, result, qname)

    # ------------------------------------------------------------------
    # Classes
    # ------------------------------------------------------------------

    def _handle_class(self, node: Any, source: bytes,
                      result: FileParseResult, scope: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        qname = qualify(scope, name)

        result.symbols.append(SymbolRecord(
            name=qname, kind="class",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
        ))

        heritage = find_child(node, "class_heritage")
        if heritage:
            self._extract_heritage(heritage, source, result, qname)

        body = node.child_by_field_name("body")
        if body:
            self._walk_class_body(body, source, result, qname)

    def _extract_heritage(self, heritage: Any, source: bytes,
                          result: FileParseResult, qname: str) -> None:
        extends = find_child(heritage, "extends_clause")
        if extends:
            val = extends.child_by_field_name("value")
            if val:
                result.inheritance.append(InheritanceRecord(
                    derived_name=qname,
                    base_name=node_text(val, source),
                    access="extends",
                ))

        implements = find_child(heritage, "implements_clause")
        if implements:
            for child in implements.children:
                if child.type == "type_identifier":
                    result.inheritance.append(InheritanceRecord(
                        derived_name=qname,
                        base_name=node_text(child, source),
                        access="implements",
                    ))

    def _walk_class_body(self, body: Any, source: bytes,
                         result: FileParseResult, scope: str) -> None:
        pending_decorator: str = ""
        for child in body.children:
            if child.type == "decorator":
                id_node = find_child(child, "identifier")
                if id_node:
                    pending_decorator = node_text(id_node, source)
                continue

            if child.type == "method_definition":
                self._handle_method(child, source, result, scope, pending_decorator)
            elif child.type == "public_field_definition":
                self._handle_field(child, source, result, scope)
            pending_decorator = ""

    # ------------------------------------------------------------------
    # Methods (inside class body)
    # ------------------------------------------------------------------

    def _handle_method(self, node: Any, source: bytes,
                       result: FileParseResult, scope: str,
                       decorator: str = "") -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)

        is_static = any(c.type == "static" for c in node.children)
        access = self._extract_access_modifier(node)

        if name == "constructor":
            kind = "constructor"
        else:
            kind = "method"

        qname = qualify(scope, name)
        sig = self._build_sig(node, source)

        result.symbols.append(SymbolRecord(
            name=qname, kind=kind,
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            signature=sig,
            access=access,
            doc_comment=f"@{decorator}" if decorator else "",
        ))

        body = node.child_by_field_name("body")
        if body:
            self._walk_body(body, source, result, qname)

    # ------------------------------------------------------------------
    # Fields / Properties (inside class body)
    # ------------------------------------------------------------------

    def _handle_field(self, node: Any, source: bytes,
                      result: FileParseResult, scope: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        access = self._extract_access_modifier(node)

        result.symbols.append(SymbolRecord(
            name=qualify(scope, name),
            kind="property",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            access=access,
        ))

    # ------------------------------------------------------------------
    # Interfaces
    # ------------------------------------------------------------------

    def _handle_interface(self, node: Any, source: bytes,
                          result: FileParseResult, scope: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        qname = qualify(scope, name)

        result.symbols.append(SymbolRecord(
            name=qname, kind="interface",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
        ))

        body = node.child_by_field_name("body")
        if body:
            for child in body.children:
                if child.type == "property_signature":
                    pn = child.child_by_field_name("name")
                    if pn:
                        result.symbols.append(SymbolRecord(
                            name=qualify(qname, node_text(pn, source)),
                            kind="property",
                            line=child.start_point[0] + 1,
                            col=child.start_point[1],
                            end_line=child.end_point[0] + 1,
                            parent_name=qname,
                        ))
                elif child.type == "method_signature":
                    mn = child.child_by_field_name("name")
                    if mn:
                        result.symbols.append(SymbolRecord(
                            name=qualify(qname, node_text(mn, source)),
                            kind="method",
                            line=child.start_point[0] + 1,
                            col=child.start_point[1],
                            end_line=child.end_point[0] + 1,
                            parent_name=qname,
                        ))

        extends_clause = find_child(node, "extends_type_clause")
        if extends_clause:
            for child in extends_clause.children:
                if child.type == "type_identifier":
                    result.inheritance.append(InheritanceRecord(
                        derived_name=qname,
                        base_name=node_text(child, source),
                        access="extends",
                    ))

    # ------------------------------------------------------------------
    # Enums
    # ------------------------------------------------------------------

    def _handle_enum(self, node: Any, source: bytes,
                     result: FileParseResult, scope: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        qname = qualify(scope, name)

        result.symbols.append(SymbolRecord(
            name=qname, kind="enum",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
        ))

        body = node.child_by_field_name("body")
        if body:
            for child in body.children:
                mn = None
                if child.type == "enum_assignment":
                    mn = child.child_by_field_name("name")
                elif child.type == "property_identifier":
                    mn = child
                if mn:
                    result.symbols.append(SymbolRecord(
                        name=qualify(qname, node_text(mn, source)),
                        kind="field",
                        line=child.start_point[0] + 1,
                        col=child.start_point[1],
                        end_line=child.end_point[0] + 1,
                        parent_name=qname,
                    ))

    # ------------------------------------------------------------------
    # Type aliases
    # ------------------------------------------------------------------

    def _handle_type_alias(self, node: Any, source: bytes,
                           result: FileParseResult, scope: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        result.symbols.append(SymbolRecord(
            name=qualify(scope, name),
            kind="type_alias",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
        ))

    # ------------------------------------------------------------------
    # Lexical declarations (const/let/var with arrow functions)
    # ------------------------------------------------------------------

    def _handle_lexical(self, node: Any, source: bytes,
                        result: FileParseResult, scope: str) -> None:
        for child in node.children:
            if child.type == "variable_declarator":
                name_node = child.child_by_field_name("name")
                value_node = child.child_by_field_name("value")
                if not name_node:
                    continue
                name = node_text(name_node, source)
                if value_node and value_node.type == "arrow_function":
                    qname = qualify(scope, name)
                    sig = self._build_sig(value_node, source)
                    result.symbols.append(SymbolRecord(
                        name=qname, kind="function",
                        line=node.start_point[0] + 1,
                        col=node.start_point[1],
                        end_line=node.end_point[0] + 1,
                        parent_name=scope,
                        signature=sig,
                    ))
                    body = value_node.child_by_field_name("body")
                    if body:
                        self._walk_body(body, source, result, qname)

    # ------------------------------------------------------------------
    # Namespaces / modules
    # ------------------------------------------------------------------

    def _handle_expression_stmt(self, node: Any, source: bytes,
                                result: FileParseResult, scope: str) -> None:
        for child in node.children:
            if child.type == "internal_module":
                self._handle_namespace(child, source, result, scope)
            else:
                handler = _DISPATCH.get(child.type)
                if handler:
                    handler(self, child, source, result, scope)

    def _handle_namespace(self, node: Any, source: bytes,
                          result: FileParseResult, scope: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        qname = qualify(scope, name)

        result.symbols.append(SymbolRecord(
            name=qname, kind="namespace",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
        ))

        body = node.child_by_field_name("body")
        if body:
            for child in body.children:
                if child.type == "export_statement":
                    self._handle_export(child, source, result, qname)
                else:
                    handler = _DISPATCH.get(child.type)
                    if handler:
                        handler(self, child, source, result, qname)
                    else:
                        self._walk(child, source, result, qname)

    # ------------------------------------------------------------------
    # Call extraction
    # ------------------------------------------------------------------

    def _walk_body(self, node: Any, source: bytes,
                   result: FileParseResult, caller: str) -> None:
        if node.type == "call_expression":
            self._handle_call(node, source, result, caller)
        elif node.type == "new_expression":
            self._handle_new(node, source, result, caller)
        for child in node.children:
            self._walk_body(child, source, result, caller)

    def _handle_call(self, node: Any, source: bytes,
                     result: FileParseResult, caller: str) -> None:
        func_node = node.children[0] if node.children else None
        if not func_node:
            return
        expr = node_text(func_node, source)
        if func_node.type == "identifier":
            callee = expr
        elif func_node.type == "member_expression":
            prop = func_node.child_by_field_name("property")
            callee = node_text(prop, source) if prop else expr
        else:
            callee = expr

        result.calls.append(CallRecord(
            caller_name=caller,
            callee_name=callee,
            call_line=node.start_point[0] + 1,
            call_col=node.start_point[1],
            callee_expr=expr,
        ))

    def _handle_new(self, node: Any, source: bytes,
                    result: FileParseResult, caller: str) -> None:
        if len(node.children) < 2:
            return
        type_node = node.children[1]
        callee = node_text(type_node, source)
        result.calls.append(CallRecord(
            caller_name=caller,
            callee_name=callee,
            call_line=node.start_point[0] + 1,
            call_col=node.start_point[1],
            callee_expr=f"new {callee}",
        ))

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_access_modifier(node: Any) -> str:
        for child in node.children:
            if child.type == "accessibility_modifier":
                if child.children:
                    return child.children[0].type
                return ""
        return ""

    def _build_sig(self, node: Any, source: bytes) -> str:
        params = node.child_by_field_name("parameters")
        if params:
            return node_text(params, source)
        return ""

    @staticmethod
    def _string_value(str_node: Any, source: bytes) -> str:
        frag = find_child(str_node, "string_fragment")
        if frag:
            return node_text(frag, source)
        raw = node_text(str_node, source)
        return raw.strip("'\"")


class JavaScriptIndexer(TypeScriptIndexer):

    @property
    def language_name(self) -> str:
        return "javascript"

    @property
    def file_extensions(self) -> list[str]:
        return [".js", ".jsx"]

    def index_file(self, filepath: str, source: bytes, tree: Any) -> FileParseResult:
        result = FileParseResult(
            file=FileRecord(path=filepath, language="javascript", size=len(source))
        )
        self._walk(tree.root_node, source, result, scope="")
        return result


_DISPATCH: dict[str, Any] = {
    "import_statement": TypeScriptIndexer._handle_import,
    "export_statement": TypeScriptIndexer._handle_export,
    "function_declaration": TypeScriptIndexer._handle_function,
    "class_declaration": TypeScriptIndexer._handle_class,
    "abstract_class_declaration": TypeScriptIndexer._handle_class,
    "interface_declaration": TypeScriptIndexer._handle_interface,
    "enum_declaration": TypeScriptIndexer._handle_enum,
    "type_alias_declaration": TypeScriptIndexer._handle_type_alias,
    "lexical_declaration": TypeScriptIndexer._handle_lexical,
    "expression_statement": TypeScriptIndexer._handle_expression_stmt,
}
