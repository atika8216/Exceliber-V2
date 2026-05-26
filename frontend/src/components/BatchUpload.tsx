import { useCallback, useEffect, useRef, useState } from 'react';
import { useBatchStore } from '../stores/batchStore';
import {
  createBatch,
  getBatchStatus,
  getBatchFiles,
  retryBatchFile,
  subscribeBatchActivity,
} from '../api/client';

interface Props {
  onFileProcessed?: (jobId: string) => void;
}

const STATUS_COLORS: Record<string, string> = {
  completed: 'var(--color-success)',
  failed: 'var(--color-danger)',
  processing: 'var(--color-indigo)',
  pending: 'var(--color-outline)',
};

export default function BatchUpload({ onFileProcessed }: Props) {
  const {
    batchJob,
    batchFiles,
    activity,
    isProcessing,
    setBatchJob,
    setBatchFiles,
    addActivity,
    setProcessing,
    reset,
  } = useBatchStore();

  const [dragOver, setDragOver] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const esRef = useRef<EventSource | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const handleFiles = useCallback(async (files: File[]) => {
    const xlsxFiles = files.filter(
      (f) =>
        f.name.endsWith('.xlsx') ||
        f.name.endsWith('.xls') ||
        f.name.endsWith('.csv'),
    );
    if (xlsxFiles.length === 0) return;

    reset();
    setProcessing(true);

    try {
      const res = await createBatch(xlsxFiles);
      setBatchJob(res.data);
    } catch (err) {
      setProcessing(false);
      console.error('Batch creation failed:', err);
    }
  }, [reset, setProcessing, setBatchJob]);

  useEffect(() => {
    if (!batchJob) return;

    esRef.current = subscribeBatchActivity(batchJob.id, (ev) => {
      addActivity(ev);
    });

    pollRef.current = setInterval(async () => {
      try {
        const [statusRes, filesRes] = await Promise.all([
          getBatchStatus(batchJob.id),
          getBatchFiles(batchJob.id),
        ]);
        setBatchJob(statusRes.data);
        setBatchFiles(filesRes.data);

        if (
          statusRes.data.status === 'completed' ||
          statusRes.data.status === 'failed'
        ) {
          setProcessing(false);
          if (pollRef.current) clearInterval(pollRef.current);
          esRef.current?.close();
        }
      } catch { /* ignore */ }
    }, 2000);

    return () => {
      esRef.current?.close();
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [batchJob?.id]);

  const handleRetry = useCallback(async (fileId: string) => {
    if (!batchJob) return;
    try {
      await retryBatchFile(batchJob.id, fileId);
      setProcessing(true);
    } catch (err) {
      console.error('Retry failed:', err);
    }
  }, [batchJob, setProcessing]);

  const onDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setDragOver(false);
      const items = Array.from(e.dataTransfer.files);
      handleFiles(items);
    },
    [handleFiles],
  );

  const onInputChange = useCallback(
    (e: React.ChangeEvent<HTMLInputElement>) => {
      if (e.target.files) handleFiles(Array.from(e.target.files));
    },
    [handleFiles],
  );

  const completedPct =
    batchJob && batchJob.file_count > 0
      ? Math.round(
          ((batchJob.completed_count + batchJob.failed_count) /
            batchJob.file_count) *
            100,
        )
      : 0;

  return (
    <div className="space-y-4">
      {/* Drop zone */}
      {!batchJob && (
        <div
          onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
          onDragLeave={() => setDragOver(false)}
          onDrop={onDrop}
          onClick={() => inputRef.current?.click()}
          className="border-2 border-dashed rounded-xl p-12 text-center cursor-pointer transition-colors"
          style={{
            borderColor: dragOver ? 'var(--color-indigo)' : 'var(--color-outline-variant)',
            backgroundColor: dragOver ? 'var(--color-surface-high)' : 'var(--color-surface-lowest)',
          }}
        >
          <div className="flex flex-col items-center gap-3">
            <div
              className="w-12 h-12 rounded-xl flex items-center justify-center"
              style={{ backgroundColor: 'var(--color-surface-high)' }}
            >
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" style={{ color: 'var(--color-indigo)' }}>
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                <polyline points="17 8 12 3 7 8" />
                <line x1="12" y1="3" x2="12" y2="15" />
              </svg>
            </div>
            <div>
              <p className="text-sm font-semibold" style={{ color: 'var(--color-on-surface)' }}>
                Batch Upload — Drop multiple Excel files here
              </p>
              <p className="text-xs mt-1" style={{ color: 'var(--color-outline)' }}>
                or click to browse (.xlsx, .xls, .csv) — files are processed in parallel with pattern matching
              </p>
            </div>
            <span
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[10px] font-semibold uppercase tracking-wider"
              style={{ backgroundColor: 'var(--color-surface-high)', color: 'var(--color-indigo)' }}
            >
              Enterprise Mode
            </span>
          </div>
          <input
            ref={inputRef}
            type="file"
            multiple
            accept=".xlsx,.xls,.csv"
            onChange={onInputChange}
            className="hidden"
          />
        </div>
      )}

      {/* Progress bar */}
      {batchJob && (
        <div className="space-y-3">
          <div className="flex items-center justify-between text-xs" style={{ color: 'var(--color-on-surface-variant)' }}>
            <span className="font-medium">
              Batch: {batchJob.completed_count}/{batchJob.file_count} files
              {batchJob.failed_count > 0 && (
                <span style={{ color: 'var(--color-danger)' }}>
                  {' '}({batchJob.failed_count} failed)
                </span>
              )}
            </span>
            <span className="font-mono">{completedPct}%</span>
          </div>
          <div className="w-full h-2 rounded-full overflow-hidden" style={{ backgroundColor: 'var(--color-surface-high)' }}>
            <div
              className="h-full rounded-full transition-all duration-500"
              style={{
                width: `${completedPct}%`,
                backgroundColor: batchJob.failed_count > 0 && batchJob.completed_count === 0
                  ? 'var(--color-danger)'
                  : 'var(--color-success)',
              }}
            />
          </div>

          {/* File table */}
          {batchFiles.length > 0 && (
            <div className="rounded overflow-hidden" style={{ border: '1px solid var(--color-outline-variant)' }}>
              <table className="w-full text-xs">
                <thead>
                  <tr style={{ backgroundColor: 'var(--color-surface-high)' }}>
                    <th className="text-left p-2 font-medium" style={{ color: 'var(--color-on-surface-variant)' }}>File</th>
                    <th className="text-left p-2 font-medium" style={{ color: 'var(--color-on-surface-variant)' }}>Status</th>
                    <th className="text-right p-2 font-medium" style={{ color: 'var(--color-on-surface-variant)' }}>Rows</th>
                    <th className="text-left p-2 font-medium" style={{ color: 'var(--color-on-surface-variant)' }}>Pattern</th>
                    <th className="text-right p-2 font-medium" style={{ color: 'var(--color-on-surface-variant)' }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {batchFiles.map((bf) => (
                    <tr
                      key={bf.id}
                      style={{ borderTop: '1px solid var(--color-outline-variant)' }}
                    >
                      <td className="p-2" style={{ color: 'var(--color-on-surface)' }}>
                        {bf.file_name || '—'}
                      </td>
                      <td className="p-2">
                        <span
                          className="inline-flex items-center gap-1"
                          style={{ color: STATUS_COLORS[bf.status] || 'var(--color-outline)' }}
                        >
                          <span
                            className={`w-1.5 h-1.5 rounded-full ${bf.status === 'processing' ? 'animate-pulse' : ''}`}
                            style={{ backgroundColor: STATUS_COLORS[bf.status] || 'var(--color-outline)' }}
                          />
                          {bf.status}
                        </span>
                      </td>
                      <td className="p-2 text-right font-mono" style={{ color: 'var(--color-on-surface-variant)' }}>
                        {bf.row_count ?? '—'}
                      </td>
                      <td className="p-2" style={{ color: 'var(--color-on-surface-variant)' }}>
                        {bf.pattern_id ? (
                          <span className="px-1.5 py-0.5 rounded text-xs" style={{ backgroundColor: 'var(--color-surface-high)' }}>
                            matched
                          </span>
                        ) : '—'}
                      </td>
                      <td className="p-2 text-right">
                        {bf.status === 'failed' && (
                          <button
                            onClick={() => handleRetry(bf.id)}
                            className="text-xs font-medium px-2 py-0.5 rounded"
                            style={{ color: 'var(--color-indigo)' }}
                          >
                            Retry
                          </button>
                        )}
                        {bf.status === 'completed' && bf.job_id && onFileProcessed && (
                          <button
                            onClick={() => onFileProcessed(bf.job_id!)}
                            className="text-xs font-medium px-2 py-0.5 rounded"
                            style={{ color: 'var(--color-indigo)' }}
                          >
                            View
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* Activity feed */}
          {activity.length > 0 && (
            <div
              className="rounded p-3 max-h-40 overflow-y-auto text-xs font-mono space-y-0.5"
              style={{ backgroundColor: 'var(--color-surface-lowest)', color: 'var(--color-outline)' }}
            >
              {activity.map((a, i) => (
                <div key={i}>{a.message}</div>
              ))}
            </div>
          )}

          {/* Reset */}
          {!isProcessing && batchJob.status !== 'running' && (
            <button
              onClick={reset}
              className="text-xs font-medium transition-colors"
              style={{ color: 'var(--color-outline)' }}
              onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--color-on-surface)'; }}
              onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--color-outline)'; }}
            >
              Upload another batch
            </button>
          )}
        </div>
      )}
    </div>
  );
}
