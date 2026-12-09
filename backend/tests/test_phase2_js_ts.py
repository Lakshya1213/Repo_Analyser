"""Phase 2 multi-language tests: JavaScript, JSX, CommonJS (.cjs), and TypeScript/TSX AST + NetworkX."""

from uuid import uuid4

from parser_graph.graph_engine import build_dependency_graph, detect_cycles, rank_hubs, reverse_bfs
from parser_graph.js_resolver import JsModulePathResolver
from parser_graph.js_ts_parser import parse_js_ts_file_pass1, resolve_js_ts_references


def test_js_ts_tsx_cjs_ast_and_dependency_graph():
    tsconfig = b"""{
      "compilerOptions": {
        "baseUrl": ".",
        "paths": { "@/*": ["src/*"] }
      }
    }"""

    raw_files = {
        "src/utils/crypto.ts": (
            b"/** Encrypts a payload string. */\n"
            b"export const encryptToken = (raw: string): string => {\n"
            b"  return raw.split('').reverse().join('');\n"
            b"};\n"
        ),
        "src/components/Navbar.tsx": (
            b"import React from 'react';\n"
            b"import { encryptToken } from '@/utils/crypto';\n\n"
            b"export interface NavbarProps { title: string; }\n\n"
            b"export const Navbar = ({ title }: NavbarProps) => {\n"
            b"  const sig = encryptToken(title);\n"
            b"  return <header>{sig}</header>;\n"
            b"};\n"
        ),
        "src/App.tsx": (
            b"import { Navbar } from './components/Navbar';\n\n"
            b"export function App() {\n"
            b"  return <Navbar title='RepoMind' />;\n"
            b"}\n"
        ),
        "public/models/encrypt.cjs": (
            b"const helper = require('./legacy');\n"
            b"function runCipher(x) { return helper(x); }\n"
        ),
        "public/models/legacy.js": (
            b"const helper = require('./encrypt.cjs');\n"
            b"export function encode(v) { return v; }\n"
        ),
    }

    resolver = JsModulePathResolver(raw_files.keys(), tsconfig_bytes=tsconfig)
    file_results = [
        parse_js_ts_file_pass1(uuid4(), path, content, resolver)
        for path, content in raw_files.items()
    ]
    refs = resolve_js_ts_references(file_results, raw_files)

    all_qnames = {s.qualified_name for fr in file_results for s in fr.symbols}
    assert "src/utils/crypto.encryptToken" in all_qnames
    assert "src/components/Navbar.NavbarProps" in all_qnames
    assert "src/components/Navbar.Navbar" in all_qnames
    assert "src/App.App" in all_qnames
    assert "public/models/encrypt.runCipher" in all_qnames

    # Verify `@/utils/crypto` tsconfig alias + arrow function call resolved
    assert any(
        r.source_qualified_name == "src/components/Navbar.Navbar"
        and r.target_qualified_name == "src/utils/crypto.encryptToken"
        and r.edge_type == "CALLS"
        for r in refs
    )

    # Verify JSX <Navbar /> usage created a CALLS edge from App -> Navbar
    assert any(
        r.source_qualified_name == "src/App.App"
        and r.target_qualified_name == "src/components/Navbar.Navbar"
        and r.edge_type == "CALLS"
        for r in refs
    )

    graph = build_dependency_graph(file_results, refs)

    # Reverse BFS on encryptToken discovers Navbar
    upstream = reverse_bfs(graph, "src/utils/crypto.encryptToken", depth=2)
    assert any(h["qualified_name"] == "src/components/Navbar.Navbar" for h in upstream)

    # Tarjan SCC detects CommonJS circular require between encrypt.cjs <-> legacy.js
    cycles = detect_cycles(graph)
    assert any("public/models/encrypt" in c and "public/models/legacy" in c for c in cycles)

    hubs = rank_hubs(graph, top_k=5)
    assert len(hubs) > 0
