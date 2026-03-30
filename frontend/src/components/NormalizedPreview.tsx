import { useState } from 'react';
import { CheckCircle, Download, Database, ChevronDown, ChevronUp, Code, Rows3, FileBox, Loader2 } from 'lucide-react';
import { exportNormalizedParquet } from '../api/client';

interface NormalizedTableData {
  sheet_name: string;
  columns: string[];
  row_count: number;
  preview_rows: Record<string, unknown>[];
  transform_code: string;
  pattern_group: string;
}

interface Props {
  tables: Record<string, NormalizedTableData>;
  jobId: string;
  onLoadToDelta?: (sheetName: string) => void;
  transformCode?: string;
  onRefine?: (feedback: string) => void;
  isRefining?: boolean;
}

export default function NormalizedPreview({
  tables,
  jobId,
  onLoadToDelta,
  transformCode,
  onRefine,
  isRefining,
}: Props) {
  const [expandedSheets, setExpandedSheets] = useState<Set<string>>(
    () => new Set(Object.keys(tables).slice(0, 1))
  );
  const [showCode, setShowCode] = useState(false);
  const [refineFeedback, setRefineFeedback] = useState('');
  const [exportingParquet, setExportingParquet] = useState<string | null>(null);

  const handleDownloadCSV = (sheetName: string) => {
    const table = tables[sheetName];
    if (!table || table.preview_rows.length === 0) return;
    const headers = table.columns;
    const csvRows = [headers.join(',')];
    for (const row of table.preview_rows) {
      csvRows.push(headers.map(h => {
        const val = row[h];
        if (val == null) return '';
        const str = String(val);
        return str.includes(',') || str.includes('"') || str.includes('\n')
          ? `"${str.replace(/"/g, '""')}"` : str;
      }).join(','));
    }
    const blob = new Blob([csvRows.join('\n')], { type: 'text/csv' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${sheetName}_normalized.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleDownloadParquet = async (sheetName: string) => {
    setExportingParquet(sheetName);
    try {
      const res = await exportNormalizedParquet(jobId, sheetName);
      if (res.download_url) {
        window.open(`/api${res.download_url}`, '_blank');
      }
    } catch (err: any) {
      console.error('Parquet export failed:', err);
      alert(`Parquet export failed: ${err.message || 'Unknown error'}`);
    } finally {
      setExportingParquet(null);
    }
  };

  const entries = Object.entries(tables);

  if (entries.length === 0) return null;

  const toggleSheet = (name: string) => {
    setExpandedSheets((prev) => {
      const next = new Set(prev);
      if (next.has(name)) next.delete(name);
      else next.add(name);
      return next;
    });
  };

  const totalRows = entries.reduce((sum, [, t]) => sum + t.row_count, 0);

  const ghostBtn =
    'flex items-center gap-1 px-2 py-1 text-xs font-medium rounded-lg transition-colors hover:bg-[var(--color-surface-high)] cursor-pointer';

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <CheckCircle className="w-5 h-5" style={{ color: 'var(--color-success)' }} />
          <h3
            className="text-sm font-semibold uppercase tracking-wider"
            style={{ color: 'var(--color-on-surface-variant)' }}
          >
            AI Normalized ({entries.length} table{entries.length !== 1 ? 's' : ''})
          </h3>
          <span className="text-xs" style={{ color: 'var(--color-outline)' }}>
            {totalRows.toLocaleString()} total rows
          </span>
        </div>
        {transformCode && (
          <button
            type="button"
            onClick={() => setShowCode(!showCode)}
            className="flex items-center gap-1.5 text-xs rounded-lg px-2 py-1 transition-colors hover:bg-[var(--color-surface-high)]"
            style={{ color: 'var(--color-on-surface-variant)' }}
          >
            <Code className="w-3.5 h-3.5" />
            {showCode ? 'Hide Code' : 'View Code'}
          </button>
        )}
      </div>

      {showCode && transformCode && (
        <div className="rounded-xl overflow-hidden" style={{ backgroundColor: 'var(--color-sidebar)' }}>
          <div className="px-4 py-2 flex items-center justify-between" style={{ backgroundColor: 'color-mix(in srgb, var(--color-surface-lowest) 8%, var(--color-sidebar))' }}>
            <span className="text-xs font-mono" style={{ color: 'var(--color-outline-variant)' }}>
              Generated Transform (pandas)
            </span>
          </div>
          <pre
            className="p-4 text-sm overflow-x-auto max-h-80 font-mono leading-relaxed"
            style={{ color: 'var(--color-surface-lowest)' }}
          >
            {transformCode}
          </pre>
          {onRefine && (
            <div
              className="px-4 py-3 flex gap-2"
              style={{ backgroundColor: 'color-mix(in srgb, var(--color-surface-lowest) 8%, var(--color-sidebar))' }}
            >
              <input
                type="text"
                value={refineFeedback}
                onChange={(e) => setRefineFeedback(e.target.value)}
                placeholder="Describe adjustments (e.g., 'add a Source column')"
                className="flex-1 bg-transparent text-sm py-2 outline-none border-0 border-b border-b-[var(--color-outline-variant)] focus:border-b-[var(--color-indigo)] transition-colors rounded-none"
                style={{ color: 'var(--color-surface-lowest)' }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && refineFeedback.trim() && !isRefining) {
                    onRefine(refineFeedback.trim());
                    setRefineFeedback('');
                  }
                }}
              />
              <button
                type="button"
                onClick={() => {
                  if (refineFeedback.trim() && !isRefining) {
                    onRefine(refineFeedback.trim());
                    setRefineFeedback('');
                  }
                }}
                disabled={!refineFeedback.trim() || isRefining}
                className="px-4 py-2 text-sm rounded-lg hover:opacity-90 disabled:opacity-50 disabled:cursor-not-allowed"
                style={{ backgroundColor: 'var(--color-indigo)', color: 'white' }}
              >
                {isRefining ? 'Refining...' : 'Refine'}
              </button>
            </div>
          )}
        </div>
      )}

      {entries.map(([sheetName, table]) => {
        const isExpanded = expandedSheets.has(sheetName);
        return (
          <div
            key={sheetName}
            className="rounded-xl overflow-hidden"
            style={{ backgroundColor: 'var(--color-surface-lowest)' }}
          >
            <button
              type="button"
              onClick={() => toggleSheet(sheetName)}
              className="w-full px-4 py-3 flex items-center justify-between cursor-pointer transition-colors hover:opacity-95"
              style={{ backgroundColor: 'var(--color-surface-low)' }}
            >
              <div className="flex items-center gap-3">
                <div
                  className="w-8 h-8 rounded-lg flex items-center justify-center"
                  style={{
                    backgroundColor: 'color-mix(in srgb, var(--color-success) 15%, var(--color-surface-lowest))',
                    color: 'var(--color-success)',
                  }}
                >
                  <Rows3 className="w-4 h-4" />
                </div>
                <div className="text-left">
                  <span className="font-medium" style={{ color: 'var(--color-on-surface)' }}>{sheetName}</span>
                  <div className="flex items-center gap-2 mt-0.5">
                    <span
                      className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-xs font-medium"
                      style={{
                        backgroundColor: 'color-mix(in srgb, var(--color-success) 12%, transparent)',
                        color: 'var(--color-success)',
                      }}
                    >
                      <CheckCircle className="w-3 h-3" />
                      AI Normalized
                    </span>
                    <span className="text-xs" style={{ color: 'var(--color-outline)' }}>
                      {table.row_count.toLocaleString()} rows · {table.columns.length} cols
                    </span>
                  </div>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <span
                  role="button"
                  tabIndex={0}
                  onClick={(e) => { e.stopPropagation(); handleDownloadCSV(sheetName); }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      e.stopPropagation();
                      handleDownloadCSV(sheetName);
                    }
                  }}
                  className={ghostBtn}
                  style={{ color: 'var(--color-on-surface-variant)' }}
                >
                  <Download className="w-3 h-3" /> CSV
                </span>
                <span
                  role="button"
                  tabIndex={0}
                  onClick={(e) => { e.stopPropagation(); handleDownloadParquet(sheetName); }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      e.stopPropagation();
                      handleDownloadParquet(sheetName);
                    }
                  }}
                  className={`${ghostBtn} ${exportingParquet === sheetName ? 'opacity-60 pointer-events-none' : ''}`}
                  style={{ color: 'var(--color-on-surface-variant)' }}
                >
                  {exportingParquet === sheetName
                    ? <Loader2 className="w-3 h-3 animate-spin" />
                    : <FileBox className="w-3 h-3" />
                  }
                  Parquet
                </span>
                {onLoadToDelta && (
                  <span
                    role="button"
                    tabIndex={0}
                    onClick={(e) => { e.stopPropagation(); onLoadToDelta(sheetName); }}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        e.stopPropagation();
                        onLoadToDelta(sheetName);
                      }
                    }}
                    className="flex items-center gap-1 px-2 py-1 text-xs font-medium rounded-lg cursor-pointer hover:opacity-90 transition-opacity"
                    style={{ backgroundColor: 'var(--color-indigo)', color: 'white' }}
                  >
                    <Database className="w-3 h-3" /> Load to Table
                  </span>
                )}
                {isExpanded ? (
                  <ChevronUp className="w-4 h-4 shrink-0" style={{ color: 'var(--color-outline)' }} />
                ) : (
                  <ChevronDown className="w-4 h-4 shrink-0" style={{ color: 'var(--color-outline)' }} />
                )}
              </div>
            </button>

            {isExpanded && table.preview_rows.length > 0 && (
              <div style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
                <div className="overflow-x-auto max-h-80">
                  <table className="w-full text-sm">
                    <thead className="sticky top-0" style={{ backgroundColor: 'var(--color-surface-container)' }}>
                      <tr>
                        {table.columns.map((col) => (
                          <th
                            key={col}
                            className="px-3 py-2 text-left font-medium whitespace-nowrap text-xs"
                            style={{ color: 'var(--color-on-surface-variant)' }}
                          >
                            {col}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {table.preview_rows.map((row, i) => (
                        <tr key={i} className="transition-colors hover:bg-[var(--color-surface-low)]">
                          {table.columns.map((col) => (
                            <td
                              key={col}
                              className="px-3 py-2 text-xs truncate max-w-48"
                              style={{ color: 'var(--color-on-surface)' }}
                            >
                              {row[col] != null ? (
                                String(row[col])
                              ) : (
                                <span className="italic" style={{ color: 'var(--color-outline-variant)' }}>null</span>
                              )}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="px-3 py-1.5 text-xs" style={{ color: 'var(--color-on-surface-variant)' }}>
                  Showing {table.preview_rows.length} of {table.row_count.toLocaleString()} rows
                  {table.pattern_group && (
                    <span className="ml-2" style={{ color: 'var(--color-outline)' }}>
                      · Pattern: {table.pattern_group}
                    </span>
                  )}
                </div>
              </div>
            )}
            {isExpanded && table.preview_rows.length === 0 && (
              <div className="px-4 py-6 text-center text-sm" style={{ borderColor: 'transparent', color: 'var(--color-outline)' }}>
                No preview data available ({table.row_count.toLocaleString()} rows produced but preview is empty)
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
