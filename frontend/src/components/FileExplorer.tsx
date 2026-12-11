import React, { useRef, useState } from 'react';
import { FileCode2, Plus, Upload, Download, Trash2, Edit3, Check, X } from 'lucide-react';
import { api } from '../api/client';
import { useIdeStore } from '../store/useIdeStore';

export const FileExplorer: React.FC = () => {
  const {
    files,
    activeFileId,
    languages,
    selectFile,
    createFile,
    renameFile,
    deleteFile,
    setToastError,
  } = useIdeStore();

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [creating, setCreating] = useState(false);
  const [newLang, setNewLang] = useState('python');
  const [newName, setNewName] = useState('script.py');
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameVal, setRenameVal] = useState('');

  const handleCreate = () => {
    const trimmed = newName.trim();
    if (!trimmed) return;
    createFile(trimmed, newLang);
    setCreating(false);
  };

  const handleDownloadActive = () => {
    const active = files.find((f) => f.id === activeFileId);
    if (!active) return;
    const blob = new Blob([active.content], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = active.filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    e.target.value = '';
    try {
      const text = await file.text();
      const validation = await api.validateFile({
        filename: file.name,
        content: text,
      });
      if (!validation.valid) {
        setToastError(`Upload rejected (${validation.error_category}): ${validation.message}`);
        return;
      }
      createFile(
        validation.sanitized_filename,
        validation.associated_language_id || 'python',
        text
      );
      setToastError(null);
    } catch (err) {
      setToastError(err instanceof Error ? err.message : 'File upload failed.');
    }
  };

  return (
    <aside className="flex h-full w-56 shrink-0 flex-col border-r border-[#262A33] bg-[#181B20]">
      <div className="flex items-center justify-between border-b border-[#262A33] px-3 py-2">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-[#9CA3AF]">
          Explorer
        </span>
        <div className="flex items-center gap-1">
          <button
            onClick={() => {
              setCreating((v) => !v);
              const spec = languages.find((l) => l.id === newLang);
              if (spec) setNewName(`untitled${spec.extensions[0]}`);
            }}
            title="New File"
            className="rounded p-1 text-[#9CA3AF] hover:bg-[#262A33] hover:text-[#F3F4F6]"
          >
            <Plus className="h-3.5 w-3.5" />
          </button>
          <button
            onClick={() => fileInputRef.current?.click()}
            title="Upload Source File"
            className="rounded p-1 text-[#9CA3AF] hover:bg-[#262A33] hover:text-[#F3F4F6]"
          >
            <Upload className="h-3.5 w-3.5" />
          </button>
          <button
            onClick={handleDownloadActive}
            title="Download Active File"
            className="rounded p-1 text-[#9CA3AF] hover:bg-[#262A33] hover:text-[#F3F4F6]"
          >
            <Download className="h-3.5 w-3.5" />
          </button>
          <input
            ref={fileInputRef}
            type="file"
            className="hidden"
            accept=".c,.cpp,.cc,.cxx,.py,.java,.js,.ts,.go,.rs,.php,.rb,.sql,.sh"
            onChange={handleUpload}
          />
        </div>
      </div>

      {creating && (
        <div className="border-b border-[#262A33] bg-[#0F1115] p-2 space-y-1.5">
          <select
            value={newLang}
            onChange={(e) => {
              const lid = e.target.value;
              setNewLang(lid);
              const spec = languages.find((l) => l.id === lid);
              if (spec) setNewName(`untitled${spec.extensions[0]}`);
            }}
            className="w-full rounded border border-[#262A33] bg-[#181B20] px-2 py-1 text-xs text-[#F3F4F6] focus:border-[#10B981] focus:outline-none"
          >
            {languages.map((l) => (
              <option key={l.id} value={l.id}>
                {l.display_name} ({l.extensions[0]})
              </option>
            ))}
          </select>
          <input
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleCreate()}
            placeholder="filename.py"
            className="w-full rounded border border-[#262A33] bg-[#181B20] px-2 py-1 text-xs text-[#F3F4F6] focus:border-[#10B981] focus:outline-none"
          />
          <div className="flex justify-end gap-1">
            <button
              onClick={() => setCreating(false)}
              className="rounded border border-[#262A33] px-2 py-0.5 text-[11px] text-[#9CA3AF] hover:text-[#F3F4F6]"
            >
              Cancel
            </button>
            <button
              onClick={handleCreate}
              className="rounded bg-[#10B981] px-2 py-0.5 text-[11px] font-semibold text-[#0F1115]"
            >
              Create
            </button>
          </div>
        </div>
      )}

      <div className="flex-1 overflow-y-auto py-1">
        {files.map((file) => {
          const isActive = file.id === activeFileId;
          const isRenaming = renamingId === file.id;
          return (
            <div
              key={file.id}
              onClick={() => !isRenaming && selectFile(file.id)}
              className={`group flex items-center justify-between px-3 py-1.5 text-xs cursor-pointer border-l-2 ${
                isActive
                  ? 'border-[#10B981] bg-[#0F1115] text-[#F3F4F6]'
                  : 'border-transparent text-[#9CA3AF] hover:bg-[#0F1115]/60 hover:text-[#F3F4F6]'
              }`}
            >
              <div className="flex items-center gap-2 min-w-0 flex-1">
                <FileCode2 className={`h-3.5 w-3.5 shrink-0 ${isActive ? 'text-[#10B981]' : 'text-[#9CA3AF]'}`} />
                {isRenaming ? (
                  <div className="flex items-center gap-1 flex-1" onClick={(e) => e.stopPropagation()}>
                    <input
                      value={renameVal}
                      onChange={(e) => setRenameVal(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' && renameVal.trim()) {
                          renameFile(file.id, renameVal.trim());
                          setRenamingId(null);
                        }
                      }}
                      className="w-full rounded border border-[#10B981] bg-[#121212] px-1 py-0.5 text-xs text-[#F3F4F6] focus:outline-none"
                      autoFocus
                    />
                    <button
                      onClick={() => {
                        if (renameVal.trim()) renameFile(file.id, renameVal.trim());
                        setRenamingId(null);
                      }}
                      className="text-[#10B981]"
                    >
                      <Check className="h-3 w-3" />
                    </button>
                    <button onClick={() => setRenamingId(null)} className="text-[#9CA3AF]">
                      <X className="h-3 w-3" />
                    </button>
                  </div>
                ) : (
                  <span className="truncate font-mono">
                    {file.filename}
                    {file.dirty && <span className="ml-1 text-[#F59E0B]">●</span>}
                  </span>
                )}
              </div>

              {!isRenaming && (
                <div className="hidden group-hover:flex items-center gap-1 pl-1">
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      setRenamingId(file.id);
                      setRenameVal(file.filename);
                    }}
                    title="Rename"
                    className="rounded p-0.5 text-[#9CA3AF] hover:text-[#F3F4F6]"
                  >
                    <Edit3 className="h-3 w-3" />
                  </button>
                  {files.length > 1 && (
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        deleteFile(file.id);
                      }}
                      title="Delete"
                      className="rounded p-0.5 text-[#9CA3AF] hover:text-[#EF4444]"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>

      <div className="border-t border-[#262A33] px-3 py-2 text-[10px] text-[#9CA3AF]">
        <div>12 Languages Registered</div>
        <div className="text-[#9CA3AF]/70">Upload never auto-executes</div>
      </div>
    </aside>
  );
};
