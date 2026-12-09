import { FormEvent, useEffect, useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  Cpu,
  ExternalLink,
  FileCode2,
  FolderGit2,
  GitBranch,
  LogOut,
  MessageSquareCode,
  Network,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { api } from '../../services/api';
import {
  AuditLogEntry,
  ChatMessage,
  Citation,
  CodeSymbol,
  GraphEdgeData,
  GraphNodeData,
  ImpactReport,
  IndexingStage,
  Repository,
  ReviewRequest,
  SourceFile,
  User,
} from '../../types/repomind';
import Ambient3DCanvas from '../Ambient3DCanvas';
import CodeInspectorDrawer from './CodeInspectorDrawer';

function renderInlineFormatted(text: string) {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return (
        <strong key={idx} className="font-semibold text-white">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith('`') && part.endsWith('`')) {
      return (
        <code
          key={idx}
          className="rounded border border-cyan-500/25 bg-[#030508] px-1.5 py-0.5 font-mono text-[11px] text-cyan-300"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}
import DependencyGraphView from './DependencyGraphView';
import { AuditLogView, RepositoriesConsoleView } from './ReposAndAuditViews';
import ReviewCenterView from './ReviewCenterView';

type TabKey = 'chat' | 'graph' | 'reviews' | 'repos' | 'audit';

const QUICK_PROMPTS = [
  'Explain how authentication works in this project.',
  'Which files will be affected if I modify generate_token?',
  'Are there any circular dependencies in backend/?',
  'Refactor JWT token generation to support configurable expiration.',
];

interface WorkspaceAppProps {
  user: User;
  initialRepos: Repository[];
  initialLogs: AuditLogEntry[];
  onSignOut: () => void;
  onOpenShowcase: () => void;
  onNotify: (msg: string) => void;
}

const EMPTY_IMPACT: ImpactReport = {
  targetSymbol: 'No repository selected',
  targetFile: '',
  riskLevel: 'Low',
  affectedFiles: [],
  circularDependencies: [],
  architecturalHubs: [],
};

export default function WorkspaceApp({
  user,
  initialRepos,
  initialLogs,
  onSignOut,
  onOpenShowcase,
  onNotify,
}: WorkspaceAppProps) {
  const [activeTab, setActiveTab] = useState<TabKey>('repos');
  const [repos, setRepos] = useState<Repository[]>(initialRepos);
  const [activeRepoId, setActiveRepoId] = useState(initialRepos[0]?.id || '');
  const [files, setFiles] = useState<SourceFile[]>([]);
  const [symbols, setSymbols] = useState<CodeSymbol[]>([]);
  const [graphNodes, setGraphNodes] = useState<GraphNodeData[]>([]);
  const [graphEdges, setGraphEdges] = useState<GraphEdgeData[]>([]);
  const [impactReport, setImpactReport] = useState<ImpactReport>(EMPTY_IMPACT);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [queryInput, setQueryInput] = useState('');
  const [thinking, setThinking] = useState(false);
  const [expandedSteps, setExpandedSteps] = useState<Record<string, boolean>>({});
  const [activeCitation, setActiveCitation] = useState<Citation | null>(null);
  const [reviews, setReviews] = useState<ReviewRequest[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>(initialLogs);
  const [syncing, setSyncing] = useState(false);

  useEffect(() => {
    if (initialRepos.length > 0) {
      setRepos(initialRepos);
      setActiveRepoId((prev) => prev || initialRepos[0].id);
    }
  }, [initialRepos]);

  async function refreshRepoArtifacts(repoId: string) {
    if (!repoId) {
      setFiles([]);
      setSymbols([]);
      setGraphNodes([]);
      setGraphEdges([]);
      setImpactReport(EMPTY_IMPACT);
      return;
    }
    const [loadedFiles, loadedSymbols, loadedGraph, loadedImpact] = await Promise.all([
      api.listFiles(repoId).catch(() => []),
      api.listSymbols(repoId).catch(() => []),
      api.getGraph(repoId).catch(() => ({ nodes: [], edges: [] })),
      api.getImpactReport(repoId).catch(() => EMPTY_IMPACT),
    ]);
    setFiles(loadedFiles);
    setSymbols(loadedSymbols);
    setGraphNodes(loadedGraph.nodes);
    setGraphEdges(loadedGraph.edges);
    setImpactReport(loadedImpact);
  }

  useEffect(() => {
    refreshRepoArtifacts(activeRepoId);
  }, [activeRepoId]);

  const activeRepo = repos.find((r) => r.id === activeRepoId) || repos[0];
  const pendingCount = reviews.filter(
    (r) => r.status === 'awaiting_level2' || r.status === 'awaiting_level3'
  ).length;

  async function handleAsk(promptText?: string) {
    const q = (promptText ?? queryInput).trim();
    if (!q || thinking) return;
    setQueryInput('');
    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: 'user',
      content: q,
    };
    setMessages((prev) => [...prev, userMsg]);
    setThinking(true);
    try {
      const reply = await api.askRepository(q);
      setMessages((prev) => [...prev, reply]);
      setExpandedSteps((prev) => ({ ...prev, [reply.id]: true }));
    } finally {
      setThinking(false);
    }
  }

  function appendAudit(
    threadId: string,
    gateLevel: 'Level 2' | 'Level 3',
    decision: AuditLogEntry['decision']
  ) {
    const entry: AuditLogEntry = {
      id: `aud-${Date.now()}`,
      timestamp: new Date().toISOString().replace('T', ' ').slice(0, 19),
      userName: user.name,
      userRole: user.role,
      repoName: activeRepo?.name || 'ecommerce-platform',
      threadId,
      commitSha: activeRepo?.commitSha || 'a4f9c21',
      diffHash: `sha256:${Math.random().toString(16).slice(2, 8)}...f19`,
      gateLevel,
      decision,
    };
    setAuditLogs((prev) => [entry, ...prev]);
  }

  function handleApproveLevel2(threadId: string) {
    setReviews((prev) =>
      prev.map((r) => (r.threadId === threadId ? { ...r, status: 'awaiting_level3' } : r))
    );
    appendAudit(threadId, 'Level 2', 'Approved Diff');
    onNotify('Level 2 diff committed to local feature branch. Level 3 PR gate is now unlocked.');
  }

  function handleRequestRevisions(threadId: string, feedback: string) {
    setReviews((prev) =>
      prev.map((r) => {
        if (r.threadId !== threadId) return r;
        return {
          ...r,
          revisionNumber: r.revisionNumber + 1,
          diffs: r.revisedDiffs || r.diffs,
          feedbackHistory: [
            ...r.feedbackHistory,
            { author: user.name, text: feedback, timestamp: 'Just now' },
          ],
        };
      })
    );
    appendAudit(threadId, 'Level 2', 'Requested Revisions');
    onNotify('Feedback sent to LangGraph Patch Generator — updated v2 diff ready for review.');
  }

  function handleReject(threadId: string) {
    setReviews((prev) =>
      prev.map((r) => (r.threadId === threadId ? { ...r, status: 'rejected' } : r))
    );
    appendAudit(threadId, 'Level 2', 'Rejected');
    onNotify('Proposed changes rejected and temporary worktree discarded.');
  }

  function handleAuthorizeLevel3PR(threadId: string) {
    setReviews((prev) =>
      prev.map((r) => (r.threadId === threadId ? { ...r, status: 'completed_pr' } : r))
    );
    appendAudit(threadId, 'Level 3', 'Authorized Git Push & PR');
    onNotify('Level 3 Git Push & Pull Request authorized and logged in Audit Trail.');
  }

  async function handleConnectRepo(
    url: string,
    branch: string,
    onProgress: (s: IndexingStage, p: number) => void,
    githubToken?: string
  ) {
    const newRepo = await api.connectRepository(url, branch, onProgress, githubToken);
    setRepos((prev) => [newRepo, ...prev.filter((r) => r.id !== newRepo.id)]);
    setActiveRepoId(newRepo.id);
    await refreshRepoArtifacts(newRepo.id);
    onNotify(`Indexed ${newRepo.owner}/${newRepo.name} (${newRepo.filesCount} files)`);
  }

  async function handleSyncRepo() {
    if (!activeRepo || syncing) return;
    setSyncing(true);
    try {
      const updated = await api.syncRepository(activeRepo.id);
      if (updated) {
        setRepos((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
      }
      await refreshRepoArtifacts(activeRepo.id);
      onNotify(`Incremental SHA-256 sync complete for ${activeRepo.owner}/${activeRepo.name}.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Sync failed');
    } finally {
      setSyncing(false);
    }
  }

  const navItems: { key: TabKey; label: string; icon: typeof MessageSquareCode; badge?: number }[] = [
    { key: 'chat', label: 'Repository Chat', icon: MessageSquareCode },
    { key: 'graph', label: 'Dependency Explorer', icon: Network },
    { key: 'reviews', label: 'Human Review Center', icon: ShieldAlert, badge: pendingCount },
    { key: 'repos', label: 'Repositories & AST', icon: FolderGit2 },
    { key: 'audit', label: 'Audit Log', icon: ShieldCheck },
  ];

  return (
    <div className="ws-ambient-bg flex h-screen flex-col text-slate-100 overflow-hidden">
      {/* Top Header Bar */}
      <header className="ws-glass flex flex-wrap items-center justify-between gap-3 border-b border-cyan-500/15 px-4 py-2.5">
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded-lg border border-cyan-400/40 bg-gradient-to-br from-cyan-500/25 to-emerald-500/20 text-cyan-300 shadow-[0_0_18px_rgba(34,211,238,0.22)]">
              <GitBranch className="h-4 w-4" />
            </div>
            <span className="font-display text-sm font-semibold tracking-wide text-white">
              Repo<span className="text-cyan-400">Mind</span>
            </span>
          </div>

          <div className="h-4 w-px bg-cyan-500/20" />

          <select
            value={activeRepo?.id}
            onChange={(e) => setActiveRepoId(e.target.value)}
            className="rounded-lg border border-cyan-500/20 bg-[#050811] px-2.5 py-1 font-mono text-xs text-slate-200 focus:border-cyan-400 focus:outline-none"
          >
            {repos.map((r) => (
              <option key={r.id} value={r.id}>
                {r.owner}/{r.name}
              </option>
            ))}
          </select>

          {activeRepo && (
            <div className="hidden items-center gap-2 md:flex">
              <span className="rounded-md border border-cyan-500/25 bg-cyan-950/30 px-2 py-0.5 font-mono text-[11px] text-cyan-300">
                {activeRepo.branch} @ {activeRepo.commitSha}
              </span>
              <span className="rounded-md border border-emerald-400/30 bg-emerald-500/10 px-2 py-0.5 font-mono text-[11px] text-emerald-300">
                Indexed · {activeRepo.filesCount} files · {activeRepo.symbolsCount} symbols
              </span>
            </div>
          )}
        </div>

        <div className="flex items-center gap-2.5">
          <button
            onClick={handleSyncRepo}
            className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-[#050811]/80 px-3 py-1.5 text-xs text-slate-300 transition hover:border-cyan-400/40 hover:text-cyan-200"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncing ? 'animate-spin text-cyan-400' : ''}`} />
            Sync Repo
          </button>

          <button
            onClick={onOpenShowcase}
            className="hidden sm:inline-flex items-center gap-1.5 rounded-lg border border-cyan-400/35 bg-cyan-500/10 px-3 py-1.5 text-xs font-medium text-cyan-200 transition hover:bg-cyan-500/20 hover:border-cyan-300/60"
          >
            <Sparkles className="h-3.5 w-3.5 text-cyan-300" />
            3D Architecture
          </button>

          <div className="flex items-center gap-2.5 rounded-xl border border-white/10 bg-[#050811]/90 py-1 pl-2.5 pr-2">
            <div className="flex h-6 w-6 items-center justify-center rounded-full bg-gradient-to-br from-cyan-500 to-teal-400 font-mono text-[10px] font-bold text-slate-950">
              {user.avatarInitials}
            </div>
            <div className="hidden text-left sm:block">
              <div className="text-[11px] font-medium leading-tight text-slate-100">{user.name}</div>
              <div className="font-mono text-[9px] text-cyan-400">{user.role}</div>
            </div>
            <button
              onClick={onSignOut}
              title="Sign Out"
              className="rounded-md p-1 text-slate-400 transition hover:bg-slate-800 hover:text-rose-300"
            >
              <LogOut className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </header>

      {/* Body: Left Rail + Main Panel */}
      <div className="flex flex-1 overflow-hidden">
        <aside className="ws-glass w-16 shrink-0 border-r border-cyan-500/15 p-2.5 md:w-56">
          <nav className="space-y-1.5">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = activeTab === item.key;
              return (
                <button
                  key={item.key}
                  onClick={() => setActiveTab(item.key)}
                  className={`flex w-full items-center justify-between rounded-xl px-2.5 py-2.5 text-xs font-medium transition ${
                    active
                      ? 'border border-cyan-400/40 bg-gradient-to-r from-cyan-500/20 via-sky-500/10 to-transparent text-cyan-100 shadow-[0_0_24px_rgba(34,211,238,0.14)]'
                      : 'text-slate-400 hover:bg-white/[0.04] hover:text-slate-100 border border-transparent'
                  }`}
                >
                  <span className="flex items-center gap-2.5">
                    <Icon className={`h-4 w-4 shrink-0 ${active ? 'text-cyan-300' : ''}`} />
                    <span className="hidden md:inline">{item.label}</span>
                  </span>
                  {item.badge !== undefined && item.badge > 0 && (
                    <span className="hidden md:inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-amber-400/20 border border-amber-400/30 px-1.5 font-mono text-[10px] font-bold text-amber-300">
                      {item.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>
        </aside>

        <main className="flex-1 overflow-y-auto bg-transparent">
          {activeTab === 'chat' && (
            <div className="relative h-full overflow-hidden">
              {/* Subtle Low-Opacity 3D Particles Backdrop (RAG Vector Flow) */}
              <div
                className={`pointer-events-none absolute inset-0 transition-opacity duration-700 ${
                  thinking ? 'opacity-30' : 'opacity-[0.16]'
                }`}
              >
                <Ambient3DCanvas
                  sequence="particles"
                  speedMs={16000}
                  interactive={false}
                  className="h-full w-full"
                />
              </div>

              <div className="relative z-10 mx-auto flex h-full max-w-5xl flex-col p-5">
                {/* Subtle 3D Investigator Core Header Card */}
                <div className="ws-card mb-4 flex flex-wrap items-center justify-between gap-4 rounded-2xl px-4 py-3 backdrop-blur-md">
                  <div className="flex items-center gap-3.5">
                    <Ambient3DCanvas
                      sequence="core"
                      speedMs={12000}
                      className="h-14 w-24 shrink-0 rounded-xl border border-cyan-400/30"
                    />
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="h-1.5 w-1.5 rounded-full bg-cyan-400 animate-pulse" />
                        <span className="font-mono text-[10px] uppercase tracking-[0.2em] text-cyan-300">
                          LangGraph + Hybrid RAG Engine
                        </span>
                      </div>
                      <p className="mt-1 text-xs text-slate-300">
                        Tree-sitter AST, NetworkX graph, and FAISS+BM25 retrieval active on{' '}
                        <span className="font-mono text-white">{activeRepo?.name}</span>.
                      </p>
                    </div>
                  </div>
                  <div className="hidden items-center gap-2 font-mono text-[10px] text-slate-300 sm:flex">
                    <span className="rounded-md border border-white/10 bg-[#030508]/80 px-2 py-1">
                      Recall@5 Ready
                    </span>
                    <span className="rounded-md border border-emerald-400/30 bg-emerald-500/10 px-2 py-1 text-emerald-300">
                      100% Citation Guard
                    </span>
                  </div>
                </div>

                {/* Quick Prompts */}
                <div className="mb-4 flex flex-wrap gap-2">
                  {QUICK_PROMPTS.map((qp) => (
                    <button
                      key={qp}
                      onClick={() => handleAsk(qp)}
                      className="rounded-full border border-cyan-500/20 bg-[#080d18]/85 px-3 py-1.5 text-[11px] text-slate-300 backdrop-blur-sm transition hover:border-cyan-400/60 hover:text-cyan-100 hover:shadow-[0_0_16px_rgba(34,211,238,0.12)]"
                    >
                      {qp}
                    </button>
                  ))}
                </div>

                {/* Conversation Thread */}
                <div className="flex-1 space-y-4 overflow-y-auto pr-1">
                  {messages.map((msg) => (
                    <div
                      key={msg.id}
                      className={`rounded-2xl border p-4 backdrop-blur-md ${
                        msg.role === 'user'
                          ? 'ml-auto max-w-2xl border-cyan-400/35 bg-gradient-to-br from-cyan-950/50 to-slate-900/70'
                          : 'ws-card'
                      }`}
                    >
                      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                        <span className="font-mono text-[10px] uppercase tracking-[0.2em] text-slate-400">
                          {msg.role === 'user' ? user.name : 'RepoMind Investigator'}
                        </span>
                        {msg.permissionLevel && (
                          <span
                            className={`rounded-full px-2.5 py-0.5 font-mono text-[10px] ${
                              msg.permissionLevel.includes('Level 2')
                                ? 'bg-amber-500/15 text-amber-300'
                                : 'bg-teal-500/15 text-teal-300'
                            }`}
                          >
                            {msg.permissionLevel}
                          </span>
                        )}
                      </div>

                      <p className="text-sm leading-relaxed text-slate-200">
                        {renderInlineFormatted(msg.content)}
                      </p>

                    {/* Collapsible LangGraph Tool Trace */}
                    {msg.steps && msg.steps.length > 0 && (
                      <div className="mt-3 rounded-xl border border-slate-800 bg-[#06070a]">
                        <button
                          onClick={() =>
                            setExpandedSteps((prev) => ({
                              ...prev,
                              [msg.id]: !prev[msg.id],
                            }))
                          }
                          className="flex w-full items-center justify-between px-3 py-2 text-xs text-slate-300"
                        >
                          <span className="flex items-center gap-2 font-mono text-[11px]">
                            <Cpu className="h-3.5 w-3.5 text-cyan-400" />
                            Agent Investigation Steps ({msg.steps.length})
                          </span>
                          <span className="flex items-center gap-2 font-mono text-[10px] text-slate-500">
                            {msg.latencyMs}ms · {msg.tokensUsed} tok
                            {expandedSteps[msg.id] ? (
                              <ChevronDown className="h-3.5 w-3.5" />
                            ) : (
                              <ChevronRight className="h-3.5 w-3.5" />
                            )}
                          </span>
                        </button>
                        {expandedSteps[msg.id] && (
                          <div className="space-y-1.5 border-t border-slate-800 px-3 py-2.5">
                            {msg.steps.map((st, idx) => (
                              <div
                                key={st.id}
                                className="flex items-start justify-between gap-3 font-mono text-[11px]"
                              >
                                <div className="text-slate-300">
                                  <span className="text-cyan-300">{idx + 1}. {st.tool}</span>
                                  <span className="text-slate-500">({st.input})</span> — {st.summary}
                                </div>
                                <span className="shrink-0 text-[10px] text-slate-500">
                                  {st.latencyMs}ms
                                </span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}

                    {/* Structured Report Flow */}
                    {msg.structuredReport && (
                      <div className="mt-3 space-y-2 rounded-xl border border-cyan-500/15 bg-[#030508]/75 p-3">
                        <p className="text-xs font-semibold text-cyan-300">
                          {renderInlineFormatted(msg.structuredReport.summary)}
                        </p>
                        {msg.structuredReport.flow.map((f, idx) => (
                          <div
                            key={idx}
                            className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-300"
                          >
                            <div>
                              <span className="font-semibold text-white">{f.step}:</span>{' '}
                              {renderInlineFormatted(f.detail)}
                            </div>
                            {f.citation && (
                              <button
                                onClick={() => setActiveCitation(f.citation!)}
                                className="inline-flex items-center gap-1 rounded border border-cyan-500/35 bg-cyan-500/10 px-2 py-0.5 font-mono text-[10px] text-cyan-300 hover:bg-cyan-500/20"
                              >
                                {f.citation.filePath}:{f.citation.startLine}–{f.citation.endLine}
                                <ExternalLink className="h-2.5 w-2.5" />
                              </button>
                            )}
                          </div>
                        ))}
                      </div>
                    )}

                    {/* Clickable Citations */}
                    {msg.citations && msg.citations.length > 0 && (
                      <div className="mt-3 flex flex-wrap items-center gap-2">
                        <span className="font-mono text-[10px] uppercase text-slate-500">
                          Verified Citations:
                        </span>
                        {msg.citations.map((cit, ci) => (
                          <button
                            key={ci}
                            onClick={() => setActiveCitation(cit)}
                            className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/25 bg-[#030508] px-2.5 py-1 font-mono text-[11px] text-cyan-300 transition hover:border-cyan-400 hover:text-white"
                          >
                            <FileCode2 className="h-3 w-3" />
                            {cit.filePath}:{cit.startLine}–{cit.endLine}
                          </button>
                        ))}
                      </div>
                    )}

                    {/* Jump to Review Center CTA if Level 2 Triggered */}
                    {msg.linkedReviewId && (
                      <div className="mt-3">
                        <button
                          onClick={() => setActiveTab('reviews')}
                          className="inline-flex items-center gap-2 rounded-lg bg-amber-500/20 border border-amber-500/40 px-3.5 py-1.5 text-xs font-semibold text-amber-200 transition hover:bg-amber-500/30"
                        >
                          <ShieldAlert className="h-3.5 w-3.5" />
                          Open Human Review Center ({msg.linkedReviewId})
                        </button>
                      </div>
                    )}
                  </div>
                ))}

                {thinking && (
                  <div className="ws-card rounded-2xl border border-cyan-400/35 p-4 font-mono text-xs text-cyan-300 animate-pulse">
                    LangGraph Investigator running hybrid FAISS+BM25 search &amp; NetworkX traversal...
                  </div>
                )}
              </div>

              {/* Input Bar */}
              <form
                onSubmit={(e: FormEvent) => {
                  e.preventDefault();
                  handleAsk();
                }}
                className="ws-card mt-4 flex items-center gap-2 rounded-2xl p-2"
              >
                <input
                  type="text"
                  value={queryInput}
                  onChange={(e) => setQueryInput(e.target.value)}
                  placeholder="Ask about architecture, blast radius of a function, or request a controlled refactor..."
                  className="flex-1 bg-transparent px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={thinking || !queryInput.trim()}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-cyan-500 to-teal-400 px-4 py-2 text-xs font-semibold text-slate-950 shadow-lg shadow-cyan-500/25 transition hover:from-cyan-400 hover:to-teal-300 disabled:opacity-50"
                >
                  <Send className="h-3.5 w-3.5" />
                  Investigate
                </button>
              </form>
              </div>
            </div>
          )}

          {activeTab === 'graph' && (
            <DependencyGraphView
              graphNodes={graphNodes}
              graphEdges={graphEdges}
              impact={impactReport}
              onInspectCitation={setActiveCitation}
            />
          )}

          {activeTab === 'reviews' && (
            <ReviewCenterView
              reviews={reviews}
              onApproveLevel2={handleApproveLevel2}
              onRequestRevisions={handleRequestRevisions}
              onReject={handleReject}
              onAuthorizeLevel3PR={handleAuthorizeLevel3PR}
            />
          )}

          {activeTab === 'repos' && (
            <RepositoriesConsoleView
              repos={repos}
              activeRepo={activeRepo}
              files={files}
              symbols={symbols}
              onConnectRepo={handleConnectRepo}
              onInspectCitation={setActiveCitation}
            />
          )}

          {activeTab === 'audit' && <AuditLogView logs={auditLogs} />}
        </main>
      </div>

      <CodeInspectorDrawer
        citation={activeCitation}
        files={files}
        onClose={() => setActiveCitation(null)}
      />
    </div>
  );
}
