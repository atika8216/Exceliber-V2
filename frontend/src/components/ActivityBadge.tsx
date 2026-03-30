import { Loader2, Sparkles } from 'lucide-react';

interface Props {
  status: 'idle' | 'loading' | 'done' | 'error';
  message?: string;
  editCount?: number;
}

const labelStyle = { color: 'var(--color-on-surface-variant)' } as const;

export default function ActivityBadge({ status, message, editCount = 0 }: Props) {
  if (status === 'idle') return null;

  return (
    <div className="inline-flex items-center gap-2 flex-wrap">
      {status === 'loading' && (
        <span className="inline-flex items-center gap-2">
          <span
            className="w-2 h-2 rounded-full shrink-0"
            style={{ backgroundColor: 'var(--color-warning)' }}
          />
          <Loader2 className="w-3 h-3 animate-spin shrink-0" style={{ color: 'var(--color-outline)' }} />
          <span className="text-xs" style={labelStyle}>{message}</span>
        </span>
      )}
      {status === 'done' && (
        <span className="inline-flex items-center gap-2">
          <span
            className="w-2 h-2 rounded-full shrink-0"
            style={{ backgroundColor: 'var(--color-success)' }}
          />
          <span className="text-xs" style={labelStyle}>{message}</span>
        </span>
      )}
      {status === 'error' && (
        <span className="inline-flex items-center gap-2">
          <span
            className="w-2 h-2 rounded-full shrink-0"
            style={{ backgroundColor: 'var(--color-danger)' }}
          />
          <span className="text-xs" style={labelStyle}>{message}</span>
        </span>
      )}
      {editCount > 0 && (
        <span className="inline-flex items-center gap-1.5 text-xs">
          <Sparkles className="w-3 h-3 shrink-0" style={{ color: 'var(--color-indigo)' }} />
          <span style={labelStyle}>
            {editCount} edit{editCount !== 1 ? 's' : ''}
          </span>
        </span>
      )}
    </div>
  );
}
