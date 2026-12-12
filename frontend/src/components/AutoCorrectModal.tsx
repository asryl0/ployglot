import React, { useEffect, useState } from 'react';
import { X, Check, RotateCcw, Play, Loader2, ShieldCheck, AlertTriangle } from 'lucide-react';
import { api } from '../api/client';
import { useIdeStore } from '../store/useIdeStore';

export const AutoCorrectModal: React.FC = () => {
  const {
    showCorrectionModal,
    setShowCorrectionModal,
    correctionResult,
    verifyResult,
    setVerifyResult,
    isVerifying,
    setLoading,
    files,
    activeFileId,
    updateActiveContent,
    setConsoleTab,
    setToastError,
  } = useIdeStore();

  const [expectedStdout, setExpectedStdout] = useState('');
  const [testStdin, setTestStdin] = useState('');
  const [autoLoopRes, setAutoLoopRes] = useState<Record<string, unknown> | null>(null);
  const [runningAutoLoop, setRunningAutoLoop] = useState(false);

  useEffect(() => {
    setAutoLoopRes(null);
  }, [correctionResult?.correction_id, showCorrectionModal]);

  if (!showCorrectionModal || !correctionResult) return null;

  const activeFile = files.find((f) => f.id === activeFileId);

  const handleRunAutonomousLoop = async () => {
    if (!activeFile) return;
    setRunningAutoLoop(true);
    try {
      const testCases = expectedStdout.trim()
        ? [
            {
              name: 'Expected stdout check',
              stdin: testStdin,
              expected_stdout_contains: expectedStdout.trim(),
              expected_exit_code: 0,
            },
          ]
        : [];
      const res = await api.runAutonomousDebug({
        language_id: correctionResult.language_id,
        source_code: correctionResult.original_source,
        filename: activeFile.filename,
        source_revision_id: correctionResult.original_revision_id,
        test_cases: testCases,
        max_attempts: 3,
      });
      setAutoLoopRes(res);
    } catch (err) {
      setToastError(err instanceof Error ? err.message : 'Autonomous loop failed');
    } finally {
      setRunningAutoLoop(false);
    }
  };

  const handleRunVerify = async () => {
    setLoading('isVerifying', true);
    try {
      const testCases = expectedStdout.trim()
        ? [
            {
              name: 'Expected stdout check',
              stdin: testStdin,
              expected_stdout_contains: expectedStdout.trim(),
              expected_exit_code: 0,
            },
          ]
        : [];
      const res = await api.debugVerify({
        correction_id: correctionResult.correction_id,
        language_id: correctionResult.language_id,
        original_source: correctionResult.original_source,
        corrected_source: correctionResult.proposed_source,
        filename: activeFile?.filename,
        proposed_revision_id: correctionResult.proposed_revision_id,
        test_cases: testCases,
      });
      setVerifyResult(res);
      setConsoleTab('tests');
    } catch (err) {
      setToastError(err instanceof Error ? err.message : 'Verification failed');
    } finally {
      setLoading('isVerifying', false);
    }
  };

  const handleAccept = () => {
    updateActiveContent(correctionResult.proposed_source);
    setShowCorrectionModal(false);
  };

  const handleRestoreOriginal = () => {
    updateActiveContent(correctionResult.original_source);
    setShowCorrectionModal(false);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4">
      <div className="flex max-h-[90vh] w-full max-w-4xl flex-col rounded-xl border border-white/[0.12] bg-[#101010]/95 backdrop-blur-xl shadow-2xl overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-white/[0.09] px-5 py-3.5">
          <div>
            <h2 className="text-sm font-semibold text-[#F2F2F2]">
              Verified Auto-Correction Diff ({correctionResult.language_id.toUpperCase()})
            </h2>
            <p className="text-xs text-[#A0A0A0]">
              Provider: {correctionResult.provider_used} · Original rev {correctionResult.original_revision_id.slice(-10)} preserved
            </p>
          </div>
          <button
            onClick={() => setShowCorrectionModal(false)}
            className="rounded-lg p-1 text-[#A0A0A0] hover:bg-white/[0.07] hover:text-[#F2F2F2]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-3.5">
          <div className="rounded-lg border border-white/[0.09] bg-white/[0.025] p-3.5 text-xs text-[#F2F2F2]">
            <div className="font-semibold text-[#F2F2F2] mb-1">Proposed Modification Summary</div>
            <div className="text-[#A0A0A0]">{correctionResult.explanation}</div>
            {correctionResult.notes.map((n, i) => (
              <div key={i} className="mt-1.5 text-[#F59E0B] flex items-center gap-1.5">
                <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                <span>{n}</span>
              </div>
            ))}
          </div>

          {/* Diff Viewer */}
          <div className="rounded-lg border border-white/[0.09] bg-[#080808] overflow-hidden">
            <div className="border-b border-white/[0.08] bg-white/[0.025] px-3.5 py-2 text-[11px] font-medium text-[#A0A0A0]">
              Original vs Proposed Diff ({correctionResult.has_changes ? 'Changes Detected' : 'No Changes'})
            </div>
            <div className="max-h-64 overflow-y-auto font-mono text-xs">
              {correctionResult.diff_lines.map((dl, idx) => (
                <div
                  key={idx}
                  className={`flex px-2.5 py-0.5 ${
                    dl.kind === 'added'
                      ? 'bg-[#10B981]/12 text-[#10B981]'
                      : dl.kind === 'removed'
                      ? 'bg-[#EF4444]/12 text-[#EF4444]'
                      : 'text-[#707070]'
                  }`}
                >
                  <span className="w-8 shrink-0 text-right pr-2 opacity-60 select-none">
                    {dl.old_line ?? ''}
                  </span>
                  <span className="w-8 shrink-0 text-right pr-2 opacity-60 select-none">
                    {dl.new_line ?? ''}
                  </span>
                  <span className="w-4 shrink-0 select-none">
                    {dl.kind === 'added' ? '+' : dl.kind === 'removed' ? '-' : ' '}
                  </span>
                  <span className="whitespace-pre-wrap break-all">{dl.content}</span>
                </div>
              ))}
            </div>
          </div>

          {/* Optional Verification Test Criteria */}
          <div className="rounded-lg border border-white/[0.09] bg-white/[0.025] p-3.5 space-y-2.5">
            <div className="text-xs font-medium text-[#F2F2F2]">
              Real Sandbox Verification Test Criteria (Optional — required for VERIFIED status)
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <input
                value={expectedStdout}
                onChange={(e) => setExpectedStdout(e.target.value)}
                placeholder="Expected stdout substring (e.g. Total passed: 2/3)"
                className="rounded-lg border border-white/[0.1] bg-[#080808] px-3 py-1.5 text-xs font-mono text-[#F2F2F2] placeholder-[#707070] focus:border-white/30 focus:outline-none"
              />
              <input
                value={testStdin}
                onChange={(e) => setTestStdin(e.target.value)}
                placeholder="Optional stdin for test run"
                className="rounded-lg border border-white/[0.1] bg-[#080808] px-3 py-1.5 text-xs font-mono text-[#F2F2F2] placeholder-[#707070] focus:border-white/30 focus:outline-none"
              />
            </div>

            {verifyResult && (
              <div className="mt-2 rounded-lg border border-white/[0.09] bg-[#080808] p-3 text-xs space-y-1">
                <div className="flex items-center gap-2 font-semibold">
                  <ShieldCheck
                    className={`h-4 w-4 ${
                      verifyResult.verification_status === 'VERIFIED'
                        ? 'text-[#10B981]'
                        : verifyResult.verification_status === 'EXECUTED'
                        ? 'text-[#F59E0B]'
                        : 'text-[#EF4444]'
                    }`}
                  />
                  <span className="text-[#F2F2F2]">Status: {verifyResult.verification_status}</span>
                </div>
                <p className="text-[#A0A0A0]">{verifyResult.verdict_explanation}</p>
                {verifyResult.stdout && (
                  <pre className="mt-1 rounded bg-[#101010] p-2 font-mono text-[#10B981] whitespace-pre-wrap">
                    {verifyResult.stdout}
                  </pre>
                )}
                {(verifyResult.stderr || verifyResult.compile_stderr) && (
                  <pre className="mt-1 rounded bg-[#101010] p-2 font-mono text-[#EF4444] whitespace-pre-wrap">
                    {verifyResult.compile_stderr || verifyResult.stderr}
                  </pre>
                )}
              </div>
            )}
            {autoLoopRes && (
              <div className="mt-2 rounded-lg border border-[#10B981]/35 bg-[#080808] p-3 text-xs space-y-1">
                <div className="font-semibold text-[#10B981]">
                  Autonomous Loop: {String(autoLoopRes.final_status)} (Attempts: {String(autoLoopRes.attempts_executed)}/
                  {String(autoLoopRes.max_attempts)})
                </div>
                <div className="font-mono text-[11px] text-[#A0A0A0]">
                  Stages: {((autoLoopRes.stages_completed as string[]) || []).join(' → ')}
                </div>
                <div className="text-[11px] text-[#F59E0B]">
                  Report ID: {String(autoLoopRes.session_id)} (Original code preserved until you click ACCEPT FIX)
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Footer Actions */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/[0.09] bg-[#080808]/60 px-5 py-3">
          <button
            onClick={handleRestoreOriginal}
            className="inline-flex items-center gap-1.5 rounded-lg border border-white/[0.1] bg-white/[0.03] px-3 py-1.5 text-xs font-medium text-[#A0A0A0] hover:border-white/20 hover:text-[#F2F2F2]"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            <span>RESTORE ORIGINAL</span>
          </button>

          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={handleRunAutonomousLoop}
              disabled={runningAutoLoop}
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/[0.12] bg-white/[0.04] px-3 py-1.5 text-xs font-medium text-[#F2F2F2] hover:border-white/25 hover:bg-white/[0.08] disabled:opacity-50"
            >
              {runningAutoLoop ? <Loader2 className="h-3.5 w-3.5 animate-spin text-[#10B981]" /> : <ShieldCheck className="h-3.5 w-3.5 text-[#10B981]" />}
              <span>AUTONOMOUS LOOP</span>
            </button>

            <button
              onClick={handleRunVerify}
              disabled={isVerifying}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#F59E0B]/40 bg-[#F59E0B]/[0.08] px-3 py-1.5 text-xs font-medium text-[#F59E0B] hover:bg-[#F59E0B]/15 disabled:opacity-50"
            >
              {isVerifying ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
              <span>RUN CORRECTED CODE</span>
            </button>

            <button
              onClick={() => setShowCorrectionModal(false)}
              className="rounded-lg border border-[#EF4444]/40 bg-[#EF4444]/[0.08] px-3 py-1.5 text-xs font-medium text-[#EF4444] hover:bg-[#EF4444]/15"
            >
              REJECT FIX
            </button>

            <button
              onClick={handleAccept}
              disabled={!correctionResult.has_changes}
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/25 bg-gradient-to-b from-white/[0.14] to-white/[0.05] px-3.5 py-1.5 text-xs font-semibold text-[#F2F2F2] hover:border-white/40 disabled:opacity-40"
            >
              <Check className="h-3.5 w-3.5 text-[#10B981]" />
              <span>ACCEPT FIX</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
