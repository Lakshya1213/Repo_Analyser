"""Phase 2 Multi-Language Support: Tree-sitter Pass 1 + Pass 2 for JavaScript, JSX, TypeScript, and TSX."""

from collections import defaultdict
from pathlib import PurePosixPath
from typing import Optional
from uuid import UUID

from tree_sitter import Language, Node, Parser
import tree_sitter_javascript as tsjs
import tree_sitter_typescript as tsts

from parser_graph.js_resolver import JsModulePathResolver
from parser_graph.models import FileParseResult, ParsedImport, ParsedReference, ParsedSymbol

JS_LANGUAGE = Language(tsjs.language())
TS_LANGUAGE = Language(tsts.language_typescript())
TSX_LANGUAGE = Language(tsts.language_tsx())


def _parser_for_path(rel_path: str) -> Parser:
    ext = PurePosixPath(rel_path).suffix.lower()
    if ext == ".tsx":
        return Parser(TSX_LANGUAGE)
    if ext == ".ts":
        return Parser(TS_LANGUAGE)
    return Parser(JS_LANGUAGE)


def _node_text(source_bytes: bytes, node: Optional[Node]) -> str:
    if node is None:
        return ""
    return source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _strip_quotes(text: str) -> str:
    t = text.strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in {"'", '"', "`"}:
        return t[1:-1]
    return t


def _extract_leading_jsdoc(source_bytes: bytes, node: Node) -> str:
    """Return JSDoc/comment block immediately preceding a declaration if present."""
    prev = node.prev_sibling
    if prev is not None and prev.type == "comment":
        txt = _node_text(source_bytes, prev).strip()
        if txt.startswith("/**"):
            cleaned = txt[3:-2].strip()
            lines = [line.lstrip(" *").strip() for line in cleaned.splitlines()]
            return " ".join(line for line in lines if line)
        return txt.lstrip("/ ").strip()
    return ""


def _extract_params(source_bytes: bytes, params_node: Optional[Node]) -> tuple[str, ...]:
    if params_node is None:
        return ()
    params: list[str] = []
    for child in params_node.named_children:
        if child.type == "comment":
            continue
        t = _node_text(source_bytes, child).strip()
        if t:
            params.append(t)
    return tuple(params)


def _extract_require_specifier(source_bytes: bytes, call_node: Node) -> Optional[str]:
    fn_node = call_node.child_by_field_name("function")
    if fn_node is None or _node_text(source_bytes, fn_node).strip() != "require":
        return None
    args_node = call_node.child_by_field_name("arguments")
    if args_node is None or not args_node.named_children:
        return None
    first = args_node.named_children[0]
    if first.type == "string":
        return _strip_quotes(_node_text(source_bytes, first))
    return None


def _parse_es_import(
    source_bytes: bytes,
    node: Node,
    rel_path: str,
    resolver: JsModulePathResolver,
) -> list[ParsedImport]:
    line = node.start_point[0] + 1
    src_node = node.child_by_field_name("source")
    if src_node is None:
        return []
    specifier = _strip_quotes(_node_text(source_bytes, src_node))
    resolved_rel = resolver.resolve_specifier(rel_path, specifier)
    resolved_mod = resolver.path_to_module.get(resolved_rel) if resolved_rel else None
    is_rel = specifier.startswith(".")

    imports_out: list[ParsedImport] = []
    clause = None
    for ch in node.named_children:
        if ch.type == "import_clause":
            clause = ch
            break

    if clause is None:
        # Side-effect import: import './index.css'
        imports_out.append(
            ParsedImport(
                module=specifier,
                imported_name=None,
                alias=None,
                is_relative=is_rel,
                level=1 if is_rel else 0,
                resolved_module=resolved_mod,
                resolved_target=resolved_mod or specifier,
                line=line,
            )
        )
        return imports_out

    for ch in clause.named_children:
        if ch.type == "identifier":
            # Default import: import Navbar from './Navbar'
            alias = _node_text(source_bytes, ch).strip()
            imports_out.append(
                ParsedImport(
                    module=specifier,
                    imported_name="__default__",
                    alias=alias,
                    is_relative=is_rel,
                    level=1 if is_rel else 0,
                    resolved_module=resolved_mod,
                    resolved_target=resolved_mod or specifier,
                    line=line,
                )
            )
        elif ch.type == "namespace_import":
            # import * as ns from './utils'
            ident = ch.named_children[-1] if ch.named_children else None
            alias = _node_text(source_bytes, ident).strip() if ident else None
            imports_out.append(
                ParsedImport(
                    module=specifier,
                    imported_name="*",
                    alias=alias,
                    is_relative=is_rel,
                    level=1 if is_rel else 0,
                    resolved_module=resolved_mod,
                    resolved_target=resolved_mod or specifier,
                    line=line,
                    is_wildcard=True,
                )
            )
        elif ch.type == "named_imports":
            for spec in ch.named_children:
                if spec.type != "import_specifier":
                    continue
                name_node = spec.child_by_field_name("name")
                alias_node = spec.child_by_field_name("alias")
                orig = _node_text(source_bytes, name_node).strip()
                alias = _node_text(source_bytes, alias_node).strip() if alias_node else orig
                target = f"{resolved_mod}.{orig}" if resolved_mod else f"{specifier}.{orig}"
                imports_out.append(
                    ParsedImport(
                        module=specifier,
                        imported_name=orig,
                        alias=alias,
                        is_relative=is_rel,
                        level=1 if is_rel else 0,
                        resolved_module=resolved_mod,
                        resolved_target=target,
                        line=line,
                    )
                )

    return imports_out


def parse_js_ts_file_pass1(
    file_id: Optional[UUID],
    rel_path: str,
    source_bytes: bytes,
    resolver: JsModulePathResolver,
) -> FileParseResult:
    """Extract module, class, method, function, and import declarations from a JS/TS/JSX/TSX file."""
    parser = _parser_for_path(rel_path)
    tree = parser.parse(source_bytes)
    root = tree.root_node

    module_name = resolver.path_to_module.get(rel_path) or resolver.rel_path_to_module(rel_path)
    total_lines = max(1, len(source_bytes.decode("utf-8", errors="replace").splitlines()))

    symbols: list[ParsedSymbol] = [
        ParsedSymbol(
            file_id=file_id,
            rel_path=rel_path,
            module_name=module_name,
            symbol_type="module",
            qualified_name=module_name,
            name=PurePosixPath(rel_path).name,
            signature=f"module {module_name}",
            docstring="",
            start_line=1,
            end_line=total_lines,
        )
    ]
    imports: list[ParsedImport] = []

    def add_function_symbol(
        name: str,
        node_for_span: Node,
        fn_node: Node,
        parent_qname: str,
        sym_type: str = "function",
        is_arrow: bool = False,
        doc_anchor: Optional[Node] = None,
    ) -> None:
        if not name:
            return
        start_line = node_for_span.start_point[0] + 1
        end_line = max(start_line, node_for_span.end_point[0] + 1)
        params = _extract_params(source_bytes, fn_node.child_by_field_name("parameters"))
        if not params:
            single_param = fn_node.child_by_field_name("parameter")
            if single_param is not None:
                params = (_node_text(source_bytes, single_param).strip(),)
        ret_node = fn_node.child_by_field_name("return_type")
        ret_type = _node_text(source_bytes, ret_node).strip() if ret_node else None
        ret_suffix = f": {ret_type.lstrip(': ').strip()}" if ret_type else ""
        is_async = _node_text(source_bytes, fn_node).lstrip().startswith("async ")
        async_prefix = "async " if is_async else ""
        if is_arrow:
            sig = f"{async_prefix}const {name} = ({', '.join(params)}){ret_suffix} => ..."
        elif sym_type == "method":
            sig = f"{async_prefix}{name}({', '.join(params)}){ret_suffix}"
        else:
            sig = f"{async_prefix}function {name}({', '.join(params)}){ret_suffix}"

        symbols.append(
            ParsedSymbol(
                file_id=file_id,
                rel_path=rel_path,
                module_name=module_name,
                symbol_type=sym_type,  # type: ignore[arg-type]
                qualified_name=f"{parent_qname}.{name}",
                name=name,
                signature=sig,
                docstring=_extract_leading_jsdoc(source_bytes, doc_anchor or node_for_span),
                start_line=start_line,
                end_line=end_line,
                parent_qualified_name=parent_qname,
                parameters=params,
                return_type=ret_type,
            )
        )

    def extract_class_bases(class_node: Node) -> tuple[str, ...]:
        bases: list[str] = []
        for ch in class_node.named_children:
            if ch.type == "class_heritage":
                for sub in ch.named_children:
                    if sub.type == "extends_clause":
                        val = sub.child_by_field_name("value") or (
                            sub.named_children[0] if sub.named_children else None
                        )
                        if val is not None:
                            bases.append(_node_text(source_bytes, val).strip())
                    elif sub.type in {"identifier", "member_expression"}:
                        bases.append(_node_text(source_bytes, sub).strip())
        return tuple(bases)

    def visit_statement(stmt: Node, outer_node: Optional[Node] = None) -> None:
        anchor = outer_node or stmt
        if stmt.type == "export_statement":
            decl = stmt.child_by_field_name("declaration")
            if decl is not None:
                visit_statement(decl, outer_node=stmt)
            return

        if stmt.type == "import_statement":
            imports.extend(_parse_es_import(source_bytes, stmt, rel_path, resolver))
            return

        if stmt.type in {"function_declaration", "generator_function_declaration"}:
            name_node = stmt.child_by_field_name("name")
            name = _node_text(source_bytes, name_node).strip()
            add_function_symbol(name, anchor, stmt, module_name, sym_type="function", doc_anchor=anchor)
            return

        if stmt.type in {"class_declaration", "abstract_class_declaration"}:
            name_node = stmt.child_by_field_name("name")
            name = _node_text(source_bytes, name_node).strip()
            if not name:
                return
            cls_qname = f"{module_name}.{name}"
            bases = extract_class_bases(stmt)
            extends_str = f" extends {', '.join(bases)}" if bases else ""
            start_line = anchor.start_point[0] + 1
            end_line = max(start_line, anchor.end_point[0] + 1)
            symbols.append(
                ParsedSymbol(
                    file_id=file_id,
                    rel_path=rel_path,
                    module_name=module_name,
                    symbol_type="class",
                    qualified_name=cls_qname,
                    name=name,
                    signature=f"class {name}{extends_str}",
                    docstring=_extract_leading_jsdoc(source_bytes, anchor),
                    start_line=start_line,
                    end_line=end_line,
                    parent_qualified_name=module_name,
                    bases=bases,
                )
            )
            body = stmt.child_by_field_name("body")
            if body is not None:
                for member in body.named_children:
                    if member.type == "method_definition":
                        m_name_node = member.child_by_field_name("name")
                        m_name = _node_text(source_bytes, m_name_node).strip()
                        add_function_symbol(
                            m_name, member, member, cls_qname, sym_type="method", doc_anchor=member
                        )
            return

        if stmt.type in {"interface_declaration", "type_alias_declaration"}:
            name_node = stmt.child_by_field_name("name")
            name = _node_text(source_bytes, name_node).strip()
            if not name:
                return
            kind = "interface" if stmt.type == "interface_declaration" else "type"
            start_line = anchor.start_point[0] + 1
            end_line = max(start_line, anchor.end_point[0] + 1)
            symbols.append(
                ParsedSymbol(
                    file_id=file_id,
                    rel_path=rel_path,
                    module_name=module_name,
                    symbol_type="class",
                    qualified_name=f"{module_name}.{name}",
                    name=name,
                    signature=f"{kind} {name}",
                    docstring=_extract_leading_jsdoc(source_bytes, anchor),
                    start_line=start_line,
                    end_line=end_line,
                    parent_qualified_name=module_name,
                )
            )
            return

        if stmt.type in {"lexical_declaration", "variable_declaration"}:
            for decl in stmt.named_children:
                if decl.type != "variable_declarator":
                    continue
                name_node = decl.child_by_field_name("name")
                val_node = decl.child_by_field_name("value")
                var_name = _node_text(source_bytes, name_node).strip()
                if val_node is None:
                    continue
                if val_node.type in {"arrow_function", "function_expression", "function"}:
                    add_function_symbol(
                        var_name,
                        anchor,
                        val_node,
                        module_name,
                        sym_type="function",
                        is_arrow=(val_node.type == "arrow_function"),
                        doc_anchor=anchor,
                    )
                elif val_node.type == "call_expression":
                    spec = _extract_require_specifier(source_bytes, val_node)
                    if spec:
                        resolved_rel = resolver.resolve_specifier(rel_path, spec)
                        resolved_mod = (
                            resolver.path_to_module.get(resolved_rel) if resolved_rel else None
                        )
                        imports.append(
                            ParsedImport(
                                module=spec,
                                imported_name="__default__",
                                alias=var_name or None,
                                is_relative=spec.startswith("."),
                                level=1 if spec.startswith(".") else 0,
                                resolved_module=resolved_mod,
                                resolved_target=resolved_mod or spec,
                                line=stmt.start_point[0] + 1,
                            )
                        )

    for top_node in root.children:
        visit_statement(top_node)

    ast_summary = {
        "rel_path": rel_path,
        "module_name": module_name,
        "has_syntax_errors": root.has_error,
        "symbol_count": len(symbols),
        "symbols": [
            {
                "qualified_name": s.qualified_name,
                "symbol_type": s.symbol_type,
                "signature": s.signature,
                "start_line": s.start_line,
                "end_line": s.end_line,
            }
            for s in symbols
        ],
        "imports": [
            {
                "module": imp.module,
                "imported_name": imp.imported_name,
                "alias": imp.alias,
                "resolved_target": imp.resolved_target,
                "line": imp.line,
            }
            for imp in imports
        ],
    }

    return FileParseResult(
        file_id=file_id,
        rel_path=rel_path,
        module_name=module_name,
        symbols=symbols,
        imports=imports,
        ast_summary=ast_summary,
    )


def resolve_js_ts_references(
    file_results: list[FileParseResult],
    file_bytes_by_path: dict[str, bytes],
) -> list[ParsedReference]:
    """Pass 2 for JS/TS/JSX/TSX: resolve IMPORTS, INHERITS, and CALLS/JSX component edges."""
    symbols_by_qname: dict[str, ParsedSymbol] = {}
    symbols_by_module: dict[str, dict[str, ParsedSymbol]] = defaultdict(dict)
    functions_by_name: dict[str, list[ParsedSymbol]] = defaultdict(list)
    imports_by_module: dict[str, dict[str, str]] = defaultdict(dict)

    for fr in file_results:
        for sym in fr.symbols:
            symbols_by_qname[sym.qualified_name] = sym
            if sym.parent_qualified_name == fr.module_name or sym.symbol_type == "module":
                symbols_by_module[fr.module_name][sym.name] = sym
            if sym.symbol_type in {"function", "method", "class"}:
                functions_by_name[sym.name].append(sym)

    for fr in file_results:
        for imp in fr.imports:
            if not imp.alias:
                continue
            if imp.resolved_module and imp.resolved_module in symbols_by_module:
                target_syms = symbols_by_module[imp.resolved_module]
                if imp.imported_name == "__default__":
                    # Prefer matching symbol name/alias or single primary component in module
                    if imp.alias in target_syms:
                        imports_by_module[fr.module_name][imp.alias] = target_syms[imp.alias].qualified_name
                    else:
                        non_mod = [s for s in target_syms.values() if s.symbol_type != "module"]
                        if len(non_mod) == 1:
                            imports_by_module[fr.module_name][imp.alias] = non_mod[0].qualified_name
                        else:
                            imports_by_module[fr.module_name][imp.alias] = imp.resolved_module
                elif imp.imported_name and imp.imported_name in target_syms:
                    imports_by_module[fr.module_name][imp.alias] = target_syms[
                        imp.imported_name
                    ].qualified_name
                else:
                    imports_by_module[fr.module_name][imp.alias] = imp.resolved_module
            elif imp.resolved_target:
                imports_by_module[fr.module_name][imp.alias] = imp.resolved_target

    def resolve_expr(
        module_name: str,
        expr: str,
        enclosing_class: Optional[str] = None,
    ) -> tuple[Optional[str], Optional[str], str]:
        clean = expr.strip()
        if not clean:
            return None, None, "low"

        if enclosing_class and clean.startswith("this."):
            member = clean.split(".", 1)[1]
            cand = f"{enclosing_class}.{member}"
            if cand in symbols_by_qname:
                return cand, None, "high"

        parts = clean.split(".")
        head, tail = parts[0], parts[1:]

        if head in symbols_by_module.get(module_name, {}):
            base_q = symbols_by_module[module_name][head].qualified_name
            full = f"{base_q}.{'.'.join(tail)}" if tail else base_q
            if full in symbols_by_qname:
                return full, None, "high"

        imp_map = imports_by_module.get(module_name, {})
        if head in imp_map:
            imported_base = imp_map[head]
            full = f"{imported_base}.{'.'.join(tail)}" if tail else imported_base
            if full in symbols_by_qname:
                return full, None, "high"
            if imported_base in symbols_by_qname:
                return imported_base, None, "medium"
            return None, full, "high"

        if len(parts) >= 2:
            attr = parts[-1]
            cands = functions_by_name.get(attr, [])
            if len(cands) == 1:
                return cands[0].qualified_name, None, "low"

        return None, None, "low"

    edges: list[ParsedReference] = []
    seen_edges: set[tuple[str, Optional[str], Optional[str], str, int]] = set()

    def add_edge(ref: ParsedReference) -> None:
        key = (
            ref.source_qualified_name,
            ref.target_qualified_name,
            ref.external_target,
            ref.edge_type,
            ref.call_line,
        )
        if key not in seen_edges:
            seen_edges.add(key)
            edges.append(ref)

    for fr in file_results:
        module_qname = fr.module_name
        for imp in fr.imports:
            if imp.resolved_module and imp.resolved_module in symbols_by_qname:
                if imp.resolved_module != module_qname:
                    add_edge(
                        ParsedReference(
                            source_qualified_name=module_qname,
                            target_qualified_name=imp.resolved_module,
                            external_target=None,
                            edge_type="IMPORTS",
                            call_line=imp.line,
                            confidence="high",
                        )
                    )
            else:
                ext = imp.resolved_target or imp.module
                if ext:
                    add_edge(
                        ParsedReference(
                            source_qualified_name=module_qname,
                            target_qualified_name=None,
                            external_target=ext,
                            edge_type="IMPORTS",
                            call_line=imp.line,
                            confidence="high",
                        )
                    )

        for sym in fr.symbols:
            if sym.symbol_type == "class" and sym.bases:
                for base_expr in sym.bases:
                    tgt, ext, conf = resolve_expr(module_qname, base_expr)
                    if tgt or ext:
                        add_edge(
                            ParsedReference(
                                source_qualified_name=sym.qualified_name,
                                target_qualified_name=tgt,
                                external_target=ext,
                                edge_type="INHERITS",
                                call_line=sym.start_line,
                                confidence=conf,
                            )
                        )

        source_bytes = file_bytes_by_path.get(fr.rel_path)
        if not source_bytes:
            continue
        parser = _parser_for_path(fr.rel_path)
        tree = parser.parse(source_bytes)

        def walk_calls(node: Node, scope_qname: str, enclosing_class: Optional[str]) -> None:
            if node.type in {"class_declaration", "abstract_class_declaration"}:
                name_node = node.child_by_field_name("name")
                cname = _node_text(source_bytes, name_node).strip()
                next_scope = f"{module_qname}.{cname}" if cname else scope_qname
                body = node.child_by_field_name("body")
                if body is not None:
                    for ch in body.children:
                        walk_calls(ch, next_scope, enclosing_class=next_scope)
                return

            if node.type in {"function_declaration", "generator_function_declaration"}:
                name_node = node.child_by_field_name("name")
                fname = _node_text(source_bytes, name_node).strip()
                next_scope = f"{module_qname}.{fname}" if fname else scope_qname
                body = node.child_by_field_name("body")
                if body is not None:
                    for ch in body.children:
                        walk_calls(ch, next_scope, enclosing_class=enclosing_class)
                return

            if node.type == "method_definition":
                name_node = node.child_by_field_name("name")
                mname = _node_text(source_bytes, name_node).strip()
                next_scope = f"{enclosing_class}.{mname}" if enclosing_class and mname else scope_qname
                body = node.child_by_field_name("body")
                if body is not None:
                    for ch in body.children:
                        walk_calls(ch, next_scope, enclosing_class=enclosing_class)
                return

            if node.type == "variable_declarator":
                name_node = node.child_by_field_name("name")
                val_node = node.child_by_field_name("value")
                vname = _node_text(source_bytes, name_node).strip()
                if val_node is not None and val_node.type in {
                    "arrow_function",
                    "function_expression",
                    "function",
                }:
                    next_scope = f"{module_qname}.{vname}" if vname else scope_qname
                    for ch in val_node.children:
                        walk_calls(ch, next_scope, enclosing_class=enclosing_class)
                    return

            if node.type in {"call_expression", "new_expression"}:
                fn_field = "constructor" if node.type == "new_expression" else "function"
                fn_node = node.child_by_field_name(fn_field)
                if fn_node is not None and fn_node.type in {"identifier", "member_expression"}:
                    expr = _node_text(source_bytes, fn_node).strip()
                    if expr != "require" and "(" not in expr:
                        tgt, ext, conf = resolve_expr(module_qname, expr, enclosing_class)
                        if (tgt or ext) and tgt != scope_qname:
                            add_edge(
                                ParsedReference(
                                    source_qualified_name=scope_qname,
                                    target_qualified_name=tgt,
                                    external_target=ext,
                                    edge_type="CALLS",
                                    call_line=node.start_point[0] + 1,
                                    confidence=conf,
                                )
                            )

            if node.type in {"jsx_opening_element", "jsx_self_closing_element"}:
                tag_node = node.child_by_field_name("name")
                tag_name = _node_text(source_bytes, tag_node).strip()
                # Uppercase JSX tag denotes a React component (skip lowercase HTML intrinsics)
                if tag_name and tag_name[0].isupper():
                    tgt, ext, conf = resolve_expr(module_qname, tag_name, enclosing_class)
                    if (tgt or ext) and tgt != scope_qname:
                        add_edge(
                            ParsedReference(
                                source_qualified_name=scope_qname,
                                target_qualified_name=tgt,
                                external_target=ext,
                                edge_type="CALLS",
                                call_line=node.start_point[0] + 1,
                                confidence=conf,
                            )
                        )

            for ch in node.children:
                walk_calls(ch, scope_qname, enclosing_class=enclosing_class)

        walk_calls(tree.root_node, module_qname, enclosing_class=None)

    return edges
