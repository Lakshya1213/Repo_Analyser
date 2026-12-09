"""Phase 2 NetworkX Multi-Layered Dependency Graph & Algorithms."""

from collections import deque
from typing import Any, Optional

import networkx as nx

from parser_graph.models import FileParseResult, ParsedReference


def build_dependency_graph(
    file_results: list[FileParseResult],
    references: list[ParsedReference],
) -> nx.MultiDiGraph:
    """Build a multi-layered NetworkX graph with both file-level and symbol-level nodes."""
    g = nx.MultiDiGraph()

    # Add symbol and file-layer nodes
    for fr in file_results:
        module_qname = fr.module_name or fr.rel_path
        for sym in fr.symbols:
            layer = "file" if sym.symbol_type == "module" else "symbol"
            g.add_node(
                sym.qualified_name,
                layer=layer,
                symbol_type=sym.symbol_type,
                name=sym.name,
                file_path=sym.rel_path,
                start_line=sym.start_line,
                end_line=sym.end_line,
                signature=sym.signature,
            )
        # Ensure module node exists even if empty
        if module_qname not in g:
            g.add_node(
                module_qname,
                layer="file",
                symbol_type="module",
                name=module_qname.split(".")[-1],
                file_path=fr.rel_path,
                start_line=1,
                end_line=1,
                signature=f"module {module_qname}",
            )

    # Add edges (internal resolved edges)
    for ref in references:
        if not ref.target_qualified_name:
            continue
        if ref.source_qualified_name not in g or ref.target_qualified_name not in g:
            continue
        g.add_edge(
            ref.source_qualified_name,
            ref.target_qualified_name,
            edge_type=ref.edge_type,
            call_line=ref.call_line,
            confidence=ref.confidence,
        )

    return g


def serialize_graph(graph: nx.MultiDiGraph) -> dict[str, Any]:
    """Serialize NetworkX MultiDiGraph to JSON-safe node-link payload for MongoDB Atlas."""
    return nx.node_link_data(graph, edges="edges")


def deserialize_graph(payload: dict[str, Any]) -> nx.MultiDiGraph:
    """Reconstruct NetworkX MultiDiGraph from persisted node-link payload."""
    return nx.node_link_graph(payload, directed=True, multigraph=True, edges="edges")


def _bfs_layers(
    graph: nx.MultiDiGraph,
    start_node: str,
    reverse: bool,
    depth: int,
    edge_types: Optional[set[str]] = None,
) -> list[dict[str, Any]]:
    if start_node not in graph:
        return []
    max_depth = max(1, min(depth, 3))
    visited: dict[str, int] = {start_node: 0}
    queue: deque[tuple[str, int]] = deque([(start_node, 0)])
    hits: list[dict[str, Any]] = []

    while queue:
        node, dist = queue.popleft()
        if dist >= max_depth:
            continue

        neighbors = graph.in_edges(node, data=True) if reverse else graph.out_edges(node, data=True)
        for u, v, data in neighbors:
            if edge_types and data.get("edge_type") not in edge_types:
                continue
            nxt = u if reverse else v
            if nxt in visited:
                continue
            visited[nxt] = dist + 1
            attrs = graph.nodes[nxt]
            hits.append(
                {
                    "qualified_name": nxt,
                    "file_path": attrs.get("file_path", ""),
                    "symbol_type": attrs.get("symbol_type", ""),
                    "edge_type": data.get("edge_type", "CALLS"),
                    "call_line": data.get("call_line"),
                    "confidence": data.get("confidence", "high"),
                    "hop_depth": dist + 1,
                }
            )
            queue.append((nxt, dist + 1))
    return hits


def reverse_bfs(
    graph: nx.MultiDiGraph,
    target_symbol: str,
    depth: int = 2,
) -> list[dict[str, Any]]:
    """Upstream impact analysis: which symbols & files depend on `target_symbol`."""
    return _bfs_layers(
        graph,
        start_node=target_symbol,
        reverse=True,
        depth=depth,
        edge_types={"CALLS", "IMPORTS", "INHERITS"},
    )


def forward_bfs(
    graph: nx.MultiDiGraph,
    source_symbol: str,
    depth: int = 2,
) -> list[dict[str, Any]]:
    """Downstream trace: what symbols & helpers `source_symbol` calls or imports."""
    return _bfs_layers(
        graph,
        start_node=source_symbol,
        reverse=False,
        depth=depth,
        edge_types={"CALLS", "IMPORTS", "INHERITS"},
    )


def shortest_call_path(
    graph: nx.MultiDiGraph,
    source_symbol: str,
    target_symbol: str,
) -> list[str]:
    """Find shortest directed execution path between two symbols."""
    if source_symbol not in graph or target_symbol not in graph:
        return []
    simple = nx.DiGraph()
    for u, v, data in graph.edges(data=True):
        if data.get("edge_type") in {"CALLS", "INHERITS"}:
            simple.add_edge(u, v)
    try:
        return nx.shortest_path(simple, source=source_symbol, target=target_symbol)
    except nx.NetworkXNoPath:
        # Fallback allowing IMPORTS edges as well
        full_simple = nx.DiGraph(graph)
        try:
            return nx.shortest_path(full_simple, source=source_symbol, target=target_symbol)
        except nx.NetworkXNoPath:
            return []


def detect_cycles(
    graph: nx.MultiDiGraph,
    scope_path: Optional[str] = None,
) -> list[list[str]]:
    """Detect non-trivial circular import cycles on the file-level IMPORTS subgraph (Tarjan SCC)."""
    imports_sub = nx.DiGraph()
    for node, attrs in graph.nodes(data=True):
        if attrs.get("layer") != "file":
            continue
        if scope_path and not str(attrs.get("file_path", "")).startswith(scope_path):
            continue
        imports_sub.add_node(node)

    for u, v, data in graph.edges(data=True):
        if data.get("edge_type") != "IMPORTS":
            continue
        # Roll symbol imports up to their owning module if needed
        u_mod = u if graph.nodes[u].get("layer") == "file" else _owning_module_node(graph, u)
        v_mod = v if graph.nodes[v].get("layer") == "file" else _owning_module_node(graph, v)
        if u_mod and v_mod and u_mod != v_mod and u_mod in imports_sub and v_mod in imports_sub:
            imports_sub.add_edge(u_mod, v_mod)

    cycles: list[list[str]] = []
    for comp in nx.strongly_connected_components(imports_sub):
        if len(comp) > 1:
            cycles.append(sorted(comp))
    return sorted(cycles)


def _owning_module_node(graph: nx.MultiDiGraph, node_qname: str) -> Optional[str]:
    file_path = graph.nodes[node_qname].get("file_path")
    for n, attrs in graph.nodes(data=True):
        if attrs.get("layer") == "file" and attrs.get("file_path") == file_path:
            return n
    return None


def _compute_pagerank(simple: nx.DiGraph, alpha: float = 0.85, iterations: int = 40) -> dict[str, float]:
    """Compute PageRank using NetworkX when numpy/scipy are present, else pure-Python power iteration."""
    if simple.number_of_nodes() == 0:
        return {}
    if simple.number_of_edges() == 0:
        return {n: 0.0 for n in simple.nodes}
    try:
        return nx.pagerank(simple, alpha=alpha)
    except ModuleNotFoundError:
        nodes = list(simple.nodes)
        n = len(nodes)
        ranks = {node: 1.0 / n for node in nodes}
        out_deg = {node: simple.out_degree(node) for node in nodes}
        dangling = [node for node, deg in out_deg.items() if deg == 0]
        base = (1.0 - alpha) / n

        for _ in range(iterations):
            dangling_sum = alpha * sum(ranks[node] for node in dangling) / n
            next_ranks: dict[str, float] = {}
            for node in nodes:
                incoming = sum(
                    ranks[pred] / out_deg[pred]
                    for pred in simple.predecessors(node)
                    if out_deg[pred] > 0
                )
                next_ranks[node] = base + dangling_sum + alpha * incoming
            ranks = next_ranks
        return ranks


def rank_hubs(graph: nx.MultiDiGraph, top_k: int = 15) -> list[dict[str, Any]]:
    """Rank symbols by incoming call/dependency count and PageRank centrality."""
    if graph.number_of_nodes() == 0:
        return []
    simple = nx.DiGraph(graph)
    pr = _compute_pagerank(simple)
    ranked: list[dict[str, Any]] = []
    for node, attrs in graph.nodes(data=True):
        if attrs.get("symbol_type") == "module":
            continue
        in_deg = graph.in_degree(node)
        ranked.append(
            {
                "qualified_name": node,
                "name": attrs.get("name", node),
                "file_path": attrs.get("file_path", ""),
                "symbol_type": attrs.get("symbol_type", ""),
                "in_degree": int(in_deg),
                "pagerank": round(float(pr.get(node, 0.0)), 6),
            }
        )
    ranked.sort(key=lambda item: (item["in_degree"], item["pagerank"]), reverse=True)
    return ranked[:top_k]
