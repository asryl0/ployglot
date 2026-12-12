import { create } from 'zustand';
import { STARTER_TEMPLATES } from '../data/sampleFiles';
import type {
  DebugAnalyzeResponse,
  DebugCorrectResponse,
  DebugVerifyResponse,
  EntitlementsResponse,
  ExecutionResultResponse,
  FlowchartGenerateResponse,
  FlowchartNodeData,
  HealthResponse,
  IntelligenceAnalyzeResponse,
  LanguageDetectionResult,
  LanguageSpec,
  QuotaExceededDetail,
} from '../types/api';

export interface WorkspaceFile {
  id: string;
  filename: string;
  languageId: string;
  content: string;
  savedContent: string;
  revisionId: string;
  serverRevisionId?: string;
  workspaceItemId?: string;
  dirty: boolean;
}

export interface EditorFocusBanner {
  lineStart: number;
  lineEnd: number;
  title: string;
  reason: string;
  severity: 'running' | 'stopped' | 'error' | 'focus';
}

export type ConsoleTab = 'output' | 'diagnostics' | 'how_i_read' | 'ai_debug' | 'tests';
export type AppView = 'ide' | 'flowchart' | 'liquid-glass' | 'login' | 'register';
export type SaveStatus = 'idle' | 'saving' | 'saved' | 'failed';

export interface AuthUser {
  id: string;
  username: string;
  email: string;
}

export interface ConflictState {
  path: string;
  serverRevisionId: string;
  serverContent: string;
  localContent: string;
}

export interface OnlineCollaborator {
  username: string;
  role: string;
}

function makeRev(fileId: string): string {
  return `${fileId}_rev_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
}

const DRAFT_STORAGE_KEY = 'codepilot_local_drafts_v1';

function loadDraftFiles(): WorkspaceFile[] | null {
  try {
    const raw = localStorage.getItem(DRAFT_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as WorkspaceFile[];
    return Array.isArray(parsed) && parsed.length > 0 ? parsed : null;
  } catch {
    return null;
  }
}

function saveDraftFiles(files: WorkspaceFile[]): void {
  try {
    localStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify(files));
  } catch {
    /* quota ignored */
  }
}

const initialFiles: WorkspaceFile[] = [
  {
    id: 'file_py',
    filename: STARTER_TEMPLATES.python.filename,
    languageId: 'python',
    content: STARTER_TEMPLATES.python.content,
    savedContent: STARTER_TEMPLATES.python.content,
    revisionId: makeRev('file_py'),
    dirty: false,
  },
  {
    id: 'file_sql',
    filename: STARTER_TEMPLATES.sql.filename,
    languageId: 'sql',
    content: STARTER_TEMPLATES.sql.content,
    savedContent: STARTER_TEMPLATES.sql.content,
    revisionId: makeRev('file_sql'),
    dirty: false,
  },
  {
    id: 'file_c',
    filename: STARTER_TEMPLATES.c.filename,
    languageId: 'c',
    content: STARTER_TEMPLATES.c.content,
    savedContent: STARTER_TEMPLATES.c.content,
    revisionId: makeRev('file_c'),
    dirty: false,
  },
];

interface IdeState {
  view: AppView;
  consoleTab: ConsoleTab;
  health: HealthResponse | null;
  languages: LanguageSpec[];
  files: WorkspaceFile[];
  activeFileId: string;
  stdin: string;

  // Persistent Project Sync, Autosave & Live Collaboration
  activeProjectId: string | null;
  activeProjectName: string | null;
  saveStatus: SaveStatus;
  conflictState: ConflictState | null;
  onlineCollaborators: OnlineCollaborator[];

  // Live backend results
  isRunning: boolean;
  isAnalyzing: boolean;
  isDebugging: boolean;
  isCorrecting: boolean;
  isVerifying: boolean;
  isGeneratingFlowchart: boolean;

  executionResult: ExecutionResultResponse | null;
  detection: LanguageDetectionResult | null;
  howIRead: IntelligenceAnalyzeResponse | null;
  debugResult: DebugAnalyzeResponse | null;
  correctionResult: DebugCorrectResponse | null;
  verifyResult: DebugVerifyResponse | null;
  flowchart: FlowchartGenerateResponse | null;
  selectedFlowchartNode: FlowchartNodeData | null;
  focusBanner: EditorFocusBanner | null;
  showCorrectionModal: boolean;
  toastError: string | null;
  entitlements: EntitlementsResponse | null;
  limitModal: QuotaExceededDetail | null;
  authUser: AuthUser | null;
  authChecking: boolean;
  authErrorBanner: string | null;

  // Actions
  setView: (view: AppView) => void;
  setConsoleTab: (tab: ConsoleTab) => void;
  setHealth: (health: HealthResponse) => void;
  setLanguages: (languages: LanguageSpec[]) => void;
  setStdin: (stdin: string) => void;
  setToastError: (msg: string | null) => void;
  setFocusBanner: (banner: EditorFocusBanner | null) => void;
  setShowCorrectionModal: (open: boolean) => void;
  setEntitlements: (entitlements: EntitlementsResponse | null) => void;
  setLimitModal: (detail: QuotaExceededDetail | null) => void;
  setAuthUser: (user: AuthUser | null) => void;
  setAuthChecking: (checking: boolean) => void;
  setAuthErrorBanner: (msg: string | null) => void;

  selectFile: (fileId: string) => void;
  updateActiveContent: (content: string) => void;
  saveActiveFile: () => void;
  setActiveLanguage: (languageId: string, updateFilename?: boolean) => void;
  createFile: (filename: string, languageId: string, content?: string, serverRevisionId?: string, workspaceItemId?: string) => void;
  replaceProjectFiles: (
    incomingFiles: Array<{ filename: string; languageId: string; content: string; serverRevisionId?: string }>
  ) => void;
  renameFile: (fileId: string, newFilename: string) => void;
  deleteFile: (fileId: string) => void;

  setActiveProject: (id: string | null, name: string | null) => void;
  setSaveStatus: (status: SaveStatus) => void;
  setConflictState: (c: ConflictState | null) => void;
  setOnlineCollaborators: (users: OnlineCollaborator[]) => void;
  updateFileRevision: (fileId: string, revisionId: string) => void;

  setExecutionResult: (res: ExecutionResultResponse | null) => void;
  setDetection: (det: LanguageDetectionResult | null) => void;
  setHowIRead: (rep: IntelligenceAnalyzeResponse | null) => void;
  setDebugResult: (res: DebugAnalyzeResponse | null) => void;
  setCorrectionResult: (res: DebugCorrectResponse | null) => void;
  setVerifyResult: (res: DebugVerifyResponse | null) => void;
  setFlowchart: (fc: FlowchartGenerateResponse | null) => void;
  setSelectedFlowchartNode: (node: FlowchartNodeData | null) => void;

  setLoading: (
    key: 'isRunning' | 'isAnalyzing' | 'isDebugging' | 'isCorrecting' | 'isVerifying' | 'isGeneratingFlowchart',
    val: boolean
  ) => void;

  jumpToCodeFromNode: (node: FlowchartNodeData) => void;
}

function viewFromPathname(pathname: string): AppView {
  if (pathname === '/ide') return 'ide';
  if (pathname === '/login') return 'login';
  if (pathname === '/register') return 'register';
  return 'liquid-glass';
}

export const useIdeStore = create<IdeState>((set, get) => {
  const hydratedFiles = loadDraftFiles() || initialFiles;
  const initialView: AppView =
    typeof window !== 'undefined' ? viewFromPathname(window.location.pathname) : 'liquid-glass';
  return {
  view: initialView,
  consoleTab: 'output',
  health: null,
  languages: [],
  files: hydratedFiles,
  activeFileId: hydratedFiles[0].id,
  stdin: '',

  activeProjectId: null,
  activeProjectName: null,
  saveStatus: 'idle',
  conflictState: null,
  onlineCollaborators: [],

  isRunning: false,
  isAnalyzing: false,
  isDebugging: false,
  isCorrecting: false,
  isVerifying: false,
  isGeneratingFlowchart: false,

  executionResult: null,
  detection: null,
  howIRead: null,
  debugResult: null,
  correctionResult: null,
  verifyResult: null,
  flowchart: null,
  selectedFlowchartNode: null,
  focusBanner: null,
  showCorrectionModal: false,
  toastError: null,
  entitlements: null,
  limitModal: null,
  authUser: null,
  authChecking: false,
  authErrorBanner: null,

  setView: (view) => {
    if (typeof window !== 'undefined') {
      const path = window.location.pathname;
      if (view === 'liquid-glass' && path !== '/' && path !== '/liquid-glass') {
        window.history.pushState(null, '', '/');
      } else if (view === 'login' && path !== '/login') {
        window.history.pushState(null, '', '/login');
      } else if (view === 'register' && path !== '/register') {
        window.history.pushState(null, '', '/register');
      } else if ((view === 'ide' || view === 'flowchart') && path !== '/ide') {
        window.history.pushState(null, '', '/ide');
      }
    }
    set({ view });
  },
  setConsoleTab: (consoleTab) => set({ consoleTab }),
  setHealth: (health) => set({ health }),
  setLanguages: (languages) => set({ languages }),
  setStdin: (stdin) => set({ stdin }),
  setToastError: (toastError) => set({ toastError }),
  setFocusBanner: (focusBanner) => set({ focusBanner }),
  setShowCorrectionModal: (showCorrectionModal) => set({ showCorrectionModal }),
  setEntitlements: (entitlements) => set({ entitlements }),
  setLimitModal: (limitModal) => set({ limitModal }),
  setAuthUser: (authUser) => set({ authUser }),
  setAuthChecking: (authChecking) => set({ authChecking }),
  setAuthErrorBanner: (authErrorBanner) => set({ authErrorBanner }),

  selectFile: (fileId) =>
    set({
      activeFileId: fileId,
      focusBanner: null,
      detection: null,
    }),

  updateActiveContent: (content) =>
    set((state) => {
      const files = state.files.map((f) =>
        f.id === state.activeFileId
          ? {
              ...f,
              content,
              dirty: content !== f.savedContent,
              revisionId: makeRev(f.id),
            }
          : f
      );
      saveDraftFiles(files);
      return { files };
    }),

  saveActiveFile: () =>
    set((state) => {
      const files = state.files.map((f) =>
        f.id === state.activeFileId ? { ...f, savedContent: f.content, dirty: false } : f
      );
      saveDraftFiles(files);
      return { files };
    }),

  setActiveLanguage: (languageId, updateFilename = false) =>
    set((state) => {
      const tpl = STARTER_TEMPLATES[languageId];
      const files = state.files.map((f) => {
        if (f.id !== state.activeFileId) return f;
        const nextFilename = updateFilename && tpl ? tpl.filename : f.filename;
        return {
          ...f,
          languageId,
          filename: nextFilename,
          revisionId: makeRev(f.id),
        };
      });
      return { files, detection: null };
    }),

  createFile: (filename, languageId, content, serverRevisionId, workspaceItemId) =>
    set((state) => {
      const id = `file_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`;
      const body = content !== undefined ? content : STARTER_TEMPLATES[languageId]?.content ?? '';
      const newFile: WorkspaceFile = {
        id,
        filename,
        languageId,
        content: body,
        savedContent: body,
        revisionId: makeRev(id),
        serverRevisionId,
        workspaceItemId,
        dirty: false,
      };
      const files = [...state.files, newFile];
      saveDraftFiles(files);
      return {
        files,
        activeFileId: id,
        focusBanner: null,
        detection: null,
      };
    }),

  replaceProjectFiles: (incomingFiles) =>
    set((state) => {
      if (!incomingFiles || incomingFiles.length === 0) return state;
      const now = Date.now().toString(36);
      const nextFiles: WorkspaceFile[] = incomingFiles.map((f, idx) => {
        const id = `file_${now}_${idx}_${Math.random().toString(36).slice(2, 5)}`;
        return {
          id,
          filename: f.filename,
          languageId: f.languageId || 'python',
          content: f.content,
          savedContent: f.content,
          revisionId: makeRev(id),
          serverRevisionId: f.serverRevisionId,
          dirty: false,
        };
      });
      saveDraftFiles(nextFiles);
      return {
        files: nextFiles,
        activeFileId: nextFiles[0].id,
        focusBanner: null,
        detection: null,
        conflictState: null,
      };
    }),

  setActiveProject: (id, name) =>
    set({
      activeProjectId: id,
      activeProjectName: name,
      saveStatus: 'idle',
      conflictState: null,
      ...(id ? {} : { onlineCollaborators: [] }),
    }),

  setSaveStatus: (saveStatus) => set({ saveStatus }),
  setConflictState: (conflictState) => set({ conflictState }),
  setOnlineCollaborators: (onlineCollaborators) => set({ onlineCollaborators }),

  updateFileRevision: (fileId, revisionId) =>
    set((state) => {
      const files = state.files.map((f) => (f.id === fileId ? { ...f, serverRevisionId: revisionId } : f));
      saveDraftFiles(files);
      return { files };
    }),

  renameFile: (fileId, newFilename) =>
    set((state) => ({
      files: state.files.map((f) => (f.id === fileId ? { ...f, filename: newFilename } : f)),
    })),

  deleteFile: (fileId) =>
    set((state) => {
      if (state.files.length <= 1) return state;
      const remaining = state.files.filter((f) => f.id !== fileId);
      const nextActive = state.activeFileId === fileId ? remaining[0].id : state.activeFileId;
      return { files: remaining, activeFileId: nextActive };
    }),

  setExecutionResult: (executionResult) => set({ executionResult }),
  setDetection: (detection) => set({ detection }),
  setHowIRead: (howIRead) => set({ howIRead }),
  setDebugResult: (debugResult) => set({ debugResult }),
  setCorrectionResult: (correctionResult) => set({ correctionResult }),
  setVerifyResult: (verifyResult) => set({ verifyResult }),
  setFlowchart: (flowchart) => set({ flowchart }),
  setSelectedFlowchartNode: (selectedFlowchartNode) => set({ selectedFlowchartNode }),

  setLoading: (key, val) => set({ [key]: val } as Partial<IdeState>),

  jumpToCodeFromNode: (node) => {
    const state = get();
    const targetFile = state.files.find((f) => f.id === node.source_file_id) || state.files.find((f) => f.id === state.activeFileId);
    const sev =
      node.state === 'ERROR'
        ? 'error'
        : node.state === 'RUNNING'
        ? 'running'
        : node.state === 'STOPPED' || node.state === 'WARNING'
        ? 'stopped'
        : 'focus';

    set({
      view: 'ide',
      activeFileId: targetFile ? targetFile.id : state.activeFileId,
      selectedFlowchartNode: node,
      focusBanner: {
        lineStart: node.line_start,
        lineEnd: node.line_end,
        title: `${node.label} (Lines ${node.line_start}${node.line_end !== node.line_start ? `-${node.line_end}` : ''})`,
        reason: `${node.funny_caption} [${node.state} · ${node.evidence_source}]`,
        severity: sev,
      },
    });
  },
  };
});
