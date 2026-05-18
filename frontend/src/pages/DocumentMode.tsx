import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Upload, FileSpreadsheet, Loader2, AlertCircle, CheckCircle2,
  Database, FileText, ListTree, Sparkles, BadgeAlert, RefreshCw,
  Copy, Check, Terminal, ScanLine, Image as ImageIcon, CloudUpload,
  Wand2, Eye,
} from 'lucide-react';
import {
  uploadDocumentIntel,
  getDocumentJob,
  loadDocumentToDelta,
  subscribeDocumentActivity,
  getSettings,
  listWarehouses,
  listCatalogs,
  listSchemas,
  listVolumes,
  type DocumentJobData,
  type DocumentIngestRequest,
  type WarehouseInfo,
} from '../api/client';
import { useDocumentStore } from '../stores/documentStore';

interface CatalogInfo { name: string; comment?: string | null }
interface SchemaInfo { name: string; comment?: string | null }
interface VolumeInfo { name: string; full_name?: string; comment?: string }

const POLL_INTERVAL_MS = 1500;

type FormState = Required<Pick<DocumentIngestRequest,
  'warehouse_id' | 'target_catalog' | 'target_schema' | 'inbox_volume'
>> & {
  target_table: string;
  chunk_table: string;
  endpoint: string;
  write_chunks: boolean;
};

const DEFAULT_FORM: FormState = {
  warehouse_id: '',
  target_catalog: '',
  target_schema: '',
  inbox_volume: '',
  target_table: 'exceliber_documents',
  chunk_table: 'exceliber_document_chunks',
  endpoint: '',
  write_chunks: true,
};

export default function DocumentMode() {
  const {
    currentJob, activity, isUploading, isLoadingToDelta,
    setCurrentJob, addActivity, clearActivity, setUploading, setLoadingToDelta, reset,
  } = useDocumentStore();

  const [form, setForm] = useState<FormState>(DEFAULT_FORM);
  const [formError, setFormError] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [betaEnabled, setBetaEnabled] = useState<boolean | null>(null);

  const [warehouses, setWarehouses] = useState<WarehouseInfo[]>([]);
  const [catalogs, setCatalogs] = useState<CatalogInfo[]>([]);
  const [schemas, setSchemas] = useState<SchemaInfo[]>([]);
  const [volumes, setVolumes] = useState<VolumeInfo[]>([]);
  const [selectedVolume, setSelectedVolume] = useState<string>('');
  const [loadingWh, setLoadingWh] = useState(false);
  const [loadingCats, setLoadingCats] = useState(false);
  const [loadingSchemas, setLoadingSchemas] = useState(false);
  const [loadingVols, setLoadingVols] = useState(false);
  const [resourceError, setResourceError] = useState<string | null>(null);

  const eventSourceRef = useRef<EventSource | null>(null);
  const pollTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Hydrate defaults from /api/settings (workspace defaults), and check beta flag.
  useEffect(() => {
    getSettings()
      .then((r) => {
        const s = r.settings || {};
        setBetaEnabled(!!s.document_intelligence_beta);
        setForm((prev) => ({
          ...prev,
          warehouse_id: prev.warehouse_id || (s.databricks?.warehouse_id ?? s['databricks.warehouse_id'] ?? ''),
          target_catalog: prev.target_catalog || (s.databricks?.catalog ?? s['databricks.catalog'] ?? ''),
          target_schema: prev.target_schema || (s.databricks?.schema ?? s['databricks.schema'] ?? ''),
        }));
      })
      .catch(() => setBetaEnabled(false));
  }, []);

  // Load warehouses + catalogs once beta is confirmed enabled.
  const loadWarehouses = useCallback(async () => {
    setLoadingWh(true);
    setResourceError(null);
    try {
      const r = await listWarehouses();
      setWarehouses(r.warehouses || []);
    } catch (e) {
      setResourceError(e instanceof Error ? e.message : 'Failed to list warehouses');
    } finally {
      setLoadingWh(false);
    }
  }, []);

  const loadCatalogs = useCallback(async () => {
    setLoadingCats(true);
    setResourceError(null);
    try {
      const r = await listCatalogs() as { catalogs?: CatalogInfo[] };
      setCatalogs(r.catalogs || []);
    } catch (e) {
      setResourceError(e instanceof Error ? e.message : 'Failed to list catalogs');
    } finally {
      setLoadingCats(false);
    }
  }, []);

  useEffect(() => {
    if (betaEnabled !== true) return;
    loadWarehouses();
    loadCatalogs();
  }, [betaEnabled, loadWarehouses, loadCatalogs]);

  // When catalog changes, reload schemas and clear downstream selections.
  useEffect(() => {
    if (!form.target_catalog) {
      setSchemas([]);
      return;
    }
    let cancelled = false;
    setLoadingSchemas(true);
    listSchemas(form.target_catalog)
      .then((r) => {
        if (cancelled) return;
        const list = (r as { schemas?: SchemaInfo[] }).schemas || [];
        setSchemas(list);
      })
      .catch((e) => {
        if (!cancelled) setResourceError(e instanceof Error ? e.message : 'Failed to list schemas');
      })
      .finally(() => { if (!cancelled) setLoadingSchemas(false); });
    return () => { cancelled = true; };
  }, [form.target_catalog]);

  // When catalog+schema set, list volumes in that schema.
  useEffect(() => {
    if (!form.target_catalog || !form.target_schema) {
      setVolumes([]);
      return;
    }
    let cancelled = false;
    setLoadingVols(true);
    listVolumes(form.target_catalog, form.target_schema)
      .then((r) => {
        if (cancelled) return;
        setVolumes(r.volumes || []);
      })
      .catch((e) => {
        if (!cancelled) setResourceError(e instanceof Error ? e.message : 'Failed to list volumes');
      })
      .finally(() => { if (!cancelled) setLoadingVols(false); });
    return () => { cancelled = true; };
  }, [form.target_catalog, form.target_schema]);

  // Derive inbox_volume path from catalog/schema/volume picks.
  useEffect(() => {
    if (form.target_catalog && form.target_schema && selectedVolume) {
      const path = `/Volumes/${form.target_catalog}/${form.target_schema}/${selectedVolume}`;
      setForm((s) => (s.inbox_volume === path ? s : { ...s, inbox_volume: path }));
    }
  }, [form.target_catalog, form.target_schema, selectedVolume]);

  const warehouseOptions = useMemo(
    () => warehouses.map((w) => ({
      value: w.id,
      label: `${w.name} (${w.size ?? w.type ?? '—'}) · ${w.state}`,
    })),
    [warehouses],
  );

  // Subscribe to activity stream when a job is created.
  useEffect(() => {
    if (!currentJob) return;
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }
    const es = subscribeDocumentActivity(currentJob.id, (event) => addActivity(event));
    eventSourceRef.current = es;
    return () => { es.close(); };
  }, [currentJob?.id, addActivity]);

  // Poll job state until ready_for_preview / completed / failed.
  useEffect(() => {
    if (!currentJob) return;
    if (
      currentJob.status === 'ready_for_preview' ||
      currentJob.status === 'completed' ||
      currentJob.status === 'failed'
    ) {
      return;
    }
    const tick = async () => {
      try {
        const updated = await getDocumentJob(currentJob.id);
        setCurrentJob(updated);
      } catch (e) {
        console.error('Poll failed', e);
      }
    };
    pollTimerRef.current = setTimeout(tick, POLL_INTERVAL_MS);
    return () => {
      if (pollTimerRef.current) clearTimeout(pollTimerRef.current);
    };
  }, [currentJob, setCurrentJob]);

  const handleUpload = useCallback(async (file: File) => {
    setFormError(null);
    if (!form.warehouse_id || !form.target_catalog || !form.target_schema || !form.inbox_volume) {
      setFormError('Warehouse ID, target catalog/schema, and inbox volume are required.');
      return;
    }
    if (!form.inbox_volume.startsWith('/Volumes/')) {
      setFormError('Inbox volume must start with /Volumes/.');
      return;
    }

    setUploading(true);
    clearActivity();
    try {
      const job = await uploadDocumentIntel(file, {
        warehouse_id: form.warehouse_id,
        target_catalog: form.target_catalog,
        target_schema: form.target_schema,
        target_table: form.target_table,
        chunk_table: form.chunk_table,
        inbox_volume: form.inbox_volume,
        write_chunks: form.write_chunks,
        endpoint: form.endpoint || undefined,
      });
      setCurrentJob(job);
    } catch (e) {
      setFormError(e instanceof Error ? e.message : 'Upload failed');
    } finally {
      setUploading(false);
    }
  }, [form, setUploading, clearActivity, setCurrentJob]);

  const handleLoadToDelta = useCallback(async () => {
    if (!currentJob) return;
    setLoadingToDelta(true);
    try {
      await loadDocumentToDelta(currentJob.id);
      const refreshed = await getDocumentJob(currentJob.id);
      setCurrentJob(refreshed);
    } catch (e) {
      setFormError(e instanceof Error ? e.message : 'Load failed');
    } finally {
      setLoadingToDelta(false);
    }
  }, [currentJob, setLoadingToDelta, setCurrentJob]);

  if (betaEnabled === false) {
    return (
      <div className="space-y-6">
        <BetaHeader />
        <div
          className="rounded-xl p-6 flex items-start gap-3"
          style={{ backgroundColor: 'var(--color-warning-container)', color: 'var(--color-on-warning-container)' }}
        >
          <BadgeAlert className="w-5 h-5 mt-0.5 shrink-0" />
          <div>
            <p className="font-semibold text-sm">Document Intelligence (BETA) is not enabled.</p>
            <p className="text-sm mt-1 opacity-90">
              Go to Admin {'>'} Feature Flags and toggle "Document Intelligence (Beta)" on to use this mode.
              Requires the <code>EXCELIBER_DOC_INTEL_ENABLED</code> env var to be set in app.yaml.
            </p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <BetaHeader />

      {/* Config form */}
      <section
        className="rounded-xl p-6"
        style={{ backgroundColor: 'var(--color-surface-low)' }}
      >
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-sm font-semibold" style={{ color: 'var(--color-on-surface)' }}>
            Target configuration
          </h3>
          <button
            type="button"
            onClick={() => { loadWarehouses(); loadCatalogs(); }}
            disabled={loadingWh || loadingCats}
            className="text-xs flex items-center gap-1 px-2 py-1 rounded disabled:opacity-50"
            style={{ color: 'var(--color-outline)' }}
            title="Refresh workspace resources"
          >
            <RefreshCw className={`w-3 h-3 ${loadingWh || loadingCats ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>

        {resourceError && (
          <div
            className="rounded-md px-3 py-2 text-xs mb-3 flex items-start gap-2"
            style={{ backgroundColor: 'var(--color-error-container)', color: 'var(--color-danger)' }}
          >
            <AlertCircle className="w-3 h-3 mt-0.5 shrink-0" />
            {resourceError}
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Select
            label="SQL warehouse"
            value={form.warehouse_id}
            onChange={(v) => setForm((s) => ({ ...s, warehouse_id: v }))}
            options={warehouseOptions}
            loading={loadingWh}
            placeholder={warehouses.length ? 'Select a warehouse' : 'No warehouses found'}
          />
          <Field
            label="Vision endpoint (optional)"
            value={form.endpoint}
            onChange={(v) => setForm((s) => ({ ...s, endpoint: v }))}
            placeholder="databricks-claude-sonnet-4-6"
            hint="Default is Claude Sonnet 4.6 — returns disciplined JSON from prompt instructions. Use llama-4-maverick if you want responseFormat=json_schema."
          />
          <Select
            label="Target catalog"
            value={form.target_catalog}
            onChange={(v) => {
              setForm((s) => ({ ...s, target_catalog: v, target_schema: '', inbox_volume: '' }));
              setSelectedVolume('');
            }}
            options={catalogs.map((c) => ({ value: c.name, label: c.name }))}
            loading={loadingCats}
            placeholder={catalogs.length ? 'Select a catalog' : 'No catalogs visible'}
          />
          <Select
            label="Target schema"
            value={form.target_schema}
            onChange={(v) => {
              setForm((s) => ({ ...s, target_schema: v, inbox_volume: '' }));
              setSelectedVolume('');
            }}
            options={schemas.map((s) => ({ value: s.name, label: s.name }))}
            loading={loadingSchemas}
            disabled={!form.target_catalog}
            placeholder={
              !form.target_catalog ? 'Pick a catalog first'
                : schemas.length ? 'Select a schema'
                  : 'No schemas in this catalog'
            }
          />
          <Select
            label="Inbox volume"
            value={selectedVolume}
            onChange={setSelectedVolume}
            options={volumes.map((v) => ({ value: v.name, label: v.full_name ? v.full_name : v.name }))}
            loading={loadingVols}
            disabled={!form.target_catalog || !form.target_schema}
            placeholder={
              !form.target_schema ? 'Pick catalog and schema first'
                : volumes.length ? 'Select a volume'
                  : 'No volumes in this schema'
            }
            hint={form.inbox_volume ? `Path: ${form.inbox_volume}` : undefined}
          />
          <Field
            label="Documents table"
            value={form.target_table}
            onChange={(v) => setForm((s) => ({ ...s, target_table: v }))}
          />
          <Field
            label="Chunks table"
            value={form.chunk_table}
            onChange={(v) => setForm((s) => ({ ...s, chunk_table: v }))}
          />
          <label className="flex items-center gap-2 text-sm" style={{ color: 'var(--color-on-surface)' }}>
            <input
              type="checkbox"
              checked={form.write_chunks}
              onChange={(e) => setForm((s) => ({ ...s, write_chunks: e.target.checked }))}
            />
            Write RAG chunks sidecar table
          </label>
        </div>
      </section>

      {/* Upload zone */}
      {!currentJob && (
        <UploadZone
          isDragging={isDragging}
          setIsDragging={setIsDragging}
          isUploading={isUploading}
          onUpload={handleUpload}
        />
      )}

      {formError && (
        <div
          className="rounded-lg px-4 py-3 text-sm flex items-start gap-2"
          style={{ backgroundColor: 'var(--color-error-container)', color: 'var(--color-danger)' }}
        >
          <AlertCircle className="w-4 h-4 mt-0.5 shrink-0" />
          {formError}
        </div>
      )}

      {/* Job state */}
      {currentJob && (
        <JobView
          job={currentJob}
          activity={activity}
          onLoadToDelta={handleLoadToDelta}
          isLoadingToDelta={isLoadingToDelta}
          onReset={() => reset()}
        />
      )}
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Subcomponents
// ─────────────────────────────────────────────────────────────────────────────

function BetaHeader() {
  return (
    <div className="flex items-start justify-between gap-3">
      <div className="flex items-start gap-3">
        <div
          className="w-10 h-10 rounded-xl flex items-center justify-center"
          style={{ backgroundColor: 'var(--color-surface-container)' }}
        >
          <Sparkles className="w-5 h-5" style={{ color: 'var(--color-indigo)' }} />
        </div>
        <div>
          <div className="flex items-center gap-2">
            <h1
              className="text-2xl font-semibold"
              style={{ color: 'var(--color-on-surface)', letterSpacing: '-0.02em' }}
            >
              Document Intelligence
            </h1>
            <span
              className="text-[10px] font-bold px-1.5 py-0.5 rounded"
              style={{ backgroundColor: 'var(--color-warning)', color: 'white' }}
            >
              BETA
            </span>
          </div>
          <p className="text-sm mt-1" style={{ color: 'var(--color-outline)' }}>
            Extract a description, structured JSON, and form objects from Excel forms with embedded images and checkboxes.
            Writes to a Delta table ready for RAG and Knowledge Assistant.
          </p>
        </div>
      </div>
    </div>
  );
}

function Field({
  label, value, onChange, placeholder, hint,
}: { label: string; value: string; onChange: (v: string) => void; placeholder?: string; hint?: string }) {
  return (
    <label className="block">
      <span className="text-xs font-medium" style={{ color: 'var(--color-outline)' }}>{label}</span>
      <input
        type="text"
        className="mt-1 w-full text-sm rounded-md px-3 py-2 focus:outline-none focus:ring-2 focus:ring-offset-0 transition-shadow"
        style={{
          backgroundColor: 'var(--color-surface-container)',
          color: 'var(--color-on-surface)',
          border: '1px solid var(--color-outline-variant)',
        }}
        value={value}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
      />
      {hint && (
        <span className="block text-[10px] mt-1 opacity-70" style={{ color: 'var(--color-outline)' }}>
          {hint}
        </span>
      )}
    </label>
  );
}

interface SelectOption { value: string; label: string }

function Select({
  label, value, onChange, options, placeholder, loading, disabled, hint,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: SelectOption[];
  placeholder?: string;
  loading?: boolean;
  disabled?: boolean;
  hint?: string;
}) {
  return (
    <label className="block">
      <span className="text-xs font-medium flex items-center gap-1.5" style={{ color: 'var(--color-outline)' }}>
        {label}
        {loading && <Loader2 className="w-3 h-3 animate-spin" />}
      </span>
      <select
        className="mt-1 w-full text-sm rounded-md px-3 py-2 disabled:opacity-50 disabled:cursor-not-allowed"
        style={{
          backgroundColor: 'var(--color-surface-container)',
          color: 'var(--color-on-surface)',
          border: '1px solid var(--color-outline-variant)',
        }}
        value={value}
        disabled={disabled || loading}
        onChange={(e) => onChange(e.target.value)}
      >
        <option value="">{placeholder ?? 'Select...'}</option>
        {options.map((o) => (
          <option key={o.value} value={o.value}>{o.label}</option>
        ))}
      </select>
      {hint && (
        <span className="block text-[10px] mt-1 font-mono opacity-70" style={{ color: 'var(--color-outline)' }}>
          {hint}
        </span>
      )}
    </label>
  );
}

function UploadZone({
  isDragging, setIsDragging, isUploading, onUpload,
}: {
  isDragging: boolean;
  setIsDragging: (v: boolean) => void;
  isUploading: boolean;
  onUpload: (file: File) => Promise<void>;
}) {
  return (
    <div
      onDragOver={(e) => { e.preventDefault(); setIsDragging(true); }}
      onDragLeave={() => setIsDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setIsDragging(false);
        const file = e.dataTransfer.files[0];
        if (file) onUpload(file);
      }}
      className={`relative rounded-xl p-16 text-center transition-all cursor-pointer ${
        isUploading ? 'opacity-60 pointer-events-none' : ''
      }`}
      style={{
        backgroundColor: isDragging ? 'var(--color-surface-high)' : 'var(--color-surface-low)',
        border: '1px dashed var(--color-outline-variant)',
      }}
    >
      <input
        type="file"
        accept=".xlsx,.xls,.xlsm"
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) onUpload(file);
        }}
        className="absolute inset-0 opacity-0 cursor-pointer"
        disabled={isUploading}
      />
      <div className="flex flex-col items-center gap-3">
        <div
          className="w-14 h-14 rounded-full flex items-center justify-center"
          style={{ backgroundColor: 'var(--color-surface-container)' }}
        >
          {isUploading ? (
            <Loader2 className="w-6 h-6 animate-spin" style={{ color: 'var(--color-indigo)' }} />
          ) : (
            <Upload className="w-6 h-6" style={{ color: 'var(--color-indigo)' }} />
          )}
        </div>
        <p className="text-sm font-medium" style={{ color: 'var(--color-on-surface)' }}>
          Drop an Excel form here, or click to browse
        </p>
        <p className="text-xs" style={{ color: 'var(--color-outline)' }}>
          .xlsx, .xls, .xlsm  · Files with checkboxes, images, and form controls work best
        </p>
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Pipeline stage model
// ─────────────────────────────────────────────────────────────────────────────

type StageKey = 'inventory' | 'render' | 'stage' | 'compose' | 'run' | 'preview';
type StagePhase = 'idle' | 'active' | 'done' | 'failed';

interface Stage {
  key: StageKey;
  label: string;
  hint: string;
  icon: React.ComponentType<{ className?: string }>;
}

const STAGES: Stage[] = [
  { key: 'inventory', label: 'Inventory',  hint: 'Scan workbook', icon: ScanLine },
  { key: 'render',    label: 'Render',     hint: 'Sheet → PNG',   icon: ImageIcon },
  { key: 'stage',     label: 'Stage',      hint: 'Upload to Volume', icon: CloudUpload },
  { key: 'compose',   label: 'Compose SQL', hint: 'Build ai_query', icon: Wand2 },
  { key: 'run',       label: 'Run AI',     hint: 'Execute on warehouse', icon: Terminal },
  { key: 'preview',   label: 'Preview',    hint: 'Review extracted JSON', icon: Eye },
];

function deriveStagePhases(job: DocumentJobData): Record<StageKey, StagePhase> {
  const has = (k: string) => !!(job.metadata && (job.metadata as Record<string, unknown>)[k]);
  const isFailed = job.status === 'failed';
  const isReady  = job.status === 'ready_for_preview' || job.status === 'loading' || job.status === 'completed';

  // Default everything idle
  const phases: Record<StageKey, StagePhase> = {
    inventory: 'idle', render: 'idle', stage: 'idle',
    compose: 'idle', run: 'idle', preview: 'idle',
  };

  // Resolve forward through the pipeline based on what's true.
  switch (job.status) {
    case 'pending':
      // nothing started
      break;
    case 'inventorying':
      phases.inventory = 'active';
      break;
    case 'rendering':
      phases.inventory = 'done';
      phases.render = 'active';
      break;
    case 'extracting':
      phases.inventory = 'done';
      phases.render = 'done';
      phases.stage = 'done';
      // Compose appears done if we have SQL in metadata, else active.
      phases.compose = has('proposed_sql') ? 'done' : 'active';
      phases.run = has('proposed_sql') ? 'active' : 'idle';
      break;
    case 'ready_for_preview':
    case 'loading':
    case 'completed':
      phases.inventory = 'done';
      phases.render = 'done';
      phases.stage = 'done';
      phases.compose = 'done';
      phases.run = 'done';
      phases.preview = isReady ? 'done' : 'active';
      break;
    case 'failed':
      // Mark the latest active stage as failed.
      // (We don't know exactly where; use a best-effort guess.)
      break;
    default:
      break;
  }

  if (isFailed) {
    // Walk backwards, find the first non-idle and mark failed.
    const order: StageKey[] = ['preview', 'run', 'compose', 'stage', 'render', 'inventory'];
    for (const k of order) {
      if (phases[k] === 'active' || phases[k] === 'done') {
        phases[k] = 'failed';
        break;
      }
    }
    // If nothing was active, fail at inventory.
    if (Object.values(phases).every((p) => p === 'idle')) {
      phases.inventory = 'failed';
    }
  }
  return phases;
}

// ─────────────────────────────────────────────────────────────────────────────
// Job view
// ─────────────────────────────────────────────────────────────────────────────

function JobView({
  job, activity, onLoadToDelta, isLoadingToDelta, onReset,
}: {
  job: DocumentJobData;
  activity: { ts: number; message: string; level: string }[];
  onLoadToDelta: () => void;
  isLoadingToDelta: boolean;
  onReset: () => void;
}) {
  const phases = useMemo(() => deriveStagePhases(job), [job]);
  const meta = job.metadata as Record<string, string> | undefined;
  const proposedSql = meta?.proposed_sql || '';
  const endpointUsed = meta?.endpoint_used || job.result?.model_used || '';
  const volumePath = meta?.volume_path || '';

  return (
    <div className="space-y-6">
      {/* Status header — sober, no AI-slop card-in-card */}
      <div
        className="rounded-xl px-5 py-4 flex items-center gap-4"
        style={{
          backgroundColor: 'var(--color-surface-low)',
          animation: 'stageRise 350ms cubic-bezier(0.22, 1, 0.36, 1) both',
        }}
      >
        <div
          className="w-9 h-9 rounded-lg flex items-center justify-center shrink-0"
          style={{ backgroundColor: 'var(--color-surface-container)' }}
        >
          <FileSpreadsheet className="w-4 h-4" style={{ color: 'var(--color-indigo)' }} />
        </div>
        <div className="flex-1 min-w-0">
          <p className="text-sm font-semibold truncate" style={{ color: 'var(--color-on-surface)' }}>
            {job.filename}
          </p>
          <p className="text-xs mt-0.5 flex items-center gap-2 flex-wrap" style={{ color: 'var(--color-outline)' }}>
            <StatusBadge status={job.status} />
            {endpointUsed && (
              <>
                <span aria-hidden>·</span>
                <span className="font-mono">{endpointUsed}</span>
              </>
            )}
          </p>
        </div>
        <button
          type="button"
          onClick={onReset}
          className="text-xs px-3 py-1.5 rounded-md transition-colors"
          style={{ backgroundColor: 'var(--color-surface-container)', color: 'var(--color-outline)' }}
          onMouseEnter={(e) => (e.currentTarget.style.backgroundColor = 'var(--color-surface-high)')}
          onMouseLeave={(e) => (e.currentTarget.style.backgroundColor = 'var(--color-surface-container)')}
        >
          New document
        </button>
      </div>

      {/* Pipeline stages */}
      <PipelineStages phases={phases} />

      {job.error && (
        <div
          className="rounded-lg px-4 py-3 text-sm flex items-start gap-2"
          style={{
            backgroundColor: 'var(--color-error-container)',
            color: 'var(--color-danger)',
            animation: 'stageRise 250ms ease-out both',
          }}
        >
          <AlertCircle className="w-4 h-4 mt-0.5 shrink-0" />
          <span>{job.error}</span>
        </div>
      )}

      {/* AI-generated SQL preview — appears the moment metadata.proposed_sql is set */}
      {proposedSql && (
        <SqlPreview
          sql={proposedSql}
          endpoint={endpointUsed}
          volumePath={volumePath}
          isRunning={phases.run === 'active'}
        />
      )}

      {/* Activity log */}
      <ActivityLog activity={activity} inFlight={!['ready_for_preview','completed','failed'].includes(job.status)} />

      {/* Result preview */}
      {job.result && <ResultPreview result={job.result} />}

      {/* Load action */}
      {job.status === 'ready_for_preview' && (
        <div
          className="flex justify-end"
          style={{ animation: 'stageRise 350ms cubic-bezier(0.22, 1, 0.36, 1) both' }}
        >
          <button
            type="button"
            onClick={onLoadToDelta}
            disabled={isLoadingToDelta}
            className="flex items-center gap-2 px-5 py-2.5 text-sm font-medium rounded-lg disabled:opacity-50 transition-transform active:scale-[0.98]"
            style={{ backgroundColor: 'var(--color-indigo)', color: 'white' }}
          >
            {isLoadingToDelta ? <Loader2 className="w-4 h-4 animate-spin" /> : <Database className="w-4 h-4" />}
            Load to Delta
          </button>
        </div>
      )}

      {job.status === 'completed' && (
        <div
          className="rounded-lg px-4 py-3 text-sm flex items-center gap-2"
          style={{
            backgroundColor: 'var(--color-surface-low)',
            color: 'var(--color-success)',
            animation: 'stageRise 350ms cubic-bezier(0.22, 1, 0.36, 1) both',
          }}
        >
          <CheckCircle2 className="w-4 h-4" style={{ animation: 'successCheckPulse 380ms ease-out both' }} />
          Document and {job.result?.chunks.length ?? 0} chunk(s) written to Delta. Ready for RAG / Knowledge Assistant.
        </div>
      )}
    </div>
  );
}

function StatusBadge({ status }: { status: DocumentJobData['status'] }) {
  const color =
    status === 'failed' ? 'var(--color-danger)' :
    status === 'completed' ? 'var(--color-success)' :
    status === 'ready_for_preview' ? 'var(--color-indigo)' :
    'var(--color-outline)';
  return (
    <span
      style={{ color, letterSpacing: '0.04em' }}
      className="font-mono uppercase text-[11px] font-semibold"
    >
      {status.replace(/_/g, ' ')}
    </span>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Pipeline stages strip
// ─────────────────────────────────────────────────────────────────────────────

function PipelineStages({ phases }: { phases: Record<StageKey, StagePhase> }) {
  return (
    <section
      className="rounded-xl px-5 py-5"
      style={{
        backgroundColor: 'var(--color-surface-low)',
        animation: 'stageRise 350ms cubic-bezier(0.22, 1, 0.36, 1) both',
        animationDelay: '40ms',
      }}
    >
      <div className="flex items-center justify-between mb-4">
        <h3 className="text-sm font-semibold" style={{ color: 'var(--color-on-surface)' }}>
          Pipeline
        </h3>
        <span className="text-[11px]" style={{ color: 'var(--color-outline)' }}>
          {STAGES.filter((s) => phases[s.key] === 'done').length} of {STAGES.length} stages complete
        </span>
      </div>
      <ol
        className="grid gap-2"
        style={{ gridTemplateColumns: `repeat(${STAGES.length}, minmax(0, 1fr))` }}
      >
        {STAGES.map((stage, idx) => (
          <StageCell
            key={stage.key}
            index={idx + 1}
            stage={stage}
            phase={phases[stage.key]}
            isLast={idx === STAGES.length - 1}
          />
        ))}
      </ol>
    </section>
  );
}

function StageCell({
  stage, phase, index, isLast,
}: { stage: Stage; phase: StagePhase; index: number; isLast: boolean }) {
  const Icon = stage.icon;

  const surface =
    phase === 'active' ? 'var(--color-surface-container)' :
    phase === 'done'   ? 'var(--color-surface-container)' :
    phase === 'failed' ? 'var(--color-error-container)' :
                         'var(--color-surface-low)';

  const iconColor =
    phase === 'active' ? 'var(--color-indigo)' :
    phase === 'done'   ? 'var(--color-success)' :
    phase === 'failed' ? 'var(--color-danger)' :
                         'var(--color-outline-variant)';

  const labelColor =
    phase === 'idle' ? 'var(--color-outline-variant)' :
    phase === 'failed' ? 'var(--color-danger)' :
                         'var(--color-on-surface)';

  return (
    <li
      className="relative rounded-lg px-3 py-3 overflow-hidden"
      style={{
        backgroundColor: surface,
        border: `1px solid ${phase === 'active' ? 'var(--color-indigo)' : 'transparent'}`,
        transition: 'background-color 220ms ease, border-color 220ms ease',
      }}
    >
      {/* Active-stage horizontal trace dot */}
      {phase === 'active' && (
        <span
          className="pointer-events-none absolute top-0 left-0 h-[2px] w-[12px] rounded-full"
          style={{
            backgroundColor: 'var(--color-indigo)',
            animation: 'stageTraceDot 1400ms cubic-bezier(0.22, 1, 0.36, 1) infinite',
            boxShadow: '0 0 8px var(--color-indigo)',
          }}
        />
      )}

      <div className="flex items-center justify-between mb-1.5">
        <span
          className="text-[10px] font-mono"
          style={{ color: 'var(--color-outline)', opacity: phase === 'idle' ? 0.5 : 1 }}
        >
          {String(index).padStart(2, '0')}
        </span>
        {phase === 'done' && <Check className="w-3.5 h-3.5" style={{ color: 'var(--color-success)' }} />}
        {phase === 'active' && (
          <Loader2 className="w-3.5 h-3.5 animate-spin" style={{ color: 'var(--color-indigo)' }} />
        )}
        {phase === 'failed' && <AlertCircle className="w-3.5 h-3.5" style={{ color: 'var(--color-danger)' }} />}
      </div>

      <div className="flex items-center gap-2 mb-0.5">
        <Icon className="w-3.5 h-3.5" />
        <span className="text-xs font-semibold" style={{ color: labelColor }}>{stage.label}</span>
      </div>
      <p className="text-[10px] leading-tight" style={{ color: 'var(--color-outline)', opacity: phase === 'idle' ? 0.5 : 1 }}>
        {stage.hint}
      </p>

      {/* Spacer note: we intentionally don't draw a connector line between cells —
          the grid + numbered "01..06" + arrow-less rhythm communicates order without
          the AI-default "connected nodes" cliche. */}
      {!isLast && null}
      <style>{`
        /* re-key icon color to follow phase via inline color cascade */
      `}</style>
      <span style={{ display: 'none' }}>{iconColor}</span>
    </li>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// AI-generated SQL preview
// ─────────────────────────────────────────────────────────────────────────────

const SQL_KEYWORDS = new Set([
  'SELECT','FROM','WHERE','AS','LIMIT','AND','OR','NOT','NULL','IS','IN','ON','JOIN',
  'CAST','LEFT','RIGHT','INNER','OUTER','GROUP','BY','ORDER','HAVING','WITH','INSERT',
  'INTO','VALUES','UPDATE','DELETE','CREATE','TABLE','VOLUME','VARIANT','TRUE','FALSE',
]);

function highlightSql(sql: string): React.ReactNode[] {
  // Lightweight, dependency-free tokenizer — splits into strings, comments,
  // keywords, function names, identifiers, numbers, and punctuation.
  const tokens: React.ReactNode[] = [];
  // Combined regex: match strings, comments, identifiers, numbers, or single chars.
  const re = /('[^']*'|--[^\n]*|\/\*[\s\S]*?\*\/|[A-Za-z_][A-Za-z_0-9]*|\d+(?:\.\d+)?|=>|::|[(),;:.])|(\s+)|(.)/g;
  let m: RegExpExecArray | null;
  let key = 0;
  while ((m = re.exec(sql)) !== null) {
    const t = m[1];
    const ws = m[2];
    const other = m[3];
    if (ws) {
      tokens.push(ws);
      continue;
    }
    if (other) {
      tokens.push(other);
      continue;
    }
    if (!t) continue;
    if (t.startsWith("'")) {
      tokens.push(<span key={key++} style={{ color: '#16a34a' }}>{t}</span>);
    } else if (t.startsWith('--') || t.startsWith('/*')) {
      tokens.push(<span key={key++} style={{ color: 'var(--color-outline)' }}>{t}</span>);
    } else if (SQL_KEYWORDS.has(t.toUpperCase())) {
      tokens.push(<span key={key++} style={{ color: 'var(--color-indigo-deep)', fontWeight: 600 }}>{t}</span>);
    } else if (/^\d/.test(t)) {
      tokens.push(<span key={key++} style={{ color: '#9333ea' }}>{t}</span>);
    } else if (t === '=>' || t === '::') {
      tokens.push(<span key={key++} style={{ color: 'var(--color-indigo)' }}>{t}</span>);
    } else {
      // Plain identifier — peek at next non-space char to detect function calls.
      const rest = sql.slice(re.lastIndex);
      const nextChar = rest.match(/^\s*(\S)/)?.[1];
      if (nextChar === '(') {
        tokens.push(<span key={key++} style={{ color: '#0891b2', fontWeight: 500 }}>{t}</span>);
      } else {
        tokens.push(<span key={key++}>{t}</span>);
      }
    }
  }
  return tokens;
}

function SqlPreview({
  sql, endpoint, volumePath, isRunning,
}: { sql: string; endpoint: string; volumePath: string; isRunning: boolean }) {
  const [copied, setCopied] = useState(false);
  const lines = sql.split('\n');

  const handleCopy = useCallback(async () => {
    try {
      await navigator.clipboard.writeText(sql);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      // ignore
    }
  }, [sql]);

  return (
    <section
      className="rounded-xl overflow-hidden"
      style={{
        backgroundColor: 'var(--color-surface-low)',
        animation: 'stageRise 350ms cubic-bezier(0.22, 1, 0.36, 1) both',
        animationDelay: '80ms',
      }}
    >
      <header
        className="px-5 py-3.5 flex items-center justify-between gap-3"
        style={{ borderBottom: '1px solid var(--color-outline-variant)' }}
      >
        <div className="flex items-center gap-2.5 min-w-0">
          <Terminal className="w-4 h-4 shrink-0" style={{ color: 'var(--color-indigo)' }} />
          <div className="min-w-0">
            <h3 className="text-sm font-semibold" style={{ color: 'var(--color-on-surface)' }}>
              AI-generated SQL · ai_query
            </h3>
            <p className="text-[11px] mt-0.5 flex items-center gap-2 flex-wrap" style={{ color: 'var(--color-outline)' }}>
              <span className="font-mono">{endpoint || '—'}</span>
              <span aria-hidden>·</span>
              <span className="font-mono truncate">{volumePath || '—'}</span>
              {isRunning && (
                <>
                  <span aria-hidden>·</span>
                  <span className="inline-flex items-center gap-1" style={{ color: 'var(--color-indigo)' }}>
                    <span
                      className="w-1.5 h-1.5 rounded-full"
                      style={{
                        backgroundColor: 'var(--color-indigo)',
                        animation: 'pulseIndigo 1.4s ease-in-out infinite',
                      }}
                    />
                    Running on warehouse
                  </span>
                </>
              )}
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={handleCopy}
          className="text-[11px] px-2.5 py-1.5 rounded-md inline-flex items-center gap-1.5 transition-colors shrink-0"
          style={{
            backgroundColor: copied ? 'var(--color-surface-container)' : 'var(--color-surface-container)',
            color: copied ? 'var(--color-success)' : 'var(--color-outline)',
          }}
          onMouseEnter={(e) => (e.currentTarget.style.color = 'var(--color-on-surface)')}
          onMouseLeave={(e) => {
            e.currentTarget.style.color = copied ? 'var(--color-success)' : 'var(--color-outline)';
          }}
        >
          {copied ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
          {copied ? 'Copied' : 'Copy SQL'}
        </button>
      </header>

      <pre
        className="text-[12px] leading-relaxed overflow-x-auto"
        style={{ backgroundColor: 'var(--color-surface-lowest)', margin: 0 }}
      >
        <code className="grid" style={{ gridTemplateColumns: 'min-content 1fr', gap: 0, padding: '14px 0' }}>
          {lines.map((line, i) => (
            <Fragment key={i}>
              <span
                className="px-4 select-none text-right font-mono text-[10px]"
                style={{ color: 'var(--color-outline-variant)' }}
              >
                {i + 1}
              </span>
              <span
                className="pr-5 font-mono"
                style={{ color: 'var(--color-on-surface)', whiteSpace: 'pre' }}
              >
                {line ? highlightSql(line) : ' '}
              </span>
            </Fragment>
          ))}
        </code>
      </pre>
    </section>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Activity log
// ─────────────────────────────────────────────────────────────────────────────

function ActivityLog({
  activity, inFlight,
}: { activity: { ts: number; message: string; level: string }[]; inFlight: boolean }) {
  const scrollRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [activity.length]);
  return (
    <section
      className="rounded-xl px-5 py-4"
      style={{
        backgroundColor: 'var(--color-surface-low)',
        animation: 'stageRise 350ms cubic-bezier(0.22, 1, 0.36, 1) both',
        animationDelay: '120ms',
      }}
    >
      <div className="flex items-center justify-between mb-3">
        <h3 className="text-sm font-semibold flex items-center gap-2" style={{ color: 'var(--color-on-surface)' }}>
          Activity
          {inFlight && (
            <span
              className="text-[10px] font-mono px-1.5 py-0.5 rounded"
              style={{ backgroundColor: 'var(--color-surface-container)', color: 'var(--color-indigo)' }}
            >
              LIVE
            </span>
          )}
        </h3>
        <span className="text-[11px]" style={{ color: 'var(--color-outline)' }}>
          {activity.length} event{activity.length === 1 ? '' : 's'}
        </span>
      </div>
      <div
        ref={scrollRef}
        className="font-mono text-[11.5px] space-y-1 max-h-56 overflow-y-auto dark-scrollbar"
        style={{ color: 'var(--color-outline)' }}
      >
        {activity.length === 0 && (
          <p className="opacity-60">Waiting for first event…</p>
        )}
        {activity.map((a, i) => {
          const ts = new Date(a.ts * 1000).toLocaleTimeString();
          const tone =
            a.level === 'error'   ? 'var(--color-danger)' :
            a.level === 'warning' ? 'var(--color-warning)' :
            a.level === 'summary' ? 'var(--color-on-surface)' :
                                    'var(--color-outline)';
          return (
            <p
              key={i}
              style={{ color: tone, animation: 'fadeIn 220ms ease-out both' }}
              className="leading-relaxed"
            >
              <span className="opacity-50 mr-2">{ts}</span>
              {a.message}
            </p>
          );
        })}
      </div>
    </section>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Result preview
// ─────────────────────────────────────────────────────────────────────────────

function ResultPreview({ result }: { result: NonNullable<DocumentJobData['result']> }) {
  return (
    <div
      className="space-y-6"
      style={{ animation: 'stageRise 350ms cubic-bezier(0.22, 1, 0.36, 1) both', animationDelay: '160ms' }}
    >
      <section
        className="rounded-xl p-5"
        style={{ backgroundColor: 'var(--color-surface-low)' }}
      >
        <header className="flex items-baseline justify-between gap-4 mb-3 flex-wrap">
          <h3 className="text-sm font-semibold flex items-center gap-2" style={{ color: 'var(--color-on-surface)' }}>
            <FileText className="w-4 h-4" /> Summary
            {result.title && (
              <span
                className="text-[11px] font-normal px-2 py-0.5 rounded font-mono"
                style={{ backgroundColor: 'var(--color-surface-container)', color: 'var(--color-outline)' }}
              >
                {result.title}
              </span>
            )}
          </h3>
          <p className="text-[11px]" style={{ color: 'var(--color-outline)' }}>
            Sheet <span className="font-mono" style={{ color: 'var(--color-on-surface)' }}>{result.sheet_name}</span>
            {' '}· Model <span className="font-mono" style={{ color: 'var(--color-on-surface)' }}>{result.model_used}</span>
            {' '}· <span className="font-mono">{result.latency_ms}ms</span>
          </p>
        </header>
        <p
          className="text-sm leading-relaxed whitespace-pre-wrap"
          style={{ color: 'var(--color-on-surface)', maxWidth: '72ch' }}
        >
          {result.summary || <span className="opacity-50">No summary returned.</span>}
        </p>
      </section>

      <section
        className="rounded-xl p-5"
        style={{ backgroundColor: 'var(--color-surface-low)' }}
      >
        <h3 className="text-sm font-semibold flex items-center gap-2 mb-3" style={{ color: 'var(--color-on-surface)' }}>
          <ListTree className="w-4 h-4" />
          Extracted JSON
          <span
            className="text-[10px] font-mono px-1.5 py-0.5 rounded"
            style={{ backgroundColor: 'var(--color-surface-container)', color: 'var(--color-outline)' }}
          >
            {Object.keys(result.extracted).length} keys
          </span>
        </h3>
        <pre
          className="text-[11.5px] font-mono p-3 rounded-md max-h-80 overflow-auto dark-scrollbar"
          style={{
            backgroundColor: 'var(--color-surface-lowest)',
            color: 'var(--color-on-surface)',
            border: '1px solid var(--color-outline-variant)',
          }}
        >
{JSON.stringify(result.extracted, null, 2)}
        </pre>
      </section>

      <section
        className="rounded-xl p-5"
        style={{ backgroundColor: 'var(--color-surface-low)' }}
      >
        <h3 className="text-sm font-semibold mb-3 flex items-center gap-2" style={{ color: 'var(--color-on-surface)' }}>
          Detected objects
          <span
            className="text-[10px] font-mono px-1.5 py-0.5 rounded"
            style={{ backgroundColor: 'var(--color-surface-container)', color: 'var(--color-outline)' }}
          >
            {result.objects.length}
          </span>
        </h3>
        {result.objects.length === 0 ? (
          <p className="text-xs" style={{ color: 'var(--color-outline)' }}>None detected.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="text-left" style={{ color: 'var(--color-outline)' }}>
                  <th className="py-2 pr-3 font-medium">Type</th>
                  <th className="py-2 pr-3 font-medium">Anchor</th>
                  <th className="py-2 pr-3 font-medium">Label</th>
                  <th className="py-2 pr-3 font-medium">Value</th>
                  <th className="py-2 font-medium">Description</th>
                </tr>
              </thead>
              <tbody style={{ color: 'var(--color-on-surface)' }}>
                {result.objects.map((o, i) => (
                  <tr key={i} style={{ borderTop: '1px solid var(--color-outline-variant)' }}>
                    <td className="py-2 pr-3 font-mono">{o.type}</td>
                    <td className="py-2 pr-3 font-mono">{o.anchor ?? '—'}</td>
                    <td className="py-2 pr-3">{o.label ?? '—'}</td>
                    <td className="py-2 pr-3 font-mono">{o.value ?? '—'}</td>
                    <td className="py-2" style={{ color: 'var(--color-on-surface-variant)' }}>{o.description ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section
        className="rounded-xl p-5"
        style={{ backgroundColor: 'var(--color-surface-low)' }}
      >
        <h3 className="text-sm font-semibold mb-3 flex items-center gap-2" style={{ color: 'var(--color-on-surface)' }}>
          RAG chunks
          <span
            className="text-[10px] font-mono px-1.5 py-0.5 rounded"
            style={{ backgroundColor: 'var(--color-surface-container)', color: 'var(--color-outline)' }}
          >
            {result.chunks.length}
          </span>
        </h3>
        {result.chunks.length === 0 ? (
          <p className="text-xs" style={{ color: 'var(--color-outline)' }}>None.</p>
        ) : (
          <ul className="space-y-2">
            {result.chunks.map((c) => (
              <li
                key={c.chunk_id}
                className="rounded-md p-3 text-xs"
                style={{ backgroundColor: 'var(--color-surface-container)' }}
              >
                <p
                  className="font-mono text-[10px] mb-1 uppercase tracking-wide"
                  style={{ color: 'var(--color-outline)' }}
                >
                  {c.chunk_type} · {c.chunk_id}
                </p>
                <p style={{ color: 'var(--color-on-surface)', maxWidth: '80ch' }}>{c.text}</p>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
