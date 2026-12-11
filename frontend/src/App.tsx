import React, { useEffect, useCallback, useState } from 'react';
import { api } from './api/client';
import { useIdeStore } from './store/useIdeStore';
import { TopHeader } from './components/TopHeader';
import { FileExplorer } from './components/FileExplorer';
import { CodeEditor } from './components/CodeEditor';
import { ConsolePanel } from './components/ConsolePanel';
import { AutoCorrectModal } from './components/AutoCorrectModal';
import { AdvancedWorkspaceModal } from './components/AdvancedWorkspaceModal';
import { FlowchartView } from './components/FlowchartView';
import { X, AlertCircle } from 'lucide-react';

export const App: React.FC = () => {
  const {
    view,
    setView,
    files,
    activeFileId,
    stdin,
    executionResult,
    toastError,
    setToastError,
    setHealth,
    setLanguages,
    setExecutionResult,
    setDetection,
    setHowIRead,
    setDebugResult,
    setCorrectionResult,
    setFlowchart,
    setConsoleTab,
    setShowCorrectionModal,
    setLoading,
    saveActiveFile,
  } = useIdeStore();

  const activeFile = files.find((f) => f.id === activeFileId) || files[0];
  const [consoleHeight, setConsoleHeight] = useState(260);
  const [showHubModal, setShowHubModal] = useState(false);

  const startResize = (e: React.MouseEvent) => {
    e.preventDefault();
    const startY = e.clientY;
    const startH = consoleHeight;
    const onMove = (ev: MouseEvent) => {
      const next = Math.max(140, Math.min(540, startH + (startY - ev.clientY)));
      setConsoleHeight(next);
    };
    const onUp = () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
  };

  // Initial load: health + authoritative 12-language registry
  useEffect(() => {
    Promise.all([api.getHealth(), api.getLanguages()])
      .then(([h, langs]) => {
        setHealth(h);
        setLanguages(langs.languages);
      })
      .catch((err) => {
        setToastError(`Backend connection error: ${err instanceof Error ? err.message : String(err)}`);
      });
  }, [setHealth, setLanguages, setToastError]);

  // Debounced advisory language detection whenever source changes
  useEffect(() => {
    if (!activeFile || !activeFile.content.trim()) return;
    const timer = setTimeout(() => {
      api
        .detectLanguage({
          language_id: activeFile.languageId,
          source_code: activeFile.content,
          filename: activeFile.filename,
          source_revision_id: activeFile.revisionId,
        })
        .then((det) => setDetection(det))
        .catch(() => {
          /* advisory only */
        });
    }, 650);
    return () => clearTimeout(timer);
  }, [activeFile?.id, activeFile?.content, activeFile?.languageId, activeFile?.revisionId, setDetection]);

  const handleRun = useCallback(async () => {
    if (!activeFile) return;
    setLoading('isRunning', true);
    setConsoleTab('output');
    setToastError(null);
    try {
      const res = await api.runAndPoll({
        language_id: activeFile.languageId,
        source_code: activeFile.content,
        filename: activeFile.filename,
        source_revision_id: activeFile.revisionId,
        stdin,
        enable_trace: true,
      });
      setExecutionResult(res);
    } catch (err) {
      setToastError(err instanceof Error ? err.message : 'Execution failed');
    } finally {
      setLoading('isRunning', false);
    }
  }, [activeFile, stdin, setExecutionResult, setConsoleTab, setLoading, setToastError]);

  // Keyboard shortcuts: Ctrl+S to save, Ctrl+Enter to Run
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
        e.preventDefault();
        saveActiveFile();
      } else if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
        e.preventDefault();
        void handleRun();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [saveActiveFile, handleRun]);

  const handleHowIRead = useCallback(async () => {
    if (!activeFile) return;
    setLoading('isAnalyzing', true);
    setConsoleTab('how_i_read');
    try {
      const rep = await api.analyzeCode({
        language_id: activeFile.languageId,
        source_code: activeFile.content,
        filename: activeFile.filename,
        source_revision_id: activeFile.revisionId,
      });
      setHowIRead(rep);
      setDetection(rep.detection);
    } catch (err) {
      setToastError(err instanceof Error ? err.message : 'Code analysis failed');
    } finally {
      setLoading('isAnalyzing', false);
    }
  }, [activeFile, setHowIRead, setDetection, setConsoleTab, setLoading, setToastError]);

  const buildEvidence = () => {
    if (!executionResult || executionResult.source_revision_id !== activeFile?.revisionId) {
      return null;
    }
    return {
      job_id: executionResult.job_id,
      status: executionResult.status,
      compile_stderr: executionResult.compile_stderr,
      stdout: executionResult.stdout,
      stderr: executionResult.stderr,
      exit_code: executionResult.exit_code,
      error_category: executionResult.error_category,
    };
  };

  const handleDebug = useCallback(async () => {
    if (!activeFile) return;
    setLoading('isDebugging', true);
    setConsoleTab('ai_debug');
    try {
      const res = await api.debugAnalyze({
        language_id: activeFile.languageId,
        source_code: activeFile.content,
        filename: activeFile.filename,
        source_revision_id: activeFile.revisionId,
        execution_evidence: buildEvidence(),
      });
      setDebugResult(res);
    } catch (err) {
      setToastError(err instanceof Error ? err.message : 'Debug analysis failed');
    } finally {
      setLoading('isDebugging', false);
    }
  }, [activeFile, executionResult, setDebugResult, setConsoleTab, setLoading, setToastError]);

  const handleAiFix = useCallback(async () => {
    if (!activeFile) return;
    setLoading('isCorrecting', true);
    try {
      const res = await api.debugCorrect({
        language_id: activeFile.languageId,
        source_code: activeFile.content,
        filename: activeFile.filename,
        source_revision_id: activeFile.revisionId,
        execution_evidence: buildEvidence(),
      });
      setCorrectionResult(res);
      setShowCorrectionModal(true);
    } catch (err) {
      setToastError(err instanceof Error ? err.message : 'Auto-correction failed');
    } finally {
      setLoading('isCorrecting', false);
    }
  }, [activeFile, executionResult, setCorrectionResult, setShowCorrectionModal, setLoading, setToastError]);

  const handleGenerateFlowchart = useCallback(
    async (navigate: boolean) => {
      if (!activeFile) return;
      setLoading('isGeneratingFlowchart', true);
      try {
        const fc = await api.generateFlowchart({
          language_id: activeFile.languageId,
          source_code: activeFile.content,
          source_file_id: activeFile.id,
          source_revision_id: activeFile.revisionId,
          filename: activeFile.filename,
          execution_job_id: executionResult?.job_id || null,
        });
        setFlowchart(fc);
        if (navigate) setView('flowchart');
      } catch (err) {
        setToastError(err instanceof Error ? err.message : 'Flowchart generation failed');
      } finally {
        setLoading('isGeneratingFlowchart', false);
      }
    },
    [activeFile, executionResult, setFlowchart, setView, setLoading, setToastError]
  );

  if (view === 'flowchart') {
    return <FlowchartView onRefreshFlowchart={() => handleGenerateFlowchart(false)} />;
  }

  return (
    <div className="flex h-screen flex-col bg-[#0F1115] text-[#F3F4F6] overflow-hidden">
      <TopHeader
        onRun={handleRun}
        onHowIRead={handleHowIRead}
        onDebug={handleDebug}
        onAiFix={handleAiFix}
        onOpenFlowchart={() => handleGenerateFlowchart(true)}
        onOpenHub={() => setShowHubModal(true)}
      />

      {toastError && (
        <div className="flex items-center justify-between gap-2 border-b border-[#EF4444]/50 bg-[#EF4444]/15 px-3 py-1.5 text-xs text-[#EF4444]">
          <div className="flex items-center gap-2">
            <AlertCircle className="h-3.5 w-3.5 shrink-0" />
            <span>{toastError}</span>
          </div>
          <button onClick={() => setToastError(null)} className="rounded p-0.5 hover:bg-black/20">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      <div className="flex flex-1 min-h-0">
        <FileExplorer />
        <main className="flex flex-1 flex-col min-w-0 min-h-0">
          <CodeEditor />
          <div
            onMouseDown={startResize}
            title="Drag to resize console"
            className="h-1.5 cursor-row-resize bg-[#181B20] hover:bg-[#10B981]/50 border-t border-[#262A33] transition-colors"
          />
          <ConsolePanel height={consoleHeight} />
        </main>
      </div>

      <AutoCorrectModal />
      <AdvancedWorkspaceModal open={showHubModal} onClose={() => setShowHubModal(false)} />
    </div>
  );
};

export default App;
