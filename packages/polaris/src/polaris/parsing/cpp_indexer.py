"""C++ language indexer using tree-sitter."""

from __future__ import annotations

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


class CppIndexer(LanguageIndexer):
    @property
    def language_name(self) -> str:
        return "cpp"

    @property
    def file_extensions(self) -> list[str]:
        return [".cpp", ".cxx", ".cc", ".c", ".h", ".hpp", ".hxx", ".hh", ".inl"]

    def index_file(self, filepath: str, source: bytes, tree: Any) -> FileParseResult:
        result = FileParseResult(
            file=FileRecord(
                path=filepath,
                language="cpp",
                mtime=0.0,
                size=len(source),
            )
        )
        self._walk(tree.root_node, source, result, scope="", access="")
        return result

    # ------------------------------------------------------------------
    # Core AST walker
    # ------------------------------------------------------------------

    def _walk(
        self,
        node: Any,
        source: bytes,
        result: FileParseResult,
        scope: str,
        access: str,
    ) -> None:
        if node.type == "ERROR":
            result.errors.append(ParseErrorRecord(
                line=node.start_point[0] + 1,
                col=node.start_point[1],
                snippet=source[node.start_byte:node.end_byte][:100].decode(
                    "utf-8", errors="replace"
                ),
            ))

        handler = self._DISPATCH.get(node.type)
        if handler:
            handler(self, node, source, result, scope, access)
        else:
            for child in node.children:
                self._walk(child, source, result, scope, access)

    # ------------------------------------------------------------------
    # Includes
    # ------------------------------------------------------------------

    def _handle_include(
        self, node: Any, source: bytes, result: FileParseResult,
        scope: str, access: str,
    ) -> None:
        path_node = node.child_by_field_name("path")
        if not path_node:
            return
        if path_node.type == "system_lib_string":
            module = self._text(path_node, source)
        elif path_node.type == "string_literal":
            content = self._find_child(path_node, "string_content")
            module = self._text(content, source) if content else self._text(path_node, source)
        else:
            module = self._text(path_node, source)
        result.imports.append(ImportRecord(
            module=module,
            line=node.start_point[0] + 1,
        ))

    # ------------------------------------------------------------------
    # Namespaces
    # ------------------------------------------------------------------

    def _handle_namespace(
        self, node: Any, source: bytes, result: FileParseResult,
        scope: str, access: str,
    ) -> None:
        name_node = self._find_child(node, "namespace_identifier")
        if name_node:
            ns_name = self._text(name_node, source)
            qualified = self._qualify(scope, ns_name)
            result.symbols.append(SymbolRecord(
                name=qualified,
                kind="namespace",
                line=node.start_point[0] + 1,
                col=node.start_point[1],
                end_line=node.end_point[0] + 1,
                parent_name=scope,
            ))
        else:
            qualified = scope

        body = self._find_child(node, "declaration_list")
        if body:
            for child in body.children:
                self._walk(child, source, result, qualified, access)

    # ------------------------------------------------------------------
    # Classes and structs
    # ------------------------------------------------------------------

    def _handle_class_specifier(
        self, node: Any, source: bytes, result: FileParseResult,
        scope: str, access: str,
    ) -> None:
        self._handle_class_or_struct(node, source, result, scope, access, "class")

    def _handle_struct_specifier(
        self, node: Any, source: bytes, result: FileParseResult,
        scope: str, access: str,
    ) -> None:
        self._handle_class_or_struct(node, source, result, scope, access, "struct")

    def _handle_class_or_struct(
        self, node: Any, source: bytes, result: FileParseResult,
        scope: str, access: str, default_keyword: str,
    ) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = self._text(name_node, source)
        qualified = self._qualify(scope, name)

        bases: list[tuple[str, str]] = []
        bcc = self._find_child(node, "base_class_clause")
        if bcc:
            bases = self._extract_bases(bcc, source)

        sig = ""
        if bases:
            sig = "(" + ", ".join(b for _, b in bases) + ")"

        result.symbols.append(SymbolRecord(
            name=qualified,
            kind="class",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            signature=sig,
            access=access,
        ))

        for acc, base in bases:
            result.inheritance.append(InheritanceRecord(
                derived_name=qualified,
                base_name=base,
                access=acc,
            ))

        body = node.child_by_field_name("body")
        if not body:
            body = self._find_child(node, "field_declaration_list")
        if body:
            default_access = "private" if default_keyword == "class" else "public"
            self._walk_class_body(body, source, result, qualified, default_access)

    def _extract_bases(
        self, bcc: Any, source: bytes,
    ) -> list[tuple[str, str]]:
        bases: list[tuple[str, str]] = []
        current_access = "public"
        for child in bcc.children:
            if child.type == "access_specifier":
                current_access = self._text(child, source).strip()
            elif child.type == "type_identifier":
                bases.append((current_access, self._text(child, source)))
            elif child.type == "template_type":
                bases.append((current_access, self._text(child, source)))
            elif child.type == "qualified_identifier":
                bases.append((current_access, self._text(child, source)))
        return bases

    def _walk_class_body(
        self, body: Any, source: bytes, result: FileParseResult,
        scope: str, current_access: str,
    ) -> None:
        for child in body.children:
            if child.type == "access_specifier":
                current_access = self._extract_access_keyword(child, source)
            elif child.type == "function_definition":
                self._handle_function_def(
                    child, source, result, scope, current_access, in_class=True
                )
            elif child.type == "field_declaration":
                self._handle_field_declaration(
                    child, source, result, scope, current_access
                )
            elif child.type == "declaration":
                self._handle_class_declaration(
                    child, source, result, scope, current_access
                )
            elif child.type == "template_declaration":
                self._handle_template(
                    child, source, result, scope, current_access
                )
            elif child.type == "friend_declaration":
                pass
            elif child.type in ("class_specifier", "struct_specifier"):
                handler = (
                    self._handle_class_specifier
                    if child.type == "class_specifier"
                    else self._handle_struct_specifier
                )
                handler(child, source, result, scope, current_access)

    def _extract_access_keyword(self, node: Any, source: bytes) -> str:
        for child in node.children:
            if child.type in ("public", "protected", "private"):
                return self._text(child, source)
        return self._text(node, source).rstrip(":").strip()

    # ------------------------------------------------------------------
    # Functions (free and methods)
    # ------------------------------------------------------------------

    def _handle_function_def(
        self, node: Any, source: bytes, result: FileParseResult,
        scope: str, access: str, in_class: bool = False,
    ) -> None:
        declarator = node.child_by_field_name("declarator")
        if not declarator:
            declarator = self._find_child(node, "function_declarator")
        if not declarator:
            return

        name, name_scope = self._extract_function_name(declarator, source)
        if not name:
            return

        if name_scope:
            qualified = self._qualify(scope, name_scope + "::" + name) if scope else name_scope + "::" + name
            parent = self._qualify(scope, name_scope) if scope else name_scope
        else:
            qualified = self._qualify(scope, name)
            parent = scope

        params = self._find_child(declarator, "parameter_list")
        sig = self._text(params, source) if params else "()"

        return_type = self._extract_return_type(node, source)
        if return_type:
            sig = sig + " -> " + return_type

        specifiers = self._extract_specifiers(node, declarator, source)
        if "virtual" in specifiers or "override" in specifiers:
            sig += " virtual" if "virtual" in specifiers else ""

        kind = "method" if (in_class or name_scope) else "function"
        if name == parent.rsplit("::", 1)[-1] if parent else "":
            kind = "constructor"
        if name.startswith("~"):
            kind = "destructor"
        if name.startswith("operator"):
            kind = "method"

        result.symbols.append(SymbolRecord(
            name=qualified,
            kind=kind,
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=parent,
            signature=sig,
            access=access,
        ))

        body_node = node.child_by_field_name("body")
        if not body_node:
            body_node = self._find_child(node, "compound_statement")
        if body_node:
            self._walk_function_body(body_node, source, result, qualified)

    def _extract_function_name(
        self, declarator: Any, source: bytes,
    ) -> tuple[str, str]:
        """Returns (name, outer_scope) from a function_declarator."""
        for child in declarator.children:
            if child.type == "identifier":
                return self._text(child, source), ""
            if child.type == "field_identifier":
                return self._text(child, source), ""
            if child.type == "destructor_name":
                return "~" + self._text_inner_id(child, source), ""
            if child.type == "operator_name":
                return self._text(child, source).replace(" ", ""), ""
            if child.type == "qualified_identifier":
                return self._extract_qualified_name(child, source)
            if child.type == "template_function":
                name_child = child.child_by_field_name("name")
                if name_child:
                    return self._text(name_child, source), ""
        return "", ""

    def _extract_qualified_name(
        self, node: Any, source: bytes,
    ) -> tuple[str, str]:
        """Returns (leaf_name, scope) from qualified_identifier like 'Foo::bar'."""
        parts: list[str] = []
        for child in node.children:
            if child.type in ("namespace_identifier", "type_identifier"):
                parts.append(self._text(child, source))
            elif child.type == "identifier":
                parts.append(self._text(child, source))
            elif child.type == "destructor_name":
                parts.append("~" + self._text_inner_id(child, source))
            elif child.type == "operator_name":
                parts.append(self._text(child, source).replace(" ", ""))
            elif child.type == "template_type":
                name_child = child.child_by_field_name("name")
                if name_child:
                    parts.append(self._text(name_child, source))
        if len(parts) >= 2:
            return parts[-1], "::".join(parts[:-1])
        elif parts:
            return parts[0], ""
        return "", ""

    def _extract_return_type(self, node: Any, source: bytes) -> str:
        type_node = node.child_by_field_name("type")
        if type_node:
            return self._text(type_node, source)
        for child in node.children:
            if child.type in (
                "primitive_type", "type_identifier", "qualified_identifier",
                "template_type", "placeholder_type_specifier",
            ):
                return self._text(child, source)
        return ""

    def _extract_specifiers(
        self, node: Any, declarator: Any, source: bytes,
    ) -> set[str]:
        specs: set[str] = set()
        for child in node.children:
            if child.type == "virtual":
                specs.add("virtual")
            elif child.type == "storage_class_specifier":
                specs.add(self._text(child, source))
            elif child.type == "type_qualifier":
                specs.add(self._text(child, source))
            elif child.type == "explicit_function_specifier":
                specs.add("explicit")
        for child in declarator.children:
            if child.type == "virtual_specifier":
                specs.add(self._text(child, source))
        return specs

    # ------------------------------------------------------------------
    # Field declarations (inside class/struct)
    # ------------------------------------------------------------------

    def _handle_field_declaration(
        self, node: Any, source: bytes, result: FileParseResult,
        scope: str, access: str,
    ) -> None:
        nested = self._find_child(node, "struct_specifier")
        if not nested:
            nested = self._find_child(node, "class_specifier")
        if nested:
            handler = (
                self._handle_struct_specifier
                if nested.type == "struct_specifier"
                else self._handle_class_specifier
            )
            handler(nested, source, result, scope, access)
            return

        nested_enum = self._find_child(node, "enum_specifier")
        if nested_enum:
            self._handle_enum(nested_enum, source, result, scope, access)
            return

        func_decl = self._find_child(node, "function_declarator")
        if func_decl:
            self._handle_method_declaration(node, func_decl, source, result, scope, access)
            return

        self._handle_field_variable(node, source, result, scope, access)

    def _handle_method_declaration(
        self, node: Any, func_decl: Any, source: bytes,
        result: FileParseResult, scope: str, access: str,
    ) -> None:
        name, _ = self._extract_function_name(func_decl, source)
        if not name:
            return
        qualified = self._qualify(scope, name)

        params = self._find_child(func_decl, "parameter_list")
        sig = self._text(params, source) if params else "()"

        return_type = self._extract_return_type(node, source)
        if return_type:
            sig = sig + " -> " + return_type

        is_pure = self._is_pure_virtual(node, source)
        specifiers = set()
        for child in node.children:
            if child.type == "virtual":
                specifiers.add("virtual")

        kind = "method"
        if name == scope.rsplit("::", 1)[-1] if scope else "":
            kind = "constructor"
        if name.startswith("~"):
            kind = "destructor"

        result.symbols.append(SymbolRecord(
            name=qualified,
            kind=kind,
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            signature=sig,
            access=access,
        ))

    def _is_pure_virtual(self, node: Any, source: bytes) -> bool:
        text = self._text(node, source)
        return text.rstrip().rstrip(";").rstrip().endswith("= 0")

    def _handle_field_variable(
        self, node: Any, source: bytes, result: FileParseResult,
        scope: str, access: str,
    ) -> None:
        for child in node.children:
            if child.type == "field_identifier":
                name = self._text(child, source)
                qualified = self._qualify(scope, name)
                result.symbols.append(SymbolRecord(
                    name=qualified,
                    kind="field",
                    line=node.start_point[0] + 1,
                    col=node.start_point[1],
                    end_line=node.end_point[0] + 1,
                    parent_name=scope,
                    access=access,
                ))
            elif child.type == "array_declarator":
                fid = self._find_child(child, "field_identifier")
                if fid:
                    name = self._text(fid, source)
                    qualified = self._qualify(scope, name)
                    result.symbols.append(SymbolRecord(
                        name=qualified,
                        kind="field",
                        line=node.start_point[0] + 1,
                        col=node.start_point[1],
                        end_line=node.end_point[0] + 1,
                        parent_name=scope,
                        access=access,
                    ))
            elif child.type == "reference_declarator":
                fid = self._find_child(child, "field_identifier")
                if fid:
                    name = self._text(fid, source)
                    qualified = self._qualify(scope, name)
                    result.symbols.append(SymbolRecord(
                        name=qualified,
                        kind="field",
                        line=node.start_point[0] + 1,
                        col=node.start_point[1],
                        end_line=node.end_point[0] + 1,
                        parent_name=scope,
                        access=access,
                    ))
            elif child.type == "pointer_declarator":
                fid = self._find_child(child, "field_identifier")
                if fid:
                    name = self._text(fid, source)
                    qualified = self._qualify(scope, name)
                    result.symbols.append(SymbolRecord(
                        name=qualified,
                        kind="field",
                        line=node.start_point[0] + 1,
                        col=node.start_point[1],
                        end_line=node.end_point[0] + 1,
                        parent_name=scope,
                        access=access,
                    ))

    # ------------------------------------------------------------------
    # Declarations inside class bodies (constructors declared with explicit, etc.)
    # ------------------------------------------------------------------

    def _handle_class_declaration(
        self, node: Any, source: bytes, result: FileParseResult,
        scope: str, access: str,
    ) -> None:
        func_decl = self._find_child(node, "function_declarator")
        if func_decl:
            self._handle_method_declaration(node, func_decl, source, result, scope, access)
            return

    # ------------------------------------------------------------------
    # Top-level declarations (global variables)
    # ------------------------------------------------------------------

    def _handle_declaration(
        self, node: Any, source: bytes, result: FileParseResult,
        scope: str, access: str,
    ) -> None:
        func_decl = self._find_child(node, "function_declarator")
        if func_decl:
            self._handle_method_declaration(node, func_decl, source, result, scope, access)
            return

        for child in node.children:
            if child.type == "init_declarator":
                name_node = self._find_declarator_name(child)
                if name_node:
                    name = self._text(name_node, source)
                    qualified = self._qualify(scope, name)
                    result.symbols.append(SymbolRecord(
                        name=qualified,
                        kind="variable",
                        line=node.start_point[0] + 1,
                        col=node.start_point[1],
                        end_line=node.end_point[0] + 1,
                        parent_name=scope,
                        access=access,
                    ))
            elif child.type == "identifier":
                if not any(
                    sib.type in (
                        "primitive_type", "type_identifier",
                        "qualified_identifier", "placeholder_type_specifier",
                        "storage_class_specifier", "type_qualifier",
                    )
                    for sib in node.children
                    if sib.id != child.id
                ):
                    continue
                is_type = False
                for sib in node.children:
                    if sib.type in (
                        "primitive_type", "type_identifier",
                        "qualified_identifier", "placeholder_type_specifier",
                    ):
                        is_type = True
                        break
                if is_type:
                    name = self._text(child, source)
                    qualified = self._qualify(scope, name)
                    result.symbols.append(SymbolRecord(
                        name=qualified,
                        kind="variable",
                        line=node.start_point[0] + 1,
                        col=node.start_point[1],
                        end_line=node.end_point[0] + 1,
                        parent_name=scope,
                        access=access,
                    ))

    def _find_declarator_name(self, node: Any) -> Any:
        for child in node.children:
            if child.type == "identifier":
                return child
            if child.type == "pointer_declarator":
                return self._find_declarator_name(child)
        return None

    # ------------------------------------------------------------------
    # Templates
    # ------------------------------------------------------------------

    def _handle_template(
        self, node: Any, source: bytes, result: FileParseResult,
        scope: str, access: str,
    ) -> None:
        for child in node.children:
            if child.type == "class_specifier":
                self._handle_class_specifier(child, source, result, scope, access)
            elif child.type == "struct_specifier":
                self._handle_struct_specifier(child, source, result, scope, access)
            elif child.type == "function_definition":
                self._handle_function_def(
                    child, source, result, scope, access,
                    in_class=bool(access),
                )
            elif child.type == "declaration":
                self._handle_declaration(child, source, result, scope, access)

    # ------------------------------------------------------------------
    # Enums
    # ------------------------------------------------------------------

    def _handle_enum(
        self, node: Any, source: bytes, result: FileParseResult,
        scope: str, access: str,
    ) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            name_node = self._find_child(node, "type_identifier")
        if not name_node:
            return
        name = self._text(name_node, source)
        qualified = self._qualify(scope, name)

        is_enum_class = any(
            c.type == "class" or (c.type == "struct" and c is not node)
            for c in node.children
        )
        kind = "enum class" if is_enum_class else "enum"

        result.symbols.append(SymbolRecord(
            name=qualified,
            kind=kind,
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            access=access,
        ))

        enumerator_list = self._find_child(node, "enumerator_list")
        if enumerator_list:
            for child in enumerator_list.children:
                if child.type == "enumerator":
                    ename_node = self._find_child(child, "identifier")
                    if ename_node:
                        ename = self._text(ename_node, source)
                        result.symbols.append(SymbolRecord(
                            name=self._qualify(qualified, ename),
                            kind="enumerator",
                            line=child.start_point[0] + 1,
                            col=child.start_point[1],
                            end_line=child.end_point[0] + 1,
                            parent_name=qualified,
                            access=access,
                        ))

    def _handle_enum_specifier(
        self, node: Any, source: bytes, result: FileParseResult,
        scope: str, access: str,
    ) -> None:
        self._handle_enum(node, source, result, scope, access)

    # ------------------------------------------------------------------
    # Typedefs and using aliases
    # ------------------------------------------------------------------

    def _handle_type_definition(
        self, node: Any, source: bytes, result: FileParseResult,
        scope: str, access: str,
    ) -> None:
        declarator = node.child_by_field_name("declarator")
        if not declarator:
            for child in node.children:
                if child.type == "type_identifier":
                    declarator = child
                    break
        if not declarator:
            return
        name = self._text(declarator, source)
        qualified = self._qualify(scope, name)
        result.symbols.append(SymbolRecord(
            name=qualified,
            kind="typedef",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            access=access,
        ))

    def _handle_alias_declaration(
        self, node: Any, source: bytes, result: FileParseResult,
        scope: str, access: str,
    ) -> None:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = self._text(name_node, source)
        qualified = self._qualify(scope, name)
        result.symbols.append(SymbolRecord(
            name=qualified,
            kind="typedef",
            line=node.start_point[0] + 1,
            col=node.start_point[1],
            end_line=node.end_point[0] + 1,
            parent_name=scope,
            access=access,
        ))

    # ------------------------------------------------------------------
    # Linkage specifications (extern "C")
    # ------------------------------------------------------------------

    def _handle_linkage_specification(
        self, node: Any, source: bytes, result: FileParseResult,
        scope: str, access: str,
    ) -> None:
        for child in node.children:
            if child.type in ("declaration", "function_definition"):
                self._walk(child, source, result, scope, access)
            elif child.type == "declaration_list":
                for sub in child.children:
                    self._walk(sub, source, result, scope, access)

    # ------------------------------------------------------------------
    # Function body walking (calls)
    # ------------------------------------------------------------------

    def _walk_function_body(
        self, node: Any, source: bytes, result: FileParseResult,
        caller: str,
    ) -> None:
        for child in node.children:
            if child.type == "call_expression":
                self._handle_call(child, source, result, caller)
            elif child.type == "new_expression":
                self._handle_new_expression(child, source, result, caller)
            else:
                self._walk_function_body(child, source, result, caller)

    def _handle_call(
        self, node: Any, source: bytes, result: FileParseResult,
        caller: str,
    ) -> None:
        func_node = node.child_by_field_name("function")
        if not func_node:
            self._walk_function_body(node, source, result, caller)
            return

        callee_expr = self._text(func_node, source)
        if func_node.type == "identifier":
            callee_name = callee_expr
        elif func_node.type == "field_expression":
            field = self._find_child(func_node, "field_identifier")
            callee_name = self._text(field, source) if field else callee_expr
        elif func_node.type == "qualified_identifier":
            parts = []
            for child in func_node.children:
                if child.type in ("namespace_identifier", "type_identifier", "identifier"):
                    parts.append(self._text(child, source))
            callee_name = "::".join(parts) if parts else callee_expr
        else:
            callee_name = callee_expr

        result.calls.append(CallRecord(
            caller_name=caller,
            callee_name=callee_name,
            caller_line=node.start_point[0] + 1,
            call_line=node.start_point[0] + 1,
            call_col=node.start_point[1],
            callee_expr=callee_expr,
        ))

        args_node = node.child_by_field_name("arguments")
        if args_node:
            self._walk_function_body(args_node, source, result, caller)

    def _handle_new_expression(
        self, node: Any, source: bytes, result: FileParseResult,
        caller: str,
    ) -> None:
        type_node = None
        for child in node.children:
            if child.type == "type_identifier":
                type_node = child
                break
            elif child.type == "qualified_identifier":
                type_node = child
                break
        if type_node:
            callee = self._text(type_node, source)
            result.calls.append(CallRecord(
                caller_name=caller,
                callee_name=callee,
                caller_line=node.start_point[0] + 1,
                call_line=node.start_point[0] + 1,
                call_col=node.start_point[1],
                callee_expr="new " + callee,
            ))

    # ------------------------------------------------------------------
    # Top-level function_definition dispatch
    # ------------------------------------------------------------------

    def _handle_top_function_def(
        self, node: Any, source: bytes, result: FileParseResult,
        scope: str, access: str,
    ) -> None:
        self._handle_function_def(node, source, result, scope, access, in_class=False)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _text(node: Any, source: bytes) -> str:
        return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")

    @staticmethod
    def _find_child(node: Any, child_type: str) -> Any:
        for child in node.children:
            if child.type == child_type:
                return child
        return None

    @staticmethod
    def _qualify(scope: str, name: str) -> str:
        return scope + "::" + name if scope else name

    def _text_inner_id(self, node: Any, source: bytes) -> str:
        for child in node.children:
            if child.type == "identifier":
                return self._text(child, source)
        return self._text(node, source).lstrip("~")

    # ------------------------------------------------------------------
    # Dispatch table
    # ------------------------------------------------------------------

    _DISPATCH: dict[str, Any] = {}


CppIndexer._DISPATCH = {
    "preproc_include": CppIndexer._handle_include,
    "namespace_definition": CppIndexer._handle_namespace,
    "class_specifier": CppIndexer._handle_class_specifier,
    "struct_specifier": CppIndexer._handle_struct_specifier,
    "function_definition": CppIndexer._handle_top_function_def,
    "template_declaration": CppIndexer._handle_template,
    "enum_specifier": CppIndexer._handle_enum_specifier,
    "type_definition": CppIndexer._handle_type_definition,
    "alias_declaration": CppIndexer._handle_alias_declaration,
    "declaration": CppIndexer._handle_declaration,
    "linkage_specification": CppIndexer._handle_linkage_specification,
}
