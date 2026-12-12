import React, { useEffect, useRef, useState } from 'react';
import {
  Play,
  Bug,
  Wrench,
  BookOpen,
  GitBranch,
  Terminal,
  AlertTriangle,
  CheckCircle2,
  Loader2,
  Save,
  Layers,
  FolderGit2,
  Users,
  CloudOff,
  Search,
  Gauge,
  User,
  ChevronDown,
  LogOut,
} from 'lucide-react';
import { useIdeStore } from '../store/useIdeStore';

interface TopHeaderProps {
  onRun: () => void;
  onHowIRead: () => void;
  onDebug: () => void;
  onAiFix: () => void;
  onOpenFlowchart: () => void;
  onOpenHub: () => void;
  onOpenCommandPalette: () => void;
  onLogout: () => void;
}

export const TopHeader: React.FC<TopHeaderProps> = ({
  onRun,
  onHowIRead,
  onDebug,
  onAiFix,
  onOpenFlowchart,
  onOpenHub,
  onOpenCommandPalette,
  onLogout,
}) => {
  const {
    languages,
    files,
    activeFileId,
    activeProjectId,
    activeProjectName,
    saveStatus,
    onlineCollaborators,
    detection,
    health,
    isRunning,
    isAnalyzing,
    isDebugging,
    isCorrecting,
    isGeneratingFlowchart,
    entitlements,
    authUser,
    setLimitModal,
    setActiveLanguage,
    saveActiveFile,
  } = useIdeStore();

  const [profileOpen, setProfileOpen] = useState(false);
  const profileRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!profileOpen) return;
    const onDocClick = (e: MouseEvent) => {
      if (profileRef.current && !profileRef.current.contains(e.target as Node)) {
        setProfileOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setProfileOpen(false);
    };
    document.addEventListener('mousedown', onDocClick);
    window.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDocClick);
      window.removeEventListener('keydown', onKey);
    };
  }, [profileOpen]);

  const activeFile = files.find((f) => f.id === activeFileId) || files[0];
  const selectedSpec = languages.find((l) => l.id === activeFile?.languageId);
  const fileQuota = entitlements?.quotas.active_files;
  const quotaPillStyle =
    fileQuota?.status === 'exhausted'
      ? 'border-[#EF4444]/40 bg-white/[0.03] text-[#EF4444]'
      : fileQuota?.status === 'warning'
      ? 'border-[#F59E0B]/40 bg-white/[0.03] text-[#F59E0B]'
      : 'border-white/[0.1] bg-white/[0.025] text-[#A0A0A0] hover:border-white/25 hover:text-[#F2F2F2]';

  return (
    <header className="relative z-20 border-b border-white/[0.09] bg-[#101010]/85 backdrop-blur-xl select-none">
      <div className="flex flex-wrap items-center justify-between gap-2.5 px-3.5 py-2">
        {/* Left: Brand + Language Selector */}
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2.5 pr-3 border-r border-white/[0.09]">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-white/[0.15] bg-white/[0.04] text-[#F2F2F2] shadow-[inset_0_1px_0_rgba(255,255,255,0.14)]">
              <Terminal className="h-4 w-4" />
            </div>
            <div>
              <div className="text-xs font-semibold tracking-[0.16em] text-[#F2F2F2]">POLYGLOT</div>
              <div className="text-[10px] leading-tight text-[#707070]">
                {health?.sandbox_mode === 'docker' ? 'DOCKER SANDBOX' : 'ISOLATED PROCESS'}
              </div>
            </div>
          </div>

          {/* Authoritative Language Selector */}
          <div className="flex items-center gap-2">
            <label htmlFor="lang-select" className="text-xs text-[#707070] hidden sm:inline">
              Language
            </label>
            <select
              id="lang-select"
              value={activeFile?.languageId || 'python'}
              onChange={(e) => setActiveLanguage(e.target.value, true)}
              style={{ colorScheme: 'dark' }}
              className="h-8 rounded-lg border border-white/[0.09] bg-[#080808] px-2.5 text-xs font-medium text-[#F2F2F2] transition-colors hover:border-white/20 focus:border-white/35 focus:outline-none"
            >
              {languages.map((lang) => (
                <option key={lang.id} value={lang.id} className="bg-[#101010] text-[#F2F2F2]">
                  {lang.display_name} ({lang.availability === 'AVAILABLE' ? 'READY' : 'UNAVAILABLE'})
                </option>
              ))}
            </select>
            {selectedSpec && (
              <span
                title={selectedSpec.availability_detail}
                className={`inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[11px] font-medium border ${
                  selectedSpec.availability === 'AVAILABLE'
                    ? 'border-white/[0.09] bg-white/[0.025] text-[#A0A0A0]'
                    : 'border-[#F59E0B]/35 bg-[#F59E0B]/[0.06] text-[#F59E0B]'
                }`}
              >
                {selectedSpec.availability === 'AVAILABLE' ? (
                  <CheckCircle2 className="h-3 w-3 text-[#10B981]" />
                ) : (
                  <AlertTriangle className="h-3 w-3 text-[#F59E0B]" />
                )}
                {selectedSpec.version ? selectedSpec.version.slice(0, 22) : selectedSpec.availability}
              </span>
            )}
          </div>

          {/* Active Persistent Project + Live Presence + Save Status */}
          {activeProjectId && (
            <div className="flex flex-wrap items-center gap-1.5 border-l border-white/[0.09] pl-3">
              <span
                title={`Persistent Project ID: ${activeProjectId}`}
                className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-white/[0.09] bg-white/[0.03] px-2.5 text-[11px] font-medium text-[#F2F2F2]"
              >
                <FolderGit2 className="h-3 w-3 text-[#A0A0A0]" />
                <span className="max-w-[140px] truncate">{activeProjectName || activeProjectId}</span>
              </span>

              {onlineCollaborators.length > 0 && (
                <span
                  title={onlineCollaborators.map((u) => `${u.username} (${u.role})`).join(', ')}
                  className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-white/[0.1] bg-white/[0.03] px-2 text-[10px] font-medium text-[#A0A0A0]"
                >
                  <span className="h-1.5 w-1.5 rounded-full bg-[#10B981]" />
                  <Users className="h-3 w-3" />
                  <span>{onlineCollaborators.length} online</span>
                </span>
              )}

              {saveStatus === 'saving' && (
                <span className="inline-flex h-7 items-center gap-1 rounded-lg border border-[#F59E0B]/35 bg-[#F59E0B]/[0.06] px-2 text-[10px] font-medium text-[#F59E0B]">
                  <Loader2 className="h-3 w-3 animate-spin" />
                  <span>Saving...</span>
                </span>
              )}
              {saveStatus === 'saved' && (
                <span className="inline-flex h-7 items-center gap-1 rounded-lg border border-white/[0.09] bg-white/[0.025] px-2 text-[10px] font-medium text-[#A0A0A0]">
                  <CheckCircle2 className="h-3 w-3 text-[#10B981]" />
                  <span>Saved</span>
                </span>
              )}
              {saveStatus === 'failed' && (
                <span className="inline-flex h-7 items-center gap-1 rounded-lg border border-[#EF4444]/40 bg-[#EF4444]/[0.08] px-2 text-[10px] font-medium text-[#EF4444]">
                  <CloudOff className="h-3 w-3" />
                  <span>Save Failed — Local Draft Preserved</span>
                </span>
              )}
            </div>
          )}
        </div>

        {/* Center/Right: Action Controls */}
        <div className="flex flex-wrap items-center gap-1.5">
          {entitlements && fileQuota && (
            <button
              type="button"
              onClick={() =>
                setLimitModal({
                  error: fileQuota.status === 'exhausted' ? 'QUOTA_EXCEEDED' : 'PLAN_OVERVIEW',
                  resource: 'active_files',
                  plan: entitlements.plan,
                  used: fileQuota.used,
                  limit: fileQuota.limit,
                  remaining_slots: fileQuota.remaining ?? undefined,
                  resets_at_utc: entitlements.resets_at_utc,
                  upgrade_required: entitlements.plan === 'free',
                  message:
                    fileQuota.status === 'exhausted'
                      ? `Free tier limit reached (${fileQuota.used}/${fileQuota.limit} active workspace files).`
                      : `Active plan: ${entitlements.plan.toUpperCase()} (${fileQuota.used}/${fileQuota.limit ?? '∞'} workspace files, ${entitlements.quotas.ai_debug_daily.used}/${entitlements.quotas.ai_debug_daily.limit ?? '∞'} AI debug runs today).`,
                })
              }
              title="View plan limits & live quota usage"
              className={`inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[11px] font-medium transition-colors ${quotaPillStyle}`}
            >
              <Gauge
                className={`h-3.5 w-3.5 ${
                  fileQuota.status === 'exhausted'
                    ? 'text-[#EF4444]'
                    : fileQuota.status === 'warning'
                    ? 'text-[#F59E0B]'
                    : 'text-[#10B981]'
                }`}
              />
              <span className="uppercase tracking-wider">{entitlements.plan}</span>
              <span className="font-mono text-[#F2F2F2]">
                {fileQuota.used}/{fileQuota.limit ?? '∞'}
              </span>
            </button>
          )}

          <button
            type="button"
            onClick={onOpenCommandPalette}
            title="Command Palette (Ctrl+K or Ctrl+Shift+P)"
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/[0.09] bg-white/[0.025] px-2.5 text-xs font-medium text-[#A0A0A0] transition-colors hover:border-white/20 hover:bg-white/[0.06] hover:text-[#F2F2F2]"
          >
            <Search className="h-3.5 w-3.5" />
            <kbd className="rounded border border-white/[0.1] bg-[#080808] px-1.5 py-0.5 font-mono text-[10px] leading-none text-[#A0A0A0]">
              Ctrl+K
            </kbd>
          </button>

          <button
            onClick={saveActiveFile}
            title="Save current file (Ctrl+S)"
            className={`inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium transition-colors ${
              activeFile?.dirty
                ? 'border-[#F59E0B]/45 bg-[#F59E0B]/[0.08] text-[#F59E0B] hover:bg-[#F59E0B]/[0.14]'
                : 'border-white/[0.09] bg-white/[0.025] text-[#A0A0A0] hover:border-white/20 hover:bg-white/[0.06] hover:text-[#F2F2F2]'
            }`}
          >
            <Save className="h-3.5 w-3.5" />
            <span className="hidden md:inline">{activeFile?.dirty ? 'Save*' : 'Saved'}</span>
          </button>

          <button
            onClick={onHowIRead}
            disabled={isAnalyzing}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/[0.09] bg-white/[0.025] px-2.5 text-xs font-medium text-[#A0A0A0] transition-colors hover:border-white/20 hover:bg-white/[0.06] hover:text-[#F2F2F2] disabled:opacity-50"
          >
            {isAnalyzing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <BookOpen className="h-3.5 w-3.5" />}
            <span>How I Read Your Code</span>
          </button>

          <button
            onClick={onRun}
            disabled={isRunning}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/25 bg-gradient-to-b from-white/[0.14] to-white/[0.05] px-3.5 text-xs font-semibold text-[#F2F2F2] shadow-[0_6px_18px_rgba(0,0,0,0.45),inset_0_1px_0_rgba(255,255,255,0.22)] transition-all hover:border-white/40 hover:from-white/[0.18] hover:to-white/[0.08] active:scale-[0.985] disabled:opacity-60"
          >
            {isRunning ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-[#10B981]" />
            ) : (
              <Play className="h-3.5 w-3.5 fill-current text-[#10B981]" />
            )}
            <span>Run</span>
          </button>

          <button
            onClick={onDebug}
            disabled={isDebugging}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/[0.1] bg-white/[0.03] px-2.5 text-xs font-medium text-[#F2F2F2] transition-colors hover:border-[#F59E0B]/45 hover:bg-white/[0.06] disabled:opacity-50"
          >
            {isDebugging ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-[#F59E0B]" />
            ) : (
              <Bug className="h-3.5 w-3.5 text-[#F59E0B]" />
            )}
            <span>Debug</span>
          </button>

          <button
            onClick={onAiFix}
            disabled={isCorrecting}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/[0.1] bg-white/[0.03] px-2.5 text-xs font-medium text-[#F2F2F2] transition-colors hover:border-white/25 hover:bg-white/[0.07] disabled:opacity-50"
          >
            {isCorrecting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Wrench className="h-3.5 w-3.5 text-[#A0A0A0]" />}
            <span>AI Fix</span>
          </button>

          <button
            onClick={onOpenHub}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/[0.1] bg-white/[0.03] px-2.5 text-xs font-medium text-[#F2F2F2] transition-colors hover:border-white/25 hover:bg-white/[0.07]"
            title="Projects, Step Debugger, Cross-File AI, History, Profiler & Sharing"
          >
            <Layers className="h-3.5 w-3.5 text-[#A0A0A0]" />
            <span>Workspace Hub</span>
          </button>

          {/* Top-right Visual Flowchart button */}
          <button
            onClick={onOpenFlowchart}
            disabled={isGeneratingFlowchart}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/[0.18] bg-white/[0.05] px-3 text-xs font-medium text-[#F2F2F2] shadow-[inset_0_1px_0_rgba(255,255,255,0.12)] transition-colors hover:border-white/30 hover:bg-white/[0.09] disabled:opacity-50"
          >
            {isGeneratingFlowchart ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <GitBranch className="h-3.5 w-3.5 text-[#A0A0A0]" />
            )}
            <span>Visual Flowchart</span>
          </button>

          {/* Authenticated User Profile Dropdown */}
          {authUser && (
            <div className="relative" ref={profileRef}>
              <button
                type="button"
                onClick={() => setProfileOpen((v) => !v)}
                aria-haspopup="menu"
                aria-expanded={profileOpen}
                className="inline-flex h-8 items-center gap-2 rounded-full border border-white/[0.12] bg-white/[0.04] px-2.5 text-xs font-medium text-[#F2F2F2] transition-colors hover:border-white/25 hover:bg-white/[0.08]"
              >
                <span className="flex h-4 w-4 items-center justify-center rounded-full border border-white/[0.14] bg-white/[0.06] text-[#F2F2F2]">
                  <User className="h-2.5 w-2.5" />
                </span>
                <span className="max-w-[110px] truncate">{authUser.username}</span>
                <ChevronDown className="h-3 w-3 text-[#707070]" />
              </button>

              {profileOpen && (
                <div
                  role="menu"
                  className="absolute right-0 mt-2 w-56 rounded-xl border border-white/[0.12] bg-[#101010]/95 backdrop-blur-xl shadow-2xl z-40 overflow-hidden"
                >
                  <div className="border-b border-white/[0.09] bg-white/[0.025] px-3.5 py-2.5">
                    <div className="text-xs font-semibold text-[#F2F2F2] truncate">{authUser.username}</div>
                    <div className="text-[11px] text-[#707070] truncate">{authUser.email}</div>
                  </div>
                  <div className="p-1.5">
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setProfileOpen(false);
                        onOpenHub();
                      }}
                      className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs text-[#F2F2F2] hover:bg-white/[0.06]"
                    >
                      <Layers className="h-3.5 w-3.5 text-[#A0A0A0]" />
                      <span>Workspace Hub</span>
                    </button>
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setProfileOpen(false);
                        onLogout();
                      }}
                      className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs text-[#EF4444] hover:bg-[#EF4444]/10"
                    >
                      <LogOut className="h-3.5 w-3.5" />
                      <span>Sign Out</span>
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Advisory Language Detection Mismatch Bar (never auto-switches!) */}
      {detection && detection.mismatch && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#F59E0B]/30 bg-[#F59E0B]/[0.06] px-3.5 py-1.5 text-xs">
          <div className="flex items-center gap-2 text-[#F59E0B]">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
            <span>
              <strong>Advisory Detection:</strong> Detected{' '}
              <span className="uppercase font-semibold">{detection.detected_language_id}</span> (
              {Math.round(detection.confidence * 100)}% confidence — {detection.evidence[0] || 'syntax match'}).
              Selected language remains{' '}
              <span className="uppercase font-semibold">{detection.selected_language_id}</span>.
            </span>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={() => setActiveLanguage(detection.detected_language_id, true)}
              className="rounded-lg border border-[#F59E0B]/50 bg-[#F59E0B]/20 px-2.5 py-0.5 text-[11px] font-medium text-[#F59E0B] hover:bg-[#F59E0B]/30"
            >
              Switch to {detection.detected_language_id.toUpperCase()}
            </button>
            <button
              onClick={() => useIdeStore.getState().setDetection(null)}
              className="rounded-lg border border-white/[0.1] bg-white/[0.03] px-2.5 py-0.5 text-[11px] text-[#A0A0A0] hover:text-[#F2F2F2]"
            >
              Keep {detection.selected_language_id.toUpperCase()}
            </button>
          </div>
        </div>
      )}
    </header>
  );
};
