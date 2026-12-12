export type AvailabilityStatus = 'AVAILABLE' | 'UNAVAILABLE';

export interface LanguageSpec {
  id: string;
  display_name: string;
  extensions: string[];
  default_filename: string;
  monaco_language: string;
  runtime_name: string;
  availability: AvailabilityStatus;
  availability_detail: string;
  version: string | null;
  compilation_strategy: string;
  execution_strategy: string;
  input_handling: string;
  timeout_sec: number;
  compile_timeout_sec: number;
  memory_limit_mb: number;
  output_limit_bytes: number;
  error_classification: string;
  analysis_adapter: string;
  dialect: string | null;
  supports_line_trace: boolean;
}

export interface LanguagesResponse {
  languages: LanguageSpec[];
  available_count: number;
  total_count: number;
  sandbox_mode: string;
}

export interface HealthResponse {
  status: string;
  service: string;
  sandbox_mode: string;
  docker_daemon_available: boolean;
  sandbox_warning: string | null;
  active_jobs: number;
  ai_provider: string;
  external_ai_configured: boolean;
  languages_available: string[];
  languages_unavailable: string[];
}

export interface FileValidateResponse {
  valid: boolean;
  sanitized_filename: string;
  extension: string;
  size_bytes: number;
  associated_language_id: string | null;
  language_mismatch: boolean;
  error_category: string | null;
  message: string;
  warnings: string[];
}

export type JobState =
  | 'QUEUED'
  | 'VALIDATING'
  | 'COMPILING'
  | 'RUNNING'
  | 'COMPLETED'
  | 'FAILED'
  | 'TIMED_OUT'
  | 'CANCELLED';

export type TraceMode = 'RUNTIME_OBSERVED' | 'INFERRED_EXECUTION' | 'STATIC_ANALYSIS';

export interface StructuredError {
  category: string;
  message: string;
  job_id?: string | null;
  diagnostics: string[];
  line_number?: number | null;
  recovery_guidance: string;
}

export interface SqlStatementResult {
  statement_index: number;
  statement: string;
  statement_type: string;
  columns: string[];
  rows: unknown[][];
  row_count: number;
  rows_affected: number;
  error: string | null;
}

export interface TraceEvent {
  step: number;
  event_type: string;
  line: number;
  function_name: string;
  locals_preview: Record<string, string>;
}

export interface ExecutionResultResponse {
  job_id: string;
  source_revision_id: string;
  language_id: string;
  filename: string;
  status: JobState;
  compilation_status: string;
  runtime_status: string;
  compile_stdout: string;
  compile_stderr: string;
  stdout: string;
  stderr: string;
  exit_code: number | null;
  duration_ms: number;
  compile_duration_ms: number;
  output_truncated: boolean;
  sandbox_mode: string;
  error_category: string | null;
  error: StructuredError | null;
  sql_results: SqlStatementResult[] | null;
  sql_dialect: string | null;
  trace_mode: TraceMode;
  trace_events: TraceEvent[];
  executed_lines: number[];
  error_lines: number[];
  stopped_lines: number[];
  submitted_at: string;
  completed_at: string | null;
}

export interface DetectionAlternative {
  language_id: string;
  confidence: number;
  evidence: string[];
}

export interface LanguageDetectionResult {
  detected_language_id: string;
  confidence: number;
  evidence: string[];
  alternatives: DetectionAlternative[];
  selected_language_id: string;
  mismatch: boolean;
  advisory_message: string;
}

export interface HowIReadSection {
  title: string;
  kind: 'observed_fact' | 'inferred_behavior';
  items: string[];
}

export interface IntelligenceAnalyzeResponse {
  source_revision_id: string;
  detection: LanguageDetectionResult;
  program_purpose: string;
  purpose_is_inferred: boolean;
  sections: HowIReadSection[];
  summary_lines: string[];
}

export interface DiagnosticIssue {
  issue_id: string;
  title: string;
  category: string;
  severity: 'CONFIRMED_ERROR' | 'STRONGLY_SUSPECTED' | 'POTENTIAL_RISK' | 'IMPROVEMENT_SUGGESTION';
  confidence: number;
  line_start: number | null;
  line_end: number | null;
  problem_description: string;
  why_it_occurs: string;
  expected_behavior: string;
  suggested_correction: string;
  supporting_evidence: string[];
  verification_status: string;
}

export interface DebugAnalyzeResponse {
  source_revision_id: string;
  language_id: string;
  provider_used: string;
  external_ai_configured: boolean;
  summary: string;
  issues: DiagnosticIssue[];
  uncertainty_notes: string[];
}

export interface DiffLine {
  kind: 'context' | 'added' | 'removed';
  old_line: number | null;
  new_line: number | null;
  content: string;
}

export interface DebugCorrectResponse {
  correction_id: string;
  original_revision_id: string;
  proposed_revision_id: string;
  language_id: string;
  provider_used: string;
  original_source: string;
  proposed_source: string;
  has_changes: boolean;
  diff_unified: string;
  diff_lines: DiffLine[];
  explanation: string;
  associated_issues: DiagnosticIssue[];
  verification_status: string;
  validation_errors: string[];
  notes: string[];
}

export interface VerificationTestCase {
  name: string;
  stdin: string;
  expected_stdout_contains: string | null;
  expected_exit_code: number;
}

export interface VerificationTestOutcome {
  name: string;
  passed: boolean;
  expected_exit_code: number;
  actual_exit_code: number | null;
  expected_stdout_contains: string | null;
  actual_stdout: string;
  actual_stderr: string;
  job_id: string | null;
  reason: string;
}

export interface DebugVerifyResponse {
  correction_id: string | null;
  proposed_revision_id: string;
  language_id: string;
  verification_status: string;
  compilation_passed: boolean;
  execution_passed: boolean;
  tests_executed: number;
  tests_passed: number;
  job_id: string | null;
  stdout: string;
  stderr: string;
  compile_stderr: string;
  exit_code: number | null;
  test_outcomes: VerificationTestOutcome[];
  verdict_explanation: string;
}

export type FlowchartNodeState = 'BROKEN_DOWN' | 'RUNNING' | 'STOPPED' | 'ERROR' | 'WARNING';

export interface FlowchartNodeData {
  id: string;
  source_file_id: string;
  source_revision_id: string;
  node_type: string;
  label: string;
  funny_caption: string;
  code_snippet: string;
  line_start: number;
  line_end: number;
  block_name: string;
  variables: string[];
  state: FlowchartNodeState;
  evidence_source: string;
  confidence: number;
  hit_count: number;
  error_message: string | null;
  position_x: number;
  position_y: number;
}

export interface FlowchartEdgeData {
  id: string;
  source: string;
  target: string;
  label: string;
  edge_kind: string;
}

export interface FlowchartGenerateResponse {
  analysis_id: string;
  source_file_id: string;
  source_revision_id: string;
  language_id: string;
  representation_mode: TraceMode;
  trace_revision_matches: boolean;
  stale_trace_warning: string | null;
  nodes: FlowchartNodeData[];
  edges: FlowchartEdgeData[];
  summary: string;
}

export type QuotaStatus = 'healthy' | 'warning' | 'exhausted';

export interface QuotaMetric {
  used: number;
  limit: number | null;
  remaining: number | null;
  status: QuotaStatus;
}

export interface EntitlementsResponse {
  plan: 'free' | 'pro';
  subject_type: 'user' | 'guest';
  resets_at_utc: string;
  limits: {
    max_active_files: number;
    max_file_size_bytes: number;
    ai_debug_daily: number;
    executions_daily: number;
    flowcharts_daily: number | null;
    burst_rpm: number;
  };
  quotas: {
    active_files: QuotaMetric;
    ai_debug_daily: QuotaMetric;
    executions_daily: QuotaMetric;
    flowcharts_daily: QuotaMetric;
  };
}

export interface QuotaExceededDetail {
  error: 'QUOTA_EXCEEDED' | 'FILE_SIZE_LIMIT_EXCEEDED' | 'BURST_RATE_LIMITED' | 'PLAN_OVERVIEW';
  resource?: string;
  plan: 'free' | 'pro';
  used?: number;
  limit?: number | null;
  remaining_slots?: number;
  requested?: number;
  size_bytes?: number;
  limit_bytes?: number;
  retry_after_sec?: number;
  resets_at_utc?: string;
  upgrade_required?: boolean;
  message: string;
}
