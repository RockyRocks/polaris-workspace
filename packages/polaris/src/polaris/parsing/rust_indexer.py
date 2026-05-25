"""Rust tree-sitter language indexer."""

from __future__ import annotations

from typing import Any

from polaris.parsing.base import LanguageIndexer
from polaris.parsing._helpers import node_text, find_child, find_children, qualify, make_error
from polaris.storage.writer import (
    FileParseResult, FileRecord, SymbolRecord, InheritanceRecord,
    CallRecord, ImportRecord,
)

_SEP = "::"


class RustIndexer(LanguageIndexer):

    @property
    def language_name(self) -> str:
        return "rust"

    @property
    def file_extensions(self) -> list[str]:
        return [".rs"]

    def index_file(self, filepath: str, source: bytes, tree: Any) -> FileParseResult:
        result = FileParseResult(
            file=FileRecord(path=filepath, language="rust", size=len(source))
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
    # Functions
    # ------------------------------------------------------------------

    def _handle_function(self, node: Any, source: bytes,
                         result: FileParseResult, scope: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        qname = qualify(scope, name, _SEP)
        vis = self._extract_visibility(node)
        sig = self._build_sig(node, source)
        kind = "method" if scope and not self._is_mod_scope(scope, result) else "function"

        result.symbols.append(SymbolRecord(
            name=qname, kind=kind,
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            signature=sig,
            access=vis,
        ))

        body = node.child_by_field_name("body")
        if body:
            self._walk_body(body, source, result, qname)

    def _handle_function_sig(self, node: Any, source: bytes,
                             result: FileParseResult, scope: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        qname = qualify(scope, name, _SEP)
        sig = self._build_sig(node, source)

        result.symbols.append(SymbolRecord(
            name=qname, kind="method",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            signature=sig,
        ))

    # ------------------------------------------------------------------
    # Structs
    # ------------------------------------------------------------------

    def _handle_struct(self, node: Any, source: bytes,
                       result: FileParseResult, scope: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        qname = qualify(scope, name, _SEP)
        vis = self._extract_visibility(node)

        result.symbols.append(SymbolRecord(
            name=qname, kind="struct",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            access=vis,
        ))

        body = node.child_by_field_name("body")
        if body and body.type == "field_declaration_list":
            for field in find_children(body, "field_declaration"):
                fn = field.child_by_field_name("name")
                if fn:
                    fname = node_text(fn, source)
                    fvis = self._extract_visibility(field)
                    type_node = field.child_by_field_name("type")
                    sig = node_text(type_node, source) if type_node else ""
                    result.symbols.append(SymbolRecord(
                        name=qualify(qname, fname, _SEP),
                        kind="field",
                        line=field.start_point[0] + 1,
                        col=field.start_point[1],
                        end_line=field.end_point[0] + 1,
                        parent_name=qname,
                        signature=sig,
                        access=fvis,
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
        qname = qualify(scope, name, _SEP)
        vis = self._extract_visibility(node)

        result.symbols.append(SymbolRecord(
            name=qname, kind="enum",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            access=vis,
        ))

        body = node.child_by_field_name("body")
        if body:
            for variant in find_children(body, "enum_variant"):
                vn = variant.child_by_field_name("name")
                if vn:
                    vname = node_text(vn, source)
                    result.symbols.append(SymbolRecord(
                        name=qualify(qname, vname, _SEP),
                        kind="enumerator",
                        line=variant.start_point[0] + 1,
                        col=variant.start_point[1],
                        end_line=variant.end_point[0] + 1,
                        parent_name=qname,
                    ))

    # ------------------------------------------------------------------
    # Traits
    # ------------------------------------------------------------------

    def _handle_trait(self, node: Any, source: bytes,
                      result: FileParseResult, scope: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        qname = qualify(scope, name, _SEP)
        vis = self._extract_visibility(node)

        result.symbols.append(SymbolRecord(
            name=qname, kind="trait",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            access=vis,
        ))

        body = node.child_by_field_name("body")
        if body:
            for child in body.children:
                if child.type == "function_item":
                    self._handle_function(child, source, result, qname)
                elif child.type == "function_signature_item":
                    self._handle_function_sig(child, source, result, qname)

    # ------------------------------------------------------------------
    # Impl blocks
    # ------------------------------------------------------------------

    def _handle_impl(self, node: Any, source: bytes,
                     result: FileParseResult, scope: str) -> None:
        type_node = node.child_by_field_name("type")
        trait_node = node.child_by_field_name("trait")
        if not type_node:
            return

        impl_type = node_text(type_node, source)
        impl_scope = qualify(scope, impl_type, _SEP)

        if trait_node:
            trait_name = node_text(trait_node, source)
            result.inheritance.append(InheritanceRecord(
                derived_name=impl_scope if scope else impl_type,
                base_name=trait_name,
                access="public",
            ))

        body = node.child_by_field_name("body")
        if body:
            for child in body.children:
                if child.type == "function_item":
                    self._handle_function(child, source, result, impl_scope)

    # ------------------------------------------------------------------
    # Modules
    # ------------------------------------------------------------------

    def _handle_mod(self, node: Any, source: bytes,
                    result: FileParseResult, scope: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        qname = qualify(scope, name, _SEP)
        vis = self._extract_visibility(node)

        result.symbols.append(SymbolRecord(
            name=qname, kind="module",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            access=vis,
        ))

        body = node.child_by_field_name("body")
        if body:
            for child in body.children:
                self._walk(child, source, result, qname)

    # ------------------------------------------------------------------
    # Use declarations (imports)
    # ------------------------------------------------------------------

    def _handle_use(self, node: Any, source: bytes,
                    result: FileParseResult, scope: str) -> None:
        for child in node.children:
            if child.type in ("scoped_identifier", "identifier",
                              "scoped_use_list", "use_wildcard",
                              "use_as_clause"):
                self._flatten_use(child, source, result, "",
                                  node.start_point[0] + 1)

    def _flatten_use(self, node: Any, source: bytes,
                     result: FileParseResult, prefix: str,
                     line: int) -> None:
        if node.type == "scoped_identifier":
            full = node_text(node, source)
            parts = full.rsplit("::", 1)
            module = parts[0] if len(parts) > 1 else ""
            name = parts[1] if len(parts) > 1 else full
            result.imports.append(ImportRecord(
                module=module, name=name, line=line,
            ))
        elif node.type == "identifier":
            result.imports.append(ImportRecord(
                module=prefix, name=node_text(node, source), line=line,
            ))
        elif node.type == "use_as_clause":
            path_node = node.children[0] if node.children else None
            alias_node = node.child_by_field_name("alias")
            if path_node:
                full = node_text(path_node, source)
                parts = full.rsplit("::", 1)
                module = parts[0] if len(parts) > 1 else ""
                name = parts[1] if len(parts) > 1 else full
                alias = node_text(alias_node, source) if alias_node else ""
                result.imports.append(ImportRecord(
                    module=module, name=name, alias=alias, line=line,
                ))
        elif node.type == "use_wildcard":
            full = node_text(node, source)
            module = full.replace("::*", "")
            result.imports.append(ImportRecord(
                module=module, name="*", line=line,
            ))
        elif node.type == "scoped_use_list":
            scope_part = None
            use_list = None
            for child in node.children:
                if child.type in ("scoped_identifier", "identifier"):
                    scope_part = node_text(child, source)
                elif child.type == "use_list":
                    use_list = child
            if use_list:
                p = scope_part or prefix
                for item in use_list.children:
                    if item.type in ("identifier", "scoped_identifier",
                                     "use_as_clause", "use_wildcard",
                                     "scoped_use_list"):
                        self._flatten_use_item(item, source, result, p, line)

    def _flatten_use_item(self, node: Any, source: bytes,
                          result: FileParseResult, prefix: str,
                          line: int) -> None:
        if node.type == "identifier":
            result.imports.append(ImportRecord(
                module=prefix, name=node_text(node, source), line=line,
            ))
        elif node.type == "scoped_identifier":
            full = f"{prefix}::{node_text(node, source)}" if prefix else node_text(node, source)
            parts = full.rsplit("::", 1)
            result.imports.append(ImportRecord(
                module=parts[0], name=parts[1], line=line,
            ))
        elif node.type == "use_as_clause":
            path_node = node.children[0] if node.children else None
            alias_node = node.child_by_field_name("alias")
            if path_node:
                name = node_text(path_node, source)
                alias = node_text(alias_node, source) if alias_node else ""
                result.imports.append(ImportRecord(
                    module=prefix, name=name, alias=alias, line=line,
                ))
        elif node.type == "use_wildcard":
            result.imports.append(ImportRecord(
                module=prefix, name="*", line=line,
            ))
        elif node.type == "scoped_use_list":
            self._flatten_use(node, source, result, prefix, line)

    # ------------------------------------------------------------------
    # Type aliases, consts, statics
    # ------------------------------------------------------------------

    def _handle_type_item(self, node: Any, source: bytes,
                          result: FileParseResult, scope: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        vis = self._extract_visibility(node)
        result.symbols.append(SymbolRecord(
            name=qualify(scope, name, _SEP),
            kind="type_alias",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            access=vis,
        ))

    def _handle_const(self, node: Any, source: bytes,
                      result: FileParseResult, scope: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        vis = self._extract_visibility(node)
        result.symbols.append(SymbolRecord(
            name=qualify(scope, name, _SEP),
            kind="constant",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            access=vis,
        ))

    def _handle_static(self, node: Any, source: bytes,
                       result: FileParseResult, scope: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        vis = self._extract_visibility(node)
        result.symbols.append(SymbolRecord(
            name=qualify(scope, name, _SEP),
            kind="static",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            access=vis,
        ))

    # ------------------------------------------------------------------
    # Macro definitions
    # ------------------------------------------------------------------

    def _handle_macro_def(self, node: Any, source: bytes,
                          result: FileParseResult, scope: str) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = node_text(name_node, source)
        result.symbols.append(SymbolRecord(
            name=qualify(scope, name, _SEP),
            kind="macro",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
        ))

    # ------------------------------------------------------------------
    # Call extraction
    # ------------------------------------------------------------------

    def _walk_body(self, node: Any, source: bytes,
                   result: FileParseResult, caller: str) -> None:
        if node.type == "call_expression":
            self._handle_call(node, source, result, caller)
        elif node.type == "macro_invocation":
            self._handle_macro_call(node, source, result, caller)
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
        elif func_node.type == "scoped_identifier":
            name_child = func_node.child_by_field_name("name")
            callee = node_text(name_child, source) if name_child else expr
        elif func_node.type == "field_expression":
            field = func_node.child_by_field_name("field")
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

    def _handle_macro_call(self, node: Any, source: bytes,
                           result: FileParseResult, caller: str) -> None:
        macro_node = node.children[0] if node.children else None
        if not macro_node:
            return
        name = node_text(macro_node, source).rstrip("!")
        result.calls.append(CallRecord(
            caller_name=caller,
            callee_name=name,
            call_line=node.start_point[0] + 1,
            call_col=node.start_point[1],
            callee_expr=f"{name}!",
        ))

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_visibility(node: Any) -> str:
        vis = find_child(node, "visibility_modifier")
        if not vis:
            return "private"
        parts = []
        for c in vis.children:
            if c.type not in ("(", ")"):
                parts.append(c.type)
        raw = "".join(parts)
        if not raw or raw == "pub":
            return "pub"
        return raw

    def _build_sig(self, node: Any, source: bytes) -> str:
        parts: list[str] = []
        params = node.child_by_field_name("parameters")
        if params:
            parts.append(node_text(params, source))
        ret = node.child_by_field_name("return_type")
        if ret:
            parts.append(f"-> {node_text(ret, source)}")
        return " ".join(parts)

    def _is_mod_scope(self, scope: str, result: FileParseResult) -> bool:
        return any(s.name == scope and s.kind == "module" for s in result.symbols)


_DISPATCH: dict[str, Any] = {
    "function_item": RustIndexer._handle_function,
    "function_signature_item": RustIndexer._handle_function_sig,
    "struct_item": RustIndexer._handle_struct,
    "enum_item": RustIndexer._handle_enum,
    "trait_item": RustIndexer._handle_trait,
    "impl_item": RustIndexer._handle_impl,
    "mod_item": RustIndexer._handle_mod,
    "use_declaration": RustIndexer._handle_use,
    "type_item": RustIndexer._handle_type_item,
    "const_item": RustIndexer._handle_const,
    "static_item": RustIndexer._handle_static,
    "macro_definition": RustIndexer._handle_macro_def,
}
