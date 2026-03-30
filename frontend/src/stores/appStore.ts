import { create } from 'zustand';

export interface SemanticType {
  column: string;
  semantic_type: string;
  format_hint?: string;
  is_key?: boolean;
}

export interface QualityIssue {
  column: string;
  issue: string;
  suggestion?: string;
  severity: string;
  auto_fixable?: boolean;
}

export interface RelatedTable {
  region_id: string;
  relationship_type: string;
}

export interface DetectedTable {
  region_id: string;
  sheet_name: string;
  location: string;
  classification: string;
  confidence: number;
  row_count: number;
  col_count: number;
  suggested_columns: any[];
  preview_rows: any[];
  suggested_name?: string | null;
  description?: string | null;
  detection_method?: 'heuristic' | 'llm' | 'vision' | 'merged';
  semantic_types?: SemanticType[];
  quality_score?: number | null;
  quality_issues?: QualityIssue[];
  related_tables?: RelatedTable[];
}

export interface SheetInfo {
  name: string;
  index: number;
  row_count: number;
  col_count: number;
  tables: DetectedTable[];
}

export interface AIInsightsData {
  summary: string;
  purpose: string;
  sheet_relationships?: Array<{ from: string; to: string; type: string }>;
  extraction_hints?: string[];
}

export interface EditAction {
  edit_id: string;
  action_type: string;
  column: string | null;
  description: string;
  timestamp: string;
  affected_rows: number;
}

export interface Suggestion {
  edit_id: string;
  action_type: string;
  column: string;
  issue: string;
  description: string;
  severity: 'high' | 'medium' | 'low';
  auto_fixable: boolean;
  affected_rows: number;
  before_after?: {
    before: Record<string, unknown>[];
    after: Record<string, unknown>[];
  };
  applied?: boolean;
}

export interface EditHistory {
  edits: EditAction[];
  suggestions: Suggestion[];
}

export interface ActivityStatus {
  status: 'idle' | 'loading' | 'done' | 'error';
  message?: string;
}

export interface UndoItem {
  id: string;
  description: string;
  jobId: string;
  regionId: string;
  editId: string;
  timestamp: number;
}

export interface NormalizedTableEntry {
  sheet_name: string;
  columns: string[];
  row_count: number;
  preview_rows: Record<string, unknown>[];
  transform_code: string;
  pattern_group: string;
}

export interface Job {
  id: string;
  filename: string;
  mode: string;
  status: string;
  created_at: string;
  sheets: SheetInfo[];
  error: string | null;
  metadata: Record<string, any>;
  ai_summary?: string | null;
  ai_insights?: AIInsightsData | null;
  enhancement_status?: 'pending' | 'running' | 'completed' | 'failed';
  selected_model?: string;
  normalized_tables?: Record<string, NormalizedTableEntry>;
  normalization_status?: string;
}

interface AppState {
  currentJob: Job | null;
  jobs: Job[];
  selectedSheet: string | null;
  selectedTable: DetectedTable | null;
  selectedModel: string;
  isLoading: boolean;
  error: string | null;
  editHistories: Record<string, EditHistory>;
  activities: Record<string, ActivityStatus>;
  undoStack: UndoItem[];
  previewVersions: Record<string, number>;
  normalizedTables: Record<string, NormalizedTableEntry>;
  normalizationStatus: string;
  transformCode: string;

  setCurrentJob: (job: Job | null) => void;
  addJob: (job: Job) => void;
  updateJob: (job: Job) => void;
  setSelectedSheet: (name: string | null) => void;
  setSelectedTable: (table: DetectedTable | null) => void;
  setSelectedModel: (model: string) => void;
  setLoading: (loading: boolean) => void;
  setError: (error: string | null) => void;
  setEditHistory: (key: string, history: EditHistory) => void;
  addAppliedEdit: (key: string, edit: EditAction) => void;
  removeEdit: (key: string, editId: string) => void;
  updateSuggestion: (key: string, editId: string, updates: Partial<Suggestion>) => void;
  setActivity: (name: string, status: ActivityStatus) => void;
  clearActivity: (name: string) => void;
  pushUndo: (item: UndoItem) => void;
  popUndo: (id: string) => void;
  clearOldUndos: () => void;
  bumpPreviewVersion: (key: string) => void;
  setNormalizedTables: (tables: Record<string, NormalizedTableEntry>) => void;
  setNormalizationStatus: (status: string) => void;
  setTransformCode: (code: string) => void;
  reset: () => void;
}

export const useAppStore = create<AppState>((set) => ({
  currentJob: null,
  jobs: [],
  selectedSheet: null,
  selectedTable: null,
  selectedModel: 'databricks-claude-sonnet-4-6',
  isLoading: false,
  error: null,
  editHistories: {},
  activities: {},
  undoStack: [],
  previewVersions: {},
  normalizedTables: {},
  normalizationStatus: 'pending',
  transformCode: '',

  setCurrentJob: (job) => set({ currentJob: job, error: null }),
  addJob: (job) => set((s) => ({ jobs: [job, ...s.jobs] })),
  updateJob: (job) =>
    set((s) => ({
      jobs: s.jobs.map((j) => (j.id === job.id ? job : j)),
      currentJob: s.currentJob?.id === job.id ? job : s.currentJob,
    })),
  setSelectedSheet: (name) => set({ selectedSheet: name }),
  setSelectedTable: (table) => set({ selectedTable: table }),
  setSelectedModel: (model) => set({ selectedModel: model }),
  setLoading: (loading) => set({ isLoading: loading }),
  setError: (error) => set({ error }),
  setEditHistory: (key, history) =>
    set((s) => ({
      editHistories: { ...s.editHistories, [key]: history },
    })),
  addAppliedEdit: (key, edit) =>
    set((s) => {
      const existing = s.editHistories[key] || { edits: [], suggestions: [] };
      return {
        editHistories: {
          ...s.editHistories,
          [key]: { ...existing, edits: [...existing.edits, edit] },
        },
      };
    }),
  removeEdit: (key, editId) =>
    set((s) => {
      const existing = s.editHistories[key];
      if (!existing) return s;
      return {
        editHistories: {
          ...s.editHistories,
          [key]: {
            ...existing,
            edits: existing.edits.filter((e) => e.edit_id !== editId),
          },
        },
      };
    }),
  updateSuggestion: (key, editId, updates) =>
    set((s) => {
      const existing = s.editHistories[key];
      if (!existing) return s;
      return {
        editHistories: {
          ...s.editHistories,
          [key]: {
            ...existing,
            suggestions: existing.suggestions.map((sg) =>
              sg.edit_id === editId ? { ...sg, ...updates } : sg
            ),
          },
        },
      };
    }),
  setActivity: (name, status) =>
    set((s) => ({
      activities: { ...s.activities, [name]: status },
    })),
  clearActivity: (name) =>
    set((s) => {
      const next = { ...s.activities };
      delete next[name];
      return { activities: next };
    }),
  pushUndo: (item) =>
    set((s) => ({
      undoStack: [item, ...s.undoStack].slice(0, 10),
    })),
  popUndo: (id) =>
    set((s) => ({
      undoStack: s.undoStack.filter((u) => u.id !== id),
    })),
  clearOldUndos: () =>
    set((s) => ({
      undoStack: s.undoStack.filter((u) => Date.now() - u.timestamp < 30000),
    })),
  bumpPreviewVersion: (key) =>
    set((s) => ({
      previewVersions: { ...s.previewVersions, [key]: (s.previewVersions[key] || 0) + 1 },
    })),
  setNormalizedTables: (tables) => set({ normalizedTables: tables }),
  setNormalizationStatus: (status) => set({ normalizationStatus: status }),
  setTransformCode: (code) => set({ transformCode: code }),
  reset: () =>
    set({
      currentJob: null,
      selectedSheet: null,
      selectedTable: null,
      isLoading: false,
      error: null,
      editHistories: {},
      activities: {},
      undoStack: [],
      previewVersions: {},
      normalizedTables: {},
      normalizationStatus: 'pending',
      transformCode: '',
    }),
}));
