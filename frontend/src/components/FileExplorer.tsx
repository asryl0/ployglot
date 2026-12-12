import React, { useMemo, useRef, useState } from 'react';
import {
  FileCode2,
  Folder,
  FolderOpen,
  ChevronRight,
  ChevronDown,
  Plus,
  Upload,
  Download,
  Trash2,
  Edit3,
  Check,
  X,
  Search,
} from 'lucide-react';
import { api, extractQuotaError } from '../api/client';
import { STARTER_TEMPLATES } from '../data/sampleFiles';
import { useIdeStore, type WorkspaceFile } from '../store/useIdeStore';

export const FileExplorer: React.FC = () => {
  const {
    files,
    activeFileId,
    languages,
    entitlements,
    selectFile,
    createFile,
    renameFile,
    deleteFile,
    setToastError,
    setEntitlements,
    setLimitModal,
  } = useIdeStore();

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [creating, setCreating] = useState(false);
  const [newLang, setNewLang] = useState('python');
  const [newName, setNewName] = useState('script.py');
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameVal, setRenameVal] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [collapsedDirs, setCollapsedDirs] = useState<Record<string, boolean>>({});

  const handleCreate = async () => {
    const trimmed = newName.trim();
    if (!trimmed) return;
    const starterContent = STARTER_TEMPLATES[newLang]?.content ?? '';
    try {
      const res = await api.uploadWorkspaceFiles([
        { filename: trimmed, content: starterContent, language_id: newLang },
      ]);
      setEntitlements(res.entitlements);
      const created = res.uploaded[0];
      createFile(created?.filename || trimmed, created?.language_id || newLang, starterContent, undefined, created?.id);
      setCreating(false);
      setToastError(null);
    } catch (err) {
      const qErr = extractQuotaError(err);
      if (qErr) {
        setLimitModal(qErr);
        api.getEntitlements().then(setEntitlements).catch(() => {});
        return;
      }
      setToastError(err instanceof Error ? err.message : 'Unable to create file.');
    }
  };

  const handleDelete = async (file: WorkspaceFile) => {
    deleteFile(file.id);
    if (file.workspaceItemId) {
      try {
        const res = await api.deleteWorkspaceFile(file.workspaceItemId);
        setEntitlements(res.entitlements);
      } catch {
        api.getEntitlements().then(setEntitlements).catch(() => {});
      }
    }
  };

  const handleDownloadActive = () => {
    const active = files.find((f) => f.id === activeFileId);
    if (!active) return;
    const blob = new Blob([active.content], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = active.filename.split('/').pop() || active.filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const selected = Array.from(e.target.files || []);
    if (selected.length === 0) return;
    e.target.value = '';
    try {
      const batch: Array<{ filename: string; content: string; language_id?: string }> = [];
      for (const file of selected) {
        const text = await file.text();
        const validation = await api.validateFile({
          filename: file.name,
          content: text,
        });
        if (!validation.valid) {
          setToastError(`Upload rejected (${validation.error_category}): ${validation.message}`);
          return;
        }
        batch.push({
          filename: validation.sanitized_filename,
          content: text,
          language_id: validation.associated_language_id || 'python',
        });
      }
      const res = await api.uploadWorkspaceFiles(batch);
      setEntitlements(res.entitlements);
      for (let i = 0; i < res.uploaded.length; i++) {
        const u = res.uploaded[i];
        const src = batch[i];
        createFile(u.filename, u.language_id || 'python', src?.content ?? '', undefined, u.id);
      }
      setToastError(null);
    } catch (err) {
      const qErr = extractQuotaError(err);
      if (qErr) {
        setLimitModal(qErr);
        api.getEntitlements().then(setEntitlements).catch(() => {});
        return;
      }
      setToastError(err instanceof Error ? err.message : 'File upload failed.');
    }
  };

  // Group files by folder prefix for collapsible nested folder tree
  const grouped = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const visible = q ? files.filter((f) => f.filename.toLowerCase().includes(q)) : files;
    const rootFiles: WorkspaceFile[] = [];
    const folders: Record<string, WorkspaceFile[]> = {};

    for (const f of visible) {
      const idx = f.filename.lastIndexOf('/');
      if (idx === -1) {
        rootFiles.push(f);
      } else {
        const dir = f.filename.slice(0, idx);
        if (!folders[dir]) folders[dir] = [];
        folders[dir].push(f);
      }
    }
    return { rootFiles, folderNames: Object.keys(folders).sort(), folders };
  }, [files, searchQuery]);

  const renderFileRow = (file: WorkspaceFile, indent = false) => {
    const isActive = file.id === activeFileId;
    const isRenaming = renamingId === file.id;
    const displayName = indent ? file.filename.split('/').pop() || file.filename : file.filename;

    return (
      <div
        key={file.id}
        onClick={() => !isRenaming && selectFile(file.id)}
        className={`group flex items-center justify-between py-1.5 text-xs cursor-pointer border-l-2 transition-colors ${
          indent ? 'pl-6 pr-3' : 'px-3'
        } ${
          isActive
            ? 'border-white/75 bg-white/[0.06] text-[#F2F2F2]'
            : 'border-transparent text-[#A0A0A0] hover:bg-white/[0.03] hover:text-[#F2F2F2]'
        }`}
      >
        <div className="flex items-center gap-2 min-w-0 flex-1">
          <FileCode2 className={`h-3.5 w-3.5 shrink-0 ${isActive ? 'text-[#F2F2F2]' : 'text-[#707070] group-hover:text-[#A0A0A0]'}`} />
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
                className="w-full rounded border border-white/30 bg-[#080808] px-1.5 py-0.5 text-xs text-[#F2F2F2] focus:outline-none"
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
              <button onClick={() => setRenamingId(null)} className="text-[#707070] hover:text-[#F2F2F2]">
                <X className="h-3 w-3" />
              </button>
            </div>
          ) : (
            <span className="truncate font-mono" title={file.filename}>
              {displayName}
              {file.dirty && <span className="ml-1.5 text-[#F59E0B]">●</span>}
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
              className="rounded p-0.5 text-[#707070] hover:text-[#F2F2F2]"
            >
              <Edit3 className="h-3 w-3" />
            </button>
            {files.length > 1 && (
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  void handleDelete(file);
                }}
                title="Delete"
                className="rounded p-0.5 text-[#707070] hover:text-[#EF4444]"
              >
                <Trash2 className="h-3 w-3" />
              </button>
            )}
          </div>
        )}
      </div>
    );
  };

  return (
    <aside className="flex h-full w-56 shrink-0 flex-col border-r border-white/[0.09] bg-[#101010]/85 backdrop-blur-md">
      <div className="flex items-center justify-between border-b border-white/[0.09] px-3 py-2">
        <span className="text-[11px] font-medium uppercase tracking-[0.16em] text-[#A0A0A0]">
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
            className="rounded-md p-1 text-[#A0A0A0] transition-colors hover:bg-white/[0.07] hover:text-[#F2F2F2]"
          >
            <Plus className="h-3.5 w-3.5" />
          </button>
          <button
            onClick={() => fileInputRef.current?.click()}
            title="Upload Source File"
            className="rounded-md p-1 text-[#A0A0A0] transition-colors hover:bg-white/[0.07] hover:text-[#F2F2F2]"
          >
            <Upload className="h-3.5 w-3.5" />
          </button>
          <button
            onClick={handleDownloadActive}
            title="Download Active File"
            className="rounded-md p-1 text-[#A0A0A0] transition-colors hover:bg-white/[0.07] hover:text-[#F2F2F2]"
          >
            <Download className="h-3.5 w-3.5" />
          </button>
          <input
            ref={fileInputRef}
            type="file"
            multiple
            className="hidden"
            accept=".c,.cpp,.cc,.cxx,.py,.java,.js,.ts,.go,.rs,.php,.rb,.sql,.sh"
            onChange={handleUpload}
          />
        </div>
      </div>

      {/* File Search */}
      <div className="border-b border-white/[0.09] px-2.5 py-2">
        <div className="relative">
          <Search className="h-3 w-3 text-[#707070] absolute left-2.5 top-2" />
          <input
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Filter files..."
            className="w-full rounded-md border border-white/[0.09] bg-[#080808]/90 pl-7 pr-2 py-1 text-[11px] text-[#F2F2F2] placeholder-[#707070] focus:border-white/30 focus:outline-none"
          />
        </div>
      </div>

      {creating && (
        <div className="border-b border-white/[0.09] bg-[#080808]/90 p-2.5 space-y-2">
          <select
            value={newLang}
            onChange={(e) => {
              const lid = e.target.value;
              setNewLang(lid);
              const spec = languages.find((l) => l.id === lid);
              if (spec) setNewName(`untitled${spec.extensions[0]}`);
            }}
            style={{ colorScheme: 'dark' }}
            className="w-full rounded-md border border-white/[0.1] bg-[#101010] px-2 py-1 text-xs text-[#F2F2F2] focus:border-white/30 focus:outline-none"
          >
            {languages.map((l) => (
              <option key={l.id} value={l.id} className="bg-[#101010]">
                {l.display_name} ({l.extensions[0]})
              </option>
            ))}
          </select>
          <input
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleCreate()}
            placeholder="src/script.py"
            className="w-full rounded-md border border-white/[0.1] bg-[#101010] px-2 py-1 text-xs text-[#F2F2F2] placeholder-[#707070] focus:border-white/30 focus:outline-none"
          />
          <div className="flex justify-end gap-1.5">
            <button
              onClick={() => setCreating(false)}
              className="rounded-md border border-white/[0.1] bg-white/[0.025] px-2.5 py-0.5 text-[11px] text-[#A0A0A0] hover:text-[#F2F2F2]"
            >
              Cancel
            </button>
            <button
              onClick={handleCreate}
              className="rounded-md border border-white/25 bg-white/[0.12] px-2.5 py-0.5 text-[11px] font-medium text-[#F2F2F2] hover:bg-white/[0.18]"
            >
              Create
            </button>
          </div>
        </div>
      )}

      <div className="flex-1 overflow-y-auto py-1">
        {grouped.folderNames.map((dir) => {
          const isCollapsed = Boolean(collapsedDirs[dir]);
          return (
            <div key={dir}>
              <button
                onClick={() => setCollapsedDirs((s) => ({ ...s, [dir]: !s[dir] }))}
                className="flex w-full items-center gap-1.5 px-2.5 py-1 text-xs text-[#A0A0A0] hover:bg-white/[0.03] hover:text-[#F2F2F2]"
              >
                {isCollapsed ? <ChevronRight className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
                {isCollapsed ? (
                  <Folder className="h-3.5 w-3.5 text-[#A0A0A0]" />
                ) : (
                  <FolderOpen className="h-3.5 w-3.5 text-[#F2F2F2]" />
                )}
                <span className="truncate font-mono">{dir}</span>
              </button>
              {!isCollapsed && grouped.folders[dir].map((f) => renderFileRow(f, true))}
            </div>
          );
        })}

        {grouped.rootFiles.map((f) => renderFileRow(f, false))}
      </div>

      <div className="border-t border-white/[0.09] bg-[#080808]/60 px-3 py-2.5 text-[10px] text-[#707070] space-y-1.5">
        {entitlements && (
          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="uppercase tracking-wider text-[#A0A0A0]">Slots ({entitlements.plan})</span>
              <span
                className={`font-mono font-semibold ${
                  entitlements.quotas.active_files.status === 'exhausted'
                    ? 'text-[#EF4444]'
                    : entitlements.quotas.active_files.status === 'warning'
                    ? 'text-[#F59E0B]'
                    : 'text-[#10B981]'
                }`}
              >
                {entitlements.quotas.active_files.used}/{entitlements.quotas.active_files.limit ?? '∞'}
              </span>
            </div>
            <div className="h-1 w-full overflow-hidden rounded-full bg-white/[0.06]">
              <div
                className={`h-full transition-all ${
                  entitlements.quotas.active_files.status === 'exhausted'
                    ? 'bg-[#EF4444]'
                    : entitlements.quotas.active_files.status === 'warning'
                    ? 'bg-[#F59E0B]'
                    : 'bg-[#10B981]'
                }`}
                style={{
                  width: `${
                    entitlements.quotas.active_files.limit
                      ? Math.min(100, Math.round((entitlements.quotas.active_files.used / entitlements.quotas.active_files.limit) * 100))
                      : 15
                  }%`,
                }}
              />
            </div>
          </div>
        )}
        <div className="text-[#A0A0A0]">12 Languages · Local Drafts Saved</div>
        <div className="text-[#707070]">Upload never auto-executes</div>
      </div>
    </aside>
  );
};
