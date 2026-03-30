import { useState } from 'react';
import { CheckCircle2, AlertTriangle, ShieldAlert, ChevronDown, ChevronUp } from 'lucide-react';
import type { QualityIssue } from '../stores/appStore';

interface Props {
  score: number | null;
  issues?: QualityIssue[];
}

export default function QualityBadge({ score, issues = [] }: Props) {
  const [expanded, setExpanded] = useState(false);

  if (score == null) return null;

  const label =
    score > 0.8 ? 'Good quality' : score >= 0.5 ? 'Fair quality' : 'Issues detected';

  const variant = score > 0.8 ? 'good' : score >= 0.5 ? 'fair' : 'poor';

  const Icon =
    score > 0.8 ? CheckCircle2 : score >= 0.5 ? AlertTriangle : ShieldAlert;

  const iconColor =
    variant === 'good'
      ? 'var(--color-success)'
      : variant === 'fair'
        ? 'var(--color-warning)'
        : 'var(--color-danger)';

  const severityColor: Record<string, string> = {
    high: 'var(--color-danger)',
    medium: 'var(--color-warning)',
    low: 'var(--color-on-surface-variant)',
  };

  return (
    <div className="inline-flex flex-col">
      <button
        type="button"
        onClick={() => issues.length > 0 && setExpanded(!expanded)}
        className={`inline-flex items-center gap-1.5 py-1 text-left transition-opacity ${
          issues.length > 0 ? 'cursor-pointer hover:opacity-80' : ''
        }`}
      >
        <Icon className="w-3.5 h-3.5 shrink-0" style={{ color: iconColor }} />
        <span className="text-xs font-bold" style={{ color: 'var(--color-on-surface)' }}>
          {label}
        </span>
        {issues.length > 0 && (
          <span className="text-xs opacity-75" style={{ color: 'var(--color-on-surface-variant)' }}>
            ({issues.length})
          </span>
        )}
        {issues.length > 0 && (
          expanded ? (
            <ChevronUp className="w-3 h-3" style={{ color: 'var(--color-outline)' }} />
          ) : (
            <ChevronDown className="w-3 h-3" style={{ color: 'var(--color-outline)' }} />
          )
        )}
      </button>

      {expanded && issues.length > 0 && (
        <div
          className="mt-2 p-3 rounded-lg text-xs space-y-2"
          style={{
            backgroundColor: 'var(--color-surface-low)',
            color: 'var(--color-outline)',
          }}
        >
          {issues.map((issue, i) => (
            <div key={i} className="flex flex-col gap-0.5">
              <div className="flex items-center gap-2">
                <span className="font-medium" style={{ color: 'var(--color-on-surface)' }}>
                  {issue.column}
                </span>
                <span style={{ color: severityColor[issue.severity] ?? 'var(--color-on-surface-variant)' }}>
                  {issue.severity}
                </span>
              </div>
              <div>{issue.issue}</div>
              {issue.suggestion && (
                <div className="italic" style={{ color: 'var(--color-on-surface-variant)' }}>
                  → {issue.suggestion}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
