import { useEffect, useMemo, useState } from 'react';
import {
  Background,
  Controls,
  Edge,
  MarkerType,
  MiniMap,
  Node,
  ReactFlow,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { AlertTriangle, Box, ExternalLink, Network, RefreshCw, Target } from 'lucide-react';
import Ambient3DCanvas from '../Ambient3DCanvas';
import { Citation, GraphEdgeData, GraphNodeData, ImpactReport } from '../../types/repomind';

interface DependencyGraphViewProps {
  graphNodes: GraphNodeData[];
  graphEdges: GraphEdgeData[];
  impact: ImpactReport;
  onInspectCitation: (c: Citation) => void;
}

const MODULE_COLORS: Record<GraphNodeData['moduleGroup'], string> = {
  auth: 'border-cyan-400/55 bg-cyan-950/70 text-cyan-100',
  users: 'border-emerald-400/55 bg-emerald-950/70 text-emerald-100',
  payments: 'border-violet-400/55 bg-violet-950/70 text-violet-100',
  core: 'border-slate-500/70 bg-slate-900/90 text-slate-200',
  tests: 'border-teal-400/55 bg-teal-950/60 text-teal-100',
};

const NODE_POSITIONS: Record<string, { x: number; y: number }> = {
  'n-main': { x: 40, y: 120 },
  'n-login': { x: 260, y: 40 },
  'n-register': { x: 260, y: 170 },
  'n-pay': { x: 260, y: 310 },
  'n-jwt': { x: 540, y: 100 },
  'n-user': { x: 520, y: 260 },
  'n-verify': { x: 780, y: 210 },
  'n-test': { x: 780, y: 50 },
};

export default function DependencyGraphView({
  graphNodes,
  graphEdges,
  impact,
  onInspectCitation,
}: DependencyGraphViewProps) {
  const defaultTarget = graphNodes.find((n) => n.isTarget)?.id || graphNodes[0]?.id || 'n-jwt';
  const [targetId, setTargetId] = useState(defaultTarget);
  const [direction, setDirection] = useState<'upstream' | 'downstream' | 'both'>('both');
  const [depth, setDepth] = useState<1 | 2 | 3>(2);
  const [highlightCycles, setHighlightCycles] = useState(true);
  const [viewMode, setViewMode] = useState<'flow' | '3d'>('flow');

  useEffect(() => {
    if (!graphNodes.some((n) => n.id === targetId)) {
      setTargetId(graphNodes.find((n) => n.isTarget)?.id || graphNodes[0]?.id || '');
    }
  }, [graphNodes, targetId]);

  const visibleIds = useMemo(() => {
    const visited = new Set<string>([targetId]);
    let frontier = [targetId];

    for (let hop = 0; hop < depth; hop++) {
      const next: string[] = [];
      for (const cur of frontier) {
        for (const e of graphEdges) {
          if ((direction === 'upstream' || direction === 'both') && e.target === cur && !visited.has(e.source)) {
            visited.add(e.source);
            next.push(e.source);
          }
          if ((direction === 'downstream' || direction === 'both') && e.source === cur && !visited.has(e.target)) {
            visited.add(e.target);
            next.push(e.target);
          }
        }
      }
      frontier = next;
    }
    return visited;
  }, [targetId, direction, depth, graphEdges]);

  const rfNodes: Node[] = useMemo(
    () =>
      graphNodes
        .filter((n) => visibleIds.has(n.id))
        .map((n, idx) => {
          const isSelected = n.id === targetId;
          return {
            id: n.id,
            position: NODE_POSITIONS[n.id] || {
              x: (idx % 4) * 240 + 40,
              y: Math.floor(idx / 4) * 115 + 40,
            },
            data: {
              label: (
                <div
                  className={`min-w-[175px] rounded-xl border px-3 py-2 text-left shadow-lg transition ${
                    isSelected
                      ? 'border-cyan-300 bg-cyan-950/85 ring-2 ring-cyan-400/50 shadow-[0_0_24px_rgba(34,211,238,0.28)]'
                      : highlightCycles && n.isCycle
                        ? 'border-amber-400/80 bg-amber-950/70 text-amber-100'
                        : MODULE_COLORS[n.moduleGroup]
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] font-semibold">{n.label}</span>
                    <span className="rounded bg-black/40 px-1.5 py-0.5 font-mono text-[9px] uppercase text-slate-300">
                      {n.moduleGroup}
                    </span>
                  </div>
                  <div className="mt-1 truncate font-mono text-[10px] opacity-75">
                    {n.filePath}
                  </div>
                </div>
              ),
            },
            style: { background: 'transparent', border: 'none', padding: 0 },
          };
        }),
    [graphNodes, visibleIds, targetId, highlightCycles]
  );

  const rfEdges: Edge[] = useMemo(
    () =>
      graphEdges
        .filter((e) => visibleIds.has(e.source) && visibleIds.has(e.target))
        .map((e) => {
          const cycleActive = highlightCycles && e.isCycle;
          const color = cycleActive ? '#f59e0b' : e.edgeType === 'TESTS' ? '#10b981' : '#22d3ee';
          return {
            id: e.id,
            source: e.source,
            target: e.target,
            label: e.edgeType,
            animated: cycleActive || e.target === targetId,
            markerEnd: { type: MarkerType.ArrowClosed, color },
            style: { stroke: color, strokeWidth: cycleActive ? 2.4 : 1.6 },
            labelStyle: { fill: '#cbd5e1', fontSize: 10, fontFamily: 'JetBrains Mono' },
            labelBgStyle: { fill: '#090c14', fillOpacity: 0.9 },
          };
        }),
    [graphEdges, visibleIds, highlightCycles, targetId]
  );

  const activeNode = graphNodes.find((n) => n.id === targetId);

  return (
    <div className="flex h-full flex-col gap-4 p-5">
      {/* Control Toolbar */}
      <div className="ws-card flex flex-wrap items-center justify-between gap-3 rounded-xl px-4 py-3">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2">
            <Target className="h-4 w-4 text-cyan-400" />
            <span className="text-xs font-medium text-slate-300">Focus Symbol:</span>
            <select
              value={targetId}
              onChange={(e) => setTargetId(e.target.value)}
              className="rounded-lg border border-cyan-500/25 bg-[#030508] px-2.5 py-1.5 font-mono text-xs text-slate-100 focus:border-cyan-400 focus:outline-none"
            >
              {graphNodes.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.label} ({n.filePath})
                </option>
              ))}
            </select>
          </div>

          <div className="flex rounded-lg border border-white/10 bg-[#030508] p-0.5 text-[11px]">
            {(['upstream', 'downstream', 'both'] as const).map((dir) => (
              <button
                key={dir}
                onClick={() => setDirection(dir)}
                className={`rounded-md px-2.5 py-1 capitalize transition ${
                  direction === dir
                    ? 'bg-gradient-to-r from-cyan-500 to-teal-400 text-slate-950 font-semibold'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {dir === 'upstream' ? 'Upstream Callers' : dir === 'downstream' ? 'Downstream' : 'Full Neighborhood'}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-2 text-xs text-slate-300">
            <span className="text-slate-400">Hops:</span>
            {([1, 2, 3] as const).map((h) => (
              <button
                key={h}
                onClick={() => setDepth(h)}
                className={`h-6 w-6 rounded font-mono text-[11px] transition ${
                  depth === h
                    ? 'bg-cyan-500 text-slate-950 font-bold'
                    : 'border border-white/10 bg-[#030508] text-slate-400 hover:text-white'
                }`}
              >
                {h}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-3">
          <div className="flex rounded-lg border border-white/10 bg-[#030508] p-0.5 text-[11px]">
            <button
              type="button"
              onClick={() => setViewMode('flow')}
              className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 transition ${
                viewMode === 'flow'
                  ? 'bg-gradient-to-r from-cyan-500 to-teal-400 text-slate-950 font-semibold'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <Network className="h-3 w-3" />
              2D Flow
            </button>
            <button
              type="button"
              onClick={() => setViewMode('3d')}
              className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 transition ${
                viewMode === '3d'
                  ? 'bg-gradient-to-r from-cyan-500 to-teal-400 text-slate-950 font-semibold'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <Box className="h-3 w-3" />
              3D Topology
            </button>
          </div>

          <label className="flex cursor-pointer items-center gap-2 text-xs text-amber-300">
            <input
              type="checkbox"
              checked={highlightCycles}
              onChange={(e) => setHighlightCycles(e.target.checked)}
              className="rounded border-slate-700 bg-slate-900 text-amber-500 focus:ring-0"
            />
            <RefreshCw className="h-3.5 w-3.5" />
            Highlight Circular Dependencies
          </label>
        </div>
      </div>

      {/* Main Split: React Flow Canvas (with subtle 3D nodes depth) + Impact Panel */}
      <div className="grid min-h-[540px] flex-1 grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="relative lg:col-span-8 overflow-hidden rounded-xl border border-slate-800 bg-[#06070a]">
          {viewMode === 'flow' ? (
            <>
              <div className="pointer-events-none absolute inset-0 opacity-[0.14]">
                <Ambient3DCanvas
                  sequence="nodes"
                  speedMs={15000}
                  interactive={false}
                  className="h-full w-full"
                />
              </div>
              <ReactFlow
                nodes={rfNodes}
                edges={rfEdges}
                onNodeClick={(_, node) => setTargetId(node.id)}
                fitView
                proOptions={{ hideAttribution: true }}
                className="relative z-10"
              >
                <Background color="#1e293b" gap={20} size={1} />
                <Controls />
                <MiniMap nodeColor="#22d3ee" maskColor="rgba(3, 5, 8, 0.78)" />
              </ReactFlow>
            </>
          ) : (
            <Ambient3DCanvas
              sequence="nodes"
              speedMs={10000}
              className="h-full min-h-[540px] w-full"
              label={`NetworkX 3D Graph Topology · ${visibleIds.size} visible nodes`}
            />
          )}
        </div>

        <div className="ws-card lg:col-span-4 flex flex-col gap-4 overflow-auto rounded-xl p-4">
          <div className="overflow-hidden rounded-xl border border-cyan-500/20 bg-[#030508]">
            <Ambient3DCanvas
              sequence="nodes"
              speedMs={12000}
              className="h-28 w-full"
              label="NetworkX Pulse · 3D"
            />
          </div>

          <div className="flex items-start justify-between border-b border-white/10 pb-3">
            <div>
              <div className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.2em] text-cyan-400">
                <Network className="h-3.5 w-3.5" />
                Code Impact Analysis
              </div>
              <h3 className="mt-1 font-mono text-sm font-semibold text-white">
                {activeNode?.label || impact.targetSymbol}
              </h3>
              <p className="font-mono text-[11px] text-slate-400">
                {activeNode?.filePath || impact.targetFile}
              </p>
            </div>
            <span className="rounded-full border border-amber-500/40 bg-amber-500/10 px-2.5 py-0.5 text-[10px] font-semibold text-amber-300">
              Risk: {impact.riskLevel}
            </span>
          </div>

          <div>
            <p className="mb-2 text-xs font-semibold text-slate-200">
              Potentially Affected Files ({impact.affectedFiles.length})
            </p>
            <div className="space-y-2">
              {impact.affectedFiles.map((af) => (
                <div
                  key={af.filePath}
                  className="rounded-lg border border-slate-800 bg-[#06070a] p-2.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-mono text-[11px] font-medium text-cyan-300">
                      {af.filePath}:{af.callSiteLine}
                    </span>
                    <button
                      onClick={() =>
                        onInspectCitation({
                          filePath: af.filePath,
                          startLine: Math.max(1, af.callSiteLine - 2),
                          endLine: af.callSiteLine + 4,
                        })
                      }
                      className="inline-flex items-center gap-1 text-[10px] text-slate-400 hover:text-white"
                    >
                      Inspect
                      <ExternalLink className="h-3 w-3" />
                    </button>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-400">{af.reason}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-300">
              <AlertTriangle className="h-3.5 w-3.5" />
              Tarjan SCC Circular Dependencies
            </div>
            <ul className="mt-1.5 space-y-1 font-mono text-[10px] text-amber-200/80">
              {impact.circularDependencies.map((c) => (
                <li key={c}>• {c}</li>
              ))}
            </ul>
          </div>

          <div>
            <p className="mb-2 text-xs font-semibold text-slate-200">
              Architectural Hubs (Centrality)
            </p>
            <div className="space-y-1.5">
              {impact.architecturalHubs.map((hub) => (
                <div
                  key={hub.symbol}
                  className="flex items-center justify-between rounded-lg border border-slate-800/80 bg-[#06070a] px-2.5 py-1.5 text-xs"
                >
                  <span className="font-mono text-[11px] text-slate-200">{hub.symbol}</span>
                  <span className="font-mono text-[10px] text-teal-400">
                    {hub.callers} callers
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
