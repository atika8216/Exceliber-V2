import { WifiOff, AlertTriangle, RefreshCw } from 'lucide-react';
import { useHealthCheck, type ConnectionState } from '../hooks/useHealthCheck';

const CONFIG: Record<
  Exclude<ConnectionState, 'connecting' | 'connected'>,
  { bg: string; text: string; icon: typeof WifiOff; label: string }
> = {
  degraded: {
    bg: 'var(--color-surface-high)',
    text: 'var(--color-warning)',
    icon: AlertTriangle,
    label: 'Some services are degraded',
  },
  disconnected: {
    bg: 'var(--color-error-container)',
    text: 'var(--color-danger)',
    icon: WifiOff,
    label: 'Backend unreachable',
  },
};

export default function ConnectionBanner() {
  const { state, checks, retry } = useHealthCheck();
  if (state === 'connecting' || state === 'connected') return null;

  const cfg = CONFIG[state];
  const Icon = cfg.icon;
  const failedChecks = Object.entries(checks).filter(
    ([, v]) => v !== 'ok' && v !== 'demo_mode',
  );

  return (
    <div
      className="flex items-center gap-3 px-6 py-2 text-xs font-medium"
      style={{ backgroundColor: cfg.bg, color: cfg.text }}
    >
      <Icon className="w-3.5 h-3.5 shrink-0" />
      <span>{cfg.label}</span>
      {failedChecks.length > 0 && (
        <span className="opacity-60 truncate">
          ({failedChecks.map(([k]) => k).join(', ')})
        </span>
      )}
      <button
        onClick={retry}
        className="ml-auto flex items-center gap-1 opacity-70 hover:opacity-100 transition-opacity"
      >
        <RefreshCw className="w-3 h-3" />
        Retry
      </button>
    </div>
  );
}
