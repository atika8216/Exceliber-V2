import { useCallback, useEffect, useState } from 'react';
import { listPatterns, type PatternData } from '../api/client';

export default function PatternLibrary() {
  const [patterns, setPatterns] = useState<PatternData[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listPatterns();
      setPatterns(res.data);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to load patterns');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  if (loading) {
    return (
      <div className="text-center py-12 text-sm" style={{ color: 'var(--color-outline)' }}>
        Loading patterns...
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded px-4 py-3 text-sm" style={{ color: 'var(--color-danger)', backgroundColor: 'var(--color-error-container)' }}>
        {error}
      </div>
    );
  }

  if (patterns.length === 0) {
    return (
      <div className="text-center py-12">
        <p className="text-sm" style={{ color: 'var(--color-outline)' }}>
          No patterns saved yet. Process files to auto-create patterns.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-lg font-semibold" style={{ color: 'var(--color-on-surface)' }}>Pattern Library</h3>
          <p className="text-sm mt-1" style={{ color: 'var(--color-outline)' }}>
            {patterns.length} pattern{patterns.length !== 1 ? 's' : ''} saved
          </p>
        </div>
        <button
          onClick={load}
          className="text-xs font-medium px-3 py-1.5 rounded-lg"
          style={{ color: 'var(--color-outline)' }}
        >
          Refresh
        </button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {patterns.map((p) => {
          const successRate = p.use_count > 0 ? Math.round((p.success_count / p.use_count) * 100) : 0;
          return (
            <div
              key={p.id}
              className="rounded-xl p-5 space-y-3"
              style={{ backgroundColor: 'var(--color-surface-lowest)' }}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <h4 className="text-sm font-semibold truncate" style={{ color: 'var(--color-on-surface)' }}>
                    {p.name || 'Unnamed Pattern'}
                  </h4>
                  {p.description && (
                    <p className="text-xs mt-1 line-clamp-2" style={{ color: 'var(--color-outline)' }}>
                      {p.description}
                    </p>
                  )}
                </div>
                <span
                  className="text-xs font-mono px-2 py-0.5 rounded shrink-0"
                  style={{ backgroundColor: 'var(--color-surface-high)', color: 'var(--color-on-surface-variant)' }}
                >
                  v{p.version}
                </span>
              </div>

              <div className="flex items-center gap-4 text-xs" style={{ color: 'var(--color-on-surface-variant)' }}>
                <span>Uses: <strong>{p.use_count}</strong></span>
                <span>Success: <strong>{successRate}%</strong></span>
                <span>Confidence: <strong>{Math.round(p.confidence * 100)}%</strong></span>
              </div>

              {p.use_count > 0 && (
                <div className="w-full h-1.5 rounded-full overflow-hidden" style={{ backgroundColor: 'var(--color-surface-high)' }}>
                  <div
                    className="h-full rounded-full"
                    style={{
                      width: `${successRate}%`,
                      backgroundColor: successRate >= 80 ? 'var(--color-success)' : successRate >= 50 ? 'var(--color-warning)' : 'var(--color-danger)',
                    }}
                  />
                </div>
              )}

              {p.expected_columns && p.expected_columns.length > 0 && (
                <div className="flex flex-wrap gap-1">
                  {p.expected_columns.slice(0, 6).map((col, i) => (
                    <span
                      key={i}
                      className="text-[10px] px-1.5 py-0.5 rounded"
                      style={{ backgroundColor: 'var(--color-surface-high)', color: 'var(--color-on-surface-variant)' }}
                    >
                      {col}
                    </span>
                  ))}
                  {p.expected_columns.length > 6 && (
                    <span className="text-[10px] px-1.5 py-0.5" style={{ color: 'var(--color-outline)' }}>
                      +{p.expected_columns.length - 6} more
                    </span>
                  )}
                </div>
              )}

              <div className="text-[10px] font-mono truncate" style={{ color: 'var(--color-outline-variant)' }}>
                {p.fingerprint.slice(0, 16)}...
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
