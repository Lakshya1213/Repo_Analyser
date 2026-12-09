"""Phase 2 Pass 2: Cross-file reference, import, inheritance, and call resolution."""

from collections import defaultdict
from typing import Optional

from tree_sitter import Node

from parser_graph.ast_pass1 import _create_python_parser, _node_text
from parser_graph.models import FileParseResult, ParsedReference, ParsedSymbol
from parser_graph.module_resolver import ModulePathResolver


class SymbolLookupIndex:
    """Cross-file symbol index including __init__.py re-exports and unique-method fallback."""

    def __init__(
        self,
        file_results: list[FileParseResult],
        resolver: ModulePathResolver,
    ) -> None:
        self.resolver = resolver
        self.symbols_by_qname: dict[str, ParsedSymbol] = {}
        self.symbols_by_module: dict[str, dict[str, ParsedSymbol]] = defaultdict(dict)
        self.methods_by_name: dict[str, list[ParsedSymbol]] = defaultdict(list)
        self.reexports: dict[str, str] = {}
        self.imports_by_module: dict[str, dict[str, str]] = defaultdict(dict)

        for fr in file_results:
            for sym in fr.symbols:
                self.symbols_by_qname[sym.qualified_name] = sym
                if sym.parent_qualified_name == fr.module_name or sym.symbol_type == "module":
                    self.symbols_by_module[fr.module_name][sym.name] = sym
                if sym.symbol_type in {"method", "function"}:
                    self.methods_by_name[sym.name].append(sym)

            for imp in fr.imports:
                if imp.alias and imp.resolved_target:
                    self.imports_by_module[fr.module_name][imp.alias] = imp.resolved_target
                if fr.rel_path.endswith("__init__.py") and imp.imported_name and imp.resolved_target:
                    if imp.imported_name != "*":
                        reexport_qname = f"{fr.module_name}.{imp.alias or imp.imported_name}"
                        self.reexports[reexport_qname] = imp.resolved_target

    def resolve_qname(self, candidate: Optional[str]) -> Optional[str]:
        """Follow __init__.py re-export chains up to 3 hops to find a real symbol."""
        cur = candidate
        for _ in range(3):
            if not cur:
                return None
            if cur in self.symbols_by_qname:
                return cur
            if cur in self.reexports:
                cur = self.reexports[cur]
                continue
            break
        return cur if cur in self.symbols_by_qname else None

    def resolve_identifier_in_module(
        self,
        module_name: str,
        expr_text: str,
        enclosing_class_qname: Optional[str] = None,
    ) -> tuple[Optional[str], Optional[str], str]:
        """Resolve an identifier or dotted attribute expression.

        Returns `(internal_qname, external_target, confidence)`.
        """
        clean = expr_text.strip()
        if not clean:
            return None, None, "low"

        # 1. `self.method` or `cls.method` inside an enclosing class
        if enclosing_class_qname and (clean.startswith("self.") or clean.startswith("cls.")):
            member = clean.split(".", 1)[1]
            candidate = f"{enclosing_class_qname}.{member}"
            if candidate in self.symbols_by_qname:
                return candidate, None, "high"

        parts = clean.split(".")
        head = parts[0]
        tail = parts[1:]

        # 2. Direct symbol in the same module
        if head in self.symbols_by_module.get(module_name, {}):
            base_qname = self.symbols_by_module[module_name][head].qualified_name
            full = f"{base_qname}.{'.'.join(tail)}" if tail else base_qname
            resolved = self.resolve_qname(full)
            if resolved:
                return resolved, None, "high"

        # 3. Local import alias table (including relative & __init__.py re-exports)
        imp_map = self.imports_by_module.get(module_name, {})
        if head in imp_map:
            imported_base = imp_map[head]
            full = f"{imported_base}.{'.'.join(tail)}" if tail else imported_base
            resolved = self.resolve_qname(full)
            if resolved:
                return resolved, None, "high"
            if self.resolver.is_internal_module(imported_base):
                # Internal module symbol resolved at module boundary
                resolved_mod = self.resolve_qname(imported_base)
                if resolved_mod:
                    return resolved_mod, None, "medium"
            return None, full, "high"

        # 4. Dynamic dispatch / injected object fallback: e.g. `service.process()`
        if len(parts) >= 2:
            attr_name = parts[-1]
            candidates = self.methods_by_name.get(attr_name, [])
            if len(candidates) == 1:
                return candidates[0].qualified_name, None, "low"
            if len(candidates) > 1:
                # Multiple possible targets; prefer same-package or report unresolved dynamic call
                same_pkg = [
                    c for c in candidates if c.module_name.split(".")[0] == module_name.split(".")[0]
                ]
                if len(same_pkg) == 1:
                    return same_pkg[0].qualified_name, None, "low"
                return None, f"dynamic:{clean}", "low"

        return None, None, "low"


def resolve_cross_file_references(
    file_results: list[FileParseResult],
    file_bytes_by_path: dict[str, bytes],
    resolver: ModulePathResolver,
) -> list[ParsedReference]:
    """Run Pass 2 across all parsed Python files to extract IMPORTS, INHERITS, and CALLS edges."""
    index = SymbolLookupIndex(file_results, resolver)
    parser = _create_python_parser()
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
        module_qname = fr.module_name or fr.rel_path

        # A. Resolve IMPORTS edges from module node
        for imp in fr.imports:
            target_qname = index.resolve_qname(imp.resolved_target) or index.resolve_qname(
                imp.resolved_module
            )
            if target_qname:
                if target_qname != module_qname:
                    add_edge(
                        ParsedReference(
                            source_qualified_name=module_qname,
                            target_qualified_name=target_qname,
                            external_target=None,
                            edge_type="IMPORTS",
                            call_line=imp.line,
                            confidence="high",
                        )
                    )
            else:
                ext = imp.resolved_target or imp.resolved_module or imp.module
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

        # B. Resolve INHERITS edges from class base lists
        for sym in fr.symbols:
            if sym.symbol_type == "class" and sym.bases:
                for base_expr in sym.bases:
                    base_clean = base_expr.split("[", 1)[0].strip()
                    tgt, ext, conf = index.resolve_identifier_in_module(fr.module_name, base_clean)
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

        # C. Walk function/method/module bodies for CALLS edges
        source_bytes = file_bytes_by_path.get(fr.rel_path)
        if not source_bytes:
            continue
        tree = parser.parse(source_bytes)

        def walk_calls(
            node: Node,
            current_scope: str,
            enclosing_class: Optional[str],
        ) -> None:
            if node.type == "class_definition":
                name_node = node.child_by_field_name("name")
                cls_name = _node_text(source_bytes, name_node).strip() if name_node else ""
                next_scope = f"{current_scope}.{cls_name}" if cls_name else current_scope
                body = node.child_by_field_name("body")
                if body is not None:
                    for ch in body.children:
                        walk_calls(ch, next_scope, enclosing_class=next_scope)
                return

            if node.type == "function_definition":
                name_node = node.child_by_field_name("name")
                fn_name = _node_text(source_bytes, name_node).strip() if name_node else ""
                next_scope = f"{current_scope}.{fn_name}" if fn_name else current_scope
                body = node.child_by_field_name("body")
                if body is not None:
                    for ch in body.children:
                        walk_calls(ch, next_scope, enclosing_class=enclosing_class)
                return

            if node.type == "call":
                fn_node = node.child_by_field_name("function")
                if fn_node is not None and fn_node.type in {"identifier", "attribute"}:
                    expr = _node_text(source_bytes, fn_node).strip()
                    # Strip chained call prefixes if attribute target is simple
                    if "(" not in expr:
                        tgt, ext, conf = index.resolve_identifier_in_module(
                            fr.module_name, expr, enclosing_class_qname=enclosing_class
                        )
                        if (tgt or ext) and tgt != current_scope:
                            add_edge(
                                ParsedReference(
                                    source_qualified_name=current_scope,
                                    target_qualified_name=tgt,
                                    external_target=ext,
                                    edge_type="CALLS",
                                    call_line=node.start_point[0] + 1,
                                    confidence=conf,
                                )
                            )

            for ch in node.children:
                walk_calls(ch, current_scope, enclosing_class=enclosing_class)

        walk_calls(tree.root_node, module_qname, enclosing_class=None)

    return edges
