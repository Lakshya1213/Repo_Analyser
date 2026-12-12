import { useEffect, useState } from 'react';
import {
  AlertOctagon,
  CheckCircle2,
  GitBranch,
  GitPullRequest,
  Lock,
  MessageSquare,
  ShieldAlert,
  Terminal,
  XCircle,
} from 'lucide-react';
import Ambient3DCanvas from '../Ambient3DCanvas';
import { ReviewRequest } from '../../types/repomind';

interface ReviewCenterViewProps {
  reviews: ReviewRequest[];
  initialSelectedId?: string;
  busy?: boolean;
  onApproveLevel2: (threadId: string) => void | Promise<void>;
  onRequestRevisions: (threadId: string, feedback: string) => void | Promise<void>;
  onReject: (threadId: string) => void | Promise<void>;
  onAuthorizeLevel3PR: (threadId: string) => void | Promise<void>;
}

export default function ReviewCenterView({
  reviews,
  initialSelectedId,
  busy = false,
  onApproveLevel2,
  onRequestRevisions,
  onReject,
  onAuthorizeLevel3PR,
}: ReviewCenterViewProps) {
  const [selectedId, setSelectedId] = useState(initialSelectedId || reviews[0]?.threadId || '');
  const [activeFileIdx, setActiveFileIdx] = useState(0);
  const [diffMode, setDiffMode] = useState<'unified' | 'split'>('unified');
  const [showFeedbackBox, setShowFeedbackBox] = useState(false);
  const [feedbackText, setFeedbackText] = useState('');
  const [showLogs, setShowLogs] = useState(false);

  useEffect(() => {
    if (initialSelectedId && reviews.some((r) => r.threadId === initialSelectedId)) {
      setSelectedId(initialSelectedId);
      setActiveFileIdx(0);
    }
  }, [initialSelectedId, reviews]);

  const selected = reviews.find((r) => r.threadId === selectedId) || reviews[0];
  if (!selected) {
    return (
      <div className="p-8 text-center text-sm text-slate-400">
        No active Human-in-the-Loop review requests.
      </div>
    );
  }

  const currentFile = selected.diffs[activeFileIdx] || selected.diffs[0];

  return (
    <div className="grid h-full min-h-0 grid-cols-1 gap-4 p-5 lg:grid-cols-12">
      {/* Left Queue */}
      <div className="ws-card lg:col-span-4 flex min-h-0 flex-col gap-3 overflow-y-auto rounded-xl p-4">
        <div className="flex items-center justify-between border-b border-white/10 pb-3">
          <div>
            <h2 className="font-display text-sm font-semibold text-white">
              Human Review Queue
            </h2>
            <p className="text-[11px] text-slate-400">
              LangGraph PostgresSaver interrupt() checkpoints
            </p>
          </div>
          <span className="rounded-full bg-amber-500/15 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-amber-300">
            {reviews.filter((r) => r.status === 'awaiting_level2' || r.status === 'awaiting_level3').length} pending
          </span>
        </div>

        <div className="space-y-2.5">
          {reviews.map((rev) => {
            const isActive = rev.threadId === selected.threadId;
            return (
              <button
                key={rev.threadId}
                onClick={() => {
                  setSelectedId(rev.threadId);
                  setActiveFileIdx(0);
                  setShowFeedbackBox(false);
                }}
                className={`w-full rounded-xl border p-3 text-left transition ${
                  isActive
                    ? 'border-cyan-400/55 bg-gradient-to-r from-cyan-500/15 to-transparent shadow-[0_0_20px_rgba(34,211,238,0.12)]'
                    : 'border-white/10 bg-[#030508]/80 hover:border-cyan-500/30'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span
                    className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold ${
                      rev.status === 'awaiting_level2'
                        ? 'bg-amber-500/15 text-amber-300'
                        : rev.status === 'awaiting_level3'
                          ? 'bg-cyan-500/20 text-cyan-300'
                          : rev.status === 'completed_pr'
                            ? 'bg-emerald-500/15 text-emerald-300'
                            : 'bg-rose-500/15 text-rose-300'
                    }`}
                  >
                    {rev.status === 'awaiting_level2'
                      ? 'Level 2: Code Review'
                      : rev.status === 'awaiting_level3'
                        ? 'Level 3: PR Gate'
                        : rev.status === 'completed_pr'
                          ? 'PR Authorized'
                          : 'Rejected'}
                  </span>
                  <span className="font-mono text-[10px] text-slate-500">
                    v{rev.revisionNumber} · {rev.createdAt}
                  </span>
                </div>
                <p className="mt-2 text-xs font-semibold text-slate-100">{rev.title}</p>
                <p className="mt-1 font-mono text-[10px] text-slate-500">
                  thread: {rev.threadId} · {rev.affectedFiles.length} files
                </p>
              </button>
            );
          })}
        </div>

        {/* 3D HITL Checkpoint State Visualizer */}
        <div className="mt-auto overflow-hidden rounded-xl border border-slate-800 bg-[#06070a]">
          <Ambient3DCanvas
            key={selected.status}
            sequence={selected.status === 'completed_pr' ? 'core' : 'rings'}
            speedMs={11000}
            className="h-36 w-full"
            label={
              selected.status === 'completed_pr'
                ? 'Level 3 PR Core · Unlocked'
                : selected.status === 'awaiting_level3'
                  ? 'Level 3 Authorization Ring · Armed'
                  : 'Level 2 Checkpoint Ring · Paused'
            }
          />
          <div className="border-t border-white/10 px-3 py-2 font-mono text-[10px] text-slate-400">
            LangGraph Thread: <span className="text-cyan-300">{selected.threadId}</span>
          </div>
        </div>
      </div>

      {/* Right Workbench */}
      <div className="ws-card lg:col-span-8 flex min-h-0 flex-col gap-4 overflow-y-auto rounded-xl p-5">
        {/* Header & Rationale */}
        <div className="border-b border-slate-800 pb-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-display text-lg font-semibold text-white">
              {selected.title}
            </h3>
            <span className="rounded-lg border border-slate-700 bg-[#06070a] px-2.5 py-1 font-mono text-[11px] text-slate-300">
              Revision #{selected.revisionNumber}
            </span>
          </div>
          <p className="mt-2 text-xs leading-relaxed text-slate-300">{selected.rationale}</p>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {selected.affectedFiles.map((f) => (
              <span
                key={f}
                className="rounded-md border border-cyan-500/20 bg-[#030508] px-2 py-0.5 font-mono text-[10px] text-cyan-300"
              >
                {f}
              </span>
            ))}
          </div>
        </div>

        {/* Sandbox Verification Panel */}
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-950/15 p-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-emerald-300">
              <CheckCircle2 className="h-4 w-4" />
              Isolated Git Worktree Verification Passed ({selected.sandboxTests.worktreeBranch})
            </div>
            <div className="flex items-center gap-3 font-mono text-[11px]">
              <span className="text-emerald-300">
                pytest: {selected.sandboxTests.pytestPassed} passed, {selected.sandboxTests.pytestFailed} failed
              </span>
              <span className="text-teal-300">ruff: {selected.sandboxTests.ruffIssues} issues</span>
              <button
                onClick={() => setShowLogs((s) => !s)}
                className="inline-flex items-center gap-1 rounded border border-emerald-500/40 px-2 py-0.5 text-[10px] text-emerald-200 hover:bg-emerald-500/15"
              >
                <Terminal className="h-3 w-3" />
                {showLogs ? 'Hide Logs' : 'View Logs'}
              </button>
            </div>
          </div>
          {showLogs && (
            <pre className="mt-3 max-h-40 overflow-auto rounded-lg bg-[#06070a] p-3 font-mono text-[11px] leading-5 text-slate-300">
              {selected.sandboxTests.logs.join('\n')}
            </pre>
          )}
        </div>

        {/* Feedback history if revised */}
        {selected.feedbackHistory.length > 0 && (
          <div className="rounded-xl border border-indigo-500/30 bg-indigo-950/20 p-3">
            <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-indigo-300">
              Human Revision Feedback Applied
            </p>
            {selected.feedbackHistory.map((fb, idx) => (
              <p key={idx} className="mt-1 text-xs text-slate-200">
                <span className="font-semibold text-indigo-300">{fb.author}:</span> “{fb.text}”
              </p>
            ))}
          </div>
        )}

        {/* Code Diff Viewer */}
        <div className="overflow-hidden rounded-xl border border-slate-800 bg-[#06070a]">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 bg-[#0a0d14] px-3 py-2">
            <div className="flex flex-wrap gap-1">
              {selected.diffs.map((df, i) => (
                <button
                  key={df.filePath}
                  onClick={() => setActiveFileIdx(i)}
                  className={`rounded-md px-2.5 py-1 font-mono text-[11px] transition ${
                    i === activeFileIdx
                      ? 'bg-cyan-500/20 text-cyan-200 border border-cyan-400/40'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  {df.filePath}
                </button>
              ))}
            </div>
            <div className="flex rounded-md border border-slate-800 bg-[#06070a] p-0.5 text-[10px]">
              <button
                onClick={() => setDiffMode('unified')}
                className={`rounded px-2 py-0.5 ${
                  diffMode === 'unified' ? 'bg-slate-800 text-white' : 'text-slate-400'
                }`}
              >
                Unified
              </button>
              <button
                onClick={() => setDiffMode('split')}
                className={`rounded px-2 py-0.5 ${
                  diffMode === 'split' ? 'bg-slate-800 text-white' : 'text-slate-400'
                }`}
              >
                Side-by-Side
              </button>
            </div>
          </div>

          <div className="max-h-72 overflow-auto p-3 font-mono text-xs leading-6">
            {diffMode === 'unified' ? (
              currentFile?.hunks.map((hunk, hi) => (
                <div key={hi} className="space-y-0.5">
                  {hunk.lines.map((ln, li) => (
                    <div
                      key={li}
                      className={`flex rounded px-2 ${
                        ln.type === 'add'
                          ? 'bg-emerald-500/15 text-emerald-200'
                          : ln.type === 'remove'
                            ? 'bg-rose-500/15 text-rose-200'
                            : 'text-slate-400'
                      }`}
                    >
                      <span className="w-7 select-none text-right text-[10px] text-slate-600">
                        {ln.oldLine ?? ''}
                      </span>
                      <span className="mr-2 w-7 select-none text-right text-[10px] text-slate-600">
                        {ln.newLine ?? ''}
                      </span>
                      <span className="mr-2 w-3 select-none font-bold">
                        {ln.type === 'add' ? '+' : ln.type === 'remove' ? '-' : ' '}
                      </span>
                      <pre className="whitespace-pre-wrap break-all">{ln.text || ' '}</pre>
                    </div>
                  ))}
                </div>
              ))
            ) : (
              currentFile?.hunks.map((hunk, hi) => (
                <div key={hi} className="grid grid-cols-2 gap-2 border-b border-slate-800/60 pb-2 mb-2">
                  <div className="space-y-0.5">
                    {hunk.lines
                      .filter((ln) => ln.type !== 'add')
                      .map((ln, li) => (
                        <div
                          key={li}
                          className={`flex rounded px-2 ${
                            ln.type === 'remove' ? 'bg-rose-500/15 text-rose-200' : 'text-slate-400'
                          }`}
                        >
                          <span className="mr-2 w-7 select-none text-right text-[10px] text-slate-600">
                            {ln.oldLine ?? ''}
                          </span>
                          <pre className="whitespace-pre-wrap break-all">{ln.text || ' '}</pre>
                        </div>
                      ))}
                  </div>
                  <div className="space-y-0.5">
                    {hunk.lines
                      .filter((ln) => ln.type !== 'remove')
                      .map((ln, li) => (
                        <div
                          key={li}
                          className={`flex rounded px-2 ${
                            ln.type === 'add' ? 'bg-emerald-500/15 text-emerald-200' : 'text-slate-400'
                          }`}
                        >
                          <span className="mr-2 w-7 select-none text-right text-[10px] text-slate-600">
                            {ln.newLine ?? ''}
                          </span>
                          <pre className="whitespace-pre-wrap break-all">{ln.text || ' '}</pre>
                        </div>
                      ))}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Level 2 Gate Controls */}
        {selected.status === 'awaiting_level2' && (
          <div className="relative space-y-3 overflow-hidden rounded-xl border border-amber-500/35 bg-amber-950/15 p-4">
            <img
              src="img/rings.webp"
              alt="Level 2 Gate Rings"
              className="img-blend pointer-events-none absolute -right-8 -bottom-6 h-36 w-52 object-cover opacity-20"
            />
            <div className="relative z-10 space-y-3">
            <div className="flex items-center gap-2 text-xs font-semibold text-amber-300">
              <ShieldAlert className="h-4 w-4" />
              Level 2 Gate — Human Code Modification Approval Required
            </div>
            <p className="text-[11px] text-slate-300">
              Approving commits these verified changes to an isolated local feature branch only. Pushing to GitHub
              and opening a Pull Request remain locked behind a separate Level 3 gate.
            </p>

            {showFeedbackBox && (
              <div className="space-y-2 pt-1">
                <textarea
                  rows={2}
                  value={feedbackText}
                  onChange={(e) => setFeedbackText(e.target.value)}
                  placeholder="Describe requested changes (e.g., 'Validate expires_in > 0 and rename constant to DEFAULT_EXPIRE_SECONDS')..."
                  className="w-full rounded-lg border border-slate-700 bg-[#06070a] p-2.5 text-xs text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                />
                <div className="flex justify-end gap-2">
                  <button
                    onClick={() => setShowFeedbackBox(false)}
                    className="rounded-lg px-3 py-1.5 text-xs text-slate-400 hover:text-white"
                  >
                    Cancel
                  </button>
                  <button
                    disabled={busy}
                    onClick={() => {
                      if (!feedbackText.trim() || busy) return;
                      onRequestRevisions(selected.threadId, feedbackText.trim());
                      setFeedbackText('');
                      setShowFeedbackBox(false);
                    }}
                    className="rounded-lg bg-gradient-to-r from-cyan-500 to-teal-400 px-3.5 py-1.5 text-xs font-semibold text-slate-950 hover:from-cyan-400 hover:to-teal-300 disabled:opacity-50"
                  >
                    {busy ? 'Regenerating Diff...' : 'Send Feedback & Regenerate Diff'}
                  </button>
                </div>
              </div>
            )}

            <div className="flex flex-wrap gap-2.5 pt-1">
              <button
                disabled={busy}
                onClick={() => onApproveLevel2(selected.threadId)}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                {busy ? 'Committing Branch...' : 'Approve & Apply to Local Branch'}
              </button>
              <button
                disabled={busy}
                onClick={() => setShowFeedbackBox((s) => !s)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-400/45 bg-cyan-500/10 px-4 py-2 text-xs font-semibold text-cyan-200 transition hover:bg-cyan-500/20 disabled:opacity-50"
              >
                <MessageSquare className="h-3.5 w-3.5" />
                Request Revisions
              </button>
              <button
                disabled={busy}
                onClick={() => onReject(selected.threadId)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-xs font-semibold text-rose-300 transition hover:bg-rose-500/20 disabled:opacity-50"
              >
                <XCircle className="h-3.5 w-3.5" />
                Reject Changes
              </button>
            </div>
            </div>
          </div>
        )}

        {/* Separate Level 3 Strict Authorization Gate */}
        {selected.status === 'awaiting_level3' && (
          <div className="relative space-y-3 overflow-hidden rounded-xl border border-rose-500/45 bg-rose-950/20 p-4">
            <img
              src="img/obsidian.webp"
              alt="Level 3 Authorization Portal"
              className="img-blend pointer-events-none absolute -right-8 -bottom-6 h-36 w-52 object-cover opacity-20"
            />
            <div className="relative z-10 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs font-semibold text-rose-300">
                <AlertOctagon className="h-4 w-4" />
                Level 3 Gate — Strict Explicit Git Push &amp; Pull Request Authorization
              </div>
              <span className="inline-flex items-center gap-1 rounded bg-rose-500/20 px-2 py-0.5 font-mono text-[10px] text-rose-200">
                <Lock className="h-3 w-3" />
                Separate Gate
              </span>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#06070a] p-3 text-xs space-y-1.5">
              <div className="flex items-center gap-2 font-mono text-[11px] text-indigo-300">
                <GitBranch className="h-3.5 w-3.5" />
                {selected.prPreview.headBranch} → {selected.prPreview.baseBranch}
              </div>
              <p className="font-semibold text-white">{selected.prPreview.title}</p>
              <pre className="whitespace-pre-wrap font-sans text-[11px] text-slate-400">
                {selected.prPreview.body}
              </pre>
            </div>
            <button
              disabled={busy}
              onClick={() => onAuthorizeLevel3PR(selected.threadId)}
              className="inline-flex items-center gap-2 rounded-lg bg-rose-600 px-4 py-2 text-xs font-semibold text-white shadow-lg shadow-rose-600/25 transition hover:bg-rose-500 disabled:opacity-50"
            >
              <GitPullRequest className="h-3.5 w-3.5" />
              {busy ? 'Authorizing PR...' : 'Authorize Git Push & Open Pull Request'}
            </button>
            </div>
          </div>
        )}

        {selected.status === 'completed_pr' && (
          <div className="flex items-center gap-2 rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-3.5 text-xs text-emerald-200">
            <GitPullRequest className="h-4 w-4 text-emerald-400" />
            Level 3 PR Authorized and pushed to <span className="font-mono">{selected.prPreview.headBranch}</span>. Recorded in Audit Log.
          </div>
        )}

        {selected.status === 'rejected' && (
          <div className="flex items-center gap-2 rounded-xl border border-rose-500/40 bg-rose-500/10 p-3.5 text-xs text-rose-200">
            <XCircle className="h-4 w-4 text-rose-400" />
            Changes rejected. Temporary git worktree discarded cleanly.
          </div>
        )}
      </div>
    </div>
  );
}
