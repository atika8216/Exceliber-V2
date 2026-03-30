import { Sparkles } from 'lucide-react';
import type { AIInsightsData } from '../stores/appStore';
import RelationshipGraph from './RelationshipGraph';

interface Props {
  insights: AIInsightsData | null;
}

const sectionHeadingClass =
  'text-xs font-semibold uppercase tracking-widest mb-2';

const sectionHeadingStyle = {
  color: 'var(--color-on-surface-variant)',
  letterSpacing: '0.08em',
} as const;

export default function AIInsights({ insights }: Props) {
  if (!insights) return null;

  const { summary, purpose, sheet_relationships, extraction_hints } = insights;

  return (
    <div className="rounded p-6 space-y-6" style={{ backgroundColor: 'var(--color-surface-low)' }}>
      <div className="flex items-center gap-2">
        <Sparkles className="w-4 h-4 shrink-0" style={{ color: 'var(--color-indigo)' }} />
        <h3 className={sectionHeadingClass} style={sectionHeadingStyle}>
          AI Insights
        </h3>
      </div>

      <p className="text-sm leading-relaxed" style={{ color: 'var(--color-on-surface)' }}>
        {summary}
      </p>

      {purpose && (
        <p className="text-sm leading-relaxed font-medium" style={{ color: 'var(--color-on-surface)' }}>
          {purpose}
        </p>
      )}

      {sheet_relationships && sheet_relationships.length > 0 && (
        <div>
          <div className={sectionHeadingClass} style={sectionHeadingStyle}>
            Sheet relationships
          </div>
          <RelationshipGraph relationships={sheet_relationships} />
        </div>
      )}

      {extraction_hints && extraction_hints.length > 0 && (
        <div>
          <div className={sectionHeadingClass} style={sectionHeadingStyle}>
            Extraction hints
          </div>
          <ul className="space-y-1 text-sm list-disc list-inside" style={{ color: 'var(--color-on-surface)' }}>
            {extraction_hints.map((hint, i) => (
              <li key={i}>{hint}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
