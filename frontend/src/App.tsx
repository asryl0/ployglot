import React, { useEffect, useCallback, useState } from 'react';
import { api, ApiError, extractQuotaError, getAuthToken, setAuthToken } from './api/client';
import { useIdeStore } from './store/useIdeStore';
import { TopHeader } from './components/TopHeader';
import { FileExplorer } from './components/FileExplorer';
import { CodeEditor } from './components/CodeEditor';
import { ConsolePanel } from './components/ConsolePanel';
import { AutoCorrectModal } from './components/AutoCorrectModal';
import { AdvancedWorkspaceModal } from './components/AdvancedWorkspaceModal';
import { LimitReachedModal } from './components/LimitReachedModal';
import { FlowchartView } from './components/FlowchartView';
import { CommandPalette } from './components/CommandPalette';
import { LiquidGlassPage } from './components/LiquidGlassPage';
import { SignInPage, SignUpPage } from './components/AuthPages';
import { X, AlertCircle, AlertTriangle, Loader2 } from 'lucide-react';

function parseRevisionConflict(err: unknown): { currentRevisionId: string; currentContent: string } | null {
  let payload: unknown = null;
  if (err instanceof ApiError && err.status === 409) {
    payload = err.body;
  } else if (err instanceof Error && err.message.startsWith('API 409:')) {
    const raw = err.message.slice('API 409:'.length).trim();
    try {
      payload = JSON.parse(raw);
    } catch {
      payload = null;
    }
  }
  if (!payload || typeof payload !== 'object') return null;
  const root = payload as Record<string, unknown>;
  const detail = (root.detail && typeof root.detail === 'object' ? root.detail : root) as Record<string, unknown>;
  if (detail.error === 'REVISION_CONFLICT') {
    return {
      currentRevisionId: String(detail.current_revision_id ?? ''),
      currentContent: String(detail.current_content ?? ''),
    };
  }
  return null;
}

const IdeWorkspace: React.FC = () => {
  const {
    view,
    setView,
    files,
    activeFileId,
    activeProjectId,
    conflictState,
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
    updateActiveContent,
    setSaveStatus,
    setConflictState,
    setOnlineCollaborators,
    updateFileRevision,
    setEntitlements,
    setLimitModal,
    setAuthUser,
    setActiveProject,
    authErrorBanner,
    setAuthErrorBanner,
  } = useIdeStore();

  const activeFile = files.find((f) => f.id === activeFileId) || files[0];
  const [consoleHeight, setConsoleHeight] = useState(260);
  const [showHubModal, setShowHubModal] = useState(false);
  const [showCommandPalette, setShowCommandPalette] = useState(false);
  const [isFormatting, setIsFormatting] = useState(false);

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

  const refreshEntitlements = useCallback(() => {
    api
      .getEntitlements()
      .then((ent) => setEntitlements(ent))
      .catch(() => {
        /* non-fatal */
      });
  }, [setEntitlements]);

  // Initial load: health + authoritative 12-language registry + entitlements
  useEffect(() => {
    Promise.all([api.getHealth(), api.getLanguages()])
      .then(([h, langs]) => {
        setHealth(h);
        setLanguages(langs.languages);
      })
      .catch((err) => {
        setToastError(`Backend connection error: ${err instanceof Error ? err.message : String(err)}`);
      });
    refreshEntitlements();
  }, [setHealth, setLanguages, setToastError, refreshEntitlements]);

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
  }, [activeFile?.id, activeFile?.filename, activeFile?.content, activeFile?.languageId, activeFile?.revisionId, setDetection]);

  const handleLogout = useCallback(() => {
    void api.logout().catch(() => {});
    setAuthToken(null);
    setAuthUser(null);
    setActiveProject(null, null);
    setOnlineCollaborators([]);
    setAuthErrorBanner(null);
    setView('login');
  }, [setAuthUser, setActiveProject, setOnlineCollaborators, setAuthErrorBanner, setView]);

  const handleUnauthorized = useCallback(
    (err: unknown): boolean => {
      if (err instanceof ApiError && err.status === 401) {
        setAuthToken(null);
        setAuthUser(null);
        setActiveProject(null, null);
        setOnlineCollaborators([]);
        setView('login');
        return true;
      }
      return false;
    },
    [setAuthUser, setActiveProject, setOnlineCollaborators, setView]
  );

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
      refreshEntitlements();
    } catch (err) {
      if (handleUnauthorized(err)) return;
      const qErr = extractQuotaError(err);
      if (qErr) {
        setLimitModal(qErr);
        refreshEntitlements();
      } else {
        setToastError(err instanceof Error ? err.message : 'Execution failed');
      }
    } finally {
      setLoading('isRunning', false);
    }
  }, [activeFile, stdin, setExecutionResult, setConsoleTab, setLoading, setToastError, setLimitModal, refreshEntitlements, handleUnauthorized]);

  // Persistent project file save helper (used by debounced autosave and Ctrl+S)
  const persistActiveFileToProject = useCallback(
    async (opts?: { expectedRevisionOverride?: string; contentOverride?: string; pathOverride?: string }) => {
      if (!activeProjectId || !activeFile) return;
      const targetPath = opts?.pathOverride ?? activeFile.filename;
      const targetContent = opts?.contentOverride ?? activeFile.content;
      const expectedRev = opts?.expectedRevisionOverride ?? activeFile.serverRevisionId;

      setSaveStatus('saving');
      try {
        const res = await api.saveProjectFile(activeProjectId, {
          path: targetPath,
          content: targetContent,
          language_id: activeFile.languageId,
          expected_revision_id: expectedRev,
        });
        if (res && typeof res.revision_id === 'string' && res.revision_id) {
          updateFileRevision(activeFile.id, res.revision_id);
        }
        saveActiveFile();
        setConflictState(null);
        setSaveStatus('saved');
      } catch (err) {
        const conflict = parseRevisionConflict(err);
        if (conflict) {
          setConflictState({
            path: targetPath,
            serverRevisionId: conflict.currentRevisionId,
            serverContent: conflict.currentContent,
            localContent: targetContent,
          });
          setSaveStatus('failed');
        } else {
          // LocalStorage draft remains preserved by useIdeStore
          setSaveStatus('failed');
        }
      }
    },
    [activeProjectId, activeFile, setSaveStatus, updateFileRevision, saveActiveFile, setConflictState]
  );

  // Debounced autosave (1800ms) when editing a persistent project file
  useEffect(() => {
    if (!activeProjectId || !activeFile || !activeFile.dirty || conflictState) return;
    const timer = setTimeout(() => {
      void persistActiveFileToProject();
    }, 1800);
    return () => clearTimeout(timer);
  }, [activeProjectId, activeFile?.id, activeFile?.content, activeFile?.dirty, conflictState, persistActiveFileToProject]);

  // Live Presence WebSocket for persistent project collaboration
  useEffect(() => {
    const token = getAuthToken();
    if (!activeProjectId || !token) {
      setOnlineCollaborators([]);
      return;
    }

    const wsProto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${wsProto}//${window.location.host}/api/projects/${activeProjectId}/ws`;
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(wsUrl);
      ws.onopen = () => {
        ws?.send(JSON.stringify({ type: 'auth', token }));
      };
      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(String(event.data)) as {
            type?: string;
            users?: Array<{ username?: string; role?: string }>;
          };
          if (msg.type === 'presence' && Array.isArray(msg.users)) {
            setOnlineCollaborators(
              msg.users.map((u) => ({
                username: String(u.username || 'unknown'),
                role: String(u.role || 'viewer'),
              }))
            );
          }
        } catch {
          /* ignore malformed frames */
        }
      };
      ws.onerror = () => {
        /* non-fatal; presence updates resume on next reconnect */
      };
    } catch {
      /* ignore WebSocket init failures */
    }

    return () => {
      if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
        ws.close();
      }
      setOnlineCollaborators([]);
    };
  }, [activeProjectId, setOnlineCollaborators]);

  const handleUseServerVersion = useCallback(() => {
    if (!conflictState || !activeFile) return;
    updateActiveContent(conflictState.serverContent);
    if (conflictState.serverRevisionId) {
      updateFileRevision(activeFile.id, conflictState.serverRevisionId);
    }
    saveActiveFile();
    setConflictState(null);
    setSaveStatus('saved');
  }, [conflictState, activeFile, updateActiveContent, updateFileRevision, saveActiveFile, setConflictState, setSaveStatus]);

  const handleForceSaveMyVersion = useCallback(async () => {
    if (!conflictState || !activeProjectId || !activeFile) return;
    await persistActiveFileToProject({
      pathOverride: conflictState.path,
      contentOverride: conflictState.localContent,
      expectedRevisionOverride: conflictState.serverRevisionId || undefined,
    });
  }, [conflictState, activeProjectId, activeFile, persistActiveFileToProject]);

  const handleSaveFile = useCallback(() => {
    saveActiveFile();
    if (activeProjectId) {
      void persistActiveFileToProject();
    }
  }, [saveActiveFile, activeProjectId, persistActiveFileToProject]);

  const handleFormatActiveFile = useCallback(async () => {
    if (!activeFile || isFormatting) return;
    setIsFormatting(true);
    setToastError(null);
    try {
      const res = await api.formatCode({
        language_id: activeFile.languageId,
        source_code: activeFile.content,
      });
      if (typeof res.formatted_code === 'string') {
        updateActiveContent(res.formatted_code);
      }
    } catch (err) {
      setToastError(err instanceof Error ? err.message : 'Code formatting failed');
    } finally {
      setIsFormatting(false);
    }
  }, [activeFile, isFormatting, updateActiveContent, setToastError]);

  // Keyboard shortcuts: Ctrl+K / Ctrl+Shift+P Command Palette, Ctrl+S Save, Ctrl+Enter Run
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const mod = e.ctrlKey || e.metaKey;
      if (mod && !e.shiftKey && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setShowCommandPalette((prev) => !prev);
      } else if (mod && e.shiftKey && e.key.toLowerCase() === 'p') {
        e.preventDefault();
        setShowCommandPalette(true);
      } else if (e.key === 'Escape' && showCommandPalette) {
        e.preventDefault();
        setShowCommandPalette(false);
      } else if (mod && e.key.toLowerCase() === 's') {
        e.preventDefault();
        handleSaveFile();
      } else if (mod && e.key === 'Enter') {
        e.preventDefault();
        void handleRun();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [showCommandPalette, handleSaveFile, handleRun]);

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
      if (handleUnauthorized(err)) return;
      setToastError(err instanceof Error ? err.message : 'Code analysis failed');
    } finally {
      setLoading('isAnalyzing', false);
    }
  }, [activeFile, setHowIRead, setDetection, setConsoleTab, setLoading, setToastError, handleUnauthorized]);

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
      refreshEntitlements();
    } catch (err) {
      if (handleUnauthorized(err)) return;
      const qErr = extractQuotaError(err);
      if (qErr) {
        setLimitModal(qErr);
        refreshEntitlements();
      } else {
        setToastError(err instanceof Error ? err.message : 'Debug analysis failed');
      }
    } finally {
      setLoading('isDebugging', false);
    }
  }, [activeFile, executionResult, setDebugResult, setConsoleTab, setLoading, setToastError, setLimitModal, refreshEntitlements, handleUnauthorized]);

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
      refreshEntitlements();
    } catch (err) {
      if (handleUnauthorized(err)) return;
      const qErr = extractQuotaError(err);
      if (qErr) {
        setLimitModal(qErr);
        refreshEntitlements();
      } else {
        setToastError(err instanceof Error ? err.message : 'Auto-correction failed');
      }
    } finally {
      setLoading('isCorrecting', false);
    }
  }, [activeFile, executionResult, setCorrectionResult, setShowCorrectionModal, setLoading, setToastError, setLimitModal, refreshEntitlements, handleUnauthorized]);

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
        refreshEntitlements();
        if (navigate) setView('flowchart');
      } catch (err) {
        if (handleUnauthorized(err)) return;
        const qErr = extractQuotaError(err);
        if (qErr) {
          setLimitModal(qErr);
          refreshEntitlements();
        } else {
          setToastError(err instanceof Error ? err.message : 'Flowchart generation failed');
        }
      } finally {
        setLoading('isGeneratingFlowchart', false);
      }
    },
    [activeFile, executionResult, setFlowchart, setView, setLoading, setToastError, setLimitModal, refreshEntitlements, handleUnauthorized]
  );

  const commandPaletteNode = (
    <CommandPalette
      open={showCommandPalette}
      onClose={() => setShowCommandPalette(false)}
      onRun={() => void handleRun()}
      onDebug={() => void handleDebug()}
      onAiFix={() => void handleAiFix()}
      onHowIRead={() => void handleHowIRead()}
      onFormatFile={() => void handleFormatActiveFile()}
      onOpenFlowchart={() => void handleGenerateFlowchart(true)}
      onOpenHub={() => setShowHubModal(true)}
      onSaveFile={handleSaveFile}
    />
  );

  if (view === 'flowchart') {
    return (
      <>
        <FlowchartView onRefreshFlowchart={() => handleGenerateFlowchart(false)} />
        {commandPaletteNode}
      </>
    );
  }

  return (
    <div className="ide-fluted-bg flex h-screen flex-col text-[#F2F2F2] overflow-hidden">
      <TopHeader
        onRun={handleRun}
        onHowIRead={handleHowIRead}
        onDebug={handleDebug}
        onAiFix={handleAiFix}
        onOpenFlowchart={() => handleGenerateFlowchart(true)}
        onOpenHub={() => setShowHubModal(true)}
        onOpenCommandPalette={() => setShowCommandPalette(true)}
        onLogout={handleLogout}
      />

      {authErrorBanner && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#F59E0B]/35 bg-[#F59E0B]/[0.08] px-3.5 py-1.5 text-xs text-[#F59E0B]">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
            <span>{authErrorBanner}</span>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                api
                  .me()
                  .then((u) => {
                    setAuthUser(u);
                    setAuthErrorBanner(null);
                  })
                  .catch(() => {});
              }}
              className="rounded-md border border-[#F59E0B]/45 bg-[#101010] px-2.5 py-0.5 text-[11px] font-medium text-[#F59E0B] hover:bg-[#F59E0B]/15"
            >
              Retry
            </button>
            <button
              type="button"
              onClick={() => setAuthErrorBanner(null)}
              className="rounded p-0.5 hover:bg-white/[0.06]"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}

      {conflictState && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EF4444]/40 bg-[#F59E0B]/[0.08] px-3.5 py-2 text-xs">
          <div className="flex items-center gap-2 text-[#F59E0B]">
            <AlertTriangle className="h-4 w-4 shrink-0 text-[#EF4444]" />
            <span>
              <strong className="text-[#EF4444]">Revision Conflict on {conflictState.path}:</strong>{' '}
              This file was modified on the server since your last sync. Your local draft is safely preserved.
            </span>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={handleUseServerVersion}
              className="rounded-md border border-[#F59E0B]/50 bg-[#101010] px-2.5 py-1 text-[11px] font-medium text-[#F59E0B] hover:bg-[#F59E0B]/15"
            >
              Use Server Version
            </button>
            <button
              onClick={() => void handleForceSaveMyVersion()}
              className="rounded-md border border-[#EF4444]/60 bg-[#EF4444] px-2.5 py-1 text-[11px] font-semibold text-[#080808] hover:opacity-90"
            >
              Force Save My Version
            </button>
          </div>
        </div>
      )}

      {toastError && (
        <div className="flex items-center justify-between gap-2 border-b border-[#EF4444]/35 bg-[#EF4444]/[0.08] px-3.5 py-1.5 text-xs text-[#EF4444]">
          <div className="flex items-center gap-2">
            <AlertCircle className="h-3.5 w-3.5 shrink-0" />
            <span>{toastError}</span>
          </div>
          <button onClick={() => setToastError(null)} className="rounded p-0.5 hover:bg-white/[0.06]">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      <div className="flex flex-1 min-h-0">
        <FileExplorer />
        <main className="flex flex-1 flex-col min-w-0 min-h-0">
          <CodeEditor onFormat={handleFormatActiveFile} isFormatting={isFormatting} />
          <div
            onMouseDown={startResize}
            title="Drag to resize console"
            className="h-1.5 cursor-row-resize bg-[#101010] hover:bg-white/25 border-t border-white/[0.09] transition-colors"
          />
          <ConsolePanel height={consoleHeight} />
        </main>
      </div>

      <AutoCorrectModal />
      <AdvancedWorkspaceModal open={showHubModal} onClose={() => setShowHubModal(false)} />
      <LimitReachedModal />
      {commandPaletteNode}
    </div>
  );
};

export const App: React.FC = () => {
  const {
    view,
    setView,
    authUser,
    authChecking,
    setAuthUser,
    setAuthChecking,
    setAuthErrorBanner,
    setActiveProject,
    setOnlineCollaborators,
  } = useIdeStore();
  const [bootstrapped, setBootstrapped] = useState(() => !getAuthToken());

  useEffect(() => {
    const syncFromPath = () => {
      const p = window.location.pathname;
      if (p === '/ide') setView('ide');
      else if (p === '/login') setView('login');
      else if (p === '/register') setView('register');
      else setView('liquid-glass');
    };
    window.addEventListener('popstate', syncFromPath);
    return () => window.removeEventListener('popstate', syncFromPath);
  }, [setView]);

  // Validate stored token on load / refresh via /api/auth/me
  useEffect(() => {
    const token = getAuthToken();
    if (!token) {
      setAuthChecking(false);
      setBootstrapped(true);
      return;
    }

    let cancelled = false;
    setAuthChecking(true);
    api
      .me()
      .then((u) => {
        if (cancelled) return;
        setAuthUser(u);
        setAuthErrorBanner(null);
      })
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
          setAuthToken(null);
          setAuthUser(null);
          setActiveProject(null, null);
          setOnlineCollaborators([]);
          const cur = useIdeStore.getState().view;
          if (cur === 'ide' || cur === 'flowchart') {
            setView('login');
          }
        } else {
          // Temporary backend/network failure must NOT clear session token
          setAuthErrorBanner('Backend temporarily unavailable. Your session token is preserved.');
        }
      })
      .finally(() => {
        if (!cancelled) {
          setAuthChecking(false);
          setBootstrapped(true);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [setAuthUser, setAuthChecking, setAuthErrorBanner, setActiveProject, setOnlineCollaborators, setView]);

  // Enforce route guards cleanly after bootstrap
  const hasSession = Boolean(authUser || getAuthToken());
  useEffect(() => {
    if (!bootstrapped || authChecking) return;
    if ((view === 'ide' || view === 'flowchart') && !hasSession) {
      setView('login');
    } else if ((view === 'login' || view === 'register') && authUser) {
      setView('ide');
    }
  }, [bootstrapped, authChecking, view, hasSession, authUser, setView]);

  if (view === 'liquid-glass') {
    return <LiquidGlassPage />;
  }

  if (!bootstrapped || authChecking) {
    return (
      <div className="flex h-screen items-center justify-center bg-[#0F1115] text-[#F3F4F6]">
        <div className="flex items-center gap-2.5 rounded border border-[#262A33] bg-[#181B20] px-4 py-3 text-xs">
          <Loader2 className="h-4 w-4 animate-spin text-[#10B981]" />
          <span>Verifying session...</span>
        </div>
      </div>
    );
  }

  if (view === 'login') {
    return authUser ? <IdeWorkspace /> : <SignInPage />;
  }

  if (view === 'register') {
    return authUser ? <IdeWorkspace /> : <SignUpPage />;
  }

  if (!hasSession) {
    return <SignInPage />;
  }

  return <IdeWorkspace />;
};

export default App;
