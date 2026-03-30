import { CheckCircle2, Circle } from 'lucide-react';

export interface ProgressStep {
  id: string;
  label: string;
  status: 'pending' | 'active' | 'completed' | 'failed';
}

interface Props {
  steps: ProgressStep[];
  error?: string | null;
}

export default function ProgressBar({ steps, error }: Props) {
  return (
    <div
      className="rounded p-6 space-y-4"
      style={{ backgroundColor: 'var(--color-surface-low)' }}
    >
      <p
        className="text-xs font-semibold uppercase tracking-widest"
        style={{ color: 'var(--color-on-surface-variant)', letterSpacing: '0.08em' }}
      >
        Processing
      </p>

      <div className="space-y-3">
        {steps.map((step) => (
          <div key={step.id} className="flex items-center gap-3">
            {step.status === 'completed' && (
              <CheckCircle2 className="w-4 h-4 shrink-0" style={{ color: 'var(--color-success)' }} />
            )}
            {step.status === 'active' && (
              <div
                className="w-2 h-2 rounded-full shrink-0"
                style={{ backgroundColor: 'var(--color-indigo)', animation: 'pulseIndigo 1.5s ease-in-out infinite' }}
              />
            )}
            {step.status === 'pending' && (
              <Circle className="w-4 h-4 shrink-0" style={{ color: 'var(--color-outline-variant)' }} />
            )}
            {step.status === 'failed' && (
              <Circle className="w-4 h-4 shrink-0" style={{ color: 'var(--color-danger)' }} />
            )}
            <span
              className={`text-sm ${step.status === 'active' ? 'font-semibold' : ''}`}
              style={{
                color: step.status === 'active' || step.status === 'completed'
                  ? 'var(--color-on-surface)'
                  : step.status === 'failed'
                    ? 'var(--color-danger)'
                    : 'var(--color-outline)',
              }}
            >
              {step.label}
            </span>
          </div>
        ))}
      </div>

      {error && (
        <div
          className="text-sm rounded px-3 py-2"
          style={{ color: 'var(--color-danger)', backgroundColor: 'var(--color-error-container)' }}
        >
          {error}
        </div>
      )}
    </div>
  );
}
