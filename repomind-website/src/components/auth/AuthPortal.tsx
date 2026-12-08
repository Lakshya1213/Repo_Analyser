import { FormEvent, useMemo, useState } from 'react';
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Eye,
  EyeOff,
  GitBranch,
  Github,
  Layers,
  Lock,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { api } from '../../services/api';
import { AuthSession, UserRole } from '../../types/repomind';

interface AuthPortalProps {
  initialMode: 'signin' | 'signup';
  onAuthenticated: (session: AuthSession, message: string) => void;
  onBackToShowcase: () => void;
}

export default function AuthPortal({
  initialMode,
  onAuthenticated,
  onBackToShowcase,
}: AuthPortalProps) {
  const [mode, setMode] = useState<'signin' | 'signup'>(initialMode);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [githubHandle, setGithubHandle] = useState('');
  const [role, setRole] = useState<UserRole>('Tech Lead / Reviewer');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [acceptPolicy, setAcceptPolicy] = useState(true);
  const [rememberMe, setRememberMe] = useState(true);
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const passwordStrength = useMemo(() => {
    let score = 0;
    if (password.length >= 8) score++;
    if (/[A-Z]/.test(password) && /[a-z]/.test(password)) score++;
    if (/\d/.test(password)) score++;
    if (/[^A-Za-z0-9]/.test(password)) score++;
    return score; // 0..4
  }, [password]);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);

    if (!email.includes('@')) {
      setError('Please enter a valid work email address.');
      return;
    }

    if (mode === 'signup') {
      if (name.trim().length < 2) {
        setError('Please enter your full name.');
        return;
      }
      if (password.length < 8) {
        setError('Password must be at least 8 characters.');
        return;
      }
      if (password !== confirmPassword) {
        setError('Passwords do not match.');
        return;
      }
      if (!acceptPolicy) {
        setError('Please acknowledge the read-only & HITL approval policy.');
        return;
      }
    }

    setLoading(true);
    try {
      if (mode === 'signin') {
        const session = await api.login(email, password);
        onAuthenticated(session, `Welcome back, ${session.user.name}`);
      } else {
        const session = await api.register({
          name,
          email,
          password,
          role,
          githubHandle,
        });
        onAuthenticated(session, `Account created — welcome to RepoMind, ${session.user.name}`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed');
    } finally {
      setLoading(false);
    }
  }

  async function handleDemoLogin() {
    setError(null);
    setLoading(true);
    try {
      const session = await api.login('alex@repomind.dev', 'Password123!');
      onAuthenticated(session, `Signed in as demo reviewer (${session.user.name})`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Demo login failed');
    } finally {
      setLoading(false);
    }
  }

  async function handleGitHubOAuth() {
    setError(null);
    setLoading(true);
    try {
      const session = await api.loginWithGitHub();
      onAuthenticated(session, `GitHub OAuth connected (@${session.user.githubHandle})`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'GitHub sign-in failed');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen bg-[#06070a] text-slate-100 grid grid-cols-1 lg:grid-cols-12">
      {/* Left Architectural Panel with blended 3D Render */}
      <div className="relative hidden lg:flex lg:col-span-5 flex-col justify-between overflow-hidden border-r border-slate-800/80 bg-[#090c14] p-10">
        <img
          src="img/obsidian.webp"
          alt="RepoMind 3D Core"
          className="img-blend pointer-events-none absolute inset-0 h-full w-full object-cover opacity-35"
        />
        <div className="relative z-10 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-indigo-500/40 bg-indigo-600/20 text-indigo-400">
              <GitBranch className="h-4 w-4" />
            </div>
            <span className="font-display text-sm font-semibold uppercase tracking-[0.28em] text-indigo-200">
              RepoMind
            </span>
          </div>
          <button
            onClick={onBackToShowcase}
            className="inline-flex items-center gap-1.5 rounded-full border border-slate-700/80 bg-slate-900/70 px-3 py-1.5 text-xs text-slate-300 transition hover:border-indigo-400 hover:text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            3D Showcase
          </button>
        </div>

        <div className="relative z-10 space-y-6">
          <span className="inline-flex items-center gap-2 rounded-full border border-teal-500/30 bg-teal-500/10 px-3 py-1 font-mono text-[11px] uppercase tracking-[0.2em] text-teal-300">
            <ShieldCheck className="h-3.5 w-3.5" />
            Authenticated Engineering Workbench
          </span>
          <h1 className="font-display text-4xl font-semibold tracking-tight text-white leading-[1.08]">
            Codebase comprehension with deterministic guarantees.
          </h1>
          <div className="space-y-3.5 text-sm text-slate-300">
            <div className="flex items-start gap-3">
              <Layers className="mt-0.5 h-4 w-4 shrink-0 text-indigo-400" />
              <span>Tree-sitter Two-Pass AST + NetworkX dependency graphs across every commit SHA.</span>
            </div>
            <div className="flex items-start gap-3">
              <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-teal-400" />
              <span>Code-aware FAISS + BM25 hybrid retrieval with 100% verified line citations.</span>
            </div>
            <div className="flex items-start gap-3">
              <Lock className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
              <span>3-Tier Human-in-the-Loop gates wired to your verified identity &amp; audit trail.</span>
            </div>
          </div>
        </div>

        <div className="relative z-10 font-mono text-[11px] text-slate-500">
          RepoMind Blueprint v1.0 · PostgreSQL + LangGraph + React Flow
        </div>
      </div>

      {/* Right Interactive Sign In / Create Account Card */}
      <div className="lg:col-span-7 flex flex-col items-center justify-center px-6 py-10">
        <div className="mb-6 flex w-full max-w-md items-center justify-between lg:hidden">
          <div className="flex items-center gap-2">
            <GitBranch className="h-5 w-5 text-indigo-400" />
            <span className="font-display text-sm font-semibold uppercase tracking-[0.25em] text-indigo-200">
              RepoMind
            </span>
          </div>
          <button
            onClick={onBackToShowcase}
            className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            3D Showcase
          </button>
        </div>

        <div className="w-full max-w-md rounded-2xl border border-slate-800/90 bg-[#0d1017]/95 p-7 shadow-2xl shadow-black/60">
          {/* Mode Tabs */}
          <div className="mb-6 grid grid-cols-2 rounded-xl border border-slate-800 bg-[#06070a] p-1">
            <button
              type="button"
              onClick={() => {
                setMode('signin');
                setError(null);
              }}
              className={`rounded-lg py-2 text-xs font-semibold transition ${
                mode === 'signin'
                  ? 'bg-indigo-600 text-white shadow'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => {
                setMode('signup');
                setError(null);
              }}
              className={`rounded-lg py-2 text-xs font-semibold transition ${
                mode === 'signup'
                  ? 'bg-indigo-600 text-white shadow'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              Create Account
            </button>
          </div>

          <h2 className="font-display text-2xl font-semibold text-white">
            {mode === 'signin' ? 'Sign in to RepoMind' : 'Create your engineering account'}
          </h2>
          <p className="mt-1 text-xs text-slate-400">
            {mode === 'signin'
              ? 'Access connected repositories, dependency graphs, and pending HITL reviews.'
              : 'Your identity & role are logged in Level 2 & Level 3 HITL approval trails.'}
          </p>

          {/* OAuth & Quick Demo */}
          <div className="mt-5 grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            <button
              type="button"
              disabled={loading}
              onClick={handleGitHubOAuth}
              className="inline-flex items-center justify-center gap-2 rounded-xl border border-slate-700 bg-slate-900/90 px-3 py-2.5 text-xs font-medium text-slate-200 transition hover:border-slate-500 hover:bg-slate-800 disabled:opacity-50"
            >
              <Github className="h-4 w-4" />
              Continue with GitHub
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={handleDemoLogin}
              className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-indigo-500/40 bg-indigo-500/10 px-3 py-2.5 text-xs font-medium text-indigo-300 transition hover:bg-indigo-500/20 disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5" />
              Demo Reviewer Login
            </button>
          </div>

          <div className="my-5 flex items-center gap-3">
            <div className="h-px flex-1 bg-slate-800" />
            <span className="font-mono text-[10px] uppercase tracking-[0.2em] text-slate-500">
              or with email
            </span>
            <div className="h-px flex-1 bg-slate-800" />
          </div>

          {error && (
            <div className="mb-4 flex items-start gap-2 rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-300">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-3.5">
            {mode === 'signup' && (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-slate-300">
                    Full Name
                  </label>
                  <input
                    type="text"
                    required
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="Priya Sharma"
                    className="w-full rounded-xl border border-slate-800 bg-[#06070a] px-3 py-2 text-xs text-slate-100 placeholder-slate-600 focus:border-indigo-500 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-slate-300">
                    GitHub Handle (Optional)
                  </label>
                  <input
                    type="text"
                    value={githubHandle}
                    onChange={(e) => setGithubHandle(e.target.value)}
                    placeholder="priya-dev"
                    className="w-full rounded-xl border border-slate-800 bg-[#06070a] px-3 py-2 font-mono text-xs text-slate-100 placeholder-slate-600 focus:border-indigo-500 focus:outline-none"
                  />
                </div>
              </div>
            )}

            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-300">
                Work Email
              </label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="alex@repomind.dev"
                className="w-full rounded-xl border border-slate-800 bg-[#06070a] px-3 py-2 text-xs text-slate-100 placeholder-slate-600 focus:border-indigo-500 focus:outline-none"
              />
            </div>

            {mode === 'signup' && (
              <div>
                <label className="mb-1 block text-[11px] font-medium text-slate-300">
                  Workspace Role (HITL Permissions)
                </label>
                <select
                  value={role}
                  onChange={(e) => setRole(e.target.value as UserRole)}
                  className="w-full rounded-xl border border-slate-800 bg-[#06070a] px-3 py-2 text-xs text-slate-100 focus:border-indigo-500 focus:outline-none"
                >
                  <option value="Developer">Developer (Level 1 Read + Propose Diffs)</option>
                  <option value="Tech Lead / Reviewer">
                    Tech Lead / Reviewer (Level 2 &amp; Level 3 Approval)
                  </option>
                  <option value="Admin">Admin (Full Policy &amp; Audit Control)</option>
                </select>
              </div>
            )}

            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-300">
                Password
              </label>
              <div className="relative">
                <input
                  type={showPassword ? 'text' : 'password'}
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full rounded-xl border border-slate-800 bg-[#06070a] px-3 py-2 pr-9 text-xs text-slate-100 placeholder-slate-600 focus:border-indigo-500 focus:outline-none"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((s) => !s)}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-300"
                >
                  {showPassword ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                </button>
              </div>

              {mode === 'signup' && password.length > 0 && (
                <div className="mt-2 flex items-center gap-1.5">
                  {[1, 2, 3, 4].map((bar) => (
                    <div
                      key={bar}
                      className={`h-1 flex-1 rounded-full transition ${
                        passwordStrength >= bar
                          ? passwordStrength >= 3
                            ? 'bg-teal-400'
                            : 'bg-amber-400'
                          : 'bg-slate-800'
                      }`}
                    />
                  ))}
                  <span className="ml-1 font-mono text-[10px] text-slate-400">
                    {passwordStrength >= 3 ? 'Strong' : 'Fair'}
                  </span>
                </div>
              )}
            </div>

            {mode === 'signup' && (
              <div>
                <label className="mb-1 block text-[11px] font-medium text-slate-300">
                  Confirm Password
                </label>
                <input
                  type={showPassword ? 'text' : 'password'}
                  required
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full rounded-xl border border-slate-800 bg-[#06070a] px-3 py-2 text-xs text-slate-100 placeholder-slate-600 focus:border-indigo-500 focus:outline-none"
                />
              </div>
            )}

            {mode === 'signin' ? (
              <div className="flex items-center justify-between pt-1 text-[11px]">
                <label className="flex items-center gap-2 text-slate-400">
                  <input
                    type="checkbox"
                    checked={rememberMe}
                    onChange={(e) => setRememberMe(e.target.checked)}
                    className="rounded border-slate-700 bg-slate-900 text-indigo-600 focus:ring-0"
                  />
                  Keep session active
                </label>
                <span className="font-mono text-[10px] text-slate-500">
                  Demo: alex@repomind.dev / Password123!
                </span>
              </div>
            ) : (
              <label className="flex items-start gap-2 pt-1 text-[11px] text-slate-400">
                <input
                  type="checkbox"
                  checked={acceptPolicy}
                  onChange={(e) => setAcceptPolicy(e.target.checked)}
                  className="mt-0.5 rounded border-slate-700 bg-slate-900 text-indigo-600 focus:ring-0"
                />
                <span>
                  I acknowledge RepoMind starts with read-only repository indexing and enforces explicit
                  Level 2 &amp; Level 3 HITL approvals before code mutations or PR creation.
                </span>
              </label>
            )}

            <button
              type="submit"
              disabled={loading}
              className="mt-2 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-xs font-semibold text-white shadow-lg shadow-indigo-600/25 transition hover:bg-indigo-500 disabled:opacity-60"
            >
              {loading
                ? 'Authenticating...'
                : mode === 'signin'
                  ? 'Sign In & Enter Workbench'
                  : 'Create Account & Enter Workbench'}
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </form>

          <div className="mt-5 flex items-center gap-2 rounded-xl border border-slate-800/80 bg-[#06070a]/70 px-3 py-2 text-[11px] text-slate-500">
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-teal-400" />
            <span>Mock auth persists locally in browser storage; swap USE_MOCK_API=false for FastAPI JWT.</span>
          </div>
        </div>
      </div>
    </div>
  );
}
