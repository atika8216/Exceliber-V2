import { useState, useEffect, useRef } from 'react';
import {
  Sparkles,
  Check,
  Undo2,
  ChevronDown,
  ChevronUp,
  Loader2,
} from 'lucide-react';
import type { Suggestion } from '../stores/appStore';

interface Props {
  jobId: string;
  regionId: string;
  suggestions: Suggestion[];
  onAccept: (editId: string) => void;
  onAcceptAll: () => void;
  onUndo: (editId: string) => void;
  onAIEdit: (instruction: string) => void;
  isLoading?: boolean;
  isApplying?: string | null;
}

const sectionHeadingClass = 'text-xs font-semibold uppercase tracking-widest';
const sectionHeadingStyle = {
  color: 'var(--color-on-surface-variant)',
  letterSpacing: '0.08em',
} as const;

function DiffTable({
  before,
  after,
}: {
  before: Record<string, unknown>[];
  after: Record<string, unknown>[];
}) {
  const rows = Math.min(3, Math.max(before.length, after.length));

  return (
    <div
      className="overflow-x-auto rounded text-xs"
      style={{ backgroundColor: 'var(--color-surface-lowest)' }}
    >
      <table className="w-full min-w-[200px]">
        <thead style={{ backgroundColor: 'var(--color-surface-container)' }}>
          <tr>
            <th
              className="px-2 py-1.5 text-left font-medium"
              style={{
                color: 'var(--color-on-surface-variant)',
                borderBottom: '1px solid var(--color-outline-variant)',
              }}
            >
              Before
            </th>
            <th
              className="px-2 py-1.5 text-left font-medium"
              style={{
                color: 'var(--color-on-surface-variant)',
                borderBottom: '1px solid var(--color-outline-variant)',
              }}
            >
              After
            </th>
          </tr>
        </thead>
        <tbody>
          {Array.from({ length: rows }).map((_, i) => (
            <tr key={i} style={{ borderBottom: '1px solid var(--color-outline-variant)' }}>
              <td
                className="px-2 py-1.5 align-top"
                style={{
                  backgroundColor: 'var(--color-surface-low)',
                  color: 'var(--color-on-surface)',
                }}
              >
                {before[i] ? (
                  <pre className="whitespace-pre-wrap break-words font-mono">
                    {JSON.stringify(before[i], null, 0).slice(0, 80)}
                    {(JSON.stringify(before[i]).length > 80) && '…'}
                  </pre>
                ) : (
                  <span style={{ color: 'var(--color-outline)' }}>—</span>
                )}
              </td>
              <td
                className="px-2 py-1.5 align-top"
                style={{
                  backgroundColor: 'var(--color-surface-high)',
                  color: 'var(--color-on-surface)',
                }}
              >
                {after[i] ? (
                  <pre className="whitespace-pre-wrap break-words font-mono">
                    {JSON.stringify(after[i], null, 0).slice(0, 80)}
                    {(JSON.stringify(after[i]).length > 80) && '…'}
                  </pre>
                ) : (
                  <span style={{ color: 'var(--color-outline)' }}>—</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function AISuggestions({
  jobId: _jobId,
  regionId: _regionId,
  suggestions,
  onAccept,
  onAcceptAll,
  onUndo,
  onAIEdit,
  isLoading = false,
  isApplying = null,
}: Props) {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [aiInstruction, setAiInstruction] = useState('');
  const [aiInputFocused, setAiInputFocused] = useState(false);
  const [recentlyChanged, setRecentlyChanged] = useState<Record<string, 'applied' | 'undone'>>({});
  const prevAppliedRef = useRef<Record<string, boolean>>({});

  useEffect(() => {
    const changes: Record<string, 'applied' | 'undone'> = {};
    for (const s of suggestions) {
      const wasApplied = prevAppliedRef.current[s.edit_id] || false;
      if (s.applied && !wasApplied) changes[s.edit_id] = 'applied';
      if (!s.applied && wasApplied) changes[s.edit_id] = 'undone';
    }
    if (Object.keys(changes).length > 0) {
      setRecentlyChanged(changes);
      const timer = setTimeout(() => setRecentlyChanged({}), 600);
      return () => clearTimeout(timer);
    }
    prevAppliedRef.current = Object.fromEntries(suggestions.map(s => [s.edit_id, !!s.applied]));
  }, [suggestions]);

  const autoFixable = suggestions.filter((s) => s.auto_fixable && !s.applied);

  const handleAIEdit = () => {
    const trimmed = aiInstruction.trim();
    if (trimmed) {
      onAIEdit(trimmed);
      setAiInstruction('');
    }
  };

  const severityDotColor = (s: Suggestion) => {
    if (s.applied) return 'var(--color-success)';
    if (s.severity === 'high') return 'var(--color-danger)';
    if (s.severity === 'medium') return 'var(--color-warning)';
    return 'var(--color-outline)';
  };

  if (isLoading) {
    return (
      <div className="rounded overflow-hidden" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
        <div
          className="h-1 w-full animate-pulse"
          style={{ backgroundColor: 'var(--color-indigo)' }}
        />
        <div className="p-4 space-y-4">
          <div className="flex items-center gap-2">
            <div
              className="w-4 h-4 rounded animate-pulse"
              style={{ backgroundColor: 'var(--color-surface-highest)' }}
            />
            <div
              className="h-4 w-32 rounded animate-pulse"
              style={{ backgroundColor: 'var(--color-surface-highest)' }}
            />
          </div>
          {[1, 2, 3].map((i) => (
            <div
              key={i}
              className="flex gap-3 p-3 rounded-lg"
              style={{ backgroundColor: 'var(--color-surface-low)' }}
            >
              <div
                className="w-2.5 h-2.5 rounded-full animate-pulse shrink-0 mt-1"
                style={{ backgroundColor: 'var(--color-surface-highest)' }}
              />
              <div className="flex-1 space-y-2">
                <div
                  className="h-3 w-24 rounded animate-pulse"
                  style={{ backgroundColor: 'var(--color-surface-highest)' }}
                />
                <div
                  className="h-3 w-full rounded animate-pulse"
                  style={{ backgroundColor: 'var(--color-surface-highest)' }}
                />
                <div
                  className="h-3 w-3/4 rounded animate-pulse"
                  style={{ backgroundColor: 'var(--color-surface-highest)' }}
                />
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="rounded overflow-hidden" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
      <div
        className="px-4 py-3 flex items-center justify-between"
        style={{ backgroundColor: 'var(--color-surface-low)' }}
      >
        <h3 className={`${sectionHeadingClass} flex items-center gap-2 mb-0`} style={sectionHeadingStyle}>
          <Sparkles className="w-4 h-4 shrink-0" style={{ color: 'var(--color-indigo)' }} />
          AI Suggestions ({suggestions.length})
        </h3>
        {autoFixable.length > 0 && (
          <button
            type="button"
            onClick={onAcceptAll}
            className="text-xs font-medium px-3 py-1.5 rounded-lg transition-opacity hover:opacity-90"
            style={{ backgroundColor: 'var(--color-indigo)', color: 'white' }}
          >
            Auto-fix {autoFixable.length} issues
          </button>
        )}
      </div>

      <div className="space-y-0 max-h-[400px] overflow-y-auto">
        {suggestions.map((s) => {
          const isExpanded = expandedId === s.edit_id;
          const hasDiff = s.before_after?.before?.length && s.before_after?.after?.length;
          const isThisApplying = isApplying === s.edit_id;

          const animClass = recentlyChanged[s.edit_id] === 'applied'
            ? 'animate-[suggestionApplied_0.5s_ease-out]'
            : recentlyChanged[s.edit_id] === 'undone'
              ? 'animate-[suggestionUndone_0.4s_ease-out]'
              : '';

          return (
            <div
              key={s.edit_id}
              className={`px-4 py-3 transition-all duration-300 ${animClass}`}
              style={{
                backgroundColor: s.applied ? 'var(--color-surface-container)' : 'var(--color-surface-low)',
              }}
            >
              <div className="flex items-start gap-3">
                <div
                  className="w-2.5 h-2.5 rounded-full shrink-0 mt-2"
                  style={{ backgroundColor: severityDotColor(s) }}
                />
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span
                      className="inline-flex px-2 py-0.5 rounded text-xs font-medium"
                      style={{
                        backgroundColor: 'var(--color-surface-container)',
                        color: 'var(--color-on-surface)',
                      }}
                    >
                      {s.column}
                    </span>
                  </div>
                  <p className="text-sm mt-1" style={{ color: 'var(--color-on-surface)' }}>
                    {s.issue}
                  </p>
                  <p className="text-xs mt-0.5" style={{ color: 'var(--color-outline)' }}>
                    {s.description}
                  </p>
                  {hasDiff && (
                    <button
                      type="button"
                      onClick={() => setExpandedId(isExpanded ? null : s.edit_id)}
                      className="mt-2 flex items-center gap-1 text-xs font-medium transition-colors hover:underline"
                      style={{ color: 'var(--color-indigo)' }}
                    >
                      {isExpanded ? (
                        <ChevronUp className="w-3.5 h-3.5" />
                      ) : (
                        <ChevronDown className="w-3.5 h-3.5" />
                      )}
                      {isExpanded ? 'Hide' : 'Show'} before/after
                    </button>
                  )}
                  {isExpanded && hasDiff && s.before_after && (
                    <div className="mt-3">
                      <DiffTable
                        before={s.before_after.before}
                        after={s.before_after.after}
                      />
                    </div>
                  )}
                </div>
                <div className="shrink-0">
                  {s.applied ? (
                    <div className="flex items-center gap-2">
                      <span
                        className="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-xs font-medium"
                        style={{ color: 'var(--color-success)' }}
                      >
                        <Check className="w-3 h-3" />
                        Applied
                      </span>
                      <button
                        type="button"
                        onClick={() => onUndo(s.edit_id)}
                        className="text-xs font-medium flex items-center gap-1 transition-colors rounded px-1.5 py-0.5"
                        style={{ color: 'var(--color-on-surface-variant)' }}
                        onMouseEnter={(e) => {
                          e.currentTarget.style.backgroundColor = 'var(--color-surface-high)';
                        }}
                        onMouseLeave={(e) => {
                          e.currentTarget.style.backgroundColor = 'transparent';
                        }}
                      >
                        <Undo2 className="w-3 h-3" />
                        Undo
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => onAccept(s.edit_id)}
                      disabled={isThisApplying}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors disabled:opacity-70"
                      style={{ color: 'var(--color-indigo)' }}
                      onMouseEnter={(e) => {
                        if (!isThisApplying) e.currentTarget.style.backgroundColor = 'var(--color-surface-high)';
                      }}
                      onMouseLeave={(e) => {
                        e.currentTarget.style.backgroundColor = 'transparent';
                      }}
                    >
                      {isThisApplying ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <Check className="w-3.5 h-3.5" />
                      )}
                      Accept
                    </button>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>

      <div className="p-4" style={{ backgroundColor: 'var(--color-surface-low)' }}>
        <div className="flex gap-2 items-end">
          <input
            type="text"
            value={aiInstruction}
            onChange={(e) => setAiInstruction(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleAIEdit()}
            onFocus={() => setAiInputFocused(true)}
            onBlur={() => setAiInputFocused(false)}
            placeholder="Ask AI to fix..."
            className="bg-transparent border-b outline-none w-full py-1.5 text-sm flex-1 min-w-0 transition-colors placeholder-[color:var(--color-outline)]"
            style={{
              borderBottomColor: aiInputFocused ? 'var(--color-indigo)' : 'var(--color-surface-highest)',
              color: 'var(--color-on-surface)',
            }}
          />
          <button
            type="button"
            onClick={handleAIEdit}
            disabled={!aiInstruction.trim()}
            className="px-3 py-2 rounded-lg transition-all flex items-center gap-1.5 shrink-0 disabled:opacity-50 disabled:cursor-not-allowed"
            style={{
              backgroundColor: 'var(--color-indigo)',
              color: 'white',
            }}
          >
            <Sparkles className="w-4 h-4" />
            <span className="text-sm font-medium">Send</span>
          </button>
        </div>
      </div>
    </div>
  );
}
