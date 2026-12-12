export type UserRole = 'Developer' | 'Tech Lead / Reviewer' | 'Admin';

export interface User {
  id: string;
  name: string;
  email: string;
  githubHandle?: string;
  role: UserRole;
  avatarInitials: string;
  provider: 'email' | 'github';
}

export interface AuthSession {
  user: User;
  accessToken: string;
}

export type IndexingStage =
  | 'pending'
  | 'cloning'
  | 'filtering'
  | 'parsing_ast'
  | 'building_graph'
  | 'embedding'
  | 'ready'
  | 'failed';

export interface Repository {
  id: string;
  name: string;
  owner: string;
  githubUrl: string;
  branch: string;
  commitSha: string;
  language: string;
  filesCount: number;
  symbolsCount: number;
  status: IndexingStage;
  lastSyncedAt: string;
}

export interface SourceFile {
  path: string;
  language: string;
  lines: number;
  sha256: string;
  moduleGroup: 'auth' | 'users' | 'payments' | 'core' | 'tests';
  content: string;
}

export interface CodeSymbol {
  id: string;
  name: string;
  qualifiedName: string;
  type: 'function' | 'class' | 'method';
  filePath: string;
  startLine: number;
  endLine: number;
  signature: string;
  inDegree: number;
}

export interface Citation {
  filePath: string;
  startLine: number;
  endLine: number;
  symbol?: string;
}

export interface AgentToolStep {
  id: string;
  tool:
    | 'lookup_symbol'
    | 'search_code'
    | 'get_dependencies'
    | 'read_code_range'
    | 'find_call_path'
    | 'detect_cycles'
    | 'list_directory'
    | 'citation_verifier';
  input: string;
  summary: string;
  latencyMs: number;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  permissionLevel?: 'Level 1 • Autonomous Read-Only' | 'Level 2 • HITL Review Triggered';
  steps?: AgentToolStep[];
  citations?: Citation[];
  linkedReviewId?: string;
  tokensUsed?: number;
  latencyMs?: number;
  structuredReport?: {
    summary: string;
    flow: { step: string; detail: string; citation?: Citation }[];
    riskNote?: string;
  };
}

export interface ChatSession {
  sessionId: string;
  title: string;
  updatedAt: string;
  relativeTime: string;
  messages: ChatMessage[];
}

export interface GraphNodeData {
  id: string;
  label: string;
  filePath: string;
  moduleGroup: 'auth' | 'users' | 'payments' | 'core' | 'tests';
  symbolType: 'function' | 'file' | 'test';
  inDegree: number;
  isTarget?: boolean;
  isCycle?: boolean;
}

export interface GraphEdgeData {
  id: string;
  source: string;
  target: string;
  edgeType: 'CALLS' | 'IMPORTS' | 'TESTS';
  isCycle?: boolean;
}

export interface ImpactReport {
  targetSymbol: string;
  targetFile: string;
  riskLevel: 'Low' | 'Medium-High' | 'Critical';
  affectedFiles: {
    filePath: string;
    callSiteLine: number;
    reason: string;
    hopDepth: number;
  }[];
  circularDependencies: string[];
  architecturalHubs: { symbol: string; filePath: string; callers: number }[];
}

export interface DiffFile {
  filePath: string;
  hunks: {
    oldStart: number;
    newStart: number;
    lines: {
      type: 'context' | 'remove' | 'add';
      oldLine?: number;
      newLine?: number;
      text: string;
    }[];
  }[];
}

export interface ReviewRequest {
  threadId: string;
  repoId: string;
  title: string;
  rationale: string;
  status: 'awaiting_level2' | 'awaiting_level3' | 'completed_pr' | 'rejected';
  revisionNumber: number;
  affectedFiles: string[];
  diffs: DiffFile[];
  revisedDiffs?: DiffFile[];
  sandboxTests: {
    worktreeBranch: string;
    pytestPassed: number;
    pytestFailed: number;
    ruffIssues: number;
    durationSec: number;
    logs: string[];
  };
  prPreview: {
    headBranch: string;
    baseBranch: string;
    title: string;
    body: string;
  };
  feedbackHistory: { author: string; text: string; timestamp: string }[];
  createdAt: string;
}

export interface AuditLogEntry {
  id: string;
  timestamp: string;
  userName: string;
  userRole: UserRole;
  repoName: string;
  threadId: string;
  commitSha: string;
  diffHash: string;
  gateLevel: 'Level 2' | 'Level 3';
  decision: 'Approved Diff' | 'Requested Revisions' | 'Rejected' | 'Authorized Git Push & PR';
}
