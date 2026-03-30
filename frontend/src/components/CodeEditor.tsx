import { useEffect, useRef } from 'react';
import Editor, { type OnMount } from '@monaco-editor/react';
import { Play, Loader2, MessageSquare } from 'lucide-react';

interface Props {
  code: string;
  onChange: (value: string) => void;
  onExecute: () => void;
  onExplain?: () => void;
  isExecuting: boolean;
  isExplaining?: boolean;
  output?: { type?: string; shape?: number[]; columns?: string[] } | null;
  explanation?: string | null;
  executionError?: string | null;
  errorLine?: number | null;
}

export default function CodeEditor({
  code,
  onChange,
  onExecute,
  onExplain,
  isExecuting,
  isExplaining = false,
  output,
  explanation,
  executionError,
  errorLine,
}: Props) {
  const editorRef = useRef<Parameters<OnMount>[0] | null>(null);
  const decorationsRef = useRef<string[]>([]);

  const handleMount: OnMount = (editor) => {
    editorRef.current = editor;
  };

  useEffect(() => {
    const ed = editorRef.current;
    if (!ed) return;

    if (errorLine != null && errorLine >= 1) {
      const model = ed.getModel();
      if (model) {
        const lineCount = model.getLineCount();
        if (errorLine <= lineCount) {
          const lineLen = model.getLineLength(errorLine) || 1;
          const newDecos = ed.deltaDecorations(decorationsRef.current, [
            {
              range: {
                startLineNumber: errorLine,
                startColumn: 1,
                endLineNumber: errorLine,
                endColumn: lineLen + 1,
              },
              options: { isWholeLine: true, lineClassName: 'code-editor-line-error' },
            },
          ]);
          decorationsRef.current = newDecos;
          return;
        }
      }
    }
    decorationsRef.current = ed.deltaDecorations(decorationsRef.current, []);
  }, [errorLine, code]);

  const hasOutput = output != null && !executionError;
  const hasExplanation = explanation != null && explanation.trim() !== '';
  const showOutputPanel = hasOutput || hasExplanation || (executionError != null && executionError.trim() !== '');

  return (
    <div className="space-y-0">
      <div className="rounded-xl overflow-hidden" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
        <style>{`
          .code-editor-line-error { background-color: var(--color-error-container) !important; }
        `}</style>
        <div
          className="flex items-center justify-between px-4 py-2.5"
          style={{
            backgroundColor: 'var(--color-surface-container)',
            borderBottom: '1px solid var(--color-outline-variant)',
          }}
        >
          <div className="flex items-center gap-2">
            <div className="w-3 h-3 rounded-full bg-red-400" />
            <div className="w-3 h-3 rounded-full bg-amber-400" />
            <div className="w-3 h-3 rounded-full bg-emerald-400" />
            <span className="ml-2 text-xs font-medium" style={{ color: 'var(--color-outline)' }}>
              transform.py
            </span>
          </div>
          <div className="flex items-center gap-2">
            {onExplain && (
              <button
                onClick={onExplain}
                disabled={isExplaining || isExecuting || !code.trim()}
                className="flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium rounded-lg disabled:opacity-50 disabled:cursor-not-allowed transition-opacity hover:opacity-90"
                style={{
                  backgroundColor: 'var(--color-surface-high)',
                  color: 'var(--color-on-surface)',
                }}
              >
                {isExplaining ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <MessageSquare className="w-4 h-4" />
                )}
                {isExplaining ? 'Explaining...' : 'Explain'}
              </button>
            )}
            <button
              onClick={onExecute}
              disabled={isExecuting || !code.trim()}
              className="flex items-center gap-1.5 px-4 py-1.5 text-sm font-medium rounded-lg bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
            >
              {isExecuting ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Play className="w-4 h-4" />
              )}
              {isExecuting ? 'Running...' : 'Run'}
            </button>
          </div>
        </div>

        <Editor
          height="360px"
          defaultLanguage="python"
          value={code}
          onChange={(val) => onChange(val || '')}
          onMount={handleMount}
          theme="vs-light"
          options={{
            minimap: { enabled: false },
            fontSize: 13,
            lineNumbers: 'on',
            scrollBeyondLastLine: false,
            wordWrap: 'on',
            padding: { top: 12 },
            automaticLayout: true,
          }}
        />
      </div>

      {showOutputPanel && (
        <div
          className="mt-2 rounded-xl overflow-hidden"
          style={{ backgroundColor: 'var(--color-surface-container)' }}
        >
          <div
            className="px-4 py-2"
            style={{
              backgroundColor: 'var(--color-surface-lowest)',
              borderBottom: '1px solid var(--color-outline-variant)',
            }}
          >
            <span className="text-xs font-medium" style={{ color: 'var(--color-outline)' }}>
              {hasExplanation ? 'Explanation' : executionError ? 'Error' : 'Output'}
            </span>
          </div>
          <div className="p-4 max-h-48 overflow-y-auto">
            {hasExplanation && (
              <p className="text-sm whitespace-pre-wrap" style={{ color: 'var(--color-on-surface)' }}>
                {explanation}
              </p>
            )}
            {executionError && !hasExplanation && (
              <pre className="text-xs whitespace-pre-wrap font-mono" style={{ color: 'var(--color-danger)' }}>
                {executionError}
              </pre>
            )}
            {hasOutput && !hasExplanation && !executionError && (
              <div className="text-sm" style={{ color: 'var(--color-on-surface)' }}>
                {output.type === 'dataframe' && output.shape && (
                  <span>
                    Success: {output.shape[0]} rows × {output.shape[1]} columns
                    {output.columns && output.columns.length > 0 && (
                      <span className="ml-2" style={{ color: 'var(--color-outline)' }}>
                        ({output.columns.slice(0, 5).join(', ')}
                        {output.columns.length > 5 ? '...' : ''})
                      </span>
                    )}
                  </span>
                )}
                {output.type === 'other' && (
                  <span>{typeof output === 'object' && 'value' in output ? String((output as { value?: unknown }).value) : JSON.stringify(output)}</span>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
