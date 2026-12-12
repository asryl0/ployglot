import type {
  DebugAnalyzeResponse,
  DebugCorrectResponse,
  DebugVerifyResponse,
  EntitlementsResponse,
  ExecutionResultResponse,
  FileValidateResponse,
  FlowchartGenerateResponse,
  HealthResponse,
  IntelligenceAnalyzeResponse,
  LanguageDetectionResult,
  LanguagesResponse,
  QuotaExceededDetail,
  VerificationTestCase,
} from '../types/api';

const BASE = '/api';

export function getAuthToken(): string | null {
  return localStorage.getItem('codepilot_token');
}

export function setAuthToken(token: string | null): void {
  if (token) localStorage.setItem('codepilot_token', token);
  else localStorage.removeItem('codepilot_token');
}

export class ApiError extends Error {
  status: number;
  body: unknown;

  constructor(status: number, text: string, statusText: string) {
    super(`API ${status}: ${text || statusText}`);
    this.name = 'ApiError';
    this.status = status;
    try {
      this.body = text ? JSON.parse(text) : null;
    } catch {
      this.body = text;
    }
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getAuthToken();
  const headers: Record<string, string> = {
    ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...((init?.headers as Record<string, string>) || {}),
  };
  const resp = await fetch(`${BASE}${path}`, {
    credentials: 'include',
    ...init,
    headers,
  });
  if (!resp.ok) {
    const text = await resp.text();
    throw new ApiError(resp.status, text, resp.statusText);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  getHealth: () => requestJson<HealthResponse>('/health'),
  getLanguages: () => requestJson<LanguagesResponse>('/languages'),

  validateFile: (payload: { filename: string; content: string; selected_language_id?: string }) =>
    requestJson<FileValidateResponse>('/files/validate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  submitExecution: (payload: {
    language_id: string;
    source_code: string;
    filename: string;
    source_revision_id: string;
    stdin?: string;
    enable_trace?: boolean;
  }) =>
    requestJson<{ job_id: string; status: string }>('/execute/submit', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getExecutionStatus: (jobId: string) =>
    requestJson<{ job_id: string; status: string }>(`/execute/${jobId}/status`),

  getExecutionResult: (jobId: string) =>
    requestJson<ExecutionResultResponse>(`/execute/${jobId}/result`),

  async runAndPoll(payload: {
    language_id: string;
    source_code: string;
    filename: string;
    source_revision_id: string;
    stdin?: string;
    enable_trace?: boolean;
  }): Promise<ExecutionResultResponse> {
    const sub = await api.submitExecution(payload);
    const terminal = new Set(['COMPLETED', 'FAILED', 'TIMED_OUT', 'CANCELLED']);
    for (let i = 0; i < 120; i++) {
      const res = await api.getExecutionResult(sub.job_id);
      if (terminal.has(res.status)) {
        return res;
      }
      await new Promise((r) => setTimeout(r, 150));
    }
    throw new Error(`Execution job '${sub.job_id}' did not reach a terminal state after 120 poll attempts.`);
  },

  detectLanguage: (payload: {
    language_id: string;
    source_code: string;
    filename?: string;
    source_revision_id: string;
  }) =>
    requestJson<LanguageDetectionResult>('/intelligence/detect', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  analyzeCode: (payload: {
    language_id: string;
    source_code: string;
    filename?: string;
    source_revision_id: string;
  }) =>
    requestJson<IntelligenceAnalyzeResponse>('/intelligence/analyze', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  debugAnalyze: (payload: {
    language_id: string;
    source_code: string;
    filename?: string;
    source_revision_id: string;
    execution_evidence?: {
      job_id?: string | null;
      status?: string | null;
      compile_stderr?: string;
      stdout?: string;
      stderr?: string;
      exit_code?: number | null;
      error_category?: string | null;
    } | null;
  }) =>
    requestJson<DebugAnalyzeResponse>('/debug/analyze', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  debugCorrect: (payload: {
    language_id: string;
    source_code: string;
    filename?: string;
    source_revision_id: string;
    execution_evidence?: {
      job_id?: string | null;
      status?: string | null;
      compile_stderr?: string;
      stdout?: string;
      stderr?: string;
      exit_code?: number | null;
      error_category?: string | null;
    } | null;
    user_instruction?: string;
  }) =>
    requestJson<DebugCorrectResponse>('/debug/correct', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  debugVerify: (payload: {
    correction_id?: string | null;
    language_id: string;
    original_source: string;
    corrected_source: string;
    filename?: string;
    proposed_revision_id: string;
    test_cases: VerificationTestCase[];
  }) =>
    requestJson<DebugVerifyResponse>('/debug/verify', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  generateFlowchart: (payload: {
    language_id: string;
    source_code: string;
    source_file_id: string;
    source_revision_id: string;
    filename?: string;
    execution_job_id?: string | null;
  }) =>
    requestJson<FlowchartGenerateResponse>('/flowchart/generate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // --- Phase 2+ Advanced Platform APIs ---
  register: (payload: { username: string; email: string; password: string }) =>
    requestJson<{ user: { id: string; username: string; email: string }; token: string; expires_at: string }>(
      '/auth/register',
      { method: 'POST', body: JSON.stringify(payload) }
    ),

  login: (payload: { username_or_email: string; password: string }) =>
    requestJson<{ user: { id: string; username: string; email: string }; token: string; expires_at: string }>(
      '/auth/login',
      { method: 'POST', body: JSON.stringify(payload) }
    ),

  me: () => requestJson<{ id: string; username: string; email: string }>('/auth/me'),

  logout: () => requestJson<{ status: string }>('/auth/logout', { method: 'POST' }),

  listProjects: () => requestJson<{ projects: Array<Record<string, unknown>> }>('/projects'),

  createProject: (payload: {
    name: string;
    description?: string;
    primary_language?: string;
    files: Array<{ path: string; content: string; language_id?: string }>;
  }) => requestJson<Record<string, unknown>>('/projects', { method: 'POST', body: JSON.stringify(payload) }),

  uploadProjectZip: (file: File, name?: string) => {
    const fd = new FormData();
    fd.append('file', file);
    const qs = name ? `?name=${encodeURIComponent(name)}` : '';
    return requestJson<Record<string, unknown>>(`/projects/upload-zip${qs}`, { method: 'POST', body: fd });
  },

  getProject: (projectId: string) => requestJson<Record<string, unknown>>(`/projects/${projectId}`),

  deleteProject: (projectId: string) =>
    requestJson<Record<string, unknown>>(`/projects/${projectId}`, { method: 'DELETE' }),

  saveProjectFile: (
    projectId: string,
    payload: { path: string; content: string; language_id?: string; expected_revision_id?: string }
  ) => requestJson<Record<string, unknown>>(`/projects/${projectId}/files`, { method: 'PUT', body: JSON.stringify(payload) }),

  executeProject: (projectId: string, payload: { entry_point?: string; stdin?: string }) =>
    requestJson<ExecutionResultResponse>(`/projects/${projectId}/execute`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  listSnapshots: (projectId: string) =>
    requestJson<{ snapshots: Array<Record<string, unknown>> }>(`/projects/${projectId}/snapshots`),

  createSnapshot: (projectId: string, payload: { label: string; description?: string }) =>
    requestJson<Record<string, unknown>>(`/projects/${projectId}/snapshots`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  compareSnapshots: (projectId: string, fromId: string, toId = 'CURRENT') =>
    requestJson<Record<string, unknown>>(
      `/projects/${projectId}/snapshots/compare?from_snapshot_id=${encodeURIComponent(fromId)}&to_snapshot_id=${encodeURIComponent(toId)}`
    ),

  restoreSnapshot: (projectId: string, snapshotId: string) =>
    requestJson<Record<string, unknown>>(`/projects/${projectId}/snapshots/${snapshotId}/restore`, {
      method: 'POST',
      body: JSON.stringify({ confirm: true }),
    }),

  listCollaborators: (projectId: string) =>
    requestJson<Record<string, unknown>>(`/projects/${projectId}/collaborators`),

  inviteCollaborator: (projectId: string, payload: { username_or_email: string; role: 'editor' | 'viewer' }) =>
    requestJson<Record<string, unknown>>(`/projects/${projectId}/collaborators`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  revokeCollaborator: (projectId: string, targetUserId: string) =>
    requestJson<Record<string, unknown>>(`/projects/${projectId}/collaborators/${targetUserId}`, {
      method: 'DELETE',
    }),

  crossFileAnalyze: (payload: {
    files: Array<{ path: string; content: string; language_id: string }>;
    entry_point?: string;
    stderr?: string;
    compile_stderr?: string;
  }) => requestJson<Record<string, unknown>>('/debug/cross-file', { method: 'POST', body: JSON.stringify(payload) }),

  startDebugger: (payload: {
    language_id: string;
    entry_file: string;
    source_revision_id: string;
    files: Array<{ path: string; content: string }>;
    breakpoints: Record<string, number[]>;
    stop_on_entry: boolean;
  }) => requestJson<Record<string, unknown>>('/debugger/start', { method: 'POST', body: JSON.stringify(payload) }),

  debuggerCommand: (sessionId: string, payload: { cmd: string; breakpoints?: Record<string, number[]> }) =>
    requestJson<Record<string, unknown>>(`/debugger/${sessionId}/command`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  stopDebugger: (sessionId: string) =>
    requestJson<Record<string, unknown>>(`/debugger/${sessionId}`, { method: 'DELETE' }),

  runProfiler: (payload: {
    language_id: string;
    source_code: string;
    filename: string;
    source_revision_id: string;
    stdin?: string;
  }) => requestJson<Record<string, unknown>>('/profiler/run', { method: 'POST', body: JSON.stringify(payload) }),

  compareProfiler: (payload: {
    language_id: string;
    original_source: string;
    optimized_source: string;
    filename: string;
    stdin?: string;
  }) => requestJson<Record<string, unknown>>('/profiler/compare', { method: 'POST', body: JSON.stringify(payload) }),

  generateEvidenceReport: (payload: {
    language_id: string;
    source_code: string;
    filename: string;
    source_revision_id: string;
    test_cases: VerificationTestCase[];
  }) => requestJson<Record<string, unknown>>('/debug/reports/generate', { method: 'POST', body: JSON.stringify(payload) }),

  runAutonomousDebug: (payload: {
    language_id: string;
    source_code: string;
    filename: string;
    source_revision_id: string;
    test_cases: VerificationTestCase[];
    regression_tests?: VerificationTestCase[];
    max_attempts?: number;
  }) => requestJson<Record<string, unknown>>('/debug/autonomous', { method: 'POST', body: JSON.stringify(payload) }),

  formatCode: (payload: { language_id: string; source_code: string }) =>
    requestJson<{
      formatted_code: string;
      changed?: boolean;
      formatter?: string;
      language_id?: string;
      message?: string;
    }>('/tools/format', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  createShareLink: (projectId: string) =>
    requestJson<{
      share_token?: string;
      share_url?: string;
      url?: string;
      token?: string;
      project_id?: string;
      read_only?: boolean;
      [key: string]: unknown;
    }>(`/projects/${encodeURIComponent(projectId)}/share-link`, {
      method: 'POST',
    }),

  revokeShareLink: (projectId: string) =>
    requestJson<{
      revoked?: boolean;
      status?: string;
      message?: string;
      [key: string]: unknown;
    }>(`/projects/${encodeURIComponent(projectId)}/share-link`, {
      method: 'DELETE',
    }),

  exportProjectZipUrl: (projectId: string): string =>
    `${BASE}/projects/${encodeURIComponent(projectId)}/export-zip`,

  async downloadProjectZip(projectId: string, fallbackName?: string): Promise<void> {
    const token = getAuthToken();
    const url = api.exportProjectZipUrl(projectId);
    const resp = await fetch(url, {
      method: 'GET',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!resp.ok) {
      const text = await resp.text();
      throw new ApiError(resp.status, text, resp.statusText);
    }
    const blob = await resp.blob();
    const disposition = resp.headers.get('Content-Disposition') || '';
    const match = disposition.match(/filename\*?=(?:UTF-8''|")?([^";\n]+)"?/i);
    const safeFallback = `${(fallbackName || `codepilot-${projectId}`).replace(/[^a-zA-Z0-9._-]/g, '_')}.zip`;
    const filename = match?.[1] ? decodeURIComponent(match[1].trim()) : safeFallback;

    const objectUrl = URL.createObjectURL(blob);
    try {
      const a = document.createElement('a');
      a.href = objectUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
    } finally {
      URL.revokeObjectURL(objectUrl);
    }
  },

  listChallenges: () =>
    requestJson<{ challenges: Array<Record<string, unknown>> }>('/challenges'),

  getEntitlements: () => requestJson<EntitlementsResponse>('/entitlements'),

  upgradePlan: (plan: 'free' | 'pro') =>
    requestJson<EntitlementsResponse>('/entitlements/upgrade', {
      method: 'POST',
      body: JSON.stringify({ plan }),
    }),

  uploadWorkspaceFiles: (files: Array<{ filename: string; content: string; language_id?: string }>) =>
    requestJson<{
      uploaded: Array<{ id: string; filename: string; language_id: string; size_bytes: number; created_at: string }>;
      entitlements: EntitlementsResponse;
    }>('/files/upload', {
      method: 'POST',
      body: JSON.stringify({ files }),
    }),

  deleteWorkspaceFile: (itemId: string) =>
    requestJson<{ deleted: boolean; item_id: string; entitlements: EntitlementsResponse }>(
      `/files/${encodeURIComponent(itemId)}`,
      { method: 'DELETE' }
    ),
};

export function extractQuotaError(err: unknown): QuotaExceededDetail | null {
  if (!(err instanceof ApiError)) return null;
  if (err.status !== 402 && err.status !== 413 && err.status !== 429) return null;
  if (!err.body || typeof err.body !== 'object') return null;
  const root = err.body as Record<string, unknown>;
  const detail = (root.detail && typeof root.detail === 'object' ? root.detail : root) as Record<string, unknown>;
  const code = String(detail.error || '');
  if (code === 'QUOTA_EXCEEDED' || code === 'FILE_SIZE_LIMIT_EXCEEDED' || code === 'BURST_RATE_LIMITED') {
    return detail as unknown as QuotaExceededDetail;
  }
  return null;
}

export const exportProjectZipUrl = api.exportProjectZipUrl;
