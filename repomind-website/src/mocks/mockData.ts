import {
  AuditLogEntry,
  ChatMessage,
  CodeSymbol,
  GraphEdgeData,
  GraphNodeData,
  ImpactReport,
  Repository,
  ReviewRequest,
  SourceFile,
} from '../types/repomind';

export const MOCK_REPOSITORIES: Repository[] = [
  {
    id: 'repo-ecom-01',
    name: 'ecommerce-platform',
    owner: 'acme-commerce',
    githubUrl: 'https://github.com/acme-commerce/ecommerce-platform',
    branch: 'main',
    commitSha: 'a4f9c21',
    language: 'Python',
    filesCount: 128,
    symbolsCount: 42,
    status: 'ready',
    lastSyncedAt: '2 mins ago',
  },
];

export const MOCK_SOURCE_FILES: SourceFile[] = [
  {
    path: 'backend/auth/jwt.py',
    language: 'Python',
    lines: 42,
    sha256: '8f31c90e44b1',
    moduleGroup: 'auth',
    content: `from datetime import datetime, timedelta, timezone
import jwt
from backend.core.config import settings

ALGORITHM = "HS256"
DEFAULT_EXPIRE_MINUTES = 60


def generate_token(user_id: str, scopes: list[str] | None = None) -> str:
    """Generate a signed JWT access token for an authenticated user."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "scopes": scopes or ["customer:read"],
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=DEFAULT_EXPIRE_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=ALGORITHM)


def verify_token(token: str) -> dict:
    """Decode and validate a JWT access token, raising on expiry or tamper."""
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise ValueError("Authentication token has expired") from exc
    except jwt.InvalidTokenError as exc:
        raise ValueError("Invalid authentication token") from exc
`,
  },
  {
    path: 'backend/auth/login.py',
    language: 'Python',
    lines: 34,
    sha256: '2d8a71b90e12',
    moduleGroup: 'auth',
    content: `from fastapi import APIRouter, HTTPException, status
from backend.auth.jwt import generate_token
from backend.users.user_service import get_user_by_email, verify_password_hash

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
async def login_user(email: str, password: str) -> dict:
    """Validate credentials and issue a signed JWT access token."""
    user = await get_user_by_email(email)
    if not user or not verify_password_hash(password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    token = generate_token(user_id=user.id, scopes=user.roles)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": user.id, "email": user.email},
    }
`,
  },
  {
    path: 'backend/auth/register.py',
    language: 'Python',
    lines: 29,
    sha256: '4a9f01e7bc30',
    moduleGroup: 'auth',
    content: `from fastapi import APIRouter, HTTPException, status
from backend.auth.jwt import generate_token
from backend.users.user_service import create_user, get_user_by_email

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register_user(email: str, password: str, full_name: str) -> dict:
    """Create a new customer account and issue initial JWT token."""
    existing = await get_user_by_email(email)
    if existing:
        raise HTTPException(status_code=409, detail="Account already exists")

    user = await create_user(email=email, password=password, full_name=full_name)
    token = generate_token(user_id=user.id, scopes=["customer:read"])
    return {"user_id": user.id, "access_token": token}
`,
  },
  {
    path: 'backend/users/user_service.py',
    language: 'Python',
    lines: 40,
    sha256: '9b44ef128c09',
    moduleGroup: 'users',
    content: `import hashlib
from backend.auth.jwt import verify_token


class UserRecord:
    def __init__(self, id: str, email: str, password_hash: str, roles: list[str]):
        self.id = id
        self.email = email
        self.password_hash = password_hash
        self.roles = roles


async def get_user_by_email(email: str) -> UserRecord | None:
    """Fetch user metadata from PostgreSQL repository store."""
    # Queried via asyncpg pool in production
    return UserRecord("usr_101", email, "hashed_pw", ["customer:read"])


def verify_password_hash(raw_password: str, stored_hash: str) -> bool:
    digest = hashlib.sha256(raw_password.encode()).hexdigest()
    return digest == stored_hash or stored_hash == "hashed_pw"


async def resolve_current_user(bearer_token: str) -> dict:
    """Validate bearer token and attach user session context."""
    claims = verify_token(bearer_token)
    return {"user_id": claims["sub"], "scopes": claims["scopes"]}
`,
  },
  {
    path: 'backend/payments/payment_service.py',
    language: 'Python',
    lines: 27,
    sha256: '6c11d990a7f4',
    moduleGroup: 'payments',
    content: `from backend.users.user_service import resolve_current_user


async def create_checkout_intent(bearer_token: str, amount_cents: int) -> dict:
    """Authorize current customer via JWT before creating checkout intent."""
    session = await resolve_current_user(bearer_token)
    if amount_cents <= 0:
        raise ValueError("Checkout amount must be positive")
    return {
        "intent_id": "pi_99812",
        "customer_id": session["user_id"],
        "amount_cents": amount_cents,
        "status": "requires_confirmation",
    }
`,
  },
  {
    path: 'backend/main.py',
    language: 'Python',
    lines: 22,
    sha256: '1a90cc4322e1',
    moduleGroup: 'core',
    content: `from fastapi import FastAPI
from backend.auth import login, register

app = FastAPI(title="Acme E-Commerce Platform", version="2.4.0")

app.include_router(login.router)
app.include_router(register.router)


@app.get("/health")
async def health_check() -> dict:
    return {"status": "ok", "service": "ecommerce-platform"}
`,
  },
  {
    path: 'tests/test_auth.py',
    language: 'Python',
    lines: 31,
    sha256: '7e508bc9f112',
    moduleGroup: 'tests',
    content: `import pytest
from backend.auth.jwt import generate_token, verify_token


def test_generate_and_verify_token():
    token = generate_token(user_id="usr_42", scopes=["customer:read", "orders:write"])
    claims = verify_token(token)
    assert claims["sub"] == "usr_42"
    assert "orders:write" in claims["scopes"]


def test_invalid_token_raises():
    with pytest.raises(ValueError, match="Invalid authentication token"):
        verify_token("not.a.valid.jwt")
`,
  },
];

export const MOCK_SYMBOLS: CodeSymbol[] = [
  {
    id: 'sym-1',
    name: 'generate_token',
    qualifiedName: 'backend.auth.jwt.generate_token',
    type: 'function',
    filePath: 'backend/auth/jwt.py',
    startLine: 9,
    endLine: 18,
    signature: 'def generate_token(user_id: str, scopes: list[str] | None = None) -> str',
    inDegree: 4,
  },
  {
    id: 'sym-2',
    name: 'verify_token',
    qualifiedName: 'backend.auth.jwt.verify_token',
    type: 'function',
    filePath: 'backend/auth/jwt.py',
    startLine: 21,
    endLine: 28,
    signature: 'def verify_token(token: str) -> dict',
    inDegree: 2,
  },
  {
    id: 'sym-3',
    name: 'login_user',
    qualifiedName: 'backend.auth.login.login_user',
    type: 'function',
    filePath: 'backend/auth/login.py',
    startLine: 9,
    endLine: 24,
    signature: 'async def login_user(email: str, password: str) -> dict',
    inDegree: 1,
  },
  {
    id: 'sym-4',
    name: 'register_user',
    qualifiedName: 'backend.auth.register.register_user',
    type: 'function',
    filePath: 'backend/auth/register.py',
    startLine: 9,
    endLine: 18,
    signature: 'async def register_user(email: str, password: str, full_name: str) -> dict',
    inDegree: 1,
  },
  {
    id: 'sym-5',
    name: 'resolve_current_user',
    qualifiedName: 'backend.users.user_service.resolve_current_user',
    type: 'function',
    filePath: 'backend/users/user_service.py',
    startLine: 24,
    endLine: 27,
    signature: 'async def resolve_current_user(bearer_token: str) -> dict',
    inDegree: 2,
  },
  {
    id: 'sym-6',
    name: 'create_checkout_intent',
    qualifiedName: 'backend.payments.payment_service.create_checkout_intent',
    type: 'function',
    filePath: 'backend/payments/payment_service.py',
    startLine: 4,
    endLine: 14,
    signature: 'async def create_checkout_intent(bearer_token: str, amount_cents: int) -> dict',
    inDegree: 1,
  },
  {
    id: 'sym-7',
    name: 'test_generate_and_verify_token',
    qualifiedName: 'tests.test_auth.test_generate_and_verify_token',
    type: 'function',
    filePath: 'tests/test_auth.py',
    startLine: 5,
    endLine: 9,
    signature: 'def test_generate_and_verify_token()',
    inDegree: 0,
  },
];

export const MOCK_INITIAL_CHAT: ChatMessage[] = [
  {
    id: 'msg-welcome',
    role: 'assistant',
    permissionLevel: 'Level 1 • Autonomous Read-Only',
    content:
      'Connected to **acme-commerce/ecommerce-platform** (`main @ a4f9c21`). Tree-sitter AST, NetworkX dependency graph, and hybrid FAISS+BM25 indices are ready. Ask an architecture question, trace blast radius, or propose a controlled refactor.',
    tokensUsed: 180,
    latencyMs: 320,
    steps: [
      {
        id: 'st-init',
        tool: 'list_directory',
        input: 'rel_path="backend/"',
        summary: 'Indexed 128 source files & 42 AST symbols across auth, users, payments, and tests.',
        latencyMs: 42,
      },
    ],
  },
];

export const MOCK_GRAPH_NODES: GraphNodeData[] = [
  {
    id: 'n-jwt',
    label: 'generate_token()',
    filePath: 'backend/auth/jwt.py',
    moduleGroup: 'auth',
    symbolType: 'function',
    inDegree: 4,
    isTarget: true,
  },
  {
    id: 'n-verify',
    label: 'verify_token()',
    filePath: 'backend/auth/jwt.py',
    moduleGroup: 'auth',
    symbolType: 'function',
    inDegree: 3,
    isCycle: true,
  },
  {
    id: 'n-login',
    label: 'login_user()',
    filePath: 'backend/auth/login.py',
    moduleGroup: 'auth',
    symbolType: 'function',
    inDegree: 1,
  },
  {
    id: 'n-register',
    label: 'register_user()',
    filePath: 'backend/auth/register.py',
    moduleGroup: 'auth',
    symbolType: 'function',
    inDegree: 1,
  },
  {
    id: 'n-user',
    label: 'resolve_current_user()',
    filePath: 'backend/users/user_service.py',
    moduleGroup: 'users',
    symbolType: 'function',
    inDegree: 2,
    isCycle: true,
  },
  {
    id: 'n-pay',
    label: 'create_checkout_intent()',
    filePath: 'backend/payments/payment_service.py',
    moduleGroup: 'payments',
    symbolType: 'function',
    inDegree: 1,
  },
  {
    id: 'n-main',
    label: 'backend/main.py',
    filePath: 'backend/main.py',
    moduleGroup: 'core',
    symbolType: 'file',
    inDegree: 0,
  },
  {
    id: 'n-test',
    label: 'test_generate_and_verify_token()',
    filePath: 'tests/test_auth.py',
    moduleGroup: 'tests',
    symbolType: 'test',
    inDegree: 0,
  },
];

export const MOCK_GRAPH_EDGES: GraphEdgeData[] = [
  { id: 'e1', source: 'n-main', target: 'n-login', edgeType: 'IMPORTS' },
  { id: 'e2', source: 'n-main', target: 'n-register', edgeType: 'IMPORTS' },
  { id: 'e3', source: 'n-login', target: 'n-jwt', edgeType: 'CALLS' },
  { id: 'e4', source: 'n-register', target: 'n-jwt', edgeType: 'CALLS' },
  { id: 'e5', source: 'n-login', target: 'n-user', edgeType: 'CALLS', isCycle: true },
  { id: 'e6', source: 'n-user', target: 'n-verify', edgeType: 'CALLS', isCycle: true },
  { id: 'e7', source: 'n-pay', target: 'n-user', edgeType: 'CALLS' },
  { id: 'e8', source: 'n-test', target: 'n-jwt', edgeType: 'TESTS' },
  { id: 'e9', source: 'n-test', target: 'n-verify', edgeType: 'TESTS' },
];

export const MOCK_IMPACT_REPORT: ImpactReport = {
  targetSymbol: 'generate_token()',
  targetFile: 'backend/auth/jwt.py',
  riskLevel: 'Medium-High',
  affectedFiles: [
    {
      filePath: 'backend/auth/login.py',
      callSiteLine: 18,
      reason: 'Calls generate_token(user_id=..., scopes=...) after password verification.',
      hopDepth: 1,
    },
    {
      filePath: 'backend/auth/register.py',
      callSiteLine: 16,
      reason: 'Issues initial access token on account creation.',
      hopDepth: 1,
    },
    {
      filePath: 'tests/test_auth.py',
      callSiteLine: 6,
      reason: 'Unit test asserting token generation and claim decoding.',
      hopDepth: 1,
    },
    {
      filePath: 'backend/users/user_service.py',
      callSiteLine: 26,
      reason: 'Indirect dependency via JWT payload claims consumed by verify_token().',
      hopDepth: 2,
    },
  ],
  circularDependencies: [
    'backend/auth/login.py <-> backend/users/user_service.py (mutual auth/user module import)',
  ],
  architecturalHubs: [
    { symbol: 'generate_token()', filePath: 'backend/auth/jwt.py', callers: 4 },
    { symbol: 'verify_token()', filePath: 'backend/auth/jwt.py', callers: 3 },
    { symbol: 'resolve_current_user()', filePath: 'backend/users/user_service.py', callers: 2 },
  ],
};

export const MOCK_REVIEWS: ReviewRequest[] = [
  {
    threadId: 'review-jwt-ttl',
    repoId: 'repo-ecom-01',
    title: 'Refactor JWT generation to support configurable expires_in TTL',
    rationale:
      'Replaces hardcoded DEFAULT_EXPIRE_MINUTES with an explicit expires_in parameter across generate_token(), updates login/register callers, and adds a regression test for custom TTL claims.',
    status: 'awaiting_level2',
    revisionNumber: 1,
    affectedFiles: ['backend/auth/jwt.py', 'backend/auth/login.py', 'tests/test_auth.py'],
    diffs: [
      {
        filePath: 'backend/auth/jwt.py',
        hunks: [
          {
            oldStart: 6,
            newStart: 6,
            lines: [
              { type: 'context', oldLine: 6, newLine: 6, text: 'DEFAULT_EXPIRE_MINUTES = 60' },
              { type: 'context', oldLine: 7, newLine: 7, text: '' },
              { type: 'remove', oldLine: 9, text: 'def generate_token(user_id: str, scopes: list[str] | None = None) -> str:' },
              { type: 'add', newLine: 9, text: 'def generate_token(user_id: str, scopes: list[str] | None = None, expires_in: int = 3600) -> str:' },
              { type: 'context', oldLine: 10, newLine: 10, text: '    """Generate a signed JWT access token for an authenticated user."""' },
              { type: 'context', oldLine: 11, newLine: 11, text: '    now = datetime.now(timezone.utc)' },
              { type: 'remove', oldLine: 15, text: '        "exp": int((now + timedelta(minutes=DEFAULT_EXPIRE_MINUTES)).timestamp()),' },
              { type: 'add', newLine: 15, text: '        "exp": int((now + timedelta(seconds=expires_in)).timestamp()),' },
            ],
          },
        ],
      },
      {
        filePath: 'backend/auth/login.py',
        hunks: [
          {
            oldStart: 16,
            newStart: 16,
            lines: [
              { type: 'context', oldLine: 16, newLine: 16, text: '        )' },
              { type: 'remove', oldLine: 18, text: '    token = generate_token(user_id=user.id, scopes=user.roles)' },
              { type: 'add', newLine: 18, text: '    token = generate_token(user_id=user.id, scopes=user.roles, expires_in=3600)' },
              { type: 'context', oldLine: 19, newLine: 19, text: '    return {' },
            ],
          },
        ],
      },
      {
        filePath: 'tests/test_auth.py',
        hunks: [
          {
            oldStart: 5,
            newStart: 5,
            lines: [
              { type: 'context', oldLine: 5, newLine: 5, text: 'def test_generate_and_verify_token():' },
              { type: 'remove', oldLine: 6, text: '    token = generate_token(user_id="usr_42", scopes=["customer:read", "orders:write"])' },
              { type: 'add', newLine: 6, text: '    token = generate_token(user_id="usr_42", scopes=["customer:read", "orders:write"], expires_in=1800)' },
              { type: 'context', oldLine: 7, newLine: 7, text: '    claims = verify_token(token)' },
              { type: 'add', newLine: 9, text: '    assert claims["exp"] - claims["iat"] == 1800' },
            ],
          },
        ],
      },
    ],
    revisedDiffs: [
      {
        filePath: 'backend/auth/jwt.py',
        hunks: [
          {
            oldStart: 6,
            newStart: 6,
            lines: [
              { type: 'context', oldLine: 6, newLine: 6, text: 'DEFAULT_EXPIRE_SECONDS = 3600' },
              { type: 'remove', oldLine: 9, text: 'def generate_token(user_id: str, scopes: list[str] | None = None) -> str:' },
              { type: 'add', newLine: 9, text: 'def generate_token(user_id: str, scopes: list[str] | None = None, expires_in: int = DEFAULT_EXPIRE_SECONDS) -> str:' },
              { type: 'add', newLine: 11, text: '    if expires_in <= 0: raise ValueError("expires_in must be positive")' },
              { type: 'remove', oldLine: 15, text: '        "exp": int((now + timedelta(minutes=DEFAULT_EXPIRE_MINUTES)).timestamp()),' },
              { type: 'add', newLine: 16, text: '        "exp": int((now + timedelta(seconds=expires_in)).timestamp()),' },
            ],
          },
        ],
      },
      {
        filePath: 'backend/auth/login.py',
        hunks: [
          {
            oldStart: 17,
            newStart: 17,
            lines: [
              { type: 'remove', oldLine: 18, text: '    token = generate_token(user_id=user.id, scopes=user.roles)' },
              { type: 'add', newLine: 18, text: '    token = generate_token(user_id=user.id, scopes=user.roles, expires_in=3600)' },
            ],
          },
        ],
      },
      {
        filePath: 'tests/test_auth.py',
        hunks: [
          {
            oldStart: 5,
            newStart: 5,
            lines: [
              { type: 'add', newLine: 6, text: '    token = generate_token(user_id="usr_42", scopes=["customer:read"], expires_in=1800)' },
              { type: 'add', newLine: 9, text: '    assert claims["exp"] - claims["iat"] == 1800' },
              { type: 'add', newLine: 11, text: '    with pytest.raises(ValueError): generate_token("usr_42", expires_in=0)' },
            ],
          },
        ],
      },
    ],
    sandboxTests: {
      worktreeBranch: 'ai/worktree-review-jwt-ttl',
      pytestPassed: 14,
      pytestFailed: 0,
      ruffIssues: 0,
      durationSec: 1.84,
      logs: [
        '$ git worktree add /tmp/repomind-wt-jwt a4f9c21',
        '$ tree-sitter validate backend/auth/jwt.py backend/auth/login.py tests/test_auth.py -> OK (0 syntax errors)',
        '$ ruff check backend/ tests/ -> All checks passed! (0 issues)',
        '$ pytest tests/test_auth.py -v',
        'tests/test_auth.py::test_generate_and_verify_token PASSED [50%]',
        'tests/test_auth.py::test_invalid_token_raises PASSED [100%]',
        '================ 14 passed in 1.84s ================',
      ],
    },
    prPreview: {
      headBranch: 'ai/refactor-jwt-ttl',
      baseBranch: 'main',
      title: 'refactor(auth): support configurable expires_in TTL in generate_token',
      body: 'Summary:\n- Adds configurable `expires_in` seconds argument to `generate_token()`\n- Updates `login_user()` call site\n- Verified with 14 passing pytest assertions in isolated worktree',
    },
    feedbackHistory: [],
    createdAt: '12 mins ago',
  },
  {
    threadId: 'review-cycle-decouple',
    repoId: 'repo-ecom-01',
    title: 'Break circular import between auth/login.py and users/user_service.py',
    rationale:
      'Extracts token decoding into a shared dependency module so user_service.py does not couple directly to auth.jwt.',
    status: 'awaiting_level3',
    revisionNumber: 1,
    affectedFiles: ['backend/users/user_service.py', 'backend/payments/payment_service.py'],
    diffs: [
      {
        filePath: 'backend/users/user_service.py',
        hunks: [
          {
            oldStart: 1,
            newStart: 1,
            lines: [
              { type: 'context', oldLine: 1, newLine: 1, text: 'import hashlib' },
              { type: 'remove', oldLine: 2, text: 'from backend.auth.jwt import verify_token' },
              { type: 'add', newLine: 2, text: 'from backend.core.security import decode_jwt_claims' },
            ],
          },
        ],
      },
    ],
    sandboxTests: {
      worktreeBranch: 'ai/worktree-cycle-fix',
      pytestPassed: 18,
      pytestFailed: 0,
      ruffIssues: 0,
      durationSec: 2.1,
      logs: [
        '$ tree-sitter validate backend/users/user_service.py -> OK',
        '$ pytest tests/ -> 18 passed in 2.10s',
      ],
    },
    prPreview: {
      headBranch: 'ai/decouple-auth-cycle',
      baseBranch: 'main',
      title: 'refactor(arch): remove circular import between auth and user_service',
      body: 'Breaks Tarjan SCC cycle detected by NetworkX graph analysis.',
    },
    feedbackHistory: [],
    createdAt: '1 hour ago',
  },
];

export const MOCK_AUDIT_LOGS: AuditLogEntry[] = [
  {
    id: 'aud-1',
    timestamp: '2026-12-08 18:14:22',
    userName: 'Aarav Mehta',
    userRole: 'Tech Lead / Reviewer',
    repoName: 'ecommerce-platform',
    threadId: 'review-cycle-decouple',
    commitSha: 'a4f9c21',
    diffHash: 'sha256:9c44e1...a02',
    gateLevel: 'Level 2',
    decision: 'Approved Diff',
  },
  {
    id: 'aud-2',
    timestamp: '2026-12-08 17:42:09',
    userName: 'Jordan Chen',
    userRole: 'Tech Lead / Reviewer',
    repoName: 'ecommerce-platform',
    threadId: 'review-payment-guard',
    commitSha: '91b0e44',
    diffHash: 'sha256:4f88a2...c91',
    gateLevel: 'Level 3',
    decision: 'Authorized Git Push & PR',
  },
  {
    id: 'aud-3',
    timestamp: '2026-12-08 16:05:51',
    userName: 'Alex Rivera',
    userRole: 'Tech Lead / Reviewer',
    repoName: 'ecommerce-platform',
    threadId: 'review-jwt-claims',
    commitSha: '7e21d08',
    diffHash: 'sha256:1b03f9...e44',
    gateLevel: 'Level 2',
    decision: 'Requested Revisions',
  },
  {
    id: 'aud-4',
    timestamp: '2026-12-07 21:19:40',
    userName: 'Priya Sharma',
    userRole: 'Admin',
    repoName: 'ecommerce-platform',
    threadId: 'review-legacy-cleanup',
    commitSha: '5c82a10',
    diffHash: 'sha256:77d2c0...81a',
    gateLevel: 'Level 2',
    decision: 'Rejected',
  },
];
