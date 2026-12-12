import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Search,
  Play,
  Bug,
  Wrench,
  BookOpen,
  AlignLeft,
  GitBranch,
  Layers,
  Save,
  FileCode,
  CornerDownLeft,
} from 'lucide-react';
import { useIdeStore } from '../store/useIdeStore';

export interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  onRun: () => void;
  onDebug: () => void;
  onAiFix: () => void;
  onHowIRead: () => void;
  onFormatFile: () => void;
  onOpenFlowchart: () => void;
  onOpenHub: () => void;
  onSaveFile: () => void;
}

interface PaletteItem {
  id: string;
  kind: 'action' | 'file';
  label: string;
  description: string;
  keywords: string;
  shortcut?: string;
  badge?: string;
  dirty?: boolean;
  isActiveFile?: boolean;
  icon: React.ReactNode;
  run: () => void;
}

function fuzzyScore(query: string, target: string): number {
  const q = query.trim().toLowerCase();
  if (!q) return 1;
  const t = target.toLowerCase();

  // Exact or substring match gets a strong boost
  const idx = t.indexOf(q);
  if (idx !== -1) {
    return 100 - Math.min(idx, 50) + (idx === 0 ? 40 : 0);
  }

  // Subsequence fuzzy match
  let qi = 0;
  let consecutive = 0;
  let score = 0;
  for (let ti = 0; ti < t.length && qi < q.length; ti++) {
    if (t[ti] === q[qi]) {
      qi++;
      consecutive++;
      score += 5 + consecutive * 3;
      if (ti === 0 || t[ti - 1] === ' ' || t[ti - 1] === '/' || t[ti - 1] === '_' || t[ti - 1] === '.') {
        score += 8;
      }
    } else {
      consecutive = 0;
    }
  }
  return qi === q.length ? score : -1;
}

export const CommandPalette: React.FC<CommandPaletteProps> = ({
  open,
  onClose,
  onRun,
  onDebug,
  onAiFix,
  onHowIRead,
  onFormatFile,
  onOpenFlowchart,
  onOpenHub,
  onSaveFile,
}) => {
  const { files, activeFileId, selectFile, setView } = useIdeStore();
  const [query, setQuery] = useState('');
  const [selectedIndex, setSelectedIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);

  const items = useMemo<PaletteItem[]>(() => {
    const actions: PaletteItem[] = [
      {
        id: 'action_run',
        kind: 'action',
        label: 'Run Code',
        description: 'Execute the active file in the sandbox',
        keywords: 'run execute start compile output',
        shortcut: 'Ctrl+Enter',
        icon: <Play className="h-4 w-4 text-[#10B981]" />,
        run: onRun,
      },
      {
        id: 'action_debug',
        kind: 'action',
        label: 'Debug',
        description: 'Analyze active file for errors and root causes',
        keywords: 'debug analyze issues errors diagnostics',
        icon: <Bug className="h-4 w-4 text-[#F59E0B]" />,
        run: onDebug,
      },
      {
        id: 'action_ai_fix',
        kind: 'action',
        label: 'AI Fix',
        description: 'Generate an AI auto-correction patch with diff preview',
        keywords: 'ai fix autocorrect patch repair',
        icon: <Wrench className="h-4 w-4 text-[#10B981]" />,
        run: onAiFix,
      },
      {
        id: 'action_how_i_read',
        kind: 'action',
        label: 'How I Read Your Code',
        description: 'Inspect structured static analysis and program breakdown',
        keywords: 'how i read analyze explain intelligence summary',
        icon: <BookOpen className="h-4 w-4 text-[#9CA3AF]" />,
        run: onHowIRead,
      },
      {
        id: 'action_format',
        kind: 'action',
        label: 'Format Active File',
        description: 'Auto-format code in the active editor tab',
        keywords: 'format prettify beautify indent style lint',
        icon: <AlignLeft className="h-4 w-4 text-[#10B981]" />,
        run: onFormatFile,
      },
      {
        id: 'action_flowchart',
        kind: 'action',
        label: 'Open Visual Flowchart',
        description: 'Generate and open the interactive execution flowchart',
        keywords: 'flowchart visual graph diagram trace',
        icon: <GitBranch className="h-4 w-4 text-[#10B981]" />,
        run: onOpenFlowchart,
      },
      {
        id: 'action_hub',
        kind: 'action',
        label: 'Open Workspace Hub',
        description: 'Projects, ZIP Export/Import, Step Debugger, Snapshots, Profiler & Share',
        keywords: 'workspace hub projects zip share debugger snapshots profiler',
        icon: <Layers className="h-4 w-4 text-[#F59E0B]" />,
        run: onOpenHub,
      },
      {
        id: 'action_save',
        kind: 'action',
        label: 'Save File',
        description: 'Save active file locally and sync to persistent project',
        keywords: 'save persist sync ctrl+s',
        shortcut: 'Ctrl+S',
        icon: <Save className="h-4 w-4 text-[#9CA3AF]" />,
        run: onSaveFile,
      },
    ];

    const fileItems: PaletteItem[] = files.map((file) => ({
      id: `file_${file.id}`,
      kind: 'file',
      label: file.filename,
      description: `Switch to open file (${file.languageId})`,
      keywords: `${file.filename} ${file.languageId} file open switch tab`,
      badge: file.languageId.toUpperCase(),
      dirty: file.dirty,
      isActiveFile: file.id === activeFileId,
      icon: <FileCode className="h-4 w-4 text-[#9CA3AF]" />,
      run: () => {
        selectFile(file.id);
        setView('ide');
      },
    }));

    return [...actions, ...fileItems];
  }, [
    files,
    activeFileId,
    onRun,
    onDebug,
    onAiFix,
    onHowIRead,
    onFormatFile,
    onOpenFlowchart,
    onOpenHub,
    onSaveFile,
    selectFile,
    setView,
  ]);

  const filtered = useMemo(() => {
    if (!query.trim()) return items;
    return items
      .map((item) => {
        const labelScore = fuzzyScore(query, item.label);
        const keywordScore = fuzzyScore(query, `${item.label} ${item.description} ${item.keywords}`);
        const score = Math.max(labelScore >= 0 ? labelScore + 25 : -1, keywordScore);
        return { item, score };
      })
      .filter((entry) => entry.score >= 0)
      .sort((a, b) => b.score - a.score)
      .map((entry) => entry.item);
  }, [items, query]);

  useEffect(() => {
    if (open) {
      setQuery('');
      setSelectedIndex(0);
      requestAnimationFrame(() => {
        inputRef.current?.focus();
      });
    }
  }, [open]);

  useEffect(() => {
    setSelectedIndex(0);
  }, [query]);

  useEffect(() => {
    if (!open) return;
    const activeEl = listRef.current?.querySelector<HTMLElement>(`[data-palette-idx="${selectedIndex}"]`);
    activeEl?.scrollIntoView({ block: 'nearest' });
  }, [selectedIndex, open]);

  if (!open) return null;

  const executeItem = (item: PaletteItem | undefined) => {
    if (!item) return;
    onClose();
    item.run();
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      onClose();
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (filtered.length > 0) {
        setSelectedIndex((prev) => (prev + 1) % filtered.length);
      }
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (filtered.length > 0) {
        setSelectedIndex((prev) => (prev - 1 + filtered.length) % filtered.length);
      }
    } else if (e.key === 'Enter') {
      e.preventDefault();
      executeItem(filtered[selectedIndex]);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/75 backdrop-blur-sm px-4 pt-[12vh]"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      onKeyDown={handleKeyDown}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Command Palette"
        className="w-full max-w-xl overflow-hidden rounded-xl border border-white/[0.12] bg-[#101010]/95 backdrop-blur-xl shadow-2xl"
      >
        {/* Search Input */}
        <div className="flex items-center gap-2.5 border-b border-white/[0.09] bg-[#080808]/90 px-3.5 py-2.5">
          <Search className="h-4 w-4 shrink-0 text-[#F2F2F2]" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Type a command or open file name..."
            className="w-full bg-transparent text-sm text-[#F2F2F2] placeholder-[#707070] focus:outline-none"
          />
          <kbd className="rounded border border-white/[0.1] bg-[#101010] px-1.5 py-0.5 font-mono text-[10px] text-[#707070]">
            ESC
          </kbd>
        </div>

        {/* Results */}
        <div ref={listRef} className="max-h-[56vh] overflow-y-auto py-1">
          {filtered.length === 0 ? (
            <div className="px-4 py-8 text-center text-xs text-[#707070]">
              No matching commands or files for <span className="font-mono text-[#F2F2F2]">"{query}"</span>
            </div>
          ) : (
            filtered.map((item, idx) => {
              const isSelected = idx === selectedIndex;
              return (
                <button
                  key={item.id}
                  type="button"
                  data-palette-idx={idx}
                  onMouseEnter={() => setSelectedIndex(idx)}
                  onClick={() => executeItem(item)}
                  className={`flex w-full items-center justify-between gap-3 border-l-2 px-3.5 py-2 text-left transition-colors ${
                    isSelected
                      ? 'border-l-white/80 bg-white/[0.07] text-[#F2F2F2]'
                      : 'border-l-transparent text-[#F2F2F2] hover:bg-white/[0.03]'
                  }`}
                >
                  <div className="flex min-w-0 items-center gap-2.5">
                    <span className="shrink-0">{item.icon}</span>
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 text-xs font-semibold text-[#F2F2F2]">
                        <span className={item.kind === 'file' ? 'font-mono truncate' : 'truncate'}>
                          {item.label}
                        </span>
                        {item.dirty && (
                          <span className="text-[10px] text-[#F59E0B]" title="Unsaved changes">
                            ●
                          </span>
                        )}
                        {item.isActiveFile && (
                          <span className="rounded border border-white/[0.14] bg-white/[0.05] px-1.5 py-0.2 text-[9px] font-medium text-[#F2F2F2]">
                            ACTIVE
                          </span>
                        )}
                      </div>
                      <div className="truncate text-[11px] text-[#A0A0A0]">{item.description}</div>
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-1.5">
                    {item.badge && (
                      <span className="rounded border border-white/[0.09] bg-[#080808] px-1.5 py-0.5 font-mono text-[10px] text-[#A0A0A0]">
                        {item.badge}
                      </span>
                    )}
                    {item.shortcut && (
                      <kbd className="rounded border border-white/[0.09] bg-[#080808] px-1.5 py-0.5 font-mono text-[10px] text-[#A0A0A0]">
                        {item.shortcut}
                      </kbd>
                    )}
                    <span className="rounded bg-[#080808] px-1.5 py-0.5 text-[9px] font-medium uppercase tracking-wider text-[#707070] border border-white/[0.08]">
                      {item.kind}
                    </span>
                    {isSelected && <CornerDownLeft className="h-3.5 w-3.5 text-[#F2F2F2]" />}
                  </div>
                </button>
              );
            })
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between border-t border-white/[0.09] bg-[#080808]/90 px-3.5 py-1.5 text-[10px] text-[#707070]">
          <div className="flex items-center gap-3">
            <span>↑↓ Navigate</span>
            <span>↵ Run</span>
            <span>Esc Close</span>
          </div>
          <span className="font-mono">{filtered.length} result{filtered.length === 1 ? '' : 's'}</span>
        </div>
      </div>
    </div>
  );
};
