import { useCallback, useEffect, useState } from 'react';
import {
  getBenchmarkHistory,
  runBenchmark,
  getDocumentTelemetry,
  type BenchmarkResultData,
  type DocumentTelemetry,
} from '../api/client';

export default function BenchmarkDashboard() {
  const [results, setResults] = useState<BenchmarkResultData[]>([]);
  const [docIntel, setDocIntel] = useState<DocumentTelemetry | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await getBenchmarkHistory(50);
      setResults(res.data);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to load benchmarks');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  // Doc Intel telemetry — silently hides when the BETA route is not registered (404).
  useEffect(() => {
    getDocumentTelemetry().then(setDocIntel).catch(() => setDocIntel(null));
  }, []);

  const handleRun = useCallback(async () => {
    setRunning(true);
    setError(null);
    try {
      await runBenchmark();
      await load();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Benchmark run failed');
    } finally {
      setRunning(false);
    }
  }, [load]);

  const runGroups = new Map<string, BenchmarkResultData[]>();
  for (const r of results) {
    const key = r.run_id;
    if (!runGroups.has(key)) runGroups.set(key, []);
    runGroups.get(key)!.push(r);
  }
  const runs = Array.from(runGroups.entries()).slice(0, 10);

  const barColor = (score: number) => {
    if (score >= 0.8) return 'var(--color-success)';
    if (score >= 0.5) return 'var(--color-warning)';
    return 'var(--color-danger)';
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-lg font-semibold" style={{ color: 'var(--color-on-surface)' }}>Benchmark Dashboard</h3>
          <p className="text-sm mt-1" style={{ color: 'var(--color-outline)' }}>
            Detection accuracy and normalization quality over time.
          </p>
        </div>
        <button
          onClick={handleRun}
          disabled={running}
          className="flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg disabled:opacity-50"
          style={{ backgroundColor: 'var(--color-indigo)', color: 'white' }}
        >
          {running ? (
            <>
              <svg className="animate-spin w-4 h-4" viewBox="0 0 24 24" fill="none">
                <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
              </svg>
              Running...
            </>
          ) : 'Run Benchmark'}
        </button>
      </div>

      {error && (
        <div className="rounded px-4 py-3 text-sm" style={{ color: 'var(--color-danger)', backgroundColor: 'var(--color-error-container)' }}>
          {error}
        </div>
      )}

      {loading ? (
        <div className="text-center py-12 text-sm" style={{ color: 'var(--color-outline)' }}>Loading...</div>
      ) : results.length === 0 ? (
        <div className="text-center py-12">
          <p className="text-sm" style={{ color: 'var(--color-outline)' }}>
            No benchmark results yet. Run a benchmark to see results.
          </p>
        </div>
      ) : (
        <>
          {/* F1 score history chart (simple bar chart) */}
          {runs.length > 0 && (
            <div className="rounded-xl p-5" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
              <h4 className="text-xs font-semibold uppercase tracking-widest mb-4" style={{ color: 'var(--color-on-surface-variant)' }}>
                Aggregate Score History (Recent Runs)
              </h4>
              <div className="flex items-end gap-2 h-32">
                {runs.reverse().map(([runId, items]) => {
                  const avg = items.reduce((s, i) => s + (i.aggregate_score ?? 0), 0) / items.length;
                  const pct = Math.max(avg * 100, 2);
                  const ts = items[0]?.timestamp;
                  const label = ts ? new Date(ts).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }) : runId.slice(0, 6);
                  return (
                    <div key={runId} className="flex-1 flex flex-col items-center gap-1">
                      <span className="text-[10px] font-mono" style={{ color: 'var(--color-on-surface-variant)' }}>
                        {(avg * 100).toFixed(0)}%
                      </span>
                      <div
                        className="w-full rounded-t transition-all"
                        style={{
                          height: `${pct}%`,
                          minHeight: '4px',
                          backgroundColor: barColor(avg),
                        }}
                      />
                      <span className="text-[9px]" style={{ color: 'var(--color-outline)' }}>{label}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Doc Intelligence (BETA) telemetry */}
          {docIntel && docIntel.total > 0 && (
            <div className="rounded-xl p-5" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
              <div className="flex items-center gap-2 mb-3">
                <h4 className="text-xs font-semibold uppercase tracking-widest" style={{ color: 'var(--color-on-surface-variant)' }}>
                  Document Intelligence
                </h4>
                <span
                  className="text-[9px] font-bold px-1 py-0.5 rounded"
                  style={{ backgroundColor: 'var(--color-warning)', color: 'white' }}
                >
                  BETA
                </span>
              </div>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
                <Stat label="Total runs" value={String(docIntel.total)} />
                <Stat
                  label="Completed"
                  value={String(docIntel.by_status.completed ?? 0)}
                  color="var(--color-success)"
                />
                <Stat
                  label="Failed"
                  value={String(docIntel.by_status.failed ?? 0)}
                  color={(docIntel.by_status.failed ?? 0) > 0 ? 'var(--color-danger)' : undefined}
                />
                <Stat
                  label="Extraction OK"
                  value={String(docIntel.extraction_status.ok ?? 0)}
                  color="var(--color-success)"
                />
                <Stat label="Avg latency" value={`${docIntel.avg_latency_ms.toFixed(0)}ms`} />
                <Stat label="P95 latency" value={`${docIntel.p95_latency_ms}ms`} />
                <Stat
                  label="Models used"
                  value={Object.keys(docIntel.models_used).length === 0
                    ? '—'
                    : Object.keys(docIntel.models_used).join(', ')}
                />
                <Stat
                  label="Errors"
                  value={String(docIntel.extraction_status.error ?? 0)}
                  color={(docIntel.extraction_status.error ?? 0) > 0 ? 'var(--color-danger)' : undefined}
                />
              </div>
            </div>
          )}

          {/* Per-template breakdown */}
          <div className="rounded-xl overflow-hidden" style={{ border: '1px solid var(--color-outline-variant)' }}>
            <table className="w-full text-xs">
              <thead>
                <tr style={{ backgroundColor: 'var(--color-surface-high)' }}>
                  <th className="text-left p-3 font-medium" style={{ color: 'var(--color-on-surface-variant)' }}>Template</th>
                  <th className="text-right p-3 font-medium" style={{ color: 'var(--color-on-surface-variant)' }}>Detection F1</th>
                  <th className="text-right p-3 font-medium" style={{ color: 'var(--color-on-surface-variant)' }}>Normalization</th>
                  <th className="text-right p-3 font-medium" style={{ color: 'var(--color-on-surface-variant)' }}>Data Loss</th>
                  <th className="text-right p-3 font-medium" style={{ color: 'var(--color-on-surface-variant)' }}>Aggregate</th>
                  <th className="text-right p-3 font-medium" style={{ color: 'var(--color-on-surface-variant)' }}>Date</th>
                </tr>
              </thead>
              <tbody>
                {results.slice(0, 20).map((r) => (
                  <tr key={r.id} style={{ borderTop: '1px solid var(--color-outline-variant)' }}>
                    <td className="p-3 font-medium" style={{ color: 'var(--color-on-surface)' }}>
                      {r.template_name || '—'}
                    </td>
                    <td className="p-3 text-right font-mono" style={{ color: barColor(r.detection_f1 ?? 0) }}>
                      {r.detection_f1 != null ? `${(r.detection_f1 * 100).toFixed(1)}%` : '—'}
                    </td>
                    <td className="p-3 text-right font-mono" style={{ color: barColor(r.normalization_accuracy ?? 0) }}>
                      {r.normalization_accuracy != null ? `${(r.normalization_accuracy * 100).toFixed(1)}%` : '—'}
                    </td>
                    <td className="p-3 text-right font-mono" style={{ color: barColor(r.data_loss_score ?? 0) }}>
                      {r.data_loss_score != null ? `${(r.data_loss_score * 100).toFixed(1)}%` : '—'}
                    </td>
                    <td className="p-3 text-right font-mono font-semibold" style={{ color: barColor(r.aggregate_score ?? 0) }}>
                      {r.aggregate_score != null ? `${(r.aggregate_score * 100).toFixed(1)}%` : '—'}
                    </td>
                    <td className="p-3 text-right" style={{ color: 'var(--color-outline)' }}>
                      {r.timestamp ? new Date(r.timestamp).toLocaleDateString() : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}

function Stat({ label, value, color }: { label: string; value: string; color?: string }) {
  return (
    <div
      className="rounded-md p-3"
      style={{ backgroundColor: 'var(--color-surface-container)' }}
    >
      <p className="text-[10px] uppercase tracking-wider" style={{ color: 'var(--color-on-surface-variant)' }}>
        {label}
      </p>
      <p className="text-base font-semibold mt-0.5" style={{ color: color ?? 'var(--color-on-surface)' }}>
        {value}
      </p>
    </div>
  );
}
