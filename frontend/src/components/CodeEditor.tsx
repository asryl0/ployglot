import React, { useEffect, useRef } from 'react';
import Editor, { type OnMount } from '@monaco-editor/react';
import type * as Monaco from 'monaco-editor';
import { X, Crosshair } from 'lucide-react';
import { useIdeStore } from '../store/useIdeStore';

export const CodeEditor: React.FC = () => {
  const {
    files,
    activeFileId,
    languages,
    executionResult,
    debugResult,
    focusBanner,
    updateActiveContent,
    setFocusBanner,
  } = useIdeStore();

  const activeFile = files.find((f) => f.id === activeFileId) || files[0];
  const langSpec = languages.find((l) => l.id === activeFile?.languageId);

  const editorRef = useRef<Monaco.editor.IStandaloneCodeEditor | null>(null);
  const monacoRef = useRef<typeof Monaco | null>(null);
  const decorationsRef = useRef<string[]>([]);

  const handleMount: OnMount = (editor, monaco) => {
    editorRef.current = editor;
    monacoRef.current = monaco;

    // Define strict CODEPILOT dark theme — ZERO purple, violet, indigo, or neon blue
    monaco.editor.defineTheme('codepilot-dark', {
      base: 'vs-dark',
      inherit: true,
      rules: [
        { token: '', foreground: 'F3F4F6', background: '121212' },
        { token: 'comment', foreground: '6B7280', fontStyle: 'italic' },
        { token: 'keyword', foreground: 'F59E0B', fontStyle: 'bold' },
        { token: 'string', foreground: '10B981' },
        { token: 'number', foreground: 'D1D5DB' },
        { token: 'type', foreground: 'E5E7EB' },
        { token: 'identifier', foreground: 'F3F4F6' },
        { token: 'delimiter', foreground: '9CA3AF' },
        { token: 'operator', foreground: 'F59E0B' },
      ],
      colors: {
        'editor.background': '#121212',
        'editor.foreground': '#F3F4F6',
        'editorLineNumber.foreground': '#4B5563',
        'editorLineNumber.activeForeground': '#F3F4F6',
        'editorCursor.foreground': '#10B981',
        'editor.lineHighlightBackground': '#181B20',
        'editor.selectionBackground': '#10B98133',
        'editorIndentGuide.background': '#262A33',
        'editorGutter.background': '#121212',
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
      ? 'border-[#EF4444]/60 bg-[#EF4444]/15 text-[#EF4444]'
      : focusBanner?.severity === 'running'
      ? 'border-[#10B981]/60 bg-[#10B981]/15 text-[#10B981]'
      : 'border-[#F59E0B]/60 bg-[#F59E0B]/15 text-[#F59E0B]';

  return (
    <div className="flex flex-1 flex-col min-h-0 bg-[#121212]">
      {/* File tab header */}
      <div className="flex items-center justify-between border-b border-[#262A33] bg-[#181B20] px-3 py-1.5 text-xs">
        <div className="flex items-center gap-2">
          <span className="font-mono font-medium text-[#F3F4F6]">{activeFile?.filename}</span>
          <span className="rounded bg-[#0F1115] px-1.5 py-0.5 font-mono text-[10px] text-[#9CA3AF] border border-[#262A33]">
            rev: {activeFile?.revisionId.slice(-10)}
          </span>
        </div>
        <span className="text-[11px] text-[#9CA3AF]">
          {langSpec?.display_name || activeFile?.languageId} · {activeFile?.content.split('\n').length || 0} lines
        </span>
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
