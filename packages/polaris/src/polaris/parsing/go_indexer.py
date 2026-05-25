"""Go tree-sitter language indexer."""

from __future__ import annotations

from typing import Any

from polaris.parsing.base import LanguageIndexer
from polaris.parsing._helpers import node_text, find_child, find_children, qualify, make_error
from polaris.storage.writer import (
    FileParseResult, FileRecord, SymbolRecord, InheritanceRecord,
    CallRecord, ImportRecord,
)


class GoIndexer(LanguageIndexer):

    @property
    def language_name(self) -> str:
        return "go"

    @property
    def file_extensions(self) -> list[str]:
        return [".go"]

    def index_file(self, filepath: str, source: bytes, tree: Any) -> FileParseResult:
        result = FileParseResult(
            file=FileRecord(path=filepath, language="go", size=len(source))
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
    # Package
    # ------------------------------------------------------------------

    def _handle_package(self, node: Any, source: bytes,
                        result: FileParseResult, scope: str) -> None:
        pkg_id = find_child(node, "package_identifier")
        if pkg_id:
            name = node_text(pkg_id, source)
            result.symbols.append(SymbolRecord(
                name=name, kind="package",
                line=node.start_point[0] + 1,
                col=node.start_point[1],
                end_line=node.end_point[0] + 1,
            ))

    # ------------------------------------------------------------------
    # Imports
    # ------------------------------------------------------------------

    def _handle_import(self, node: Any, source: bytes,
                       result: FileParseResult, scope: str) -> None:
        spec_list = find_child(node, "import_spec_list")
        if spec_list:
            for spec in find_children(spec_list, "import_spec"):
                self._parse_import_spec(spec, source, result)
        else:
            spec = find_child(node, "import_spec")
            if spec:
                self._parse_import_spec(spec, source, result)

    def _parse_import_spec(self, node: Any, source: bytes,
                           result: FileParseResult) -> None:
        alias_node = find_child(node, "package_identifier")
        str_node = find_child(node, "interpreted_string_literal")
        if not str_node:
            return
        raw = node_text(str_node, source)
        module = raw.strip('"')
        alias = node_text(alias_node, source) if alias_node else ""
        dot_node = find_child(node, "dot")
        if dot_node:
            alias = "."
        result.imports.append(ImportRecord(
            module=module, alias=alias,
            line=node.start_point[0] + 1,
        ))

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
        sig = self._build_signature(node, source)
        access = "public" if name[0:1].isupper() else "package"

        result.symbols.append(SymbolRecord(
            name=qname, kind="function",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            signature=sig,
            access=access,
        ))

        body = node.child_by_field_name("body")
        if body:
            self._walk_body(body, source, result, qname)

    # ------------------------------------------------------------------
    # Methods (with receiver)
    # ------------------------------------------------------------------

    def _handle_method(self, node: Any, source: bytes,
                       result: FileParseResult, scope: str) -> None:
        name_node = node.child_by_field_name("name")
        receiver_node = node.child_by_field_name("receiver")
        if not name_node:
            return
        name = node_text(name_node, source)
        receiver_type = self._extract_receiver_type(receiver_node, source) if receiver_node else ""
        parent = qualify(scope, receiver_type) if receiver_type else scope
        qname = qualify(parent, name)
        sig = self._build_signature(node, source)
        access = "public" if name[0:1].isupper() else "package"

        result.symbols.append(SymbolRecord(
            name=qname, kind="method",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=parent,
            signature=sig,
            access=access,
        ))

        body = node.child_by_field_name("body")
        if body:
            self._walk_body(body, source, result, qname)

    def _extract_receiver_type(self, receiver: Any, source: bytes) -> str:
        for child in receiver.children:
            if child.type == "parameter_declaration":
                type_node = child.child_by_field_name("type")
                if type_node:
                    if type_node.type == "pointer_type":
                        inner = find_child(type_node, "type_identifier")
                        if inner:
                            return node_text(inner, source)
                    elif type_node.type == "type_identifier":
                        return node_text(type_node, source)
        return ""

    # ------------------------------------------------------------------
    # Type declarations (struct, interface, type alias)
    # ------------------------------------------------------------------

    def _handle_type_decl(self, node: Any, source: bytes,
                          result: FileParseResult, scope: str) -> None:
        for spec in find_children(node, "type_spec"):
            self._handle_type_spec(spec, source, result, scope)

    def _handle_type_spec(self, node: Any, source: bytes,
                          result: FileParseResult, scope: str) -> None:
        name_node = node.child_by_field_name("name")
        type_node = node.child_by_field_name("type")
        if not name_node:
            return
        name = node_text(name_node, source)
        qname = qualify(scope, name)
        access = "public" if name[0:1].isupper() else "package"

        if type_node and type_node.type == "struct_type":
            result.symbols.append(SymbolRecord(
                name=qname, kind="struct",
                line=node.start_point[0] + 1,
                col=node.start_point[1],
                end_line=node.end_point[0] + 1,
                parent_name=scope,
                access=access,
            ))
            self._walk_struct_fields(type_node, source, result, qname)

        elif type_node and type_node.type == "interface_type":
            result.symbols.append(SymbolRecord(
                name=qname, kind="interface",
                line=node.start_point[0] + 1,
                col=node.start_point[1],
                end_line=node.end_point[0] + 1,
                parent_name=scope,
                access=access,
            ))
            self._walk_interface_methods(type_node, source, result, qname)

        else:
            result.symbols.append(SymbolRecord(
                name=qname, kind="type_alias",
                line=node.start_point[0] + 1,
                col=node.start_point[1],
                end_line=node.end_point[0] + 1,
                parent_name=scope,
                access=access,
            ))

    def _walk_struct_fields(self, struct_node: Any, source: bytes,
                            result: FileParseResult, parent: str) -> None:
        fdl = find_child(struct_node, "field_declaration_list")
        if not fdl:
            return
        for field in find_children(fdl, "field_declaration"):
            name_node = field.child_by_field_name("name")
            if name_node:
                fname = node_text(name_node, source)
                access = "public" if fname[0:1].isupper() else "package"
                type_node = field.child_by_field_name("type")
                sig = node_text(type_node, source) if type_node else ""
                result.symbols.append(SymbolRecord(
                    name=qualify(parent, fname),
                    kind="field",
                    line=field.start_point[0] + 1,
                    col=field.start_point[1],
                    end_line=field.end_point[0] + 1,
                    parent_name=parent,
                    signature=sig,
                    access=access,
                ))
            else:
                type_node = field.child_by_field_name("type")
                if type_node:
                    base = node_text(type_node, source).lstrip("*")
                    result.inheritance.append(InheritanceRecord(
                        derived_name=parent,
                        base_name=base,
                        access="public",
                    ))

    def _walk_interface_methods(self, iface_node: Any, source: bytes,
                                result: FileParseResult, parent: str) -> None:
        for child in iface_node.children:
            if child.type == "method_spec":
                mname_node = find_child(child, "field_identifier")
                if mname_node:
                    mname = node_text(mname_node, source)
                    params = find_child(child, "parameter_list")
                    sig = node_text(params, source) if params else "()"
                    result.symbols.append(SymbolRecord(
                        name=qualify(parent, mname),
                        kind="method",
                        line=child.start_point[0] + 1,
                        col=child.start_point[1],
                        end_line=child.end_point[0] + 1,
                        parent_name=parent,
                        signature=sig,
                    ))
            elif child.type == "type_identifier":
                base = node_text(child, source)
                result.inheritance.append(InheritanceRecord(
                    derived_name=parent,
                    base_name=base,
                    access="public",
                ))
            elif child.type == "constraint_elem":
                tid = find_child(child, "type_identifier")
                if tid:
                    base = node_text(tid, source)
                    result.inheritance.append(InheritanceRecord(
                        derived_name=parent,
                        base_name=base,
                        access="public",
                    ))

    # ------------------------------------------------------------------
    # Variables and constants
    # ------------------------------------------------------------------

    def _handle_var(self, node: Any, source: bytes,
                    result: FileParseResult, scope: str) -> None:
        for spec in find_children(node, "var_spec"):
            self._handle_var_spec(spec, source, result, scope, "variable")

    def _handle_const(self, node: Any, source: bytes,
                      result: FileParseResult, scope: str) -> None:
        for spec in find_children(node, "const_spec"):
            self._handle_var_spec(spec, source, result, scope, "constant")

    def _handle_var_spec(self, node: Any, source: bytes,
                         result: FileParseResult, scope: str,
                         kind: str) -> None:
        for child in node.children:
            if child.type == "identifier":
                name = node_text(child, source)
                qname = qualify(scope, name)
                access = "public" if name[0:1].isupper() else "package"
                result.symbols.append(SymbolRecord(
                    name=qname, kind=kind,
                    line=child.start_point[0] + 1,
                    col=child.start_point[1],
                    end_line=child.end_point[0] + 1,
                    parent_name=scope,
                    access=access,
                ))
                break

    # ------------------------------------------------------------------
    # Call extraction (walk function body)
    # ------------------------------------------------------------------

    def _walk_body(self, node: Any, source: bytes,
                   result: FileParseResult, caller: str) -> None:
        if node.type == "call_expression":
            self._handle_call(node, source, result, caller)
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
        elif func_node.type == "selector_expression":
            field = find_child(func_node, "field_identifier")
            callee = node_text(field, source) if field else expr
        else:
            callee = expr

        result.calls.append(CallRecord(
            caller_name=caller,
            callee_name=callee,
            call_line=node.start_point[0] + 1,
            call_col=node.start_point[1],
            callee_expr=expr,
        ))

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _build_signature(self, node: Any, source: bytes) -> str:
        parts: list[str] = []
        params = node.child_by_field_name("parameters")
        if params:
            parts.append(node_text(params, source))
        result_node = node.child_by_field_name("result")
        if result_node:
            parts.append(f"-> {node_text(result_node, source)}")
        return " ".join(parts)


_DISPATCH: dict[str, Any] = {
    "package_clause": GoIndexer._handle_package,
    "import_declaration": GoIndexer._handle_import,
    "function_declaration": GoIndexer._handle_function,
    "method_declaration": GoIndexer._handle_method,
    "type_declaration": GoIndexer._handle_type_decl,
    "var_declaration": GoIndexer._handle_var,
    "const_declaration": GoIndexer._handle_const,
}
