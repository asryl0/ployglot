import React, { useEffect, useState } from 'react';
import {
  X,
  FolderArchive,
  BugPlay,
  Network,
  History,
  Gauge,
  Users,
  Play,
  StepForward,
  ArrowDownToLine,
  ArrowUpFromLine,
  Square,
  Upload,
  LogOut,
  RotateCcw,
} from 'lucide-react';
import { api, getAuthToken, setAuthToken } from '../api/client';
import { useIdeStore } from '../store/useIdeStore';

type HubTab = 'projects' | 'debugger' | 'cross_file' | 'history' | 'profiler' | 'collab';

interface AdvancedWorkspaceModalProps {
  open: boolean;
  onClose: () => void;
}

export const AdvancedWorkspaceModal: React.FC<AdvancedWorkspaceModalProps> = ({ open, onClose }) => {
  const { files, activeFileId, createFile, updateActiveContent, setFocusBanner, setExecutionResult, setConsoleTab } =
    useIdeStore();
  const activeFile = files.find((f) => f.id === activeFileId) || files[0];

  const [tab, setTab] = useState<HubTab>('projects');
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Auth & Persistent Projects state
  const [user, setUser] = useState<{ id: string; username: string; email: string } | null>(null);
  const [authMode, setAuthMode] = useState<'login' | 'register'>('login');
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [projects, setProjects] = useState<Array<Record<string, unknown>>>([]);
  const [activeProjectId, setActiveProjectId] = useState<string | null>(null);
  const [newProjName, setNewProjName] = useState('My CodePilot Project');

  // Debugger state
  const [dbgSession, setDbgSession] = useState<Record<string, unknown> | null>(null);
  const [bpInput, setBpInput] = useState('');
  const [timelineIdx, setTimelineIdx] = useState<number>(0);

  // Cross-file state
  const [crossFileRes, setCrossFileRes] = useState<Record<string, unknown> | null>(null);

  // History / Snapshots state
  const [snapshots, setSnapshots] = useState<Array<Record<string, unknown>>>([]);
  const [snapLabel, setSnapLabel] = useState('Checkpoint');
  const [diffResult, setDiffResult] = useState<Record<string, unknown> | null>(null);

  // Profiler state
  const [profileRes, setProfileRes] = useState<Record<string, unknown> | null>(null);

  // Collaborators state
  const [collabs, setCollabs] = useState<Record<string, unknown> | null>(null);
  const [inviteIdent, setInviteIdent] = useState('');
  const [inviteRole, setInviteRole] = useState<'editor' | 'viewer'>('editor');

  useEffect(() => {
    if (!open) return;
    if (getAuthToken()) {
      api
        .me()
        .then((u) => {
          setUser(u);
          return api.listProjects();
        })
        .then((r) => setProjects(r.projects))
        .catch(() => {
          setAuthToken(null);
          setUser(null);
        });
    }
  }, [open]);

  if (!open) return null;

  const clearAlerts = () => {
    setStatusMsg(null);
    setErrorMsg(null);
  };

  const handleAuth = async (e: React.FormEvent) => {
    e.preventDefault();
    clearAlerts();
    try {
      const res =
        authMode === 'register'
          ? await api.register({ username, email, password })
          : await api.login({ username_or_email: username, password });
      setAuthToken(res.token);
      setUser(res.user);
      const list = await api.listProjects();
      setProjects(list.projects);
      setStatusMsg(`Signed in as ${res.user.username}`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Authentication failed');
    }
  };

  const handleLogout = () => {
    setAuthToken(null);
    setUser(null);
    setProjects([]);
    setActiveProjectId(null);
    setStatusMsg('Signed out.');
  };

  const handleSaveWorkspaceAsProject = async () => {
    clearAlerts();
    try {
      const created = await api.createProject({
        name: newProjName,
        files: files.map((f) => ({ path: f.filename, content: f.content, language_id: f.languageId })),
      });
      const proj = created.project as Record<string, unknown>;
      setActiveProjectId(String(proj.id));
      const list = await api.listProjects();
      setProjects(list.projects);
      setStatusMsg(`Saved persistent project '${proj.name}' (${proj.id})`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to save project');
    }
  };

  const handleZipUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    e.target.value = '';
    clearAlerts();
    try {
      const res = await api.uploadProjectZip(file);
      const proj = res.project as Record<string, unknown>;
      const uploadedFiles = (res.files as Array<Record<string, string>>) || [];
      setActiveProjectId(String(proj.id));
      for (const uf of uploadedFiles) {
        createFile(uf.path, uf.language_id || 'python', uf.content);
      }
      const list = await api.listProjects();
      setProjects(list.projects);
      setStatusMsg(`Uploaded ZIP '${proj.name}' with ${uploadedFiles.length} file(s).`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'ZIP upload failed');
    }
  };

  const handleOpenProject = async (pid: string) => {
    clearAlerts();
    try {
      const data = await api.getProject(pid);
      setActiveProjectId(pid);
      const pfiles = (data.files as Array<Record<string, string>>) || [];
      for (const pf of pfiles) {
        createFile(pf.path, pf.language_id || 'python', pf.content);
      }
      const snaps = await api.listSnapshots(pid);
      setSnapshots(snaps.snapshots);
      const c = await api.listCollaborators(pid);
      setCollabs(c);
      setStatusMsg(`Loaded project (${pfiles.length} files).`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to load project');
    }
  };

  const handleRunProject = async () => {
    if (!activeProjectId) return;
    clearAlerts();
    try {
      const res = await api.executeProject(activeProjectId, {});
      setExecutionResult(res);
      setConsoleTab('output');
      onClose();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Project execution failed');
    }
  };

  // --- Debugger ---
  const handleStartDebugger = async () => {
    if (!activeFile) return;
    clearAlerts();
    const bps = bpInput
      .split(',')
      .map((s) => parseInt(s.trim(), 10))
      .filter((n) => !Number.isNaN(n) && n > 0);
    try {
      const res = await api.startDebugger({
        language_id: activeFile.languageId,
        entry_file: activeFile.filename,
        source_revision_id: activeFile.revisionId,
        files: files.map((f) => ({ path: f.filename, content: f.content })),
        breakpoints: bps.length ? { [activeFile.filename]: bps } : {},
        stop_on_entry: true,
      });
      setDbgSession(res);
      const tl = (res.timeline as Array<Record<string, unknown>>) || [];
      setTimelineIdx(Math.max(0, tl.length - 1));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to start debugger');
    }
  };

  const handleDbgCmd = async (cmd: string) => {
    if (!dbgSession?.session_id) return;
    clearAlerts();
    try {
      const res = await api.debuggerCommand(String(dbgSession.session_id), { cmd });
      setDbgSession(res);
      const tl = (res.timeline as Array<Record<string, unknown>>) || [];
      setTimelineIdx(Math.max(0, tl.length - 1));
      const cur = res.current_state as Record<string, unknown> | undefined;
      if (cur && typeof cur.line === 'number') {
        setFocusBanner({
          lineStart: cur.line,
          lineEnd: cur.line,
          title: `Debugger Paused (${cur.file}:${cur.line})`,
          reason: `In ${cur.function}() — step #${cur.step}`,
          severity: 'running',
        });
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Debugger command failed');
    }
  };

  // --- Cross-file ---
  const handleCrossFile = async () => {
    clearAlerts();
    try {
      const res = await api.crossFileAnalyze({
        files: files.map((f) => ({ path: f.filename, content: f.content, language_id: f.languageId })),
        entry_point: activeFile?.filename,
      });
      setCrossFileRes(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Cross-file analysis failed');
    }
  };

  // --- Profiler ---
  const handleProfile = async () => {
    if (!activeFile) return;
    clearAlerts();
    try {
      const res = await api.runProfiler({
        language_id: activeFile.languageId,
        source_code: activeFile.content,
        filename: activeFile.filename,
        source_revision_id: activeFile.revisionId,
      });
      setProfileRes(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Profiling failed');
    }
  };

  const timeline = (dbgSession?.timeline as Array<Record<string, unknown>>) || [];
  const viewedState = timeline[timelineIdx] || (dbgSession?.current_state as Record<string, unknown> | undefined);
  const viewedVars = (viewedState?.variables as Array<Record<string, unknown>>) || [];
  const viewedStack = (viewedState?.call_stack as Array<Record<string, unknown>>) || [];

  const tabs: { id: HubTab; label: string; icon: React.ReactNode }[] = [
    { id: 'projects', label: 'Projects & ZIP', icon: <FolderArchive className="h-3.5 w-3.5" /> },
    { id: 'debugger', label: 'Step Debugger & Vars', icon: <BugPlay className="h-3.5 w-3.5" /> },
    { id: 'cross_file', label: 'Cross-File Root Cause', icon: <Network className="h-3.5 w-3.5" /> },
    { id: 'history', label: 'History & Snapshots', icon: <History className="h-3.5 w-3.5" /> },
    { id: 'profiler', label: 'Performance Profiler', icon: <Gauge className="h-3.5 w-3.5" /> },
    { id: 'collab', label: 'Share & RBAC', icon: <Users className="h-3.5 w-3.5" /> },
  ];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
      <div className="flex h-[88vh] w-full max-w-5xl flex-col rounded border border-[#262A33] bg-[#181B20] shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#262A33] px-4 py-3">
          <div className="flex items-center gap-3">
            <h2 className="text-sm font-bold text-[#F3F4F6]">CODEPILOT Engineering Hub</h2>
            {user && (
              <span className="rounded border border-[#10B981]/40 bg-[#10B981]/10 px-2 py-0.5 text-[11px] text-[#10B981]">
                {user.username}
              </span>
            )}
          </div>
          <button onClick={onClose} className="rounded p-1 text-[#9CA3AF] hover:bg-[#262A33] hover:text-[#F3F4F6]">
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Tabs */}
        <div className="flex items-center gap-1 overflow-x-auto border-b border-[#262A33] px-3 bg-[#0F1115]">
          {tabs.map((t) => (
            <button
              key={t.id}
              onClick={() => {
                setTab(t.id);
                clearAlerts();
              }}
              className={`inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-xs font-medium whitespace-nowrap ${
                tab === t.id ? 'border-[#10B981] text-[#F3F4F6]' : 'border-transparent text-[#9CA3AF] hover:text-[#F3F4F6]'
              }`}
            >
              {t.icon}
              <span>{t.label}</span>
            </button>
          ))}
        </div>

        {/* Alerts */}
        {statusMsg && (
          <div className="border-b border-[#10B981]/40 bg-[#10B981]/10 px-4 py-1.5 text-xs text-[#10B981]">{statusMsg}</div>
        )}
        {errorMsg && (
          <div className="border-b border-[#EF4444]/40 bg-[#EF4444]/10 px-4 py-1.5 text-xs text-[#EF4444]">{errorMsg}</div>
        )}

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-4 text-xs space-y-4">
          {tab === 'projects' && (
            <div className="space-y-4">
              {!user ? (
                <form onSubmit={handleAuth} className="max-w-md space-y-2.5 rounded border border-[#262A33] bg-[#0F1115] p-4">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-[#F3F4F6]">
                      {authMode === 'login' ? 'Sign In to Persistent Projects' : 'Create Account'}
                    </span>
                    <button
                      type="button"
                      onClick={() => setAuthMode((m) => (m === 'login' ? 'register' : 'login'))}
                      className="text-[#10B981] underline"
                    >
                      {authMode === 'login' ? 'Need an account?' : 'Have an account?'}
                    </button>
                  </div>
                  <input
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="Username (or email for login)"
                    className="w-full rounded border border-[#262A33] bg-[#181B20] px-2.5 py-1.5 text-[#F3F4F6]"
                    required
                  />
                  {authMode === 'register' && (
                    <input
                      type="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="Email"
                      className="w-full rounded border border-[#262A33] bg-[#181B20] px-2.5 py-1.5 text-[#F3F4F6]"
                      required
                    />
                  )}
                  <input
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Password (min 6 chars)"
                    className="w-full rounded border border-[#262A33] bg-[#181B20] px-2.5 py-1.5 text-[#F3F4F6]"
                    required
                  />
                  <button type="submit" className="rounded bg-[#10B981] px-3 py-1.5 font-semibold text-[#0F1115]">
                    {authMode === 'login' ? 'Sign In' : 'Register'}
                  </button>
                </form>
              ) : (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-[#262A33] bg-[#0F1115] p-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        value={newProjName}
                        onChange={(e) => setNewProjName(e.target.value)}
                        className="rounded border border-[#262A33] bg-[#181B20] px-2.5 py-1 text-[#F3F4F6]"
                      />
                      <button
                        onClick={handleSaveWorkspaceAsProject}
                        className="rounded bg-[#10B981] px-3 py-1 font-semibold text-[#0F1115]"
                      >
                        Save Workspace as Project
                      </button>
                      <label className="inline-flex cursor-pointer items-center gap-1.5 rounded border border-[#F59E0B]/60 bg-[#F59E0B]/10 px-3 py-1 font-semibold text-[#F59E0B]">
                        <Upload className="h-3.5 w-3.5" />
                        <span>Upload ZIP Project</span>
                        <input type="file" accept=".zip" className="hidden" onChange={handleZipUpload} />
                      </label>
                      {activeProjectId && (
                        <button
                          onClick={handleRunProject}
                          className="inline-flex items-center gap-1 rounded border border-[#10B981] px-3 py-1 font-semibold text-[#10B981]"
                        >
                          <Play className="h-3 w-3" /> Run Active Project
                        </button>
                      )}
                    </div>
                    <button onClick={handleLogout} className="inline-flex items-center gap-1 text-[#9CA3AF] hover:text-[#EF4444]">
                      <LogOut className="h-3.5 w-3.5" /> Sign Out
                    </button>
                  </div>

                  <div className="space-y-1.5">
                    <div className="font-semibold text-[#9CA3AF]">Your Projects ({projects.length})</div>
                    {projects.map((p) => (
                      <div
                        key={String(p.id)}
                        className="flex items-center justify-between rounded border border-[#262A33] bg-[#0F1115] px-3 py-2"
                      >
                        <div>
                          <div className="font-semibold text-[#F3F4F6]">
                            {String(p.name)}{' '}
                            <span className="ml-1 rounded bg-[#262A33] px-1.5 py-0.5 text-[10px] text-[#10B981]">
                              {String(p.user_role)}
                            </span>
                          </div>
                          <div className="text-[11px] text-[#9CA3AF]">
                            {String(p.file_count)} files · Primary: {String(p.primary_language)}
                          </div>
                        </div>
                        <button
                          onClick={() => handleOpenProject(String(p.id))}
                          className="rounded border border-[#10B981] px-2.5 py-1 font-semibold text-[#10B981] hover:bg-[#10B981]/15"
                        >
                          Open
                        </button>
                      </div>
                    ))}
                  </div>
                </>
              )}
            </div>
          )}

          {tab === 'debugger' && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-2 rounded border border-[#262A33] bg-[#0F1115] p-3">
                <input
                  value={bpInput}
                  onChange={(e) => setBpInput(e.target.value)}
                  placeholder="Breakpoints (e.g. 3, 7, 12)"
                  className="w-48 rounded border border-[#262A33] bg-[#181B20] px-2.5 py-1 font-mono text-[#F3F4F6]"
                />
                <button
                  onClick={handleStartDebugger}
                  className="inline-flex items-center gap-1 rounded bg-[#10B981] px-3 py-1 font-semibold text-[#0F1115]"
                >
                  <Play className="h-3.5 w-3.5" /> Start Debug ({activeFile?.filename})
                </button>
                {Boolean(dbgSession?.supported) && dbgSession?.status === 'PAUSED' && (
                  <>
                    <button onClick={() => handleDbgCmd('continue')} className="rounded border border-[#10B981] px-2.5 py-1 text-[#10B981]">
                      Continue
                    </button>
                    <button onClick={() => handleDbgCmd('step_over')} className="inline-flex items-center gap-1 rounded border border-[#262A33] px-2.5 py-1 text-[#F3F4F6]">
                      <StepForward className="h-3.5 w-3.5" /> Step Over
                    </button>
                    <button onClick={() => handleDbgCmd('step_into')} className="inline-flex items-center gap-1 rounded border border-[#262A33] px-2.5 py-1 text-[#F3F4F6]">
                      <ArrowDownToLine className="h-3.5 w-3.5" /> Step Into
                    </button>
                    <button onClick={() => handleDbgCmd('step_out')} className="inline-flex items-center gap-1 rounded border border-[#262A33] px-2.5 py-1 text-[#F3F4F6]">
                      <ArrowUpFromLine className="h-3.5 w-3.5" /> Step Out
                    </button>
                    <button onClick={() => handleDbgCmd('stop')} className="inline-flex items-center gap-1 rounded border border-[#EF4444]/60 px-2.5 py-1 text-[#EF4444]">
                      <Square className="h-3 w-3" /> Stop
                    </button>
                  </>
                )}
              </div>

              {dbgSession && dbgSession.supported === false && (
                <div className="rounded border border-[#F59E0B]/50 bg-[#F59E0B]/10 p-3 text-[#F59E0B]">
                  {String(dbgSession.message)}
                </div>
              )}

              {Boolean(dbgSession?.supported) && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {/* Visual Variable Tracker */}
                  <div className="rounded border border-[#262A33] bg-[#0F1115] p-3 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-[#F3F4F6]">
                        Visual Variable Tracker (Step {timelineIdx + 1}/{timeline.length})
                      </span>
                      {timeline.length > 1 && (
                        <input
                          type="range"
                          min={0}
                          max={timeline.length - 1}
                          value={timelineIdx}
                          onChange={(e) => setTimelineIdx(Number(e.target.value))}
                          className="w-28 accent-[#10B981]"
                        />
                      )}
                    </div>
                    {viewedVars.length === 0 ? (
                      <div className="text-[#9CA3AF]">No local variables at this execution step.</div>
                    ) : (
                      <div className="space-y-1 font-mono">
                        {viewedVars.map((v, i) => (
                          <div
                            key={i}
                            className={`flex items-center justify-between rounded border px-2 py-1 ${
                              v.changed ? 'border-[#10B981]/60 bg-[#10B981]/10' : 'border-[#262A33] bg-[#181B20]'
                            }`}
                          >
                            <div>
                              <span className="text-[#F3F4F6] font-semibold">{String(v.name)}</span>
                              <span className="ml-1.5 text-[10px] text-[#9CA3AF]">({String(v.type)})</span>
                            </div>
                            <div className="text-right">
                              <span className="text-[#10B981]">{String(v.value)}</span>
                              {v.previous_value != null && Boolean(v.changed) && (
                                <span className="ml-2 text-[10px] text-[#F59E0B]">was {String(v.previous_value)}</span>
                              )}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Call Stack & Location */}
                  <div className="rounded border border-[#262A33] bg-[#0F1115] p-3 space-y-2">
                    <div className="font-semibold text-[#F3F4F6]">
                      Execution Location &amp; Call Stack ({String(dbgSession?.status)})
                    </div>
                    <div className="font-mono text-[#F59E0B]">
                      {viewedState?.file ? `${viewedState.file}:${viewedState.line} in ${viewedState.function}()` : 'Program terminated'}
                    </div>
                    <div className="space-y-1 font-mono text-[11px]">
                      {viewedStack.map((fr, idx) => (
                        <div key={idx} className="rounded bg-[#181B20] px-2 py-1 text-[#9CA3AF]">
                          #{idx} {String(fr.function)}() — {String(fr.file)}:{String(fr.line)}
                        </div>
                      ))}
                    </div>
                    {Boolean(viewedState?.stdout) && (
                      <pre className="rounded bg-[#121212] p-2 font-mono text-[#10B981] whitespace-pre-wrap">
                        {String(viewedState?.stdout)}
                      </pre>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}

          {tab === 'cross_file' && (
            <div className="space-y-3">
              <button onClick={handleCrossFile} className="rounded bg-[#10B981] px-3 py-1.5 font-semibold text-[#0F1115]">
                Analyze Cross-File Dependencies &amp; Root Causes ({files.length} open files)
              </button>
              {crossFileRes && (
                <div className="space-y-3">
                  <div className="rounded border border-[#262A33] bg-[#0F1115] p-3 text-[#F3F4F6]">
                    {String(crossFileRes.summary)}
                  </div>
                  {((crossFileRes.issues as Array<Record<string, unknown>>) || []).map((iss) => (
                    <div key={String(iss.issue_id)} className="rounded border border-[#EF4444]/40 bg-[#0F1115] p-3 space-y-1">
                      <div className="font-semibold text-[#EF4444]">{String(iss.title)}</div>
                      <div className="text-[#9CA3AF]">
                        Error Location: <span className="font-mono text-[#F3F4F6]">{JSON.stringify(iss.error_location)}</span> · Root Cause:{' '}
                        <span className="font-mono text-[#F59E0B]">{JSON.stringify(iss.root_cause_location)}</span>
                      </div>
                      <div className="text-[#10B981]">Fix: {String(iss.recommended_correction)}</div>
                    </div>
                  ))}
                  {((crossFileRes.proposed_patches as Array<Record<string, unknown>>) || []).map((pt, idx) => (
                    <div key={idx} className="rounded border border-[#10B981]/40 bg-[#0F1115] p-3 space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="font-mono font-semibold text-[#10B981]">Patch for {String(pt.path)}</span>
                        <button
                          onClick={() => {
                            if (activeFile && activeFile.filename === pt.path) {
                              updateActiveContent(String(pt.proposed_content));
                              setStatusMsg(`Applied patch to ${pt.path}`);
                            }
                          }}
                          className="rounded bg-[#10B981] px-2 py-0.5 font-semibold text-[#0F1115]"
                        >
                          Apply to Active File
                        </button>
                      </div>
                      <pre className="rounded bg-[#121212] p-2 font-mono text-[11px] text-[#9CA3AF] overflow-x-auto">
                        {String(pt.unified_diff)}
                      </pre>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {tab === 'history' && (
            <div className="space-y-3">
              {!activeProjectId ? (
                <div className="text-[#9CA3AF]">Sign in and open/save a persistent project in the Projects tab to manage snapshots.</div>
              ) : (
                <>
                  <div className="flex items-center gap-2">
                    <input
                      value={snapLabel}
                      onChange={(e) => setSnapLabel(e.target.value)}
                      className="rounded border border-[#262A33] bg-[#0F1115] px-2.5 py-1 text-[#F3F4F6]"
                    />
                    <button
                      onClick={async () => {
                        await api.createSnapshot(activeProjectId, { label: snapLabel });
                        const s = await api.listSnapshots(activeProjectId);
                        setSnapshots(s.snapshots);
                        setStatusMsg(`Created snapshot '${snapLabel}'.`);
                      }}
                      className="rounded bg-[#10B981] px-3 py-1 font-semibold text-[#0F1115]"
                    >
                      Create Snapshot
                    </button>
                  </div>
                  {snapshots.map((s) => (
                    <div key={String(s.id)} className="flex items-center justify-between rounded border border-[#262A33] bg-[#0F1115] p-2.5">
                      <div>
                        <div className="font-semibold text-[#F3F4F6]">{String(s.label)}</div>
                        <div className="text-[11px] text-[#9CA3AF]">
                          {String(s.snapshot_type)} · by {String(s.created_by)} · {String(s.created_at)}
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <button
                          onClick={async () => {
                            const d = await api.compareSnapshots(activeProjectId, String(s.id), 'CURRENT');
                            setDiffResult(d);
                          }}
                          className="rounded border border-[#262A33] px-2 py-1 text-[#F3F4F6] hover:border-[#10B981]"
                        >
                          Compare vs Current
                        </button>
                        <button
                          onClick={async () => {
                            await api.restoreSnapshot(activeProjectId, String(s.id));
                            await handleOpenProject(activeProjectId);
                            setStatusMsg(`Restored '${s.label}' (pre-restore backup saved).`);
                          }}
                          className="inline-flex items-center gap-1 rounded border border-[#F59E0B] px-2 py-1 text-[#F59E0B]"
                        >
                          <RotateCcw className="h-3 w-3" /> Restore
                        </button>
                      </div>
                    </div>
                  ))}
                  {diffResult && (
                    <div className="rounded border border-[#262A33] bg-[#121212] p-3 font-mono text-[11px] space-y-2">
                      <div className="font-sans font-semibold text-[#F3F4F6]">
                        Diff: {String(diffResult.from_label)} → {String(diffResult.to_label)} ({String(diffResult.changed_file_count)} changed)
                      </div>
                      {((diffResult.diffs as Array<Record<string, unknown>>) || []).map((d, i) => (
                        <pre key={i} className="whitespace-pre-wrap text-[#9CA3AF] border-t border-[#262A33] pt-2">
                          {String(d.unified_diff || `${d.path}: ${d.status}`)}
                        </pre>
                      ))}
                    </div>
                  )}
                </>
              )}
            </div>
          )}

          {tab === 'profiler' && (
            <div className="space-y-3">
              <button onClick={handleProfile} className="rounded bg-[#10B981] px-3 py-1.5 font-semibold text-[#0F1115]">
                Profile Active File ({activeFile?.filename})
              </button>
              {profileRes && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  <div className="rounded border border-[#10B981]/40 bg-[#0F1115] p-3 space-y-1.5">
                    <div className="font-semibold text-[#10B981]">
                      Measured Runtime ({String(profileRes.measurement_mode)})
                    </div>
                    <div className="font-mono text-[#F3F4F6]">
                      Duration: {String((profileRes.measured as Record<string, unknown>)?.duration_ms)} ms
                    </div>
                    <div className="font-mono text-[#F3F4F6]">
                      Peak Memory:{' '}
                      {(profileRes.measured as Record<string, unknown>)?.peak_memory_kb != null
                        ? `${(profileRes.measured as Record<string, unknown>).peak_memory_kb} KB`
                        : 'UNAVAILABLE'}
                    </div>
                    <div className="pt-2 space-y-1 font-mono text-[11px]">
                      {(((profileRes.measured as Record<string, unknown>)?.functions as Array<Record<string, unknown>>) || [])
                        .slice(0, 8)
                        .map((fn, i) => (
                          <div key={i} className="flex justify-between rounded bg-[#181B20] px-2 py-1">
                            <span className="text-[#F3F4F6]">
                              {String(fn.function)}() ({String(fn.call_count)}x)
                            </span>
                            <span className="text-[#10B981]">{String(fn.cumulative_time_ms)} ms</span>
                          </div>
                        ))}
                    </div>
                  </div>
                  <div className="rounded border border-[#F59E0B]/40 bg-[#0F1115] p-3 space-y-1.5">
                    <div className="font-semibold text-[#F59E0B]">Static Complexity Estimate (Not Measured)</div>
                    <div className="font-mono text-[#F3F4F6]">
                      Time: {String((profileRes.static_complexity as Record<string, unknown>)?.estimated_time_complexity)}
                    </div>
                    <div className="font-mono text-[#9CA3AF]">
                      Space: {String((profileRes.static_complexity as Record<string, unknown>)?.estimated_space_complexity)}
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {tab === 'collab' && (
            <div className="space-y-3">
              {!activeProjectId ? (
                <div className="text-[#9CA3AF]">Open a persistent project first to manage collaborators &amp; RBAC.</div>
              ) : (
                <>
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      value={inviteIdent}
                      onChange={(e) => setInviteIdent(e.target.value)}
                      placeholder="Collaborator username or email"
                      className="rounded border border-[#262A33] bg-[#0F1115] px-2.5 py-1 text-[#F3F4F6]"
                    />
                    <select
                      value={inviteRole}
                      onChange={(e) => setInviteRole(e.target.value as 'editor' | 'viewer')}
                      className="rounded border border-[#262A33] bg-[#0F1115] px-2 py-1 text-[#F3F4F6]"
                    >
                      <option value="editor">Editor</option>
                      <option value="viewer">Viewer</option>
                    </select>
                    <button
                      onClick={async () => {
                        clearAlerts();
                        try {
                          await api.inviteCollaborator(activeProjectId, { username_or_email: inviteIdent, role: inviteRole });
                          setCollabs(await api.listCollaborators(activeProjectId));
                          setInviteIdent('');
                          setStatusMsg('Collaborator invited.');
                        } catch (err) {
                          setErrorMsg(err instanceof Error ? err.message : 'Invite failed');
                        }
                      }}
                      className="rounded bg-[#10B981] px-3 py-1 font-semibold text-[#0F1115]"
                    >
                      Invite
                    </button>
                  </div>
                  {((collabs?.collaborators as Array<Record<string, unknown>>) || []).map((c) => (
                    <div key={String(c.user_id)} className="flex items-center justify-between rounded border border-[#262A33] bg-[#0F1115] px-3 py-2">
                      <span>
                        <strong className="text-[#F3F4F6]">{String(c.username)}</strong> ({String(c.role)})
                      </span>
                      <button
                        onClick={async () => {
                          await api.revokeCollaborator(activeProjectId, String(c.user_id));
                          setCollabs(await api.listCollaborators(activeProjectId));
                          setStatusMsg('Access revoked.');
                        }}
                        className="text-[#EF4444] hover:underline"
                      >
                        Revoke
                      </button>
                    </div>
                  ))}
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
