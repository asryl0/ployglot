import type {
  DebugAnalyzeResponse,
  DebugCorrectResponse,
  DebugVerifyResponse,
  ExecutionResultResponse,
  FileValidateResponse,
  FlowchartGenerateResponse,
  HealthResponse,
  IntelligenceAnalyzeResponse,
  LanguageDetectionResult,
  LanguagesResponse,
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

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getAuthToken();
  const headers: Record<string, string> = {
    ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...((init?.headers as Record<string, string>) || {}),
  };
  const resp = await fetch(`${BASE}${path}`, {
    ...init,
    headers,
  });
  if (!resp.ok) {
    const text = await resp.text();
    throw new Error(`API ${resp.status}: ${text || resp.statusText}`);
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
    return api.getExecutionResult(sub.job_id);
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
};
