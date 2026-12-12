"""Phase 3 AST-Guided Contextual Chunking Strategy.

Follows Section 4.1 of the blueprint:
  - One symbol (function/method/class/module config block), one primary chunk
  - Prepend a structured context header (File, Parent/Class, Imports, Signature, Docstring)
  - Bundle tiny helpers (<= 3 lines) into a parent/module overview chunk
  - Split giant functions (> 150 lines) at inner AST statement boundaries while repeating headers
"""

from typing import Any, Optional
from uuid import UUID, uuid4

from tree_sitter import Language, Parser
import tree_sitter_python as tspython

from retrieval.models import CodeChunk

TINY_SYMBOL_MAX_LINES = 3
GIANT_SYMBOL_MAX_LINES = 150
SUBCHUNK_TARGET_LINES = 110

_PY_LANG = Language(tspython.language())


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def _format_context_header(
    rel_path: str,
    qualified_name: str,
    symbol_type: str,
    parent_info: str,
    imports_summary: str,
    signature: str,
    docstring: str,
) -> tuple[str, str]:
    """Return `(full_header, compact_header_summary)`."""
    lines = [
        f"File: {rel_path}",
        f"Symbol: {qualified_name} ({symbol_type})",
    ]
    if parent_info:
        lines.append(f"Parent: {parent_info}")
    if imports_summary:
        lines.append(f"Imports: {imports_summary}")
    if signature:
        lines.append(f"Signature: {signature}")
    if docstring:
        doc_line = " ".join(docstring.splitlines())[:280]
        lines.append(f"Docstring: {doc_line}")
    full_header = "\n".join(lines)
    summary = f"{rel_path} | {qualified_name} | {signature}"[:400]
    return full_header, summary


def _find_python_inner_split_lines(
    source_bytes: bytes,
    start_line: int,
    end_line: int,
) -> list[int]:
    """Use Tree-sitter AST statement boundaries (if/for/while/try/with) inside a giant function."""
    parser = Parser(_PY_LANG)
    tree = parser.parse(source_bytes)
    boundary_types = {
        "if_statement",
        "for_statement",
        "while_statement",
        "try_statement",
        "with_statement",
        "return_statement",
        "expression_statement",
    }
    candidates: set[int] = set()

    def walk(node) -> None:
        s_line = node.start_point[0] + 1
        e_line = node.end_point[0] + 1
        if e_line < start_line or s_line > end_line:
            return
        if node.type in boundary_types and start_line < s_line < end_line:
            candidates.add(s_line)
        for ch in node.children:
            walk(ch)

    walk(tree.root_node)
    return sorted(candidates)


def _split_line_ranges(
    start_line: int,
    end_line: int,
    ast_split_lines: list[int],
    target_lines: int = SUBCHUNK_TARGET_LINES,
) -> list[tuple[int, int]]:
    """Partition `[start_line, end_line]` cleanly at AST boundaries near `target_lines`."""
    if end_line - start_line + 1 <= GIANT_SYMBOL_MAX_LINES:
        return [(start_line, end_line)]

    ranges: list[tuple[int, int]] = []
    cur_start = start_line
    while cur_start <= end_line:
        ideal_end = cur_start + target_lines - 1
        if ideal_end >= end_line:
            ranges.append((cur_start, end_line))
            break

        # Pick the closest AST statement boundary at or slightly after/before ideal_end
        valid = [ln for ln in ast_split_lines if cur_start + 15 <= ln <= min(end_line, cur_start + GIANT_SYMBOL_MAX_LINES)]
        if valid:
            split_at = min(valid, key=lambda ln: abs(ln - ideal_end))
            chunk_end = max(cur_start, split_at - 1)
        else:
            chunk_end = ideal_end

        ranges.append((cur_start, chunk_end))
        cur_start = chunk_end + 1
    return ranges


def build_ast_chunks_for_file(
    repo_id: UUID,
    commit_sha: str,
    file_id: UUID,
    rel_path: str,
    language: str,
    raw_bytes: bytes,
    symbols: list[dict[str, Any]],
    imports_list: Optional[list[str]] = None,
) -> list[CodeChunk]:
    """Build AST-aligned contextual CodeChunks for a single source file."""
    text = raw_bytes.decode("utf-8", errors="replace")
    all_lines = text.splitlines()
    total_lines = max(1, len(all_lines))
    imports_summary = ", ".join((imports_list or [])[:12])

    # Non-module symbols (classes, functions, methods) sorted by start_line
    non_module_syms = [
        s for s in symbols if s.get("symbol_type") in {"class", "function", "method"}
    ]
    non_module_syms.sort(key=lambda s: (int(s["start_line"]), int(s["end_line"])))

    # Exclude class symbols that merely wrap methods already indexed individually,
    # unless the class has no methods or has tiny bundled helpers.
    method_parents = {
        ".".join(str(s["qualified_name"]).split(".")[:-1])
        for s in non_module_syms
        if s.get("symbol_type") == "method"
    }

    chunks: list[CodeChunk] = []
    tiny_helpers: list[dict[str, Any]] = []

    def slice_lines(s_line: int, e_line: int) -> str:
        s_idx = max(0, s_line - 1)
        e_idx = min(total_lines, e_line)
        return "\n".join(all_lines[s_idx:e_idx])

    for sym in non_module_syms:
        sym_type = str(sym["symbol_type"])
        qname = str(sym["qualified_name"])
        s_line = max(1, int(sym["start_line"]))
        e_line = max(s_line, min(total_lines, int(sym["end_line"])))
        span_len = e_line - s_line + 1

        if sym_type in {"function", "method"} and span_len <= TINY_SYMBOL_MAX_LINES:
            tiny_helpers.append(sym)
            continue

        # If a class has methods, keep a compact class header chunk (attributes/bases/docstring)
        if sym_type == "class" and qname in method_parents and span_len > 20:
            first_method_start = min(
                int(m["start_line"])
                for m in non_module_syms
                if m.get("symbol_type") == "method"
                and str(m["qualified_name"]).startswith(f"{qname}.")
            )
            overview_end = max(s_line, min(e_line, first_method_start - 1))
            body = slice_lines(s_line, overview_end)
            header, summary = _format_context_header(
                rel_path=rel_path,
                qualified_name=qname,
                symbol_type="class_overview",
                parent_info="",
                imports_summary=imports_summary,
                signature=str(sym.get("signature") or qname),
                docstring=str(sym.get("docstring") or ""),
            )
            full_text = f"{header}\n---\n{body}"
            chunks.append(
                CodeChunk(
                    chunk_id=uuid4(),
                    repo_id=repo_id,
                    commit_sha=commit_sha,
                    file_id=file_id,
                    symbol_id=sym.get("id"),
                    rel_path=rel_path,
                    qualified_name=qname,
                    symbol_type="class",
                    language=language,
                    start_line=s_line,
                    end_line=overview_end,
                    chunk_index=0,
                    token_count=_estimate_tokens(full_text),
                    header_summary=summary,
                    text=full_text,
                )
            )
            continue

        parent_name = ".".join(qname.split(".")[:-1]) if "." in qname else ""
        ast_splits = (
            _find_python_inner_split_lines(raw_bytes, s_line, e_line)
            if language == "python" and span_len > GIANT_SYMBOL_MAX_LINES
            else []
        )
        sub_ranges = _split_line_ranges(s_line, e_line, ast_splits)
        header, summary = _format_context_header(
            rel_path=rel_path,
            qualified_name=qname,
            symbol_type=sym_type,
            parent_info=parent_name,
            imports_summary=imports_summary,
            signature=str(sym.get("signature") or qname),
            docstring=str(sym.get("docstring") or ""),
        )

        for idx, (sub_s, sub_e) in enumerate(sub_ranges):
            body = slice_lines(sub_s, sub_e)
            part_note = f" [part {idx + 1}/{len(sub_ranges)}]" if len(sub_ranges) > 1 else ""
            full_text = f"{header}{part_note}\n---\n{body}"
            chunks.append(
                CodeChunk(
                    chunk_id=uuid4(),
                    repo_id=repo_id,
                    commit_sha=commit_sha,
                    file_id=file_id,
                    symbol_id=sym.get("id"),
                    rel_path=rel_path,
                    qualified_name=qname,
                    symbol_type=sym_type,
                    language=language,
                    start_line=sub_s,
                    end_line=sub_e,
                    chunk_index=idx,
                    token_count=_estimate_tokens(full_text),
                    header_summary=summary,
                    text=full_text,
                )
            )

    # Bundle tiny helpers (<= 3 lines) into one overview chunk per parent/file
    if tiny_helpers:
        tiny_helpers.sort(key=lambda s: int(s["start_line"]))
        min_s = min(int(s["start_line"]) for s in tiny_helpers)
        max_e = max(int(s["end_line"]) for s in tiny_helpers)
        bundled_names = ", ".join(str(s["qualified_name"]).split(".")[-1] for s in tiny_helpers[:10])
        bundled_body = "\n\n".join(
            slice_lines(int(s["start_line"]), int(s["end_line"])) for s in tiny_helpers
        )
        mod_sym = next((s for s in symbols if s.get("symbol_type") == "module"), None)
        mod_qname = str(mod_sym["qualified_name"]) if mod_sym else rel_path
        header, summary = _format_context_header(
            rel_path=rel_path,
            qualified_name=f"{mod_qname}.helpers",
            symbol_type="helper_bundle",
            parent_info=mod_qname,
            imports_summary=imports_summary,
            signature=f"helpers: {bundled_names}",
            docstring="",
        )
        full_text = f"{header}\n---\n{bundled_body}"
        chunks.append(
            CodeChunk(
                chunk_id=uuid4(),
                repo_id=repo_id,
                commit_sha=commit_sha,
                file_id=file_id,
                symbol_id=tiny_helpers[0].get("id"),
                rel_path=rel_path,
                qualified_name=str(tiny_helpers[0]["qualified_name"]),
                symbol_type="function",
                language=language,
                start_line=min_s,
                end_line=max_e,
                chunk_index=0,
                token_count=_estimate_tokens(full_text),
                header_summary=summary,
                text=full_text,
            )
        )

    # Fallback: module-level / config / markdown files with no function/class chunks
    if not chunks and total_lines > 0:
        mod_sym = next((s for s in symbols if s.get("symbol_type") == "module"), None)
        mod_id = mod_sym.get("id") if mod_sym else None
        mod_qname = str(mod_sym["qualified_name"]) if mod_sym else rel_path
        sub_ranges = _split_line_ranges(1, total_lines, [], target_lines=100)
        header, summary = _format_context_header(
            rel_path=rel_path,
            qualified_name=mod_qname,
            symbol_type="module",
            parent_info="",
            imports_summary=imports_summary,
            signature=f"{language} module {rel_path}",
            docstring=str(mod_sym.get("docstring") if mod_sym else ""),
        )
        for idx, (sub_s, sub_e) in enumerate(sub_ranges):
            body = slice_lines(sub_s, sub_e)
            if not body.strip():
                continue
            full_text = f"{header}\n---\n{body}"
            chunks.append(
                CodeChunk(
                    chunk_id=uuid4(),
                    repo_id=repo_id,
                    commit_sha=commit_sha,
                    file_id=file_id,
                    symbol_id=mod_id,
                    rel_path=rel_path,
                    qualified_name=mod_qname,
                    symbol_type="module",
                    language=language,
                    start_line=sub_s,
                    end_line=sub_e,
                    chunk_index=idx,
                    token_count=_estimate_tokens(full_text),
                    header_summary=summary,
                    text=full_text,
                )
            )

    return chunks
