import React from 'react';
import {
  TerminalSquare,
  AlertCircle,
  BookOpen,
  Bug,
  CheckCircle2,
  Clock,
  Database,
  ShieldAlert,
} from 'lucide-react';
import { useIdeStore, type ConsoleTab } from '../store/useIdeStore';

interface ConsolePanelProps {
  height?: number;
}

export const ConsolePanel: React.FC<ConsolePanelProps> = ({ height = 260 }) => {
  const {
    consoleTab,
    setConsoleTab,
    files,
    activeFileId,
    executionResult,
    howIRead,
    debugResult,
    verifyResult,
    stdin,
    setStdin,
    setFocusBanner,
  } = useIdeStore();

  const activeFile = files.find((f) => f.id === activeFileId);
  const isStaleResult = Boolean(
    executionResult && activeFile && executionResult.source_revision_id !== activeFile.revisionId
  );

  const tabs: { id: ConsoleTab; label: string; icon: React.ReactNode; badge?: number }[] = [
    { id: 'output', label: 'Console & Output', icon: <TerminalSquare className="h-3.5 w-3.5" /> },
    {
      id: 'diagnostics',
      label: 'Diagnostics',
      icon: <AlertCircle className="h-3.5 w-3.5" />,
      badge: debugResult?.issues.length || (executionResult?.error ? 1 : 0),
    },
    { id: 'how_i_read', label: 'How I Read Your Code', icon: <BookOpen className="h-3.5 w-3.5" /> },
    { id: 'ai_debug', label: 'AI Debug', icon: <Bug className="h-3.5 w-3.5" /> },
    { id: 'tests', label: 'Verification & Tests', icon: <CheckCircle2 className="h-3.5 w-3.5" /> },
  ];

  const statusColor = (status?: string) => {
    if (status === 'COMPLETED' || status === 'VERIFIED') return 'text-[#10B981] border-[#10B981]/35 bg-[#10B981]/[0.08]';
    if (status === 'TIMED_OUT' || status === 'EXECUTED') return 'text-[#F59E0B] border-[#F59E0B]/35 bg-[#F59E0B]/[0.08]';
    return 'text-[#EF4444] border-[#EF4444]/35 bg-[#EF4444]/[0.08]';
  };

  return (
    <section
      style={{ height }}
      className="flex shrink-0 flex-col bg-[#101010]/85 backdrop-blur-md"
    >
      {/* Tab bar */}
      <div className="flex items-center justify-between border-b border-white/[0.09] px-2.5">
        <div className="flex items-center gap-1 overflow-x-auto">
          {tabs.map((t) => (
            <button
              key={t.id}
              onClick={() => setConsoleTab(t.id)}
              className={`inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-xs font-medium whitespace-nowrap transition-colors ${
                consoleTab === t.id
                  ? 'border-white/75 text-[#F2F2F2]'
                  : 'border-transparent text-[#707070] hover:text-[#F2F2F2]'
              }`}
            >
              {t.icon}
              <span>{t.label}</span>
              {t.badge ? (
                <span className="rounded bg-[#EF4444]/15 px-1.5 py-0.2 text-[10px] font-semibold text-[#EF4444]">
                  {t.badge}
                </span>
              ) : null}
            </button>
          ))}
        </div>

        {/* Stdin quick input */}
        <div className="hidden lg:flex items-center gap-1.5 pr-2">
          <span className="text-[10px] uppercase tracking-wider text-[#707070]">stdin</span>
          <input
            value={stdin}
            onChange={(e) => setStdin(e.target.value)}
            placeholder="Optional program input..."
            className="w-44 rounded-md border border-white/[0.09] bg-[#080808]/90 px-2.5 py-1 text-xs font-mono text-[#F2F2F2] placeholder-[#707070] focus:border-white/30 focus:outline-none"
          />
        </div>
      </div>

      {/* Tab Body */}
      <div className="flex-1 overflow-y-auto p-3.5 font-mono text-xs">
        {consoleTab === 'output' && (
          <div className="space-y-2.5">
            {!executionResult ? (
              <div className="text-[#A0A0A0]">
                Press <span className="text-[#F2F2F2] font-semibold">Run</span> to execute the current source revision in the isolated backend sandbox.
              </div>
            ) : (
              <>
                <div className="flex flex-wrap items-center gap-2 font-sans text-[11px]">
                  <span className={`rounded-md border px-2 py-0.5 font-medium ${statusColor(executionResult.status)}`}>
                    {executionResult.status}
                  </span>
                  {isStaleResult && (
                    <span className="rounded-md border border-[#F59E0B]/40 bg-[#F59E0B]/[0.08] px-2 py-0.5 font-medium text-[#F59E0B]">
                      STALE — Code edited since this run
                    </span>
                  )}
                  <span className="text-[#707070]">Job: {executionResult.job_id}</span>
                  <span className="text-[#A0A0A0]">Exit: {executionResult.exit_code ?? '—'}</span>
                  <span className="inline-flex items-center gap-1 text-[#A0A0A0]">
                    <Clock className="h-3 w-3" /> {executionResult.duration_ms}ms
                  </span>
                  <span className="rounded-md border border-white/[0.09] bg-white/[0.025] px-2 py-0.5 text-[#A0A0A0]">
                    Trace: {executionResult.trace_mode}
                  </span>
                  {executionResult.sql_dialect && (
                    <span className="inline-flex items-center gap-1 rounded-md border border-white/[0.1] bg-white/[0.03] px-2 py-0.5 text-[#F2F2F2]">
                      <Database className="h-3 w-3 text-[#10B981]" /> Dialect: {executionResult.sql_dialect}
                    </span>
                  )}
                </div>

                {executionResult.compile_stderr && (
                  <div className="rounded-lg border border-[#EF4444]/35 bg-[#080808]/90 p-2.5 text-[#EF4444]">
                    <div className="mb-1 text-[10px] font-sans font-semibold uppercase tracking-wider">Compiler Diagnostics</div>
                    <pre className="whitespace-pre-wrap">{executionResult.compile_stderr}</pre>
                  </div>
                )}

                {executionResult.sql_results && executionResult.sql_results.length > 0 ? (
                  <div className="space-y-3 font-sans">
                    {executionResult.sql_results.map((r) => (
                      <div key={r.statement_index} className="rounded-lg border border-white/[0.09] bg-[#080808]/80 p-2.5">
                        <div className="mb-1.5 flex items-center justify-between text-[11px] text-[#A0A0A0]">
                          <span className="font-mono text-[#F2F2F2]">
                            #{r.statement_index} [{r.statement_type}]
                          </span>
                          <span>
                            {r.error
                              ? 'ERROR'
                              : r.columns.length > 0
                              ? `${r.row_count} row(s)`
                              : `${r.rows_affected} row(s) affected`}
                          </span>
                        </div>
                        {r.error ? (
                          <div className="font-mono text-[#EF4444]">{r.error}</div>
                        ) : r.columns.length > 0 ? (
                          <div className="overflow-x-auto">
                            <table className="w-full border-collapse text-left font-mono text-xs">
                              <thead>
                                <tr className="border-b border-white/[0.1] text-[#A0A0A0]">
                                  {r.columns.map((c, idx) => (
                                    <th key={idx} className="px-2 py-1 font-semibold">
                                      {c}
                                    </th>
                                  ))}
                                </tr>
                              </thead>
                              <tbody>
                                {r.rows.map((row, rIdx) => (
                                  <tr key={rIdx} className="border-b border-white/[0.05]">
                                    {row.map((cell, cIdx) => (
                                      <td key={cIdx} className="px-2 py-1 text-[#F2F2F2]">
                                        {cell === null ? <span className="text-[#707070]">NULL</span> : String(cell)}
                                      </td>
                                    ))}
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        ) : (
                          <div className="text-[#10B981] text-[11px]">Statement executed successfully.</div>
                        )}
                      </div>
                    ))}
                  </div>
                ) : (
                  <>
                    {executionResult.stdout && (
                      <div className="rounded-lg border border-white/[0.09] bg-[#080808]/85 p-3 text-[#F2F2F2]">
                        <div className="mb-1 text-[10px] font-sans font-semibold uppercase tracking-wider text-[#707070]">stdout</div>
                        <pre className="whitespace-pre-wrap">{executionResult.stdout}</pre>
                      </div>
                    )}
                    {executionResult.stderr && (
                      <div className="rounded-lg border border-[#EF4444]/35 bg-[#080808]/85 p-3 text-[#EF4444]">
                        <div className="mb-1 text-[10px] font-sans font-semibold uppercase tracking-wider">stderr</div>
                        <pre className="whitespace-pre-wrap">{executionResult.stderr}</pre>
                      </div>
                    )}
                  </>
                )}

                {executionResult.error && (
                  <div className="rounded-lg border border-[#F59E0B]/35 bg-[#F59E0B]/[0.06] p-2.5 font-sans text-xs text-[#F59E0B]">
                    <strong>{executionResult.error.category}:</strong> {executionResult.error.message}
                    {executionResult.error.recovery_guidance && (
                      <div className="mt-0.5 text-[#F2F2F2]/80">Recovery: {executionResult.error.recovery_guidance}</div>
                    )}
                  </div>
                )}
              </>
            )}
          </div>
        )}

        {consoleTab === 'diagnostics' && (
          <div className="space-y-2.5 font-sans">
            {!executionResult?.error && (!debugResult || debugResult.issues.length === 0) ? (
              <div className="text-[#A0A0A0]">No active diagnostics. Run or Debug your code to inspect issues.</div>
            ) : (
              <>
                {executionResult?.error && (
                  <div className="rounded-lg border border-[#EF4444]/40 bg-white/[0.025] p-3">
                    <div className="flex items-center gap-2 text-[#EF4444] font-semibold">
                      <ShieldAlert className="h-4 w-4" />
                      <span>{executionResult.error.category}</span>
                      {executionResult.error.line_number && (
                        <button
                          onClick={() =>
                            setFocusBanner({
                              lineStart: executionResult.error!.line_number!,
                              lineEnd: executionResult.error!.line_number!,
                              title: executionResult.error!.category,
                              reason: executionResult.error!.message,
                              severity: 'error',
                            })
                          }
                          className="rounded-md border border-[#EF4444]/40 px-2 py-0.5 text-[10px] hover:bg-[#EF4444]/15"
                        >
                          Jump to Line {executionResult.error.line_number}
                        </button>
                      )}
                    </div>
                    <p className="mt-1 text-[#F2F2F2]">{executionResult.error.message}</p>
                    <p className="mt-1 text-[#A0A0A0]">{executionResult.error.recovery_guidance}</p>
                  </div>
                )}

                {debugResult?.issues.map((issue) => (
                  <div key={issue.issue_id} className="rounded-lg border border-white/[0.09] bg-white/[0.025] p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                            issue.severity === 'CONFIRMED_ERROR'
                              ? 'bg-[#EF4444]/15 text-[#EF4444]'
                              : 'bg-[#F59E0B]/15 text-[#F59E0B]'
                          }`}
                        >
                          {issue.severity}
                        </span>
                        <span className="font-semibold text-[#F2F2F2]">{issue.title}</span>
                      </div>
                      {issue.line_start && (
                        <button
                          onClick={() =>
                            setFocusBanner({
                              lineStart: issue.line_start!,
                              lineEnd: issue.line_end || issue.line_start!,
                              title: issue.title,
                              reason: issue.problem_description,
                              severity: issue.severity === 'CONFIRMED_ERROR' ? 'error' : 'stopped',
                            })
                          }
                          className="rounded-md border border-white/[0.12] bg-white/[0.03] px-2 py-0.5 text-[10px] text-[#F2F2F2] hover:border-white/30"
                        >
                          Line {issue.line_start}
                        </button>
                      )}
                    </div>
                    <p className="mt-1.5 text-[#A0A0A0]">{issue.problem_description}</p>
                    <p className="mt-1 text-[#10B981]">Fix hint: {issue.suggested_correction}</p>
                  </div>
                ))}
              </>
            )}
          </div>
        )}

        {consoleTab === 'how_i_read' && (
          <div className="space-y-3 font-sans">
            {!howIRead ? (
              <div className="text-[#A0A0A0]">
                Click <strong className="text-[#F2F2F2]">How I Read Your Code</strong> in the header to inspect the AST & structural breakdown.
              </div>
            ) : (
              <>
                <div className="flex flex-wrap items-center gap-2 text-[11px] text-[#A0A0A0]">
                  {howIRead.summary_lines.map((s, i) => (
                    <span key={i} className="rounded-md border border-white/[0.09] bg-white/[0.025] px-2.5 py-0.5">
                      {s}
                    </span>
                  ))}
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                  {howIRead.sections.map((sec, idx) => (
                    <div key={idx} className="rounded-lg border border-white/[0.09] bg-white/[0.025] p-3">
                      <div className="flex items-center justify-between mb-1.5">
                        <span className="font-semibold text-[#F2F2F2]">{sec.title}</span>
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                            sec.kind === 'observed_fact'
                              ? 'bg-[#10B981]/15 text-[#10B981]'
                              : 'bg-[#F59E0B]/15 text-[#F59E0B]'
                          }`}
                        >
                          {sec.kind === 'observed_fact' ? 'OBSERVED FACT' : 'INFERRED'}
                        </span>
                      </div>
                      <ul className="space-y-1 text-[#A0A0A0] list-disc pl-4">
                        {sec.items.map((item, i) => (
                          <li key={i}>{item}</li>
                        ))}
                      </ul>
                    </div>
                  ))}
                </div>
              </>
            )}
          </div>
        )}

        {consoleTab === 'ai_debug' && (
          <div className="space-y-2.5 font-sans">
            {!debugResult ? (
              <div className="text-[#A0A0A0]">
                Click <strong className="text-[#F59E0B]">Debug</strong> to run grounded analysis with real execution evidence.
              </div>
            ) : (
              <>
                <div className="flex flex-wrap items-center gap-2 text-[11px]">
                  <span className="rounded-md border border-white/[0.1] bg-white/[0.03] px-2.5 py-0.5 text-[#F2F2F2]">
                    Provider: {debugResult.provider_used}
                  </span>
                  <span className="text-[#A0A0A0]">{debugResult.summary}</span>
                </div>
                {debugResult.uncertainty_notes.map((note, idx) => (
                  <div key={idx} className="rounded-lg border border-[#F59E0B]/35 bg-[#F59E0B]/[0.06] p-2.5 text-[11px] text-[#F59E0B]">
                    {note}
                  </div>
                ))}
                {debugResult.issues.map((issue) => (
                  <div key={issue.issue_id} className="rounded-lg border border-white/[0.09] bg-white/[0.025] p-3 space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-[#F2F2F2]">{issue.title}</span>
                      <span className="text-[11px] text-[#707070]">
                        Confidence: {Math.round(issue.confidence * 100)}%
                      </span>
                    </div>
                    <div className="text-[#A0A0A0]">Why: {issue.why_it_occurs}</div>
                    <div className="text-[#10B981]">Suggestion: {issue.suggested_correction}</div>
                    {issue.supporting_evidence.length > 0 && (
                      <div className="font-mono text-[11px] text-[#707070] pt-1 border-t border-white/[0.07]">
                        Evidence: {issue.supporting_evidence.join(' | ')}
                      </div>
                    )}
                  </div>
                ))}
              </>
            )}
          </div>
        )}

        {consoleTab === 'tests' && (
          <div className="space-y-2.5 font-sans">
            {!verifyResult ? (
              <div className="text-[#A0A0A0]">
                Use <strong className="text-[#F2F2F2]">AI Fix</strong> → <strong>Run &amp; Verify</strong> to execute real sandbox verification tests.
              </div>
            ) : (
              <>
                <div className="flex items-center gap-2">
                  <span className={`rounded-md border px-2 py-0.5 text-[11px] font-semibold ${statusColor(verifyResult.verification_status)}`}>
                    {verifyResult.verification_status}
                  </span>
                  <span className="text-[#F2F2F2]">{verifyResult.verdict_explanation}</span>
                </div>
                {verifyResult.test_outcomes.map((o, idx) => (
                  <div key={idx} className="rounded-lg border border-white/[0.09] bg-white/[0.025] p-2.5 flex items-center justify-between">
                    <div>
                      <div className="font-semibold text-[#F2F2F2]">{o.name}</div>
                      <div className="text-[11px] text-[#A0A0A0]">{o.reason}</div>
                    </div>
                    <span className={o.passed ? 'text-[#10B981] font-semibold' : 'text-[#EF4444] font-semibold'}>
                      {o.passed ? 'PASS' : 'FAIL'}
                    </span>
                  </div>
                ))}
              </>
            )}
          </div>
        )}
      </div>
    </section>
  );
};
