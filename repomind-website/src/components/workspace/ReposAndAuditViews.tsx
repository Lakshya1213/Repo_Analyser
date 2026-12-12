import { FormEvent, useMemo, useState } from 'react';
import {
  CheckCircle2,
  Code2,
  Cpu,
  FileText,
  FolderGit2,
  GitBranch,
  KeyRound,
  Layers,
  Lock,
  Plus,
  Search,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import Ambient3DCanvas from '../Ambient3DCanvas';
import {
  AuditLogEntry,
  Citation,
  CodeSymbol,
  IndexingStage,
  Repository,
  SourceFile,
} from '../../types/repomind';

const STAGES: { key: IndexingStage; label: string }[] = [
  { key: 'cloning', label: 'Shallow Git Clone' },
  { key: 'filtering', label: '.gitignore & Binary Filter' },
  { key: 'parsing_ast', label: 'Tree-sitter 2-Pass AST' },
  { key: 'building_graph', label: 'NetworkX Dependency Graph' },
  { key: 'embedding', label: 'BGE + FAISS Indexing' },
  { key: 'ready', label: 'Ready' },
];

export function RepositoriesConsoleView({
  repos,
  activeRepo: selectedRepo,
  files,
  symbols,
  onConnectRepo,
  onInspectCitation,
}: {
  repos: Repository[];
  activeRepo?: Repository;
  files: SourceFile[];
  symbols: CodeSymbol[];
  onConnectRepo: (
    url: string,
    branch: string,
    onProgress: (s: IndexingStage, p: number) => void,
    githubToken?: string
  ) => Promise<void>;
  onInspectCitation: (c: Citation) => void;
}) {
  const [url, setUrl] = useState('https://github.com/pallets/click');
  const [branch, setBranch] = useState('');
  const [usePat, setUsePat] = useState(false);
  const [pat, setPat] = useState('');
  const [indexing, setIndexing] = useState(false);
  const [connectError, setConnectError] = useState<string | null>(null);
  const [stage, setStage] = useState<IndexingStage>('ready');
  const [pct, setPct] = useState(100);
  const [search, setSearch] = useState('');
  const [symbolLimit, setSymbolLimit] = useState(120);
  const [moduleFilter, setModuleFilter] = useState<'all' | SourceFile['moduleGroup']>('all');
  const [astScene, setAstScene] = useState<'sculpture' | 'monolith'>('sculpture');

  async function handleConnect(e: FormEvent) {
    e.preventDefault();
    if (!url.trim() || indexing) return;
    setIndexing(true);
    setConnectError(null);
    setStage('pending');
    setPct(5);
    try {
      await onConnectRepo(
        url.trim(),
        branch.trim(),
        (s, p) => {
          setStage(s);
          setPct(p);
        },
        usePat ? pat.trim() : undefined
      );
    } catch (err) {
      setStage('failed');
      setConnectError(err instanceof Error ? err.message : 'Repository indexing failed');
    } finally {
      setIndexing(false);
    }
  }

  const filteredFiles = useMemo(
    () => (moduleFilter === 'all' ? files : files.filter((f) => f.moduleGroup === moduleFilter)),
    [files, moduleFilter]
  );

  const filteredSymbols = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return symbols;
    return symbols.filter(
      (s) =>
        s.name.toLowerCase().includes(q) ||
        s.filePath.toLowerCase().includes(q) ||
        s.signature.toLowerCase().includes(q)
    );
  }, [symbols, search]);

  const visibleSymbols = useMemo(
    () => filteredSymbols.slice(0, symbolLimit),
    [filteredSymbols, symbolLimit]
  );

  const activeRepo = selectedRepo || repos[0];

  return (
    <div className="space-y-5 p-5">
      {/* 3D Repository Understanding & Two-Pass AST Banner */}
      <div className="ws-card grid grid-cols-1 overflow-hidden rounded-2xl lg:grid-cols-12">
        <div className="lg:col-span-7 flex flex-col justify-between gap-4 p-6">
          <div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="inline-flex items-center gap-2 rounded-full border border-cyan-400/35 bg-cyan-500/10 px-3 py-1 font-mono text-[10px] uppercase tracking-[0.2em] text-cyan-300">
                <Layers className="h-3 w-3" />
                Tree-sitter Two-Pass AST Engine
              </span>
              <div className="flex rounded-lg border border-white/10 bg-[#030508] p-0.5 text-[10px] font-mono">
                <button
                  type="button"
                  onClick={() => setAstScene('sculpture')}
                  className={`rounded px-2.5 py-1 transition ${
                    astScene === 'sculpture'
                      ? 'bg-gradient-to-r from-cyan-500 to-teal-400 text-slate-950 font-semibold'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  Spatial AST
                </button>
                <button
                  type="button"
                  onClick={() => setAstScene('monolith')}
                  className={`rounded px-2.5 py-1 transition ${
                    astScene === 'monolith'
                      ? 'bg-gradient-to-r from-cyan-500 to-teal-400 text-slate-950 font-semibold'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  Monolith Tree
                </button>
              </div>
            </div>

            <h2 className="mt-3 flex items-center gap-2 font-display text-xl font-semibold text-white">
              <GitBranch className="h-5 w-5 text-cyan-400" />
              Repository Ingestion &amp; AST Symbol Extraction
            </h2>
            <p className="mt-1.5 max-w-2xl text-xs leading-relaxed text-slate-400">
              Shallow git clones feed a two-pass Tree-sitter parser: Pass 1 indexes classes, methods,
              and exact line spans; Pass 2 resolves cross-file imports and calls into NetworkX without
              splitting functions mid-body.
            </p>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-xl border border-white/10 bg-[#030508]/85 p-3">
              <div className="font-mono text-[10px] uppercase text-slate-500">Indexed Repos</div>
              <div className="mt-1 font-display text-xl font-semibold text-white">{repos.length}</div>
            </div>
            <div className="rounded-xl border border-cyan-500/20 bg-[#030508]/85 p-3">
              <div className="font-mono text-[10px] uppercase text-cyan-400/90">Source Files</div>
              <div className="mt-1 font-display text-xl font-semibold text-cyan-300">
                {activeRepo?.filesCount ?? files.length}
              </div>
            </div>
            <div className="rounded-xl border border-emerald-500/20 bg-[#030508]/85 p-3">
              <div className="font-mono text-[10px] uppercase text-emerald-400/90">AST Symbols</div>
              <div className="mt-1 font-display text-xl font-semibold text-emerald-300">
                {activeRepo?.symbolsCount ?? symbols.length}
              </div>
            </div>
            <div className="rounded-xl border border-white/10 bg-[#030508]/85 p-3">
              <div className="font-mono text-[10px] uppercase text-slate-400">Parser Mode</div>
              <div className="mt-1 flex items-center gap-1 font-mono text-xs font-semibold text-emerald-300">
                <Cpu className="h-3.5 w-3.5" />
                2-Pass
              </div>
            </div>
          </div>
        </div>

        <div className="lg:col-span-5 min-h-[220px] border-t border-cyan-500/15 lg:border-l lg:border-t-0">
          <Ambient3DCanvas
            key={astScene}
            sequence={astScene}
            speedMs={11000}
            className="h-full min-h-[220px] w-full"
            label={
              astScene === 'sculpture'
                ? 'Two-Pass AST Spatial Layers · 3D'
                : 'Repository Monolith Tree · 3D'
            }
          />
        </div>
      </div>
      {/* Connect Repo & Pipeline */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <form
          onSubmit={handleConnect}
          className="ws-card lg:col-span-6 space-y-3 rounded-xl p-5"
        >
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <FolderGit2 className="h-4 w-4 text-cyan-400" />
            Connect GitHub Repository (Read-Only Initial Sync)
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="sm:col-span-2">
              <label className="mb-1 block text-[11px] text-slate-400">Repository URL</label>
              <input
                type="url"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                className="w-full rounded-lg border border-white/10 bg-[#030508] px-3 py-2 font-mono text-xs text-slate-100 focus:border-cyan-400 focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-slate-400">Branch (auto if blank)</label>
              <input
                type="text"
                value={branch}
                placeholder="auto"
                onChange={(e) => setBranch(e.target.value)}
                className="w-full rounded-lg border border-white/10 bg-[#030508] px-3 py-2 font-mono text-xs text-slate-100 placeholder-slate-600 focus:border-cyan-400 focus:outline-none"
              />
            </div>
          </div>
          <div className="flex items-center justify-between pt-1">
            <label className="flex items-center gap-2 text-xs text-slate-400">
              <input
                type="checkbox"
                checked={usePat}
                onChange={(e) => setUsePat(e.target.checked)}
                className="rounded border-slate-700 bg-slate-900 text-cyan-500 focus:ring-0"
              />
              Private repo (attach read-only PAT)
            </label>
            <button
              type="submit"
              disabled={indexing}
              className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-cyan-500 to-teal-400 px-4 py-2 text-xs font-semibold text-slate-950 shadow-lg shadow-cyan-500/20 transition hover:from-cyan-400 hover:to-teal-300 disabled:opacity-60"
            >
              <Plus className="h-3.5 w-3.5" />
              {indexing ? 'Indexing...' : 'Connect & Index'}
            </button>
          </div>
          {usePat && (
            <input
              type="password"
              value={pat}
              onChange={(e) => setPat(e.target.value)}
              placeholder="ghp_readonly_token_..."
              className="w-full rounded-lg border border-white/10 bg-[#030508] px-3 py-1.5 font-mono text-xs text-slate-200 placeholder-slate-600 focus:border-cyan-400 focus:outline-none"
            />
          )}
          {connectError && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {connectError}
            </div>
          )}
        </form>

        {/* Live Indexing Pipeline */}
        <div className="ws-card lg:col-span-6 rounded-xl p-5">
          <div className="flex items-center justify-between">
            <span className="text-sm font-semibold text-white">Indexing Pipeline Telemetry</span>
            <span className="font-mono text-xs text-cyan-300">{pct}%</span>
          </div>
          <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-slate-800/90">
            <div
              className="h-full bg-gradient-to-r from-cyan-400 to-emerald-400 transition-all duration-300"
              style={{ width: `${pct}%` }}
            />
          </div>
          <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-3">
            {STAGES.map((st, idx) => {
              const curIdx = STAGES.findIndex((s) => s.key === stage);
              const done = stage === 'ready' || curIdx >= idx;
              return (
                <div
                  key={st.key}
                  className={`flex items-center gap-1.5 rounded-lg border px-2.5 py-2 text-[11px] ${
                    done
                      ? 'border-teal-500/40 bg-teal-500/10 text-teal-200'
                      : 'border-slate-800 bg-[#06070a] text-slate-500'
                  }`}
                >
                  <CheckCircle2 className={`h-3.5 w-3.5 shrink-0 ${done ? 'text-teal-400' : 'text-slate-700'}`} />
                  <span className="truncate">{st.label}</span>
                </div>
              );
            })}
          </div>
          <p className="mt-3 font-mono text-[10px] text-slate-500">
            Skipped automatically: .git/, node_modules/, __pycache__/, .venv/, binaries &amp; lockfiles
          </p>
        </div>
      </div>

      {/* Connected Repos + File Tree + Symbol Inventory */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="ws-card lg:col-span-4 space-y-3 rounded-xl p-4">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-400">
              Indexed Files ({activeRepo?.filesCount || files.length})
            </h3>
            <span className="font-mono text-[10px] text-cyan-400">SHA-256 verified</span>
          </div>
          <div className="flex flex-wrap gap-1">
            {(['all', 'auth', 'users', 'payments', 'core', 'tests'] as const).map((mod) => (
              <button
                key={mod}
                type="button"
                onClick={() => setModuleFilter(mod)}
                className={`rounded-md px-2 py-0.5 font-mono text-[10px] capitalize transition ${
                  moduleFilter === mod
                    ? 'bg-gradient-to-r from-cyan-500 to-teal-400 text-slate-950 font-semibold'
                    : 'border border-white/10 bg-[#030508] text-slate-400 hover:text-slate-200'
                }`}
              >
                {mod}
              </button>
            ))}
          </div>
          <div className="max-h-96 space-y-1.5 overflow-y-auto pr-1">
            {filteredFiles.map((f) => (
              <button
                key={f.path}
                onClick={() =>
                  onInspectCitation({ filePath: f.path, startLine: 1, endLine: Math.min(25, f.lines) })
                }
                className="flex w-full items-center justify-between rounded-lg border border-white/10 bg-[#030508]/85 px-3 py-2 text-left transition hover:border-cyan-400/50"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <FileText className="h-3.5 w-3.5 shrink-0 text-cyan-400" />
                  <span className="truncate font-mono text-[11px] text-slate-200">{f.path}</span>
                </div>
                <span className="font-mono text-[10px] text-slate-500">{f.lines}L</span>
              </button>
            ))}
          </div>
        </div>

        <div className="ws-card relative lg:col-span-8 overflow-hidden rounded-xl p-4">
          <img
            src="img/monolith.webp"
            alt="AST Monolith Backdrop"
            className="img-blend pointer-events-none absolute -right-12 -bottom-10 h-56 w-80 object-cover opacity-15"
          />
          <div className="relative z-10">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Code2 className="h-4 w-4 text-cyan-400" />
                <h3 className="text-sm font-semibold text-white">Tree-sitter AST Symbol Inventory</h3>
              </div>
              <div className="relative">
                <Search className="absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Filter symbols, signatures, paths..."
                  className="rounded-lg border border-white/10 bg-[#030508] py-1.5 pl-8 pr-3 text-xs text-slate-100 placeholder-slate-600 focus:border-cyan-400 focus:outline-none"
                />
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-800 font-mono text-[10px] uppercase text-slate-500">
                    <th className="py-2 pr-3">Symbol &amp; Signature</th>
                    <th className="py-2 pr-3">File</th>
                    <th className="py-2 pr-3">Lines</th>
                    <th className="py-2">Callers</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {visibleSymbols.map((sym) => (
                    <tr
                      key={sym.id}
                      onClick={() =>
                        onInspectCitation({
                          filePath: sym.filePath,
                          startLine: sym.startLine,
                          endLine: sym.endLine,
                          symbol: sym.name,
                        })
                      }
                      className="cursor-pointer transition hover:bg-slate-900/70"
                    >
                      <td className="py-2.5 pr-3">
                        <div className="font-mono font-medium text-cyan-300">{sym.name}()</div>
                        <div className="max-w-xs truncate font-mono text-[10px] text-slate-500">
                          {sym.signature}
                        </div>
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-[11px] text-slate-400">
                        {sym.filePath}
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-[11px] text-slate-400">
                        L{sym.startLine}–{sym.endLine}
                      </td>
                      <td className="py-2.5 font-mono text-[11px] text-teal-400">
                        {sym.inDegree}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {filteredSymbols.length > visibleSymbols.length && (
                <div className="mt-3 flex items-center justify-between border-t border-slate-800 pt-3 text-xs text-slate-400">
                  <span className="font-mono text-[11px]">
                    Showing {visibleSymbols.length} of {filteredSymbols.length} symbols
                  </span>
                  <button
                    type="button"
                    onClick={() => setSymbolLimit((n) => n + 120)}
                    className="rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-3 py-1 font-mono text-[11px] text-cyan-300 transition hover:bg-cyan-500/20"
                  >
                    Show 120 more
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

export function AuditLogView({ logs }: { logs: AuditLogEntry[] }) {
  const [gateFilter, setGateFilter] = useState<'ALL' | 'Level 2' | 'Level 3'>('ALL');
  const [query, setQuery] = useState('');
  const [selectedLogId, setSelectedLogId] = useState<string>(logs[0]?.id || '');

  const filteredLogs = logs.filter((log) => {
    const matchesGate = gateFilter === 'ALL' || log.gateLevel === gateFilter;
    const q = query.trim().toLowerCase();
    const matchesSearch =
      !q ||
      log.userName.toLowerCase().includes(q) ||
      log.threadId.toLowerCase().includes(q) ||
      log.decision.toLowerCase().includes(q) ||
      log.diffHash.toLowerCase().includes(q);
    return matchesGate && matchesSearch;
  });

  const selectedLog =
    filteredLogs.find((l) => l.id === selectedLogId) || filteredLogs[0] || logs[0];

  const l2Count = logs.filter((l) => l.gateLevel === 'Level 2').length;
  const l3Count = logs.filter((l) => l.gateLevel === 'Level 3').length;

  return (
    <div className="space-y-5 p-5">
      {/* 3D Security Core Hero Banner (uses uploaded Titanium Rings 3D video) */}
      <div className="ws-card grid grid-cols-1 overflow-hidden rounded-2xl lg:grid-cols-12">
        <div className="lg:col-span-7 flex flex-col justify-between gap-4 p-6">
          <div>
            <span className="inline-flex items-center gap-2 rounded-full border border-cyan-400/35 bg-cyan-500/10 px-3 py-1 font-mono text-[10px] uppercase tracking-[0.2em] text-cyan-300">
              <Lock className="h-3 w-3" />
              3-Tier HITL Policy Guard Active
            </span>
            <h2 className="mt-3 flex items-center gap-2 font-display text-xl font-semibold text-white">
              <ShieldCheck className="h-5 w-5 text-cyan-400" />
              Immutable HITL Decision &amp; Authorization Audit Log
            </h2>
            <p className="mt-1.5 max-w-2xl text-xs leading-relaxed text-slate-400">
              Every Level 2 code modification and Level 3 Git push / Pull Request is cryptographically
              bound to the reviewer&apos;s identity, commit SHA, and verified diff hash. The LLM cannot
              bypass backend policy checks.
            </p>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-xl border border-white/10 bg-[#030508]/85 p-3">
              <div className="font-mono text-[10px] uppercase text-slate-500">Total Events</div>
              <div className="mt-1 font-display text-xl font-semibold text-white">{logs.length}</div>
            </div>
            <div className="rounded-xl border border-amber-500/20 bg-[#030508]/85 p-3">
              <div className="font-mono text-[10px] uppercase text-amber-400/90">Level 2 Gates</div>
              <div className="mt-1 font-display text-xl font-semibold text-amber-300">{l2Count}</div>
            </div>
            <div className="rounded-xl border border-rose-500/20 bg-[#030508]/85 p-3">
              <div className="font-mono text-[10px] uppercase text-rose-400/90">Level 3 PRs</div>
              <div className="mt-1 font-display text-xl font-semibold text-rose-300">{l3Count}</div>
            </div>
            <div className="rounded-xl border border-cyan-500/20 bg-[#030508]/85 p-3">
              <div className="font-mono text-[10px] uppercase text-cyan-400/90">Bypasses</div>
              <div className="mt-1 font-display text-xl font-semibold text-cyan-300">0</div>
            </div>
          </div>
        </div>

        <div className="lg:col-span-5 min-h-[220px] border-t border-cyan-500/15 lg:border-l lg:border-t-0">
          <Ambient3DCanvas
            sequence="rings"
            className="h-full min-h-[220px] w-full"
            label="HITL Titanium Authorization Core · 3D"
          />
        </div>
      </div>

      {/* Main Split: Audit Table + Cryptographic Attestation & Policy Panel */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="ws-card lg:col-span-8 rounded-xl p-5">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex rounded-lg border border-white/10 bg-[#030508] p-0.5 text-[11px]">
              {(['ALL', 'Level 2', 'Level 3'] as const).map((g) => (
                <button
                  key={g}
                  onClick={() => setGateFilter(g)}
                  className={`rounded-md px-3 py-1 font-medium transition ${
                    gateFilter === g
                      ? 'bg-gradient-to-r from-cyan-500 to-teal-400 text-slate-950 font-semibold'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  {g === 'ALL' ? 'All Gates' : g}
                </button>
              ))}
            </div>

            <div className="relative">
              <Search className="absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search user, thread, hash..."
                className="rounded-lg border border-white/10 bg-[#030508] py-1.5 pl-8 pr-3 text-xs text-slate-100 placeholder-slate-600 focus:border-cyan-400 focus:outline-none"
              />
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-800 font-mono text-[10px] uppercase text-slate-500">
                  <th className="py-2.5 pr-4">Timestamp</th>
                  <th className="py-2.5 pr-4">Authenticated User</th>
                  <th className="py-2.5 pr-4">Gate</th>
                  <th className="py-2.5 pr-4">Decision</th>
                  <th className="py-2.5 pr-4">Thread / Commit</th>
                  <th className="py-2.5">Diff Hash</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {filteredLogs.length === 0 && (
                  <tr>
                    <td colSpan={6} className="py-8 text-center text-xs text-slate-500">
                      No Level 2 or Level 3 HITL decisions recorded yet.
                    </td>
                  </tr>
                )}
                {filteredLogs.map((log) => {
                  const isSelected = selectedLog?.id === log.id;
                  return (
                    <tr
                      key={log.id}
                      onClick={() => setSelectedLogId(log.id)}
                      className={`cursor-pointer transition ${
                        isSelected ? 'bg-cyan-950/35' : 'hover:bg-white/[0.03]'
                      }`}
                    >
                      <td className="py-3 pr-4 font-mono text-[11px] text-slate-400">
                        {log.timestamp}
                      </td>
                      <td className="py-3 pr-4">
                        <div className="font-medium text-slate-200">{log.userName}</div>
                        <div className="text-[10px] text-slate-500">{log.userRole}</div>
                      </td>
                      <td className="py-3 pr-4">
                        <span
                          className={`rounded px-2 py-0.5 font-mono text-[10px] ${
                            log.gateLevel === 'Level 3'
                              ? 'bg-rose-500/15 text-rose-300'
                              : 'bg-amber-500/15 text-amber-300'
                          }`}
                        >
                          {log.gateLevel}
                        </span>
                      </td>
                      <td className="py-3 pr-4 font-medium text-slate-100">{log.decision}</td>
                      <td className="py-3 pr-4 font-mono text-[11px] text-cyan-300">
                        {log.threadId} · {log.commitSha}
                      </td>
                      <td className="py-3 font-mono text-[10px] text-slate-500">{log.diffHash}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>

        {/* Right: Cryptographic Attestation & 3-Tier Policy Vault */}
        <div className="lg:col-span-4 flex flex-col gap-4">
          {selectedLog && (
            <div className="ws-card rounded-xl p-4 space-y-3">
              <div className="flex items-center justify-between border-b border-white/10 pb-2.5">
                <span className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.2em] text-cyan-300">
                  <KeyRound className="h-3.5 w-3.5" />
                  Event Attestation Chain
                </span>
                <span className="font-mono text-[10px] text-emerald-400">Verified</span>
              </div>
              <div className="space-y-2 rounded-lg border border-white/10 bg-[#030508] p-3 font-mono text-[11px]">
                <div className="flex justify-between gap-2">
                  <span className="text-slate-500">Signer:</span>
                  <span className="text-slate-200">{selectedLog.userName}</span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-slate-500">Thread:</span>
                  <span className="text-cyan-300">{selectedLog.threadId}</span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-slate-500">Commit:</span>
                  <span className="text-slate-200">{selectedLog.commitSha}</span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-slate-500">Diff SHA:</span>
                  <span className="text-emerald-300">{selectedLog.diffHash}</span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-slate-500">Outcome:</span>
                  <span className="text-white">{selectedLog.decision}</span>
                </div>
              </div>
            </div>
          )}

          <div className="ws-card relative overflow-hidden rounded-xl p-4">
            <img
              src="img/core.webp"
              alt="Policy Vault Core"
              className="img-blend pointer-events-none absolute -right-8 -bottom-6 h-40 w-56 object-cover opacity-30"
            />
            <div className="relative z-10 space-y-2.5">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-white">
                <ShieldAlert className="h-4 w-4 text-amber-400" />
                Enforced Backend Policy Invariants
              </div>
              <ul className="space-y-1.5 text-[11px] text-slate-300">
                <li>• <span className="text-teal-300 font-medium">Level 1:</span> Read-only AST &amp; graph tools; zero mutations.</li>
                <li>• <span className="text-amber-300 font-medium">Level 2:</span> Mandatory <span className="font-mono">interrupt()</span> + isolated <span className="font-mono">git worktree</span> tests.</li>
                <li>• <span className="text-rose-300 font-medium">Level 3:</span> Independent RBAC &amp; explicit PR gate before push.</li>
              </ul>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
