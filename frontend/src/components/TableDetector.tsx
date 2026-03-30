import { useState, useEffect, type CSSProperties } from 'react';
import {
  Table2,
  Download,
  Database,
  Brain,
  Eye,
  Layers,
  Cpu,
  DollarSign,
  Calendar,
  Key,
  Mail,
  Percent,
  Hash,
  Type,
  Loader2,
  Sparkles,
} from 'lucide-react';
import {
  getTablePreview,
  getEditedPreview,
  suggestEdits,
  applyEdit,
  applyAllEdits,
  undoEdit,
  aiEdit,
} from '../api/client';
import { useAppStore } from '../stores/appStore';
import AISuggestions from './AISuggestions';
import ActivityBadge from './ActivityBadge';
import type { DetectedTable, SemanticType } from '../stores/appStore';
import QualityBadge from './QualityBadge';

interface Props {
  jobId: string;
  tables: (DetectedTable & { sheet: string })[];
  onExportParquet: (regionId: string) => void;
  onLoadToDelta: (regionId: string) => void;
}

const METHOD_CONFIG: Record<string, { label: string; icon: typeof Brain }> = {
  llm: { label: 'AI', icon: Brain },
  vision: { label: 'Vision', icon: Eye },
  merged: { label: 'Merged', icon: Layers },
  heuristic: { label: 'Heuristic', icon: Cpu },
  ai_normalized: { label: 'AI Normalized', icon: Sparkles },
};

const SEMANTIC_ICON_MAP: Record<string, typeof DollarSign> = {
  currency: DollarSign,
  date: Calendar,
  key: Key,
  email: Mail,
  percentage: Percent,
  number: Hash,
  identifier: Key,
  text: Type,
};

function SemanticChips({ types }: { types?: SemanticType[] }) {
  if (!types || types.length === 0) return null;

  const unique = new Map<string, SemanticType>();
  for (const t of types) {
    const k = t.semantic_type?.toLowerCase();
    if (k && !unique.has(k)) unique.set(k, t);
  }

  return (
    <div className="flex items-center gap-1 flex-wrap">
      {[...unique.entries()].slice(0, 5).map(([key, st]) => {
        const Icon = SEMANTIC_ICON_MAP[key];
        return (
          <span
            key={key}
            title={`${st.column}: ${key}${st.is_key ? ' (key)' : ''}`}
            className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-xs"
            style={{
              backgroundColor: 'var(--color-surface-container)',
              color: 'var(--color-on-surface-variant)',
            }}
          >
            {Icon && <Icon className="w-3 h-3" />}
            {key}
          </span>
        );
      })}
      {unique.size > 5 && (
        <span className="text-xs" style={{ color: 'var(--color-outline)' }}>
          +{unique.size - 5}
        </span>
      )}
    </div>
  );
}

function DetectionMethodBadge({ method }: { method?: string }) {
  const config = METHOD_CONFIG[method || 'heuristic'] ?? METHOD_CONFIG.heuristic;
  const Icon = config.icon;
  return (
    <span
      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium"
      style={{
        backgroundColor: 'var(--color-surface-container)',
        color: 'var(--color-on-surface-variant)',
      }}
    >
      <Icon className="w-3 h-3" />
      {config.label}
    </span>
  );
}

const previewCache = new Map<
  string,
  { headers: string[]; rows: Record<string, unknown>[]; total_rows: number; table_name: string; location: string }
>();

function InlineTablePreview({ jobId, regionId }: { jobId: string; regionId: string }) {
  const cacheKey = `${jobId}:${regionId}`;
  const cached = previewCache.get(cacheKey);
  const version = useAppStore((s) => s.previewVersions[cacheKey] || 0);
  const [data, setData] = useState<{
    headers: string[];
    rows: Record<string, unknown>[];
    total_rows: number;
    table_name: string;
    location: string;
  } | null>(cached ?? null);
  const [loading, setLoading] = useState(!cached);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (version > 0) {
      previewCache.delete(cacheKey);
      if (data) setRefreshing(true);
      else setLoading(true);

      getEditedPreview(jobId, regionId, 10)
        .then((res) => {
          const entry = {
            headers: res.headers,
            rows: res.rows,
            total_rows: res.total_rows,
            table_name: res.table_name ?? '',
            location: res.location ?? '',
          };
          setData(entry);
        })
        .catch((e) => setError(e instanceof Error ? e.message : 'Failed to load'))
        .finally(() => { setLoading(false); setRefreshing(false); });
      return;
    }

    const cachedEntry = previewCache.get(cacheKey);
    if (cachedEntry) {
      setData(cachedEntry);
      setLoading(false);
      return;
    }
    getTablePreview(jobId, regionId, 10)
      .then((res) => {
        const entry = {
          headers: res.headers,
          rows: res.rows,
          total_rows: res.total_rows,
          table_name: res.table_name,
          location: res.location,
        };
        previewCache.set(cacheKey, entry);
        setData(entry);
      })
      .catch((e) => setError(e instanceof Error ? e.message : 'Failed to load'))
      .finally(() => setLoading(false));
  }, [jobId, regionId, cacheKey, version]);

  if (loading)
    return (
      <div className="flex items-center gap-2 py-4 text-sm" style={{ color: 'var(--color-outline)' }}>
        <Loader2 className="w-4 h-4 animate-spin" /> Loading preview...
      </div>
    );
  if (error)
    return (
      <div className="py-3 text-sm" style={{ color: 'var(--color-danger)' }}>
        {error}
      </div>
    );
  if (!data || data.headers.length === 0)
    return (
      <div className="py-3 text-sm" style={{ color: 'var(--color-outline)' }}>
        No data in this region.
      </div>
    );

  return (
    <div className="relative">
      <div className="rounded overflow-hidden" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
        <div className="overflow-x-auto max-h-72">
          <table className="w-full text-sm">
            <thead className="sticky top-0 z-10" style={{ backgroundColor: 'var(--color-surface-container)' }}>
              <tr>
                {data.headers.map((h) => (
                  <th
                    key={h}
                    className="px-3 py-2 text-left font-medium whitespace-nowrap text-xs"
                    style={{
                      color: 'var(--color-on-surface-variant)',
                      borderBottom: '1px solid var(--color-outline-variant)',
                    }}
                  >
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.rows.map((row, i) => (
                <tr
                  key={i}
                  className="[&:hover]:bg-[var(--color-surface-low)]"
                  style={{ borderBottom: '1px solid var(--color-outline-variant)' }}
                >
                  {data.headers.map((h) => (
                    <td
                      key={h}
                      className="px-3 py-1.5 text-xs truncate max-w-48"
                      style={{ color: 'var(--color-on-surface)' }}
                    >
                      {row[h] != null ? (
                        String(row[h])
                      ) : (
                        <span className="italic" style={{ color: 'var(--color-outline)' }}>
                          null
                        </span>
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div
          className="px-3 py-1.5 text-xs"
          style={{
            backgroundColor: 'var(--color-surface-low)',
            color: 'var(--color-on-surface-variant)',
          }}
        >
          {data.table_name} · {data.location} · showing {data.rows.length} of {data.total_rows} rows
        </div>
      </div>
      {refreshing && (
        <div
          className="absolute inset-0 flex items-center justify-center rounded z-10 animate-pulse"
          style={{ backgroundColor: 'rgba(252, 248, 249, 0.75)' }}
        >
          <span className="text-xs flex items-center gap-1.5" style={{ color: 'var(--color-on-surface-variant)' }}>
            <Loader2 className="w-3.5 h-3.5 animate-spin" /> Refreshing...
          </span>
        </div>
      )}
    </div>
  );
}

const sectionLabelClass = 'text-xs font-semibold uppercase tracking-widest';
const sectionLabelStyle = {
  color: 'var(--color-on-surface-variant)',
  letterSpacing: '0.08em',
} as const;

function classificationIconStyle(classification: string | undefined): CSSProperties {
  if (classification === 'table') {
    return { backgroundColor: 'var(--color-surface-container)', color: 'var(--color-success)' };
  }
  if (classification === 'metadata') {
    return { backgroundColor: 'var(--color-surface-container)', color: 'var(--color-indigo)' };
  }
  return { backgroundColor: 'var(--color-surface-high)', color: 'var(--color-outline)' };
}

function classificationBadgeStyle(classification: string | undefined): CSSProperties {
  if (classification === 'table') {
    return { backgroundColor: 'var(--color-surface-container)', color: 'var(--color-on-surface)' };
  }
  if (classification === 'metadata') {
    return { backgroundColor: 'var(--color-surface-container)', color: 'var(--color-on-surface-variant)' };
  }
  return { backgroundColor: 'var(--color-surface-high)', color: 'var(--color-on-surface-variant)' };
}

export default function TableDetector({ jobId, tables, onExportParquet, onLoadToDelta }: Props) {
  const {
    editHistories,
    setEditHistory,
    updateSuggestion,
    addAppliedEdit,
    removeEdit,
    activities,
    setActivity,
    pushUndo,
    selectedModel,
    bumpPreviewVersion,
  } = useAppStore();

  const [expandedTables, setExpandedTables] = useState<Set<string>>(new Set());
  const [applyingId, setApplyingId] = useState<string | null>(null);
  const [suggestingFor, setSuggestingFor] = useState<Set<string>>(new Set());

  const handleSuggest = async (regionId: string) => {
    const key = `${jobId}:${regionId}`;
    if (editHistories[key]?.suggestions?.length) return;

    setSuggestingFor((prev) => new Set(prev).add(regionId));
    setActivity(`suggest-${regionId}`, { status: 'loading', message: 'Generating suggestions...' });
    try {
      const result = await suggestEdits(jobId, regionId, selectedModel);
      setEditHistory(key, {
        edits: editHistories[key]?.edits || [],
        suggestions: result.suggestions.map((s) => ({ ...s, applied: false })),
      });
      setActivity(`suggest-${regionId}`, {
        status: 'done',
        message: `${result.suggestions.length} suggestions`,
      });
    } catch {
      setActivity(`suggest-${regionId}`, {
        status: 'error',
        message: 'Failed to generate suggestions',
      });
    } finally {
      setSuggestingFor((prev) => {
        const n = new Set(prev);
        n.delete(regionId);
        return n;
      });
    }
  };

  const handleAccept = async (regionId: string, editId: string) => {
    const key = `${jobId}:${regionId}`;
    setApplyingId(editId);
    try {
      const result = await applyEdit(jobId, regionId, editId);
      updateSuggestion(key, editId, { applied: true });
      addAppliedEdit(key, {
        edit_id: result.edit_id,
        action_type: '',
        column: null,
        description: result.description,
        timestamp: new Date().toISOString(),
        affected_rows: 0,
      });
      pushUndo({
        id: result.edit_id,
        description: result.description,
        jobId,
        regionId,
        editId: result.edit_id,
        timestamp: Date.now(),
      });
      bumpPreviewVersion(key);
    } catch (e) {
      console.error('Apply failed:', e);
    } finally {
      setApplyingId(null);
    }
  };

  const handleAcceptAll = async (regionId: string) => {
    const key = `${jobId}:${regionId}`;
    const autoFixable =
      editHistories[key]?.suggestions?.filter((s) => s.auto_fixable && !s.applied) || [];
    if (autoFixable.length === 0) return;

    setActivity(`apply-all-${regionId}`, { status: 'loading', message: 'Applying all fixes...' });
    try {
      const ids = autoFixable.map((s) => s.edit_id);
      const result = await applyAllEdits(jobId, regionId, ids);
      for (const s of autoFixable) {
        updateSuggestion(key, s.edit_id, { applied: true });
      }
      setActivity(`apply-all-${regionId}`, {
        status: 'done',
        message: `${result.applied_count} fixes applied`,
      });
      bumpPreviewVersion(key);
    } catch {
      setActivity(`apply-all-${regionId}`, { status: 'error', message: 'Failed to apply' });
    }
  };

  const handleUndo = async (regionId: string, editId: string) => {
    const key = `${jobId}:${regionId}`;
    try {
      await undoEdit(jobId, regionId, editId);
      updateSuggestion(key, editId, { applied: false });
      removeEdit(key, editId);
      bumpPreviewVersion(key);
    } catch (e) {
      console.error('Undo failed:', e);
    }
  };

  const handleAIEdit = async (regionId: string, instruction: string) => {
    const key = `${jobId}:${regionId}`;
    setActivity(`ai-edit-${regionId}`, { status: 'loading', message: 'AI editing...' });
    try {
      const result = await aiEdit(jobId, regionId, instruction, selectedModel);
      addAppliedEdit(key, {
        edit_id: result.edit_id,
        action_type: 'ai_transform',
        column: null,
        description: result.description,
        timestamp: new Date().toISOString(),
        affected_rows: 0,
      });
      pushUndo({
        id: result.edit_id,
        description: result.description,
        jobId,
        regionId,
        editId: result.edit_id,
        timestamp: Date.now(),
      });
      setActivity(`ai-edit-${regionId}`, { status: 'done', message: 'AI edit applied' });
      bumpPreviewVersion(key);
    } catch {
      setActivity(`ai-edit-${regionId}`, { status: 'error', message: 'AI edit failed' });
    }
  };

  const togglePreview = (regionId: string) => {
    setExpandedTables((prev) => {
      const next = new Set(prev);
      if (next.has(regionId)) next.delete(regionId);
      else next.add(regionId);
      return next;
    });
  };

  if (tables.length === 0) {
    return (
      <div
        className="rounded-xl p-8 text-center"
        style={{ backgroundColor: 'var(--color-surface-lowest)', color: 'var(--color-outline)' }}
      >
        No tables detected yet. Upload and parse an Excel file first.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <h3 className={sectionLabelClass} style={sectionLabelStyle}>
        Detected Tables ({tables.length})
      </h3>

      {tables.map((table) => {
        const displayName = table.suggested_name
          ? table.suggested_name.replace(/_/g, ' ')
          : `${table.sheet} · ${table.location}`;

        return (
          <div key={table.region_id} className="rounded-xl p-4 transition-opacity" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-start gap-3 min-w-0 flex-1">
                <div
                  className="w-10 h-10 rounded-lg flex items-center justify-center shrink-0"
                  style={classificationIconStyle(table.classification)}
                >
                  <Table2 className="w-5 h-5" />
                </div>
                <div className="min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-semibold capitalize truncate" style={{ color: 'var(--color-on-surface)' }}>
                      {displayName}
                    </span>
                    <span className="text-xs shrink-0" style={{ color: 'var(--color-outline)' }}>
                      {table.location}
                    </span>
                  </div>

                  {table.description && (
                    <p className="text-xs mt-0.5 line-clamp-2" style={{ color: 'var(--color-on-surface-variant)' }}>
                      {table.description}
                    </p>
                  )}

                  <div className="flex items-center gap-2 mt-2 flex-wrap">
                    <DetectionMethodBadge method={table.detection_method} />

                    <span
                      className="px-2 py-0.5 rounded-full text-xs font-medium"
                      style={classificationBadgeStyle(table.classification)}
                    >
                      {table.classification}
                    </span>

                    <span className="text-xs" style={{ color: 'var(--color-on-surface-variant)' }}>
                      {table.confidence > 0
                        ? `${(table.confidence * 100).toFixed(0)}%`
                        : '—'}
                    </span>

                    {table.row_count > 0 && (
                      <span className="text-xs" style={{ color: 'var(--color-outline)' }}>
                        {table.row_count}r &times; {table.col_count}c
                      </span>
                    )}

                    <QualityBadge
                      score={table.quality_score ?? null}
                      issues={table.quality_issues}
                    />
                  </div>

                  {table.semantic_types && table.semantic_types.length > 0 && (
                    <div className="mt-2">
                      <SemanticChips types={table.semantic_types} />
                    </div>
                  )}
                </div>
              </div>

              <div className="flex gap-2 shrink-0">
                {table.classification === 'table' && (
                  <>
                    <button
                      type="button"
                      onClick={() => onExportParquet(table.region_id)}
                      className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg transition-colors"
                      style={{ color: 'var(--color-on-surface-variant)' }}
                      onMouseEnter={(e) => {
                        e.currentTarget.style.backgroundColor = 'var(--color-surface-high)';
                      }}
                      onMouseLeave={(e) => {
                        e.currentTarget.style.backgroundColor = 'transparent';
                      }}
                    >
                      <Download className="w-3.5 h-3.5" />
                      Parquet
                    </button>
                    <button
                      type="button"
                      onClick={() => onLoadToDelta(table.region_id)}
                      className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg transition-opacity hover:opacity-90"
                      style={{ backgroundColor: 'var(--color-indigo)', color: 'white' }}
                    >
                      <Database className="w-3.5 h-3.5" />
                      Load to Table
                    </button>
                  </>
                )}
              </div>
            </div>

            {table.classification === 'table' && (
              <div className="mt-3 space-y-3">
                <div>
                  <button
                    type="button"
                    onClick={() => togglePreview(table.region_id)}
                    className="text-xs font-medium hover:underline"
                    style={{ color: 'var(--color-indigo)' }}
                  >
                    {expandedTables.has(table.region_id) ? 'Hide preview' : 'Preview data →'}
                  </button>
                  {expandedTables.has(table.region_id) && (
                    <div
                      className="mt-2 rounded-lg overflow-hidden"
                      style={{ backgroundColor: 'var(--color-surface-low)' }}
                    >
                      <InlineTablePreview jobId={jobId} regionId={table.region_id} />
                    </div>
                  )}
                </div>

                <div>
                  {!editHistories[`${jobId}:${table.region_id}`]?.suggestions?.length &&
                  !suggestingFor.has(table.region_id) ? (
                    <button
                      type="button"
                      onClick={() => handleSuggest(table.region_id)}
                      className="text-xs font-medium hover:underline flex items-center gap-1"
                      style={{ color: 'var(--color-indigo)' }}
                    >
                      <Sparkles className="w-3.5 h-3.5" />
                      AI Suggestions
                    </button>
                  ) : null}

                  {(editHistories[`${jobId}:${table.region_id}`]?.suggestions?.length > 0 ||
                    suggestingFor.has(table.region_id)) && (
                    <AISuggestions
                      jobId={jobId}
                      regionId={table.region_id}
                      suggestions={editHistories[`${jobId}:${table.region_id}`]?.suggestions || []}
                      onAccept={(editId) => handleAccept(table.region_id, editId)}
                      onAcceptAll={() => handleAcceptAll(table.region_id)}
                      onUndo={(editId) => handleUndo(table.region_id, editId)}
                      onAIEdit={(instruction) => handleAIEdit(table.region_id, instruction)}
                      isLoading={suggestingFor.has(table.region_id)}
                      isApplying={applyingId}
                    />
                  )}
                </div>

                <ActivityBadge
                  status={
                    activities[`apply-all-${table.region_id}`]?.status ||
                    activities[`suggest-${table.region_id}`]?.status ||
                    activities[`ai-edit-${table.region_id}`]?.status ||
                    'idle'
                  }
                  message={
                    activities[`apply-all-${table.region_id}`]?.message ||
                    activities[`suggest-${table.region_id}`]?.message ||
                    activities[`ai-edit-${table.region_id}`]?.message
                  }
                  editCount={editHistories[`${jobId}:${table.region_id}`]?.edits?.length || 0}
                />
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
