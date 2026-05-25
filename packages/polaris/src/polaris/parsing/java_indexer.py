"""Java tree-sitter language indexer."""

from __future__ import annotations

from typing import Any

from polaris.parsing.base import LanguageIndexer
from polaris.parsing._helpers import node_text, find_child, find_children, qualify, make_error
from polaris.storage.writer import (
    FileParseResult, FileRecord, SymbolRecord, InheritanceRecord,
    CallRecord, ImportRecord,
)


class JavaIndexer(LanguageIndexer):

    @property
    def language_name(self) -> str:
        return "java"

    @property
    def file_extensions(self) -> list[str]:
        return [".java"]

    def index_file(self, filepath: str, source: bytes, tree: Any) -> FileParseResult:
        result = FileParseResult(
            file=FileRecord(path=filepath, language="java", size=len(source))
        )
        self._walk(tree.root_node, source, result, scope="", access="")
        return result

    # ------------------------------------------------------------------
    # Tree walking
    # ------------------------------------------------------------------

    def _walk(self, node: Any, source: bytes, result: FileParseResult,
              scope: str, access: str) -> None:
        if node.type == "ERROR":
            result.errors.append(make_error(node, source))
            return

        handler = _DISPATCH.get(node.type)
        if handler:
            handler(self, node, source, result, scope, access)
        else:
            for child in node.children:
                self._walk(child, source, result, scope, access)

    # ------------------------------------------------------------------
    # Package
    # ------------------------------------------------------------------

    def _handle_package(self, node: Any, source: bytes,
                        result: FileParseResult, scope: str,
                        access: str) -> None:
        pass

    # ------------------------------------------------------------------
    # Imports
    # ------------------------------------------------------------------

    def _handle_import(self, node: Any, source: bytes,
                       result: FileParseResult, scope: str,
                       access: str) -> None:
        is_static = any(c.type == "static" for c in node.children)
        scoped = find_child(node, "scoped_identifier")
        if not scoped:
            return
        full_path = node_text(scoped, source)
        parts = full_path.rsplit(".", 1)
        module = parts[0] if len(parts) > 1 else full_path
        name = parts[1] if len(parts) > 1 else ""
        asterisk = find_child(node, "asterisk")
        if asterisk:
            module = full_path
            name = "*"
        result.imports.append(ImportRecord(
            module=module,
            name=name,
            alias="static" if is_static else "",
            line=node.start_point[0] + 1,
        ))

    # ------------------------------------------------------------------
    # Classes
    # ------------------------------------------------------------------

    def _handle_class(self, node: Any, source: bytes,
                      result: FileParseResult, scope: str,
                      access: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        qname = qualify(scope, name)
        mod_access = self._extract_access(node)

        result.symbols.append(SymbolRecord(
            name=qname, kind="class",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            access=mod_access,
        ))

        superclass = node.child_by_field_name("superclass")
        if superclass:
            for child in superclass.children:
                if child.type == "type_identifier":
                    result.inheritance.append(InheritanceRecord(
                        derived_name=qname,
                        base_name=node_text(child, source),
                        access="extends",
                    ))

        interfaces = node.child_by_field_name("interfaces")
        if interfaces:
            type_list = find_child(interfaces, "type_list")
            if type_list:
                for tid in find_children(type_list, "type_identifier"):
                    result.inheritance.append(InheritanceRecord(
                        derived_name=qname,
                        base_name=node_text(tid, source),
                        access="implements",
                    ))

        body = node.child_by_field_name("body")
        if body:
            self._walk_class_body(body, source, result, qname)

    def _walk_class_body(self, body: Any, source: bytes,
                         result: FileParseResult, scope: str) -> None:
        for child in body.children:
            if child.type in ("method_declaration", "constructor_declaration",
                              "field_declaration", "class_declaration",
                              "interface_declaration", "enum_declaration"):
                handler = _DISPATCH.get(child.type)
                if handler:
                    handler(self, child, source, result, scope, "")

    # ------------------------------------------------------------------
    # Interfaces
    # ------------------------------------------------------------------

    def _handle_interface(self, node: Any, source: bytes,
                          result: FileParseResult, scope: str,
                          access: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        qname = qualify(scope, name)
        mod_access = self._extract_access(node)

        result.symbols.append(SymbolRecord(
            name=qname, kind="interface",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            access=mod_access,
        ))

        extends_clause = find_child(node, "extends_interfaces")
        if extends_clause:
            type_list = find_child(extends_clause, "type_list")
            if type_list:
                for tid in find_children(type_list, "type_identifier"):
                    result.inheritance.append(InheritanceRecord(
                        derived_name=qname,
                        base_name=node_text(tid, source),
                        access="extends",
                    ))

        body = node.child_by_field_name("body")
        if body:
            for child in body.children:
                if child.type == "method_declaration":
                    self._handle_method(child, source, result, qname, "")

    # ------------------------------------------------------------------
    # Methods
    # ------------------------------------------------------------------

    def _handle_method(self, node: Any, source: bytes,
                       result: FileParseResult, scope: str,
                       access: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        qname = qualify(scope, name)
        mod_access = self._extract_access(node)
        is_static = self._has_modifier(node, "static")
        kind = "function" if is_static else "method"
        sig = self._build_method_sig(node, source)

        result.symbols.append(SymbolRecord(
            name=qname, kind=kind,
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            signature=sig,
            access=mod_access,
        ))

        body = node.child_by_field_name("body")
        if body:
            self._walk_body(body, source, result, qname)

    # ------------------------------------------------------------------
    # Constructors
    # ------------------------------------------------------------------

    def _handle_constructor(self, node: Any, source: bytes,
                            result: FileParseResult, scope: str,
                            access: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        qname = qualify(scope, name)
        mod_access = self._extract_access(node)
        sig = self._build_method_sig(node, source)

        result.symbols.append(SymbolRecord(
            name=qname, kind="constructor",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            signature=sig,
            access=mod_access,
        ))

        body = node.child_by_field_name("body")
        if body:
            self._walk_body(body, source, result, qname)

    # ------------------------------------------------------------------
    # Fields
    # ------------------------------------------------------------------

    def _handle_field(self, node: Any, source: bytes,
                      result: FileParseResult, scope: str,
                      access: str) -> None:
        mod_access = self._extract_access(node)
        type_node = node.child_by_field_name("type")
        type_str = node_text(type_node, source) if type_node else ""

        for child in node.children:
            if child.type == "variable_declarator":
                vname_node = child.child_by_field_name("name")
                if vname_node:
                    fname = node_text(vname_node, source)
                    result.symbols.append(SymbolRecord(
                        name=qualify(scope, fname),
                        kind="field",
                        line=child.start_point[0] + 1,
                        col=child.start_point[1],
                        end_line=child.end_point[0] + 1,
                        parent_name=scope,
                        signature=type_str,
                        access=mod_access,
                    ))

    # ------------------------------------------------------------------
    # Enums
    # ------------------------------------------------------------------

    def _handle_enum(self, node: Any, source: bytes,
                     result: FileParseResult, scope: str,
                     access: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        qname = qualify(scope, name)
        mod_access = self._extract_access(node)

        result.symbols.append(SymbolRecord(
            name=qname, kind="enum",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            access=mod_access,
        ))

        body = node.child_by_field_name("body")
        if body:
            for child in body.children:
                if child.type == "enum_constant":
                    cn = child.child_by_field_name("name")
                    if cn:
                        cname = node_text(cn, source)
                        result.symbols.append(SymbolRecord(
                            name=qualify(qname, cname),
                            kind="field",
                            line=child.start_point[0] + 1,
                            col=child.start_point[1],
                            end_line=child.end_point[0] + 1,
                            parent_name=qname,
                            access=mod_access,
                        ))
                elif child.type == "method_declaration":
                    self._handle_method(child, source, result, qname, "")
                elif child.type == "enum_body_declarations":
                    for inner in child.children:
                        if inner.type == "method_declaration":
                            self._handle_method(inner, source, result, qname, "")

    # ------------------------------------------------------------------
    # Call extraction
    # ------------------------------------------------------------------

    def _walk_body(self, node: Any, source: bytes,
                   result: FileParseResult, caller: str) -> None:
        if node.type == "method_invocation":
            self._handle_call(node, source, result, caller)
        elif node.type == "object_creation_expression":
            self._handle_new(node, source, result, caller)
        for child in node.children:
            self._walk_body(child, source, result, caller)

    def _handle_call(self, node: Any, source: bytes,
                     result: FileParseResult, caller: str) -> None:
        name_node = node.child_by_field_name("name")
        obj_node = node.child_by_field_name("object")
        if not name_node:
            return
        callee = node_text(name_node, source)
        if obj_node:
            expr = f"{node_text(obj_node, source)}.{callee}"
        else:
            expr = callee

        result.calls.append(CallRecord(
            caller_name=caller,
            callee_name=callee,
            call_line=node.start_point[0] + 1,
            call_col=node.start_point[1],
            callee_expr=expr,
        ))

    def _handle_new(self, node: Any, source: bytes,
                    result: FileParseResult, caller: str) -> None:
        type_node = node.child_by_field_name("type")
        if not type_node:
            return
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
    def _extract_access(node: Any) -> str:
        mods = find_child(node, "modifiers")
        if not mods:
            return "package"
        for child in mods.children:
            if child.type in ("public", "private", "protected"):
                return child.type
        return "package"

    @staticmethod
    def _has_modifier(node: Any, mod: str) -> bool:
        mods = find_child(node, "modifiers")
        if not mods:
            return False
        return any(c.type == mod for c in mods.children)

    def _build_method_sig(self, node: Any, source: bytes) -> str:
        parts: list[str] = []
        params = node.child_by_field_name("parameters")
        if params:
            parts.append(node_text(params, source))
        type_node = node.child_by_field_name("type")
        if type_node:
            parts.append(f"-> {node_text(type_node, source)}")
        return " ".join(parts)


_DISPATCH: dict[str, Any] = {
    "package_declaration": JavaIndexer._handle_package,
    "import_declaration": JavaIndexer._handle_import,
    "class_declaration": JavaIndexer._handle_class,
    "interface_declaration": JavaIndexer._handle_interface,
    "enum_declaration": JavaIndexer._handle_enum,
    "method_declaration": JavaIndexer._handle_method,
    "constructor_declaration": JavaIndexer._handle_constructor,
    "field_declaration": JavaIndexer._handle_field,
}
