import {
  MOCK_AUDIT_LOGS,
  MOCK_GRAPH_EDGES,
  MOCK_GRAPH_NODES,
  MOCK_IMPACT_REPORT,
  MOCK_REPOSITORIES,
  MOCK_REVIEWS,
  MOCK_SOURCE_FILES,
  MOCK_SYMBOLS,
} from '../mocks/mockData';
import {
  AuditLogEntry,
  AuthSession,
  ChatMessage,
  ChatSession,
  CodeSymbol,
  GraphEdgeData,
  GraphNodeData,
  ImpactReport,
  IndexingStage,
  Repository,
  ReviewRequest,
  SourceFile,
  User,
  UserRole,
} from '../types/repomind';

// Live FastAPI backend active for Auth + Phase 1 Repo Ingestion & Files.
// Phases 2-5 endpoints (AST symbols, RAG chat, Graph, HITL) remain previewed until built.
export const USE_MOCK_API = false;
const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').trim().replace(/\/+$/, '');
const apiUrl = (path: string) => `${API_BASE_URL}${path}`;
const SESSION_KEY = 'repomind_auth_session_v1';
const USERS_KEY = 'repomind_mock_users_v1';

interface JobStreamPayload {
  stage: IndexingStage;
  progressPct?: number;
  errorMessage?: string | null;
  repository?: Repository | null;
}

/**
 * Subscribe to live job SSE updates and transparently fall back to HTTP polling
 * if the reverse proxy closes an idle SSE stream.
 */
async function waitForIndexingJob(
  jobId: string,
  fallbackRepo: Repository | null,
  failureMessage: string,
  onStage?: (stage: IndexingStage, progressPct: number) => void,
): Promise<Repository | null> {
  return new Promise<Repository | null>((resolve, reject) => {
    let settled = false;
    let pollingStarted = false;
    const jobStreamUrl = apiUrl(`/api/jobs/${encodeURIComponent(jobId)}/stream`);
    const jobStatusUrl = apiUrl(`/api/jobs/${encodeURIComponent(jobId)}`);
    const es = new EventSource(jobStreamUrl);

    const finishResolve = (repo: Repository | null) => {
      if (settled) return;
      settled = true;
      es.close();
      resolve(repo);
    };

    const finishReject = (err: unknown) => {
      if (settled) return;
      settled = true;
      es.close();
      reject(err instanceof Error ? err : new Error(String(err)));
    };

    const handlePayload = (data: JobStreamPayload): boolean => {
      if (onStage && typeof data.progressPct === 'number') {
        onStage(data.stage, data.progressPct);
      }
      if (data.stage === 'ready') {
        finishResolve(data.repository || fallbackRepo);
        return true;
      }
      if (data.stage === 'failed') {
        finishReject(new Error(data.errorMessage || failureMessage));
        return true;
      }
      return false;
    };

    const pollUntilDone = async () => {
      if (pollingStarted || settled) return;
      pollingStarted = true;
      let consecutiveErrors = 0;
      const deadline = Date.now() + 10 * 60 * 1000;

      while (!settled && Date.now() < deadline) {
        await delay(2000);
        if (settled) return;
        try {
          const pollRes = await fetch(jobStatusUrl);
          if (!pollRes.ok) {
            consecutiveErrors += 1;
          } else {
            consecutiveErrors = 0;
            const data = (await pollRes.json()) as JobStreamPayload;
            if (handlePayload(data)) return;
          }
        } catch {
          consecutiveErrors += 1;
        }
        if (consecutiveErrors >= 15) {
          finishReject(new Error('Lost connection while indexing repository'));
          return;
        }
      }
      if (!settled) {
        finishReject(new Error('Timed out waiting for repository indexing to finish'));
      }
    };

    es.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data) as JobStreamPayload;
        handlePayload(data);
      } catch (err) {
        finishReject(err);
      }
    };

    es.onerror = () => {
      es.close();
      void pollUntilDone();
    };
  });
}

interface StoredUser extends User {
  password: string;
}

function getStoredUsers(): StoredUser[] {
  const raw = localStorage.getItem(USERS_KEY);
  if (raw) {
    try {
      return JSON.parse(raw) as StoredUser[];
    } catch {
      /* fallback */
    }
  }
  const seed: StoredUser[] = [
    {
      id: 'usr-demo',
      name: 'Alex Rivera',
      email: 'alex@repomind.dev',
      githubHandle: 'arivera-dev',
      role: 'Tech Lead / Reviewer',
      avatarInitials: 'AR',
      provider: 'email',
      password: 'Password123!',
    },
  ];
  localStorage.setItem(USERS_KEY, JSON.stringify(seed));
  return seed;
}

function initialsFrom(name: string): string {
  const parts = name.trim().split(/\s+/);
  return parts
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() || '')
    .join('') || 'RM';
}

const delay = (ms: number) => new Promise((res) => setTimeout(res, ms));

export const api = {
  // ── Auth API (/api/auth/*) ───────────────────────────────────────────
  getSavedSession(): AuthSession | null {
    const raw = localStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    try {
      return JSON.parse(raw) as AuthSession;
    } catch {
      return null;
    }
  },

  async login(email: string, password: string): Promise<AuthSession> {
    if (!USE_MOCK_API) {
      const res = await fetch(apiUrl('/api/auth/login'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'Invalid email or password');
      }
      const session = (await res.json()) as AuthSession;
      localStorage.setItem(SESSION_KEY, JSON.stringify(session));
      return session;
    }
    await delay(450);
    const users = getStoredUsers();
    const found = users.find((u) => u.email.toLowerCase() === email.trim().toLowerCase());
    if (!found || found.password !== password) {
      throw new Error('Invalid email or password. Try demo: alex@repomind.dev / Password123!');
    }
    const { password: _pw, ...user } = found;
    const session: AuthSession = { user, accessToken: `mock-jwt-${Date.now()}` };
    localStorage.setItem(SESSION_KEY, JSON.stringify(session));
    return session;
  },

  async register(payload: {
    name: string;
    email: string;
    password: string;
    role: UserRole;
    githubHandle?: string;
  }): Promise<AuthSession> {
    if (!USE_MOCK_API) {
      const res = await fetch(apiUrl('/api/auth/register'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'Could not register account');
      }
      const session = (await res.json()) as AuthSession;
      localStorage.setItem(SESSION_KEY, JSON.stringify(session));
      return session;
    }
    await delay(500);
    const users = getStoredUsers();
    if (users.some((u) => u.email.toLowerCase() === payload.email.trim().toLowerCase())) {
      throw new Error('An account with this email already exists.');
    }
    const newUser: StoredUser = {
      id: `usr-${Date.now()}`,
      name: payload.name.trim(),
      email: payload.email.trim(),
      githubHandle: payload.githubHandle?.trim() || undefined,
      role: payload.role,
      avatarInitials: initialsFrom(payload.name),
      provider: 'email',
      password: payload.password,
    };
    localStorage.setItem(USERS_KEY, JSON.stringify([...users, newUser]));
    const { password: _pw, ...user } = newUser;
    const session: AuthSession = { user, accessToken: `mock-jwt-${Date.now()}` };
    localStorage.setItem(SESSION_KEY, JSON.stringify(session));
    return session;
  },

  async loginWithGitHub(): Promise<AuthSession> {
    if (!USE_MOCK_API) {
      throw new Error(
        'GitHub OAuth requires Phase 6 client credentials. Use Email Sign In / Create Account or Demo Reviewer Login.'
      );
    }
    await delay(650);
    const user: User = {
      id: 'usr-gh-01',
      name: 'Jordan Chen',
      email: 'jordan@acme-commerce.dev',
      githubHandle: 'jchen-eng',
      role: 'Tech Lead / Reviewer',
      avatarInitials: 'JC',
      provider: 'github',
    };
    const session: AuthSession = { user, accessToken: `mock-gh-oauth-${Date.now()}` };
    localStorage.setItem(SESSION_KEY, JSON.stringify(session));
    return session;
  },

  logout(): void {
    localStorage.removeItem(SESSION_KEY);
  },

  // ── Repository & Ingestion API (/api/repos/*) ────────────────────────
  async listRepositories(): Promise<Repository[]> {
    if (!USE_MOCK_API) {
      const res = await fetch(apiUrl('/api/repos'));
      if (!res.ok) throw new Error('Failed to load repositories from backend');
      return res.json();
    }
    return [...MOCK_REPOSITORIES];
  },

  async listFiles(repoId?: string): Promise<SourceFile[]> {
    if (!USE_MOCK_API) {
      if (!repoId) return [];
      const res = await fetch(apiUrl(`/api/repos/${encodeURIComponent(repoId)}/files`));
      if (!res.ok) throw new Error('Failed to load indexed files');
      return res.json();
    }
    return [...MOCK_SOURCE_FILES];
  },

  async listSymbols(repoId?: string): Promise<CodeSymbol[]> {
    if (!USE_MOCK_API) {
      if (!repoId) return [];
      const res = await fetch(apiUrl(`/api/repos/${encodeURIComponent(repoId)}/symbols`));
      if (!res.ok) throw new Error('Failed to load AST symbols');
      return res.json();
    }
    return [...MOCK_SYMBOLS];
  },

  async connectRepository(
    githubUrl: string,
    branch: string,
    onStage: (stage: IndexingStage, pct: number) => void,
    githubToken?: string
  ): Promise<Repository> {
    if (!USE_MOCK_API) {
      const res = await fetch(apiUrl('/api/repos'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          githubUrl,
          branch: branch || undefined,
          githubToken: githubToken || undefined,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'Failed to connect repository');
      }
      const { jobId, repository } = (await res.json()) as {
        repoId: string;
        jobId: string;
        repository: Repository;
      };

      return (
        (await waitForIndexingJob(jobId, repository, 'Repository indexing failed', onStage)) ||
        repository
      );
    }
    const clean = githubUrl.replace(/\/+$/, '');
    const parts = clean.split('/');
    const name = parts[parts.length - 1] || 'custom-service';
    const owner = parts[parts.length - 2] || 'github-org';

    const stages: [IndexingStage, number][] = [
      ['pending', 8],
      ['cloning', 24],
      ['filtering', 42],
      ['parsing_ast', 64],
      ['building_graph', 82],
      ['embedding', 94],
      ['ready', 100],
    ];
    for (const [st, pct] of stages) {
      onStage(st, pct);
      await delay(360);
    }

    return {
      id: `repo-${Date.now()}`,
      name,
      owner,
      githubUrl: clean,
      branch: branch || 'main',
      commitSha: Math.random().toString(16).slice(2, 9),
      language: 'Python',
      filesCount: 84,
      symbolsCount: 31,
      status: 'ready',
      lastSyncedAt: 'Just now',
    };
  },

  async syncRepository(repoId: string): Promise<Repository | null> {
    if (USE_MOCK_API) return null;
    const res = await fetch(apiUrl(`/api/repos/${encodeURIComponent(repoId)}/sync`), {
      method: 'POST',
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || 'Sync failed');
    }
    const { jobId } = (await res.json()) as { jobId: string };
    return waitForIndexingJob(jobId, null, 'Sync failed');
  },

  // ── Investigation & Graph API ────────────────────────────────────────
  async askRepository(
    query: string,
    repoId?: string,
    onStep?: (step: import('../types/repomind').AgentToolStep) => void,
    userId?: string,
    sessionId?: string,
    sessionTitle?: string
  ): Promise<ChatMessage> {
    if (!USE_MOCK_API) {
      if (!repoId) {
        throw new Error('Connect and select a repository first before asking questions.');
      }
      const res = await fetch(apiUrl(`/api/repos/${encodeURIComponent(repoId)}/ask`), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          query,
          userId: userId || 'web-user',
          sessionId,
          sessionTitle,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'Failed to start investigation');
      }
      const { threadId } = (await res.json()) as { threadId: string };

      return new Promise<ChatMessage>((resolve, reject) => {
        const es = new EventSource(apiUrl(`/api/threads/${encodeURIComponent(threadId)}/stream`));
        es.onmessage = (event) => {
          try {
            const payload = JSON.parse(event.data) as {
              type: 'step' | 'done' | 'error';
              step?: import('../types/repomind').AgentToolStep;
              message?: ChatMessage;
              detail?: string;
            };
            if (payload.type === 'step' && payload.step) {
              onStep?.(payload.step);
            } else if (payload.type === 'done' && payload.message) {
              es.close();
              resolve(payload.message);
            } else if (payload.type === 'error') {
              es.close();
              reject(new Error(payload.detail || 'Investigation failed'));
            }
          } catch (err) {
            es.close();
            reject(err);
          }
        };
        es.onerror = () => {
          es.close();
          reject(new Error('Lost SSE connection during investigation'));
        };
      });
    }
    const q = query.toLowerCase();
    await delay(550);

    if (q.includes('refactor') || q.includes('expires_in') || q.includes('ttl') || q.includes('modify')) {
      return {
        id: `msg-${Date.now()}`,
        role: 'assistant',
        permissionLevel: 'Level 2 • HITL Review Triggered',
        content:
          'This request modifies repository source code, so the **Backend Policy Gate** routed it to a **Level 2 Human-in-the-Loop** workflow. I ran impact analysis, generated unified diffs for 3 files, validated syntax with Tree-sitter, and executed `pytest` + `ruff` in an isolated `git worktree`.',
        linkedReviewId: 'review-jwt-ttl',
        tokensUsed: 1420,
        latencyMs: 1840,
        steps: [
          {
            id: 's1',
            tool: 'lookup_symbol',
            input: 'symbol_name="generate_token"',
            summary: 'Located backend/auth/jwt.py:9-18 (4 incoming callers).',
            latencyMs: 38,
          },
          {
            id: 's2',
            tool: 'get_dependencies',
            input: 'target="generate_token", direction="upstream", depth=2',
            summary: 'Identified login_user(), register_user(), and test_generate_and_verify_token().',
            latencyMs: 54,
          },
          {
            id: 's3',
            tool: 'read_code_range',
            input: 'file_path="backend/auth/jwt.py", start=1, end=28',
            summary: 'Inspected hardcoded DEFAULT_EXPIRE_MINUTES=60 and payload assembly.',
            latencyMs: 22,
          },
        ],
        citations: [
          { filePath: 'backend/auth/jwt.py', startLine: 9, endLine: 18, symbol: 'generate_token' },
          { filePath: 'backend/auth/login.py', startLine: 18, endLine: 20, symbol: 'login_user' },
          { filePath: 'tests/test_auth.py', startLine: 5, endLine: 9, symbol: 'test_generate_and_verify_token' },
        ],
        structuredReport: {
          summary:
            'Proposed refactoring thread `review-jwt-ttl` is paused at `interrupt()` awaiting your Level 2 review in the Human Review Center.',
          flow: [
            {
              step: 'Patch Plan',
              detail: 'Add `expires_in: int = 3600` to `generate_token` and update caller & tests.',
              citation: { filePath: 'backend/auth/jwt.py', startLine: 9, endLine: 18 },
            },
            {
              step: 'Worktree Sandbox',
              detail: '14/14 pytest assertions passed; 0 ruff lint issues.',
            },
          ],
          riskNote: 'Level 2 approval commits locally only; Git push & PR require a separate Level 3 gate.',
        },
      };
    }

    if (q.includes('circular') || q.includes('cycle')) {
      return {
        id: `msg-${Date.now()}`,
        role: 'assistant',
        permissionLevel: 'Level 1 • Autonomous Read-Only',
        content:
          'Tarjan Strongly Connected Components (SCC) analysis on the NetworkX `IMPORTS` subgraph detected **1 circular dependency cycle** between `auth` and `users`.',
        tokensUsed: 760,
        latencyMs: 690,
        steps: [
          {
            id: 'c1',
            tool: 'detect_cycles',
            input: 'scope_path="backend/"',
            summary: 'Found 1 non-trivial cycle: auth/login.py <-> users/user_service.py.',
            latencyMs: 29,
          },
          {
            id: 'c2',
            tool: 'read_code_range',
            input: 'file_path="backend/users/user_service.py", start=1, end=27',
            summary: 'Confirmed user_service.py imports verify_token from backend.auth.jwt.',
            latencyMs: 19,
          },
        ],
        citations: [
          { filePath: 'backend/auth/login.py', startLine: 1, endLine: 4 },
          { filePath: 'backend/users/user_service.py', startLine: 1, endLine: 4 },
        ],
        structuredReport: {
          summary:
            '`backend/auth/login.py` imports `user_service`, while `backend/users/user_service.py` imports `verify_token` from `backend/auth/jwt.py`.',
          flow: [
            {
              step: 'Edge 1 (auth -> users)',
              detail: '`login.py` imports `get_user_by_email` and `verify_password_hash`.',
              citation: { filePath: 'backend/auth/login.py', startLine: 1, endLine: 4 },
            },
            {
              step: 'Edge 2 (users -> auth)',
              detail: '`user_service.py` imports `verify_token` for `resolve_current_user()`.',
              citation: { filePath: 'backend/users/user_service.py', startLine: 1, endLine: 4 },
            },
          ],
        },
      };
    }

    if (q.includes('affected') || q.includes('break') || q.includes('generate_token')) {
      return {
        id: `msg-${Date.now()}`,
        role: 'assistant',
        permissionLevel: 'Level 1 • Autonomous Read-Only',
        content:
          'Modifying `generate_token()` in `backend/auth/jwt.py` impacts **4 files** across 2 dependency hops in the NetworkX call graph.',
        tokensUsed: 940,
        latencyMs: 880,
        steps: [
          {
            id: 'i1',
            tool: 'lookup_symbol',
            input: 'symbol_name="generate_token"',
            summary: 'Resolved backend.auth.jwt.generate_token (lines 9-18).',
            latencyMs: 24,
          },
          {
            id: 'i2',
            tool: 'get_dependencies',
            input: 'target="generate_token", direction="upstream", depth=2',
            summary: 'Traversed reverse BFS: 3 direct callers, 1 indirect downstream consumer.',
            latencyMs: 36,
          },
          {
            id: 'i3',
            tool: 'citation_verifier',
            input: '4 cited ranges',
            summary: '100% of file paths and line ranges verified against commit a4f9c21.',
            latencyMs: 11,
          },
        ],
        citations: [
          { filePath: 'backend/auth/jwt.py', startLine: 9, endLine: 18, symbol: 'generate_token' },
          { filePath: 'backend/auth/login.py', startLine: 18, endLine: 23, symbol: 'login_user' },
          { filePath: 'backend/auth/register.py', startLine: 15, endLine: 18, symbol: 'register_user' },
          { filePath: 'tests/test_auth.py', startLine: 5, endLine: 9, symbol: 'test_generate_and_verify_token' },
        ],
        structuredReport: {
          summary: 'Direct blast radius includes login, registration, and authentication unit tests.',
          flow: [
            {
              step: 'Hop 1 — Login Endpoint',
              detail: 'Calls `generate_token(user_id=user.id, scopes=user.roles)`.',
              citation: { filePath: 'backend/auth/login.py', startLine: 18, endLine: 19 },
            },
            {
              step: 'Hop 1 — Registration Endpoint',
              detail: 'Issues initial customer token after account creation.',
              citation: { filePath: 'backend/auth/register.py', startLine: 16, endLine: 17 },
            },
            {
              step: 'Hop 1 — Test Suite',
              detail: 'Verifies token claims round-trip through `verify_token()`.',
              citation: { filePath: 'tests/test_auth.py', startLine: 5, endLine: 9 },
            },
          ],
        },
      };
    }

    // Default: Explain authentication architecture
    return {
      id: `msg-${Date.now()}`,
      role: 'assistant',
      permissionLevel: 'Level 1 • Autonomous Read-Only',
      content:
        'The application implements stateless **HS256 JWT authentication** orchestrated across `auth`, `users`, and `payments`.',
      tokensUsed: 1120,
      latencyMs: 1050,
      steps: [
        {
          id: 'a1',
          tool: 'search_code',
          input: 'query="JWT authentication login verify token"',
          summary: 'Hybrid FAISS+BM25 RRF returned 5 AST-aligned chunks (Recall top hit: jwt.py).',
          latencyMs: 64,
        },
        {
          id: 'a2',
          tool: 'find_call_path',
          input: 'source="login_user", target="generate_token"',
          summary: 'Verified direct call edge login.py:18 -> jwt.py:9.',
          latencyMs: 28,
        },
        {
          id: 'a3',
          tool: 'read_code_range',
          input: 'file_path="backend/auth/login.py", start=9, end=24',
          summary: 'Confirmed credential validation and bearer payload structure.',
          latencyMs: 18,
        },
        {
          id: 'a4',
          tool: 'citation_verifier',
          input: '4 cited ranges',
          summary: 'Verified 100% file paths & line boundaries against PostgreSQL.',
          latencyMs: 9,
        },
      ],
      citations: [
        { filePath: 'backend/auth/login.py', startLine: 9, endLine: 24, symbol: 'login_user' },
        { filePath: 'backend/auth/jwt.py', startLine: 9, endLine: 28, symbol: 'generate_token' },
        { filePath: 'backend/users/user_service.py', startLine: 24, endLine: 27, symbol: 'resolve_current_user' },
        { filePath: 'backend/payments/payment_service.py', startLine: 4, endLine: 14, symbol: 'create_checkout_intent' },
      ],
      structuredReport: {
        summary: 'Execution flows from FastAPI route validation to HS256 signing and downstream claim verification.',
        flow: [
          {
            step: '1. Credential Validation',
            detail: '`login_user()` fetches the user record and checks `verify_password_hash()`.',
            citation: { filePath: 'backend/auth/login.py', startLine: 9, endLine: 16 },
          },
          {
            step: '2. Token Signing',
            detail: '`generate_token()` encodes `sub`, `scopes`, `iat`, and `exp` claims with HS256.',
            citation: { filePath: 'backend/auth/jwt.py', startLine: 9, endLine: 18 },
          },
          {
            step: '3. Protected Services',
            detail: '`create_checkout_intent()` delegates token validation to `resolve_current_user()`.',
            citation: { filePath: 'backend/payments/payment_service.py', startLine: 4, endLine: 8 },
          },
        ],
      },
    };
  },

  async getGraph(repoId?: string): Promise<{ nodes: GraphNodeData[]; edges: GraphEdgeData[] }> {
    if (!USE_MOCK_API) {
      if (!repoId) return { nodes: [], edges: [] };
      const res = await fetch(apiUrl(`/api/repos/${encodeURIComponent(repoId)}/graph`));
      if (!res.ok) return { nodes: [], edges: [] };
      return res.json();
    }
    return { nodes: MOCK_GRAPH_NODES, edges: MOCK_GRAPH_EDGES };
  },

  async getImpactReport(repoId?: string, target?: string): Promise<ImpactReport> {
    if (!USE_MOCK_API) {
      if (!repoId) {
        return {
          targetSymbol: 'No symbol selected',
          targetFile: '',
          riskLevel: 'Low',
          affectedFiles: [],
          circularDependencies: [],
          architecturalHubs: [],
        };
      }
      const qs = target ? `?target=${encodeURIComponent(target)}` : '';
      const res = await fetch(apiUrl(`/api/repos/${encodeURIComponent(repoId)}/impact${qs}`));
      if (res.ok) {
        const data = (await res.json()) as ImpactReport | null;
        if (data) return data;
      }
      return {
        targetSymbol: 'No Python AST graph yet',
        targetFile: '',
        riskLevel: 'Low',
        affectedFiles: [],
        circularDependencies: [],
        architecturalHubs: [],
      };
    }
    return MOCK_IMPACT_REPORT;
  },

  async listThreads(repoId?: string): Promise<ChatMessage[]> {
    if (!USE_MOCK_API) {
      if (!repoId) return [];
      const res = await fetch(apiUrl(`/api/repos/${encodeURIComponent(repoId)}/threads`));
      if (!res.ok) return [];
      return res.json();
    }
    return [];
  },

  async listChatSessions(repoId?: string): Promise<ChatSession[]> {
    if (!USE_MOCK_API) {
      if (!repoId) return [];
      const res = await fetch(apiUrl(`/api/repos/${encodeURIComponent(repoId)}/sessions`));
      if (!res.ok) return [];
      return res.json();
    }
    return [];
  },

  async listReviews(repoId?: string): Promise<ReviewRequest[]> {
    if (!USE_MOCK_API) {
      const qs = repoId ? `?repo_id=${encodeURIComponent(repoId)}` : '';
      const res = await fetch(apiUrl(`/api/reviews${qs}`));
      if (!res.ok) return [];
      return res.json();
    }
    return structuredClone(MOCK_REVIEWS);
  },

  async approveLevel2(
    threadId: string,
    userId: string,
    userName: string
  ): Promise<{ threadId: string; status: string; review?: ReviewRequest | null }> {
    const res = await fetch(apiUrl(`/api/reviews/${encodeURIComponent(threadId)}/approve-level2`), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ userId, userName }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || 'Level 2 approval failed');
    }
    return res.json();
  },

  async requestRevisions(
    threadId: string,
    feedback: string,
    userId: string,
    userName: string
  ): Promise<{ threadId: string; status: string; review?: ReviewRequest | null }> {
    const res = await fetch(apiUrl(`/api/reviews/${encodeURIComponent(threadId)}/request-revisions`), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ feedback, userId, userName }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || 'Revision request failed');
    }
    return res.json();
  },

  async rejectReview(
    threadId: string,
    userId: string,
    userName: string
  ): Promise<{ threadId: string; status: string; review?: ReviewRequest | null }> {
    const res = await fetch(apiUrl(`/api/reviews/${encodeURIComponent(threadId)}/reject`), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ userId, userName }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || 'Reject failed');
    }
    return res.json();
  },

  async authorizeLevel3PR(
    threadId: string,
    userId: string,
    userName: string,
    githubToken?: string
  ): Promise<{
    threadId: string;
    status: string;
    prResult?: { mode?: string; prUrl?: string; detail?: string };
    review?: ReviewRequest | null;
  }> {
    const res = await fetch(apiUrl(`/api/reviews/${encodeURIComponent(threadId)}/authorize-pr`), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ userId, userName, githubToken }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || 'Level 3 PR authorization failed');
    }
    return res.json();
  },

  async listAuditLogs(repoId?: string): Promise<AuditLogEntry[]> {
    if (!USE_MOCK_API) {
      const qs = repoId ? `?repo_id=${encodeURIComponent(repoId)}` : '';
      const res = await fetch(apiUrl(`/api/audit-logs${qs}`));
      if (!res.ok) return [];
      return res.json();
    }
    return [...MOCK_AUDIT_LOGS];
  },
};
