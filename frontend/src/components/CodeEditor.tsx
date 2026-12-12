import React, { useEffect, useRef, useState } from 'react';
import Editor, { type OnMount } from '@monaco-editor/react';
import type * as Monaco from 'monaco-editor';
import { X, Crosshair, AlignLeft, Loader2, FileCode } from 'lucide-react';
import { api } from '../api/client';
import { useIdeStore } from '../store/useIdeStore';

interface CodeEditorProps {
  onFormat?: () => void | Promise<void>;
  isFormatting?: boolean;
}

export const CodeEditor: React.FC<CodeEditorProps> = ({ onFormat, isFormatting: externalFormatting }) => {
  const {
    files,
    activeFileId,
    languages,
    executionResult,
    debugResult,
    focusBanner,
    selectFile,
    deleteFile,
    updateActiveContent,
    setFocusBanner,
    setToastError,
  } = useIdeStore();

  const [internalFormatting, setInternalFormatting] = useState(false);
  const isFormatting = externalFormatting ?? internalFormatting;

  const activeFile = files.find((f) => f.id === activeFileId) || files[0];
  const langSpec = languages.find((l) => l.id === activeFile?.languageId);

  const handleFormat = async () => {
    if (!activeFile || isFormatting) return;
    if (onFormat) {
      await onFormat();
      return;
    }
    setInternalFormatting(true);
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
      setInternalFormatting(false);
    }
  };

  const editorRef = useRef<Monaco.editor.IStandaloneCodeEditor | null>(null);
  const monacoRef = useRef<typeof Monaco | null>(null);
  const decorationsRef = useRef<string[]>([]);

  const handleMount: OnMount = (editor, monaco) => {
    editorRef.current = editor;
    monacoRef.current = monaco;

    // Define refined monochrome-charcoal Monaco dark theme matching landing page
    monaco.editor.defineTheme('codepilot-dark', {
      base: 'vs-dark',
      inherit: true,
      rules: [
        { token: '', foreground: 'F2F2F2', background: '080808' },
        { token: 'comment', foreground: '707070', fontStyle: 'italic' },
        { token: 'keyword', foreground: 'E4E4E7', fontStyle: 'bold' },
        { token: 'string', foreground: 'A7F3D0' },
        { token: 'number', foreground: 'D4D4D8' },
        { token: 'type', foreground: 'E5E7EB' },
        { token: 'identifier', foreground: 'F2F2F2' },
        { token: 'delimiter', foreground: 'A0A0A0' },
        { token: 'operator', foreground: 'D4D4D8' },
      ],
      colors: {
        'editor.background': '#080808',
        'editor.foreground': '#F2F2F2',
        'editorLineNumber.foreground': '#52525B',
        'editorLineNumber.activeForeground': '#F2F2F2',
        'editorCursor.foreground': '#F2F2F2',
        'editor.lineHighlightBackground': '#121215',
        'editor.selectionBackground': '#FFFFFF22',
        'editorIndentGuide.background': '#1E1E24',
        'editorGutter.background': '#080808',
      },
    });
    monaco.editor.setTheme('codepilot-dark');
  };

  // Apply execution / error / focus line decorations and diagnostics markers
  useEffect(() => {
    const editor = editorRef.current;
    const monaco = monacoRef.current;
    if (!editor || !monaco || !activeFile) return;

    const model = editor.getModel();
    if (!model) return;

    const newDecorations: Monaco.editor.IModelDeltaDecoration[] = [];

    // Only show execution trace highlights if revision matches!
    if (executionResult && executionResult.source_revision_id === activeFile.revisionId) {
      for (const ln of executionResult.executed_lines) {
        if (ln >= 1 && ln <= model.getLineCount()) {
          newDecorations.push({
            range: new monaco.Range(ln, 1, ln, 1),
            options: { isWholeLine: true, className: 'cp-line-running' },
          });
        }
      }
      for (const ln of executionResult.stopped_lines) {
        if (ln >= 1 && ln <= model.getLineCount()) {
          newDecorations.push({
            range: new monaco.Range(ln, 1, ln, 1),
            options: { isWholeLine: true, className: 'cp-line-stopped' },
          });
        }
      }
      for (const ln of executionResult.error_lines) {
        if (ln >= 1 && ln <= model.getLineCount()) {
          newDecorations.push({
            range: new monaco.Range(ln, 1, ln, 1),
            options: { isWholeLine: true, className: 'cp-line-error' },
          });
        }
      }
    }

    if (focusBanner) {
      const start = Math.max(1, Math.min(focusBanner.lineStart, model.getLineCount()));
      const end = Math.max(start, Math.min(focusBanner.lineEnd, model.getLineCount()));
      const cls =
        focusBanner.severity === 'error'
          ? 'cp-line-error'
          : focusBanner.severity === 'running'
          ? 'cp-line-running'
          : 'cp-line-focus';
      newDecorations.push({
        range: new monaco.Range(start, 1, end, 1),
        options: { isWholeLine: true, className: cls },
      });
      editor.revealLineInCenter(start);
      editor.setPosition({ lineNumber: start, column: 1 });
    }

    decorationsRef.current = editor.deltaDecorations(decorationsRef.current, newDecorations);

    // Monaco diagnostic markers from debug analysis
    const markers: Monaco.editor.IMarkerData[] = [];
    if (debugResult && debugResult.source_revision_id === activeFile.revisionId) {
      for (const issue of debugResult.issues) {
        if (issue.line_start && issue.line_start >= 1 && issue.line_start <= model.getLineCount()) {
          markers.push({
            startLineNumber: issue.line_start,
            endLineNumber: issue.line_end || issue.line_start,
            startColumn: 1,
            endColumn: model.getLineMaxColumn(issue.line_start),
            message: `[${issue.severity}] ${issue.title}: ${issue.problem_description}`,
            severity:
              issue.severity === 'CONFIRMED_ERROR'
                ? monaco.MarkerSeverity.Error
                : monaco.MarkerSeverity.Warning,
          });
        }
      }
    }
    monaco.editor.setModelMarkers(model, 'codepilot', markers);
  }, [activeFile?.id, activeFile?.revisionId, executionResult, debugResult, focusBanner]);

  const bannerColors =
    focusBanner?.severity === 'error'
      ? 'border-[#EF4444]/40 bg-[#EF4444]/[0.08] text-[#EF4444]'
      : focusBanner?.severity === 'running'
      ? 'border-[#10B981]/40 bg-[#10B981]/[0.08] text-[#10B981]'
      : 'border-[#F59E0B]/40 bg-[#F59E0B]/[0.08] text-[#F59E0B]';

  return (
    <div className="flex flex-1 flex-col min-h-0 bg-[#080808]">
      {/* Horizontal Open-Files Tab Bar + Format Action */}
      <div className="flex items-stretch justify-between border-b border-white/[0.09] bg-[#101010]/90 backdrop-blur-md text-xs select-none">
        <div className="flex min-w-0 flex-1 items-stretch overflow-x-auto">
          {files.map((file) => {
            const isActive = file.id === activeFile?.id;
            return (
              <div
                key={file.id}
                role="tab"
                aria-selected={isActive}
                onClick={() => selectFile(file.id)}
                title={file.filename}
                className={`group flex shrink-0 cursor-pointer items-center gap-1.5 border-r border-white/[0.07] border-t-2 px-3.5 py-2 font-mono text-xs transition-colors ${
                  isActive
                    ? 'border-t-white/75 bg-[#080808] text-[#F2F2F2] font-medium'
                    : 'border-t-transparent bg-transparent text-[#707070] hover:bg-white/[0.03] hover:text-[#F2F2F2]'
                }`}
              >
                <FileCode className={`h-3.5 w-3.5 shrink-0 ${isActive ? 'text-[#F2F2F2]' : 'text-[#707070] group-hover:text-[#A0A0A0]'}`} />
                <span className="max-w-[160px] truncate">{file.filename}</span>
                {file.dirty && (
                  <span className="text-[10px] leading-none text-[#F59E0B]" title="Unsaved changes">
                    ●
                  </span>
                )}
                {files.length > 1 && (
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      deleteFile(file.id);
                    }}
                    title={`Close ${file.filename}`}
                    className={`ml-0.5 rounded p-0.5 transition-colors ${
                      isActive
                        ? 'text-[#A0A0A0] hover:bg-white/[0.08] hover:text-[#EF4444]'
                        : 'text-[#707070] opacity-0 group-hover:opacity-100 hover:bg-white/[0.08] hover:text-[#EF4444]'
                    }`}
                  >
                    <X className="h-3 w-3" />
                  </button>
                )}
              </div>
            );
          })}
        </div>

        {/* Right: Metadata + Compact Format Button */}
        <div className="flex shrink-0 items-center gap-2.5 border-l border-white/[0.09] bg-[#101010]/90 px-3 py-1">
          <span className="hidden lg:inline text-[11px] text-[#707070] font-mono">
            {langSpec?.display_name || activeFile?.languageId} · {activeFile?.content.split('\n').length || 0}L
          </span>
          <button
            type="button"
            onClick={() => void handleFormat()}
            disabled={!activeFile || isFormatting}
            title="Format active file"
            className="inline-flex h-7 items-center gap-1 rounded-md border border-white/[0.1] bg-white/[0.03] px-2.5 text-[11px] font-medium text-[#A0A0A0] transition-colors hover:border-white/25 hover:bg-white/[0.06] hover:text-[#F2F2F2] disabled:opacity-50"
          >
            {isFormatting ? (
              <Loader2 className="h-3 w-3 animate-spin" />
            ) : (
              <AlignLeft className="h-3 w-3" />
            )}
            <span>Format</span>
          </button>
        </div>
      </div>

      {/* Flowchart Jump-to-Code Focus Banner */}
      {focusBanner && (
        <div className={`flex items-center justify-between gap-2 border-b px-3 py-1.5 text-xs ${bannerColors}`}>
          <div className="flex items-center gap-2 min-w-0">
            <Crosshair className="h-3.5 w-3.5 shrink-0" />
            <span className="truncate">
              <strong>{focusBanner.title}:</strong> {focusBanner.reason}
            </span>
          </div>
          <button
            onClick={() => setFocusBanner(null)}
            className="rounded p-0.5 hover:bg-black/20"
            title="Dismiss focus highlight"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Monaco Editor */}
      <div className="flex-1 min-h-0">
        <Editor
          height="100%"
          language={langSpec?.monaco_language || 'plaintext'}
          value={activeFile?.content || ''}
          onChange={(val) => updateActiveContent(val ?? '')}
          onMount={handleMount}
          theme="codepilot-dark"
          options={{
            fontSize: 13,
            fontFamily: '"JetBrains Mono", "Fira Code", Consolas, monospace',
            minimap: { enabled: false },
            scrollBeyondLastLine: false,
            automaticLayout: true,
            lineNumbers: 'on',
            renderLineHighlight: 'all',
            tabSize: 4,
            padding: { top: 10, bottom: 10 },
          }}
        />
      </div>
    </div>
  );
};
