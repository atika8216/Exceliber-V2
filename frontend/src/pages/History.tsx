import { useEffect, useState } from 'react';
import { Clock, FileSpreadsheet, CheckCircle2, XCircle, Loader2 } from 'lucide-react';
import { listJobs } from '../api/client';

export default function History() {
  const [jobs, setJobs] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    listJobs()
      .then((data) => setJobs(Array.isArray(data) ? data : []))
      .catch(() => setJobs([]))
      .finally(() => setLoading(false));
  }, []);

  const statusIcon = (status: string) => {
    switch (status) {
      case 'completed': return <CheckCircle2 className="w-4 h-4 text-emerald-600" />;
      case 'failed': return <XCircle className="w-4 h-4 text-red-500" />;
      default: return <Loader2 className="w-4 h-4 text-amber-500 animate-spin" />;
    }
  };

  const statusColor = (status: string) => {
    switch (status) {
      case 'completed': return 'bg-emerald-100 text-emerald-700';
      case 'failed': return 'bg-red-100 text-red-700';
      default: return 'bg-amber-100 text-amber-700';
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold" style={{ color: 'var(--color-on-surface)' }}>
          Job History
        </h2>
        <p className="text-sm mt-1" style={{ color: 'var(--color-outline)' }}>
          Track all your parsing, transformation, and export jobs.
        </p>
      </div>

      {loading ? (
        <div className="flex items-center justify-center py-12">
          <Loader2 className="w-8 h-8 animate-spin" style={{ color: 'var(--color-outline)' }} />
        </div>
      ) : jobs.length === 0 ? (
        <div
          className="rounded-xl p-12 text-center"
          style={{ backgroundColor: 'var(--color-surface-lowest)' }}
        >
          <Clock className="w-12 h-12 mx-auto mb-4" style={{ color: 'var(--color-outline-variant)' }} />
          <p style={{ color: 'var(--color-outline)' }}>No jobs yet. Upload an Excel file to get started.</p>
        </div>
      ) : (
        <div className="rounded-xl overflow-hidden" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
          <table className="w-full text-sm">
            <thead style={{ backgroundColor: 'var(--color-surface-container)' }}>
              <tr>
                <th className="px-4 py-3 text-left font-medium" style={{ color: 'var(--color-on-surface-variant)' }}>
                  File
                </th>
                <th className="px-4 py-3 text-left font-medium" style={{ color: 'var(--color-on-surface-variant)' }}>
                  Mode
                </th>
                <th className="px-4 py-3 text-left font-medium" style={{ color: 'var(--color-on-surface-variant)' }}>
                  Status
                </th>
                <th className="px-4 py-3 text-left font-medium" style={{ color: 'var(--color-on-surface-variant)' }}>
                  Sheets
                </th>
                <th className="px-4 py-3 text-left font-medium" style={{ color: 'var(--color-on-surface-variant)' }}>
                  Created
                </th>
              </tr>
            </thead>
            <tbody>
              {jobs.map((job: any, index: number) => (
                <tr
                  key={job.id}
                  className="transition-colors hover:bg-[var(--color-surface-container)]"
                  style={
                    index > 0 ? { borderTop: '1px solid var(--color-outline-variant)' } : undefined
                  }
                >
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2">
                      <FileSpreadsheet className="w-4 h-4" style={{ color: 'var(--color-outline)' }} />
                      <span className="font-medium" style={{ color: 'var(--color-on-surface)' }}>
                        {job.filename}
                      </span>
                    </div>
                  </td>
                  <td className="px-4 py-3" style={{ color: 'var(--color-outline)' }}>{job.mode}</td>
                  <td className="px-4 py-3">
                    <span className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-xs font-medium ${statusColor(job.status)}`}>
                      {statusIcon(job.status)}
                      {job.status}
                    </span>
                  </td>
                  <td className="px-4 py-3" style={{ color: 'var(--color-outline)' }}>
                    {job.sheets?.length || 0}
                  </td>
                  <td className="px-4 py-3 text-xs" style={{ color: 'var(--color-outline)' }}>
                    {new Date(job.created_at).toLocaleString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
