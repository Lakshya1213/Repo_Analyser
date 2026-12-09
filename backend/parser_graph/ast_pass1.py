"""Phase 2 Pass 1: Tree-sitter per-file local declaration & import extraction."""

import ast
from typing import Optional
from uuid import UUID

from tree_sitter import Language, Node, Parser
import tree_sitter_python as tspython

from parser_graph.models import FileParseResult, ParsedImport, ParsedSymbol
from parser_graph.module_resolver import ModulePathResolver

PY_LANGUAGE = Language(tspython.language())


def _create_python_parser() -> Parser:
    return Parser(PY_LANGUAGE)


def _node_text(source_bytes: bytes, node: Optional[Node]) -> str:
    if node is None:
        return ""
    return source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _extract_docstring(source_bytes: bytes, body_node: Optional[Node]) -> str:
    """Return cleaned docstring from the first statement of a module, class, or function block."""
    if body_node is None:
        return ""
    for child in body_node.children:
        if child.type == "comment" or not child.is_named:
            continue
        if child.type == "expression_statement" and child.named_children:
            first = child.named_children[0]
            if first.type == "string":
                raw = _node_text(source_bytes, first).strip()
                try:
                    val = ast.literal_eval(raw)
                    if isinstance(val, str):
                        return val.strip()
                except Exception:
                    return raw.strip("\"' ")
        break
    return ""


def _extract_parameters(source_bytes: bytes, params_node: Optional[Node]) -> tuple[str, ...]:
    if params_node is None:
        return ()
    params: list[str] = []
    for child in params_node.named_children:
        if child.type == "comment":
            continue
        text = _node_text(source_bytes, child).strip()
        if text:
            params.append(text)
    return tuple(params)


def _extract_decorators(source_bytes: bytes, decorated_node: Node) -> tuple[str, ...]:
    decs: list[str] = []
    for child in decorated_node.children:
        if child.type == "decorator":
            decs.append(_node_text(source_bytes, child).strip())
    return tuple(decs)


def _extract_class_bases(source_bytes: bytes, class_node: Node) -> tuple[str, ...]:
    superclasses = class_node.child_by_field_name("superclasses")
    if superclasses is None:
        return ()
    bases: list[str] = []
    for child in superclasses.named_children:
        if child.type == "keyword_argument":
            continue
        text = _node_text(source_bytes, child).strip()
        if text:
            bases.append(text)
    return tuple(bases)


def _parse_import_statement(source_bytes: bytes, node: Node, resolver: ModulePathResolver) -> list[ParsedImport]:
    line = node.start_point[0] + 1
    results: list[ParsedImport] = []
    for child in node.named_children:
        if child.type == "dotted_name":
            mod = _node_text(source_bytes, child).strip()
            alias = mod.split(".")[0]
            results.append(
                ParsedImport(
                    module=mod,
                    imported_name=None,
                    alias=alias,
                    is_relative=False,
                    level=0,
                    resolved_module=mod,
                    resolved_target=mod,
                    line=line,
                )
            )
        elif child.type == "aliased_import":
            name_node = child.child_by_field_name("name")
            alias_node = child.child_by_field_name("alias")
            mod = _node_text(source_bytes, name_node).strip()
            alias = _node_text(source_bytes, alias_node).strip() or mod
            results.append(
                ParsedImport(
                    module=mod,
                    imported_name=None,
                    alias=alias,
                    is_relative=False,
                    level=0,
                    resolved_module=mod,
                    resolved_target=mod,
                    line=line,
                )
            )
    return results


def _parse_import_from_statement(
    source_bytes: bytes,
    node: Node,
    rel_path: str,
    current_module: str,
    resolver: ModulePathResolver,
) -> list[ParsedImport]:
    line = node.start_point[0] + 1
    mod_node = node.child_by_field_name("module_name")
    is_relative = False
    level = 0
    raw_module: Optional[str] = None

    if mod_node is not None:
        if mod_node.type == "relative_import":
            is_relative = True
            for sub in mod_node.children:
                if sub.type == "import_prefix":
                    level = _node_text(source_bytes, sub).count(".")
                elif sub.type == "dotted_name":
                    raw_module = _node_text(source_bytes, sub).strip()
        else:
            raw_module = _node_text(source_bytes, mod_node).strip()

    resolved_mod = resolver.resolve_import_module(
        current_rel_path=rel_path,
        current_module=current_module,
        module=raw_module,
        is_relative=is_relative,
        level=level,
    )

    results: list[ParsedImport] = []
    for child in node.named_children:
        if child == mod_node:
            continue
        if child.type == "wildcard_import":
            results.append(
                ParsedImport(
                    module=raw_module,
                    imported_name="*",
                    alias="*",
                    is_relative=is_relative,
                    level=level,
                    resolved_module=resolved_mod,
                    resolved_target=resolved_mod,
                    line=line,
                    is_wildcard=True,
                )
            )
        elif child.type == "dotted_name":
            sym_name = _node_text(source_bytes, child).strip()
            target = f"{resolved_mod}.{sym_name}" if resolved_mod else sym_name
            results.append(
                ParsedImport(
                    module=raw_module,
                    imported_name=sym_name,
                    alias=sym_name,
                    is_relative=is_relative,
                    level=level,
                    resolved_module=resolved_mod,
                    resolved_target=target,
                    line=line,
                )
            )
        elif child.type == "aliased_import":
            name_node = child.child_by_field_name("name")
            alias_node = child.child_by_field_name("alias")
            sym_name = _node_text(source_bytes, name_node).strip()
            alias = _node_text(source_bytes, alias_node).strip() or sym_name
            target = f"{resolved_mod}.{sym_name}" if resolved_mod else sym_name
            results.append(
                ParsedImport(
                    module=raw_module,
                    imported_name=sym_name,
                    alias=alias,
                    is_relative=is_relative,
                    level=level,
                    resolved_module=resolved_mod,
                    resolved_target=target,
                    line=line,
                )
            )
    return results


def parse_python_file_pass1(
    file_id: Optional[UUID],
    rel_path: str,
    source_bytes: bytes,
    resolver: ModulePathResolver,
) -> FileParseResult:
    """Extract module/class/method/function symbols and local imports for one Python file."""
    parser = _create_python_parser()
    tree = parser.parse(source_bytes)
    root = tree.root_node

    module_name = resolver.path_to_module.get(rel_path) or resolver.rel_path_to_module(rel_path)
    total_lines = max(1, len(source_bytes.decode("utf-8", errors="replace").splitlines()))
    module_doc = _extract_docstring(source_bytes, root)

    symbols: list[ParsedSymbol] = [
        ParsedSymbol(
            file_id=file_id,
            rel_path=rel_path,
            module_name=module_name,
            symbol_type="module",
            qualified_name=module_name or rel_path,
            name=(module_name.split(".")[-1] if module_name else rel_path),
            signature=f"module {module_name or rel_path}",
            docstring=module_doc,
            start_line=1,
            end_line=total_lines,
        )
    ]
    imports: list[ParsedImport] = []

    def visit_block(
        container: Node,
        parent_qname: str,
        in_class: bool,
        decorators: tuple[str, ...] = (),
        outer_start_line: Optional[int] = None,
    ) -> None:
        for child in container.children:
            if child.type == "decorated_definition":
                decs = _extract_decorators(source_bytes, child)
                dec_start = child.start_point[0] + 1
                definition = child.child_by_field_name("definition")
                if definition is not None:
                    visit_definition(definition, parent_qname, in_class, decs, dec_start)
            elif child.type in {"class_definition", "function_definition"}:
                visit_definition(child, parent_qname, in_class, decorators, outer_start_line)
            elif child.type == "import_statement":
                imports.extend(_parse_import_statement(source_bytes, child, resolver))
            elif child.type == "import_from_statement":
                imports.extend(
                    _parse_import_from_statement(source_bytes, child, rel_path, module_name, resolver)
                )

    def visit_definition(
        node: Node,
        parent_qname: str,
        in_class: bool,
        decorators: tuple[str, ...],
        outer_start_line: Optional[int],
    ) -> None:
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return
        name = _node_text(source_bytes, name_node).strip()
        if not name:
            return

        qname = f"{parent_qname}.{name}" if parent_qname else name
        start_line = outer_start_line or (node.start_point[0] + 1)
        end_line = max(start_line, node.end_point[0] + 1)
        body = node.child_by_field_name("body")
        doc = _extract_docstring(source_bytes, body)

        if node.type == "class_definition":
            bases = _extract_class_bases(source_bytes, node)
            bases_str = f"({', '.join(bases)})" if bases else ""
            symbols.append(
                ParsedSymbol(
                    file_id=file_id,
                    rel_path=rel_path,
                    module_name=module_name,
                    symbol_type="class",
                    qualified_name=qname,
                    name=name,
                    signature=f"class {name}{bases_str}",
                    docstring=doc,
                    start_line=start_line,
                    end_line=end_line,
                    parent_qualified_name=parent_qname,
                    decorators=decorators,
                    bases=bases,
                )
            )
            if body is not None:
                visit_block(body, qname, in_class=True)
        elif node.type == "function_definition":
            params = _extract_parameters(source_bytes, node.child_by_field_name("parameters"))
            ret_node = node.child_by_field_name("return_type")
            ret_type = _node_text(source_bytes, ret_node).strip() if ret_node else None
            prefix = "async def" if _node_text(source_bytes, node).lstrip().startswith("async ") else "def"
            ret_suffix = f" -> {ret_type}" if ret_type else ""
            sig = f"{prefix} {name}({', '.join(params)}){ret_suffix}"
            sym_type = "method" if in_class else "function"
            symbols.append(
                ParsedSymbol(
                    file_id=file_id,
                    rel_path=rel_path,
                    module_name=module_name,
                    symbol_type=sym_type,
                    qualified_name=qname,
                    name=name,
                    signature=sig,
                    docstring=doc,
                    start_line=start_line,
                    end_line=end_line,
                    parent_qualified_name=parent_qname,
                    parameters=params,
                    return_type=ret_type,
                    decorators=decorators,
                )
            )
            if body is not None:
                # Extract nested helper functions and local imports inside functions
                visit_block(body, qname, in_class=False)

    visit_block(root, module_name or rel_path, in_class=False)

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
