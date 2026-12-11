import React from 'react';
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
} from 'lucide-react';
import { useIdeStore } from '../store/useIdeStore';

interface TopHeaderProps {
  onRun: () => void;
  onHowIRead: () => void;
  onDebug: () => void;
  onAiFix: () => void;
  onOpenFlowchart: () => void;
  onOpenHub: () => void;
}

export const TopHeader: React.FC<TopHeaderProps> = ({
  onRun,
  onHowIRead,
  onDebug,
  onAiFix,
  onOpenFlowchart,
  onOpenHub,
}) => {
  const {
    languages,
    files,
    activeFileId,
    detection,
    health,
    isRunning,
    isAnalyzing,
    isDebugging,
    isCorrecting,
    isGeneratingFlowchart,
    setActiveLanguage,
    saveActiveFile,
  } = useIdeStore();

  const activeFile = files.find((f) => f.id === activeFileId) || files[0];
  const selectedSpec = languages.find((l) => l.id === activeFile?.languageId);

  return (
    <header className="border-b border-[#262A33] bg-[#181B20] select-none">
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
        {/* Left: Brand + Language Selector */}
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2 pr-2 border-r border-[#262A33]">
            <div className="flex h-7 w-7 items-center justify-center rounded border border-[#10B981]/50 bg-[#0F1115] text-[#10B981]">
              <Terminal className="h-4 w-4" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-wider text-[#F3F4F6]">CODEPILOT</div>
              <div className="text-[10px] leading-none text-[#9CA3AF]">
                {health?.sandbox_mode === 'docker' ? 'DOCKER SANDBOX' : 'ISOLATED PROCESS'}
              </div>
            </div>
          </div>

          {/* Authoritative Language Selector */}
          <div className="flex items-center gap-2">
            <label htmlFor="lang-select" className="text-xs text-[#9CA3AF] hidden sm:inline">
              Language:
            </label>
            <select
              id="lang-select"
              value={activeFile?.languageId || 'python'}
              onChange={(e) => setActiveLanguage(e.target.value, true)}
              className="rounded border border-[#262A33] bg-[#0F1115] px-2.5 py-1 text-xs font-medium text-[#F3F4F6] focus:border-[#10B981] focus:outline-none"
            >
              {languages.map((lang) => (
                <option key={lang.id} value={lang.id}>
                  {lang.display_name} ({lang.availability === 'AVAILABLE' ? 'READY' : 'UNAVAILABLE'})
                </option>
              ))}
            </select>
            {selectedSpec && (
              <span
                title={selectedSpec.availability_detail}
                className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10px] font-semibold border ${
                  selectedSpec.availability === 'AVAILABLE'
                    ? 'border-[#10B981]/40 bg-[#10B981]/10 text-[#10B981]'
                    : 'border-[#F59E0B]/40 bg-[#F59E0B]/10 text-[#F59E0B]'
                }`}
              >
                {selectedSpec.availability === 'AVAILABLE' ? (
                  <CheckCircle2 className="h-3 w-3" />
                ) : (
                  <AlertTriangle className="h-3 w-3" />
                )}
                {selectedSpec.version ? selectedSpec.version.slice(0, 22) : selectedSpec.availability}
              </span>
            )}
          </div>
        </div>

        {/* Center/Right: Action Controls */}
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            onClick={saveActiveFile}
            title="Save current file (Ctrl+S)"
            className={`inline-flex items-center gap-1.5 rounded border px-2.5 py-1.5 text-xs font-medium transition-colors ${
              activeFile?.dirty
                ? 'border-[#F59E0B]/60 bg-[#F59E0B]/10 text-[#F59E0B] hover:bg-[#F59E0B]/20'
                : 'border-[#262A33] bg-[#0F1115] text-[#9CA3AF] hover:text-[#F3F4F6]'
            }`}
          >
            <Save className="h-3.5 w-3.5" />
            <span className="hidden md:inline">{activeFile?.dirty ? 'Save*' : 'Saved'}</span>
          </button>

          <button
            onClick={onHowIRead}
            disabled={isAnalyzing}
            className="inline-flex items-center gap-1.5 rounded border border-[#262A33] bg-[#0F1115] px-2.5 py-1.5 text-xs font-medium text-[#F3F4F6] hover:border-[#9CA3AF] disabled:opacity-50"
          >
            {isAnalyzing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <BookOpen className="h-3.5 w-3.5 text-[#9CA3AF]" />}
            <span>How I Read Your Code</span>
          </button>

          <button
            onClick={onRun}
            disabled={isRunning}
            className="inline-flex items-center gap-1.5 rounded border border-[#10B981] bg-[#10B981] px-3 py-1.5 text-xs font-semibold text-[#0F1115] hover:bg-[#0EA472] disabled:opacity-60"
          >
            {isRunning ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5 fill-current" />}
            <span>Run</span>
          </button>

          <button
            onClick={onDebug}
            disabled={isDebugging}
            className="inline-flex items-center gap-1.5 rounded border border-[#F59E0B]/60 bg-[#F59E0B]/10 px-2.5 py-1.5 text-xs font-medium text-[#F59E0B] hover:bg-[#F59E0B]/20 disabled:opacity-50"
          >
            {isDebugging ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Bug className="h-3.5 w-3.5" />}
            <span>Debug</span>
          </button>

          <button
            onClick={onAiFix}
            disabled={isCorrecting}
            className="inline-flex items-center gap-1.5 rounded border border-[#262A33] bg-[#0F1115] px-2.5 py-1.5 text-xs font-medium text-[#F3F4F6] hover:border-[#10B981] hover:text-[#10B981] disabled:opacity-50"
          >
            {isCorrecting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Wrench className="h-3.5 w-3.5 text-[#10B981]" />}
            <span>AI Fix</span>
          </button>

          <button
            onClick={onOpenHub}
            className="inline-flex items-center gap-1.5 rounded border border-[#262A33] bg-[#0F1115] px-2.5 py-1.5 text-xs font-medium text-[#F3F4F6] hover:border-[#F59E0B] hover:text-[#F59E0B]"
            title="Projects, Step Debugger, Cross-File AI, History, Profiler & Sharing"
          >
            <Layers className="h-3.5 w-3.5 text-[#F59E0B]" />
            <span>Workspace Hub</span>
          </button>

          {/* Top-right Visual Flowchart signature button */}
          <button
            onClick={onOpenFlowchart}
            disabled={isGeneratingFlowchart}
            className="inline-flex items-center gap-1.5 rounded border border-[#10B981]/60 bg-[#10B981]/15 px-3 py-1.5 text-xs font-semibold text-[#10B981] hover:bg-[#10B981]/25 disabled:opacity-50"
          >
            {isGeneratingFlowchart ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <GitBranch className="h-3.5 w-3.5" />
            )}
            <span>Visual Flowchart</span>
          </button>
        </div>
      </div>

      {/* Advisory Language Detection Mismatch Bar (never auto-switches!) */}
      {detection && detection.mismatch && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#F59E0B]/40 bg-[#F59E0B]/10 px-3 py-1.5 text-xs">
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
              className="rounded border border-[#F59E0B] bg-[#F59E0B] px-2 py-0.5 text-[11px] font-semibold text-[#0F1115] hover:opacity-90"
            >
              Switch to {detection.detected_language_id.toUpperCase()}
            </button>
            <button
              onClick={() => useIdeStore.getState().setDetection(null)}
              className="rounded border border-[#262A33] bg-[#0F1115] px-2 py-0.5 text-[11px] text-[#9CA3AF] hover:text-[#F3F4F6]"
            >
              Keep {detection.selected_language_id.toUpperCase()}
            </button>
          </div>
        </div>
      )}
    </header>
  );
};
