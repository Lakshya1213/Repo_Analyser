import { FormEvent, memo, useCallback, useEffect, useRef, useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  Cpu,
  ExternalLink,
  FileCode2,
  FolderGit2,
  GitBranch,
  History,
  LogOut,
  MessageSquareCode,
  Network,
  Plus,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { api } from '../../services/api';
import {
  AgentToolStep,
  AuditLogEntry,
  ChatMessage,
  ChatSession,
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
  'Explain the overall architecture and entrypoints of this repository.',
  'Which files and components depend on the main entrypoint or core module?',
  'Are there any circular dependencies in this repository?',
  'Refactor the main helper function to add configurable timeout.',
];

interface WorkspaceAppProps {
  user: User;
  initialRepos: Repository[];
  initialLogs: AuditLogEntry[];
  onSignOut: () => void;
  onOpenShowcase: () => void;
  onNotify: (msg: string) => void;
}

interface ChatMessageCardProps {
  msg: ChatMessage;
  userName: string;
  expanded: boolean;
  onToggleExpand: (msgId: string) => void;
  onInspectCitation: (citation: Citation) => void;
  onOpenReviews: (reviewThreadId?: string) => void;
}

const ChatMessageCard = memo(function ChatMessageCard({
  msg,
  userName,
  expanded,
  onToggleExpand,
  onInspectCitation,
  onOpenReviews,
}: ChatMessageCardProps) {
  return (
    <div
      className={`rounded-2xl border p-4 ${
        msg.role === 'user'
          ? 'ml-auto max-w-2xl border-cyan-400/35 bg-gradient-to-br from-cyan-950/75 to-slate-900/90'
          : 'ws-card'
      }`}
    >
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <span className="font-mono text-[10px] uppercase tracking-[0.2em] text-slate-400">
          {msg.role === 'user' ? userName : 'RepoMind Investigator'}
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

      <p className="whitespace-pre-line text-sm leading-relaxed text-slate-200">
        {renderInlineFormatted(msg.content)}
      </p>

      {/* Collapsible LangGraph Tool Trace */}
      {msg.steps && msg.steps.length > 0 && (
        <div className="mt-3 rounded-xl border border-slate-800 bg-[#06070a]">
          <button
            onClick={() => onToggleExpand(msg.id)}
            className="flex w-full items-center justify-between px-3 py-2 text-xs text-slate-300"
          >
            <span className="flex items-center gap-2 font-mono text-[11px]">
              <Cpu className="h-3.5 w-3.5 text-cyan-400" />
              Agent Investigation Steps ({msg.steps.length})
            </span>
            <span className="flex items-center gap-2 font-mono text-[10px] text-slate-500">
              {msg.latencyMs}ms · {msg.tokensUsed} tok
              {expanded ? (
                <ChevronDown className="h-3.5 w-3.5" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5" />
              )}
            </span>
          </button>
          {expanded && (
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
        <div className="mt-3 space-y-2 rounded-xl border border-cyan-500/15 bg-[#030508]/85 p-3">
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
                  onClick={() => onInspectCitation(f.citation!)}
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
              onClick={() => onInspectCitation(cit)}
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
            onClick={() => onOpenReviews(msg.linkedReviewId)}
            className="inline-flex items-center gap-2 rounded-lg bg-amber-500/20 border border-amber-500/40 px-3.5 py-1.5 text-xs font-semibold text-amber-200 transition hover:bg-amber-500/30"
          >
            <ShieldAlert className="h-3.5 w-3.5" />
            Open Human Review Center ({msg.linkedReviewId})
          </button>
        </div>
      )}
    </div>
  );
});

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
  const [chatSessions, setChatSessions] = useState<ChatSession[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string>(() => `sess-${Date.now()}`);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const chatBottomRef = useRef<HTMLDivElement>(null);
  const [queryInput, setQueryInput] = useState('');
  const [thinking, setThinking] = useState(false);
  const [liveSteps, setLiveSteps] = useState<AgentToolStep[]>([]);
  const [expandedSteps, setExpandedSteps] = useState<Record<string, boolean>>({});
  const [activeCitation, setActiveCitation] = useState<Citation | null>(null);
  const [reviews, setReviews] = useState<ReviewRequest[]>([]);
  const [selectedReviewId, setSelectedReviewId] = useState<string>('');
  const [reviewBusy, setReviewBusy] = useState(false);
  const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>(initialLogs);
  const [syncing, setSyncing] = useState(false);

  const refreshHitlData = useCallback(async () => {
    const [loadedReviews, loadedAudit] = await Promise.all([
      api.listReviews().catch(() => []),
      api.listAuditLogs().catch(() => []),
    ]);
    setReviews(loadedReviews);
    setAuditLogs(loadedAudit);
  }, []);

  useEffect(() => {
    refreshHitlData();
  }, [refreshHitlData]);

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
      setChatSessions([]);
      setMessages([]);
      return;
    }
    const [loadedFiles, loadedSymbols, loadedGraph, loadedImpact, loadedSessions] = await Promise.all([
      api.listFiles(repoId).catch(() => []),
      api.listSymbols(repoId).catch(() => []),
      api.getGraph(repoId).catch(() => ({ nodes: [], edges: [] })),
      api.getImpactReport(repoId).catch(() => EMPTY_IMPACT),
      api.listChatSessions(repoId).catch(() => []),
    ]);
    setFiles(loadedFiles);
    setSymbols(loadedSymbols);
    setGraphNodes(loadedGraph.nodes);
    setGraphEdges(loadedGraph.edges);
    setImpactReport(loadedImpact);
    setChatSessions(loadedSessions);
    if (loadedSessions.length > 0) {
      setActiveSessionId(loadedSessions[0].sessionId);
      setMessages(loadedSessions[0].messages);
    } else {
      setActiveSessionId(`sess-${Date.now()}`);
      setMessages([]);
    }
  }

  useEffect(() => {
    refreshRepoArtifacts(activeRepoId);
  }, [activeRepoId]);

  useEffect(() => {
    chatBottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages.length, thinking]);

  const toggleMessageSteps = useCallback((msgId: string) => {
    setExpandedSteps((prev) => ({
      ...prev,
      [msgId]: !prev[msgId],
    }));
  }, []);

  const openReviewsTab = useCallback((reviewThreadId?: string) => {
    if (reviewThreadId) setSelectedReviewId(reviewThreadId);
    setActiveTab('reviews');
  }, []);

  const activeRepo = repos.find((r) => r.id === activeRepoId) || repos[0];
  const pendingCount = reviews.filter(
    (r) => r.status === 'awaiting_level2' || r.status === 'awaiting_level3'
  ).length;

  function handleNewChat() {
    if (thinking) return;
    setActiveSessionId(`sess-${Date.now()}`);
    setMessages([]);
  }

  function handleSelectSession(sess: ChatSession) {
    if (thinking) return;
    setActiveSessionId(sess.sessionId);
    setMessages(sess.messages);
  }

  async function handleAsk(promptText?: string) {
    const q = (promptText ?? queryInput).trim();
    if (!q || thinking) return;
    setQueryInput('');
    const currentSessionId = activeSessionId || `sess-${Date.now()}`;
    const existingSession = chatSessions.find((s) => s.sessionId === currentSessionId);
    const sessionTitle =
      existingSession?.title ||
      (messages.find((m) => m.role === 'user')?.content || q).slice(0, 64);
    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: 'user',
      content: q,
    };
    setMessages((prev) => [...prev, userMsg]);
    setLiveSteps([]);
    setThinking(true);
    try {
      const reply = await api.askRepository(
        q,
        activeRepo?.id,
        (step) => {
          setLiveSteps((prev) => [...prev, step]);
        },
        user.id,
        currentSessionId,
        sessionTitle
      );
      setMessages((prev) => [...prev, reply]);
      setExpandedSteps((prev) => ({ ...prev, [reply.id]: true }));
      if (activeRepo?.id) {
        api
          .listChatSessions(activeRepo.id)
          .then((sessList) => setChatSessions(sessList))
          .catch(() => {});
      }
      if (reply.linkedReviewId) {
        setSelectedReviewId(reply.linkedReviewId);
        await refreshHitlData();
      }
    } catch (err) {
      const errMsg: ChatMessage = {
        id: `err-${Date.now()}`,
        role: 'assistant',
        content: err instanceof Error ? err.message : 'Investigation failed.',
      };
      setMessages((prev) => [...prev, errMsg]);
    } finally {
      setLiveSteps([]);
      setThinking(false);
    }
  }

  async function handleApproveLevel2(threadId: string) {
    if (reviewBusy) return;
    setReviewBusy(true);
    try {
      await api.approveLevel2(threadId, user.id, user.name);
      await refreshHitlData();
      onNotify('Level 2 diff committed to isolated local branch. Level 3 PR gate unlocked.');
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Level 2 approval failed');
    } finally {
      setReviewBusy(false);
    }
  }

  async function handleRequestRevisions(threadId: string, feedback: string) {
    if (reviewBusy) return;
    setReviewBusy(true);
    try {
      await api.requestRevisions(threadId, feedback, user.id, user.name);
      await refreshHitlData();
      onNotify('Revision feedback applied in sandbox worktree — updated diff ready for review.');
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Revision generation failed');
    } finally {
      setReviewBusy(false);
    }
  }

  async function handleReject(threadId: string) {
    if (reviewBusy) return;
    setReviewBusy(true);
    try {
      await api.rejectReview(threadId, user.id, user.name);
      await refreshHitlData();
      onNotify('Proposed changes rejected and temporary git worktree discarded.');
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Reject failed');
    } finally {
      setReviewBusy(false);
    }
  }

  async function handleAuthorizeLevel3PR(threadId: string) {
    if (reviewBusy) return;
    setReviewBusy(true);
    try {
      const res = await api.authorizeLevel3PR(threadId, user.id, user.name);
      await refreshHitlData();
      onNotify(
        res.prResult?.detail || 'Level 3 Git Push & Pull Request authorized and logged in Audit Trail.'
      );
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Level 3 authorization failed');
    } finally {
      setReviewBusy(false);
    }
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
      <div className="flex flex-1 min-h-0 overflow-hidden">
        <aside className="ws-glass w-16 shrink-0 border-r border-cyan-500/15 p-2.5 md:w-56 overflow-y-auto">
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

        <main className="flex-1 min-h-0 overflow-y-auto bg-transparent">
          {activeTab === 'chat' && (
            <div className="relative flex h-full min-h-0 overflow-hidden">
              {/* Subtle Low-Opacity Particles Backdrop (GPU-free static atmospheric image) */}
              <div
                className={`pointer-events-none absolute inset-0 transition-opacity duration-500 ${
                  thinking ? 'opacity-25' : 'opacity-[0.14]'
                }`}
              >
                <img
                  src="img/particles.webp"
                  alt=""
                  aria-hidden="true"
                  className="h-full w-full object-cover"
                />
              </div>

              {/* Saved Conversations History Sidebar (Persisted in Supabase PostgreSQL) */}
              <aside className="relative z-10 hidden w-60 shrink-0 min-h-0 flex-col border-r border-cyan-500/15 bg-[#040710]/85 p-3 lg:flex">
                <div className="mb-2.5 flex items-center justify-between gap-2">
                  <span className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.16em] text-slate-400">
                    <History className="h-3.5 w-3.5 text-cyan-400" />
                    Conversations
                  </span>
                  <button
                    type="button"
                    onClick={handleNewChat}
                    disabled={thinking}
                    className="inline-flex items-center gap-1 rounded-lg border border-cyan-400/35 bg-cyan-500/10 px-2 py-1 font-mono text-[10px] font-medium text-cyan-200 transition hover:bg-cyan-500/20 disabled:opacity-50"
                  >
                    <Plus className="h-3 w-3" />
                    New
                  </button>
                </div>

                <div className="flex-1 min-h-0 space-y-1 overflow-y-auto pr-1">
                  {chatSessions.length === 0 ? (
                    <p className="rounded-lg border border-white/5 bg-[#030508]/60 p-2.5 text-[11px] text-slate-500">
                      Conversations on {activeRepo?.name || 'this repo'} save automatically across server restarts.
                    </p>
                  ) : (
                    chatSessions.map((sess) => {
                      const isActive = sess.sessionId === activeSessionId;
                      return (
                        <button
                          key={sess.sessionId}
                          type="button"
                          onClick={() => handleSelectSession(sess)}
                          className={`flex w-full items-center justify-between gap-2 rounded-lg border px-2.5 py-2 text-left text-xs transition ${
                            isActive
                              ? 'border-cyan-400/45 bg-cyan-500/15 text-white'
                              : 'border-transparent text-slate-400 hover:border-white/10 hover:bg-white/[0.04] hover:text-slate-200'
                          }`}
                        >
                          <span className="truncate font-medium">{sess.title}</span>
                          <span className="shrink-0 font-mono text-[10px] text-slate-500">
                            {sess.relativeTime}
                          </span>
                        </button>
                      );
                    })
                  )}
                </div>
              </aside>

              <div className="relative z-10 mx-auto flex flex-1 min-h-0 max-w-5xl flex-col p-4 md:p-5">
                {/* Mobile / Compact Session Switcher */}
                <div className="mb-3 flex items-center justify-between gap-2 lg:hidden">
                  <select
                    value={chatSessions.some((s) => s.sessionId === activeSessionId) ? activeSessionId : ''}
                    onChange={(e) => {
                      const found = chatSessions.find((s) => s.sessionId === e.target.value);
                      if (found) handleSelectSession(found);
                    }}
                    className="flex-1 truncate rounded-lg border border-cyan-500/20 bg-[#050811] px-2.5 py-1.5 text-xs text-slate-200 focus:border-cyan-400 focus:outline-none"
                  >
                    <option value="">Current / New Conversation</option>
                    {chatSessions.map((s) => (
                      <option key={s.sessionId} value={s.sessionId}>
                        {s.title} ({s.relativeTime})
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    onClick={handleNewChat}
                    disabled={thinking}
                    className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-cyan-400/35 bg-cyan-500/10 px-2.5 py-1.5 text-xs text-cyan-200"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    New Chat
                  </button>
                </div>

                {/* Subtle 3D Investigator Core Header Card */}
                <div className="ws-card mb-3 flex flex-wrap items-center justify-between gap-4 rounded-2xl px-4 py-3">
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
                      className="rounded-full border border-cyan-500/20 bg-[#080d18]/92 px-3 py-1.5 text-[11px] text-slate-300 transition hover:border-cyan-400/60 hover:text-cyan-100 hover:shadow-[0_0_16px_rgba(34,211,238,0.12)]"
                    >
                      {qp}
                    </button>
                  ))}
                </div>

                {/* Conversation Thread */}
                <div className="flex-1 min-h-0 space-y-4 overflow-y-auto pr-1">
                  {messages.map((msg) => (
                    <ChatMessageCard
                      key={msg.id}
                      msg={msg}
                      userName={user.name}
                      expanded={Boolean(expandedSteps[msg.id])}
                      onToggleExpand={toggleMessageSteps}
                      onInspectCitation={setActiveCitation}
                      onOpenReviews={openReviewsTab}
                    />
                  ))}

                {thinking && (
                  <div className="ws-card rounded-2xl border border-cyan-400/35 p-4 font-mono text-xs text-cyan-300 space-y-2">
                    <div className="animate-pulse">
                      LangGraph Investigator (Groq) executing hybrid RAG &amp; NetworkX tools...
                    </div>
                    {liveSteps.length > 0 && (
                      <div className="space-y-1 border-t border-cyan-500/15 pt-2 text-[11px] text-slate-300">
                        {liveSteps.map((st, idx) => (
                          <div key={st.id}>
                            <span className="text-cyan-300">{idx + 1}. {st.tool}</span>{' '}
                            <span className="text-slate-500">({st.input})</span> — {st.summary}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}
                  <div ref={chatBottomRef} />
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
              initialSelectedId={selectedReviewId}
              busy={reviewBusy}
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
        commitSha={activeRepo?.commitSha}
        onClose={() => setActiveCitation(null)}
      />
    </div>
  );
}
