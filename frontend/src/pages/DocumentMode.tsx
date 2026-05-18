import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Upload, FileSpreadsheet, Loader2, AlertCircle, CheckCircle2,
  Database, FileText, ListTree, Sparkles, BadgeAlert,
} from 'lucide-react';
import {
  uploadDocumentIntel,
  getDocumentJob,
  loadDocumentToDelta,
  subscribeDocumentActivity,
  getSettings,
  type DocumentJobData,
  type DocumentIngestRequest,
} from '../api/client';
import { useDocumentStore } from '../stores/documentStore';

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
        <h3 className="text-sm font-semibold mb-4" style={{ color: 'var(--color-on-surface)' }}>
          Target configuration
        </h3>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Field
            label="SQL warehouse ID"
            value={form.warehouse_id}
            onChange={(v) => setForm((s) => ({ ...s, warehouse_id: v }))}
            placeholder="abcd1234567890ef"
          />
          <Field
            label="Vision endpoint (optional)"
            value={form.endpoint}
            onChange={(v) => setForm((s) => ({ ...s, endpoint: v }))}
            placeholder="databricks-llama-4-maverick"
          />
          <Field
            label="Target catalog"
            value={form.target_catalog}
            onChange={(v) => setForm((s) => ({ ...s, target_catalog: v }))}
          />
          <Field
            label="Target schema"
            value={form.target_schema}
            onChange={(v) => setForm((s) => ({ ...s, target_schema: v }))}
          />
          <Field
            label="Inbox volume (folder)"
            value={form.inbox_volume}
            onChange={(v) => setForm((s) => ({ ...s, inbox_volume: v }))}
            placeholder="/Volumes/catalog/schema/inbox"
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
  label, value, onChange, placeholder,
}: { label: string; value: string; onChange: (v: string) => void; placeholder?: string }) {
  return (
    <label className="block">
      <span className="text-xs font-medium" style={{ color: 'var(--color-outline)' }}>{label}</span>
      <input
        type="text"
        className="mt-1 w-full text-sm rounded-md px-3 py-2"
        style={{
          backgroundColor: 'var(--color-surface-container)',
          color: 'var(--color-on-surface)',
          border: '1px solid var(--color-outline-variant)',
        }}
        value={value}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
      />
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

function JobView({
  job, activity, onLoadToDelta, isLoadingToDelta, onReset,
}: {
  job: DocumentJobData;
  activity: { ts: number; message: string; level: string }[];
  onLoadToDelta: () => void;
  isLoadingToDelta: boolean;
  onReset: () => void;
}) {
  const inFlight = !['ready_for_preview', 'completed', 'failed'].includes(job.status);
  return (
    <div className="space-y-6">
      {/* Status header */}
      <div
        className="rounded-xl p-5 flex items-center gap-4"
        style={{ backgroundColor: 'var(--color-surface-low)' }}
      >
        <FileSpreadsheet className="w-5 h-5" style={{ color: 'var(--color-indigo)' }} />
        <div className="flex-1">
          <p className="text-sm font-semibold" style={{ color: 'var(--color-on-surface)' }}>{job.filename}</p>
          <p className="text-xs mt-0.5" style={{ color: 'var(--color-outline)' }}>
            Status: <StatusBadge status={job.status} />
          </p>
        </div>
        <button
          type="button"
          onClick={onReset}
          className="text-xs px-3 py-1.5 rounded-md"
          style={{ backgroundColor: 'var(--color-surface-container)', color: 'var(--color-outline)' }}
        >
          New document
        </button>
      </div>

      {job.error && (
        <div
          className="rounded-lg px-4 py-3 text-sm flex items-start gap-2"
          style={{ backgroundColor: 'var(--color-error-container)', color: 'var(--color-danger)' }}
        >
          <AlertCircle className="w-4 h-4 mt-0.5 shrink-0" />
          <span>{job.error}</span>
        </div>
      )}

      {/* Activity log */}
      <section
        className="rounded-xl p-5"
        style={{ backgroundColor: 'var(--color-surface-low)' }}
      >
        <h3 className="text-sm font-semibold mb-3" style={{ color: 'var(--color-on-surface)' }}>
          Activity {inFlight && <Loader2 className="inline w-3 h-3 ml-1 animate-spin" />}
        </h3>
        <div
          className="font-mono text-xs space-y-1 max-h-64 overflow-y-auto"
          style={{ color: 'var(--color-outline)' }}
        >
          {activity.length === 0 && <p className="opacity-50">Waiting...</p>}
          {activity.map((a, i) => (
            <p key={i} className={a.level === 'error' ? 'text-[var(--color-danger)]' : ''}>
              <span className="opacity-50">{new Date(a.ts * 1000).toLocaleTimeString()}</span>{' '}
              {a.message}
            </p>
          ))}
        </div>
      </section>

      {/* Result preview */}
      {job.result && <ResultPreview result={job.result} />}

      {/* Load action */}
      {job.status === 'ready_for_preview' && (
        <div className="flex justify-end">
          <button
            type="button"
            onClick={onLoadToDelta}
            disabled={isLoadingToDelta}
            className="flex items-center gap-2 px-5 py-2.5 text-sm font-medium rounded-lg disabled:opacity-50"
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
          style={{ backgroundColor: 'var(--color-surface-container)', color: 'var(--color-success)' }}
        >
          <CheckCircle2 className="w-4 h-4" />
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
  return <span style={{ color }} className="font-mono uppercase">{status}</span>;
}

function ResultPreview({ result }: { result: NonNullable<DocumentJobData['result']> }) {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <section
        className="rounded-xl p-5"
        style={{ backgroundColor: 'var(--color-surface-low)' }}
      >
        <h3 className="text-sm font-semibold flex items-center gap-2 mb-3" style={{ color: 'var(--color-on-surface)' }}>
          <FileText className="w-4 h-4" /> Summary
          {result.title && <span className="text-xs opacity-70">— {result.title}</span>}
        </h3>
        <p className="text-sm leading-relaxed whitespace-pre-wrap" style={{ color: 'var(--color-on-surface)' }}>
          {result.summary || <span className="opacity-50">No summary returned.</span>}
        </p>
        <p className="text-xs mt-3" style={{ color: 'var(--color-outline)' }}>
          Sheet: <code>{result.sheet_name}</code> · Model: <code>{result.model_used}</code> · {result.latency_ms}ms
        </p>
      </section>

      <section
        className="rounded-xl p-5"
        style={{ backgroundColor: 'var(--color-surface-low)' }}
      >
        <h3 className="text-sm font-semibold flex items-center gap-2 mb-3" style={{ color: 'var(--color-on-surface)' }}>
          <ListTree className="w-4 h-4" /> Extracted JSON ({Object.keys(result.extracted).length} top-level keys)
        </h3>
        <pre
          className="text-xs font-mono p-3 rounded-md max-h-72 overflow-auto"
          style={{ backgroundColor: 'var(--color-surface-container)', color: 'var(--color-on-surface)' }}
        >
{JSON.stringify(result.extracted, null, 2)}
        </pre>
      </section>

      <section
        className="rounded-xl p-5 lg:col-span-2"
        style={{ backgroundColor: 'var(--color-surface-low)' }}
      >
        <h3 className="text-sm font-semibold mb-3" style={{ color: 'var(--color-on-surface)' }}>
          Detected objects ({result.objects.length})
        </h3>
        {result.objects.length === 0 ? (
          <p className="text-xs opacity-60" style={{ color: 'var(--color-outline)' }}>None detected.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead style={{ color: 'var(--color-outline)' }}>
                <tr className="text-left">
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
                    <td className="py-2 opacity-80">{o.description ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section
        className="rounded-xl p-5 lg:col-span-2"
        style={{ backgroundColor: 'var(--color-surface-low)' }}
      >
        <h3 className="text-sm font-semibold mb-3" style={{ color: 'var(--color-on-surface)' }}>
          RAG chunks ({result.chunks.length})
        </h3>
        {result.chunks.length === 0 ? (
          <p className="text-xs opacity-60" style={{ color: 'var(--color-outline)' }}>None.</p>
        ) : (
          <ul className="space-y-2">
            {result.chunks.map((c) => (
              <li
                key={c.chunk_id}
                className="rounded-md p-3 text-xs"
                style={{ backgroundColor: 'var(--color-surface-container)' }}
              >
                <p className="font-mono opacity-60 mb-1">{c.chunk_type} · {c.chunk_id}</p>
                <p style={{ color: 'var(--color-on-surface)' }}>{c.text}</p>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
