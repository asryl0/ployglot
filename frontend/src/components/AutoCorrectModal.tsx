import React, { useState } from 'react';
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

  if (!showCorrectionModal || !correctionResult) return null;

  const activeFile = files.find((f) => f.id === activeFileId);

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
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
      <div className="flex max-h-[90vh] w-full max-w-4xl flex-col rounded border border-[#262A33] bg-[#181B20] shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#262A33] px-4 py-3">
          <div>
            <h2 className="text-sm font-bold text-[#F3F4F6]">
              Verified Auto-Correction Diff ({correctionResult.language_id.toUpperCase()})
            </h2>
            <p className="text-xs text-[#9CA3AF]">
              Provider: {correctionResult.provider_used} · Original rev {correctionResult.original_revision_id.slice(-10)} preserved
            </p>
          </div>
          <button
            onClick={() => setShowCorrectionModal(false)}
            className="rounded p-1 text-[#9CA3AF] hover:bg-[#262A33] hover:text-[#F3F4F6]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-4 space-y-3">
          <div className="rounded border border-[#262A33] bg-[#0F1115] p-3 text-xs text-[#F3F4F6]">
            <div className="font-semibold text-[#10B981] mb-1">Proposed Modification Summary</div>
            <div>{correctionResult.explanation}</div>
            {correctionResult.notes.map((n, i) => (
              <div key={i} className="mt-1.5 text-[#F59E0B] flex items-center gap-1.5">
                <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                <span>{n}</span>
              </div>
            ))}
          </div>

          {/* Diff Viewer */}
          <div className="rounded border border-[#262A33] bg-[#121212] overflow-hidden">
            <div className="border-b border-[#262A33] bg-[#181B20] px-3 py-1.5 text-[11px] font-semibold text-[#9CA3AF]">
              Original vs Proposed Diff ({correctionResult.has_changes ? 'Changes Detected' : 'No Changes'})
            </div>
            <div className="max-h-64 overflow-y-auto font-mono text-xs">
              {correctionResult.diff_lines.map((dl, idx) => (
                <div
                  key={idx}
                  className={`flex px-2 py-0.5 ${
                    dl.kind === 'added'
                      ? 'bg-[#10B981]/15 text-[#10B981]'
                      : dl.kind === 'removed'
                      ? 'bg-[#EF4444]/15 text-[#EF4444]'
                      : 'text-[#9CA3AF]'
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
          <div className="rounded border border-[#262A33] bg-[#0F1115] p-3 space-y-2">
            <div className="text-xs font-semibold text-[#F3F4F6]">
              Real Sandbox Verification Test Criteria (Optional — required for VERIFIED status)
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <input
                value={expectedStdout}
                onChange={(e) => setExpectedStdout(e.target.value)}
                placeholder="Expected stdout substring (e.g. Total passed: 2/3)"
                className="rounded border border-[#262A33] bg-[#181B20] px-2.5 py-1.5 text-xs font-mono text-[#F3F4F6] focus:border-[#10B981] focus:outline-none"
              />
              <input
                value={testStdin}
                onChange={(e) => setTestStdin(e.target.value)}
                placeholder="Optional stdin for test run"
                className="rounded border border-[#262A33] bg-[#181B20] px-2.5 py-1.5 text-xs font-mono text-[#F3F4F6] focus:border-[#10B981] focus:outline-none"
              />
            </div>

            {verifyResult && (
              <div className="mt-2 rounded border border-[#262A33] bg-[#121212] p-2.5 text-xs space-y-1">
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
                  <span className="text-[#F3F4F6]">Status: {verifyResult.verification_status}</span>
                </div>
                <p className="text-[#9CA3AF]">{verifyResult.verdict_explanation}</p>
                {verifyResult.stdout && (
                  <pre className="mt-1 rounded bg-[#0F1115] p-2 font-mono text-[#10B981] whitespace-pre-wrap">
                    {verifyResult.stdout}
                  </pre>
                )}
                {(verifyResult.stderr || verifyResult.compile_stderr) && (
                  <pre className="mt-1 rounded bg-[#0F1115] p-2 font-mono text-[#EF4444] whitespace-pre-wrap">
                    {verifyResult.compile_stderr || verifyResult.stderr}
                  </pre>
                )}
              </div>
            )}
          </div>
        </div>

        {/* Footer Actions */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#262A33] px-4 py-3">
          <button
            onClick={handleRestoreOriginal}
            className="inline-flex items-center gap-1.5 rounded border border-[#262A33] bg-[#0F1115] px-3 py-1.5 text-xs font-medium text-[#9CA3AF] hover:text-[#F3F4F6]"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            <span>RESTORE ORIGINAL</span>
          </button>

          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={handleRunVerify}
              disabled={isVerifying}
              className="inline-flex items-center gap-1.5 rounded border border-[#F59E0B] bg-[#F59E0B]/15 px-3 py-1.5 text-xs font-semibold text-[#F59E0B] hover:bg-[#F59E0B]/25 disabled:opacity-50"
            >
              {isVerifying ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
              <span>RUN CORRECTED CODE</span>
            </button>

            <button
              onClick={() => setShowCorrectionModal(false)}
              className="rounded border border-[#EF4444]/60 bg-[#EF4444]/10 px-3 py-1.5 text-xs font-semibold text-[#EF4444] hover:bg-[#EF4444]/20"
            >
              REJECT FIX
            </button>

            <button
              onClick={handleAccept}
              disabled={!correctionResult.has_changes}
              className="inline-flex items-center gap-1.5 rounded bg-[#10B981] px-3 py-1.5 text-xs font-semibold text-[#0F1115] hover:bg-[#0EA472] disabled:opacity-40"
            >
              <Check className="h-3.5 w-3.5" />
              <span>ACCEPT FIX</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
