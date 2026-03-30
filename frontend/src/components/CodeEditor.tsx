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
      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
        <style>{`
          .code-editor-line-error { background-color: rgb(254 226 226) !important; }
        `}</style>
        <div className="flex items-center justify-between px-4 py-2.5 bg-slate-50 border-b border-slate-200">
          <div className="flex items-center gap-2">
            <div className="w-3 h-3 rounded-full bg-red-400" />
            <div className="w-3 h-3 rounded-full bg-amber-400" />
            <div className="w-3 h-3 rounded-full bg-emerald-400" />
            <span className="ml-2 text-xs font-medium text-slate-500">transform.py</span>
          </div>
          <div className="flex items-center gap-2">
            {onExplain && (
              <button
                onClick={onExplain}
                disabled={isExplaining || isExecuting || !code.trim()}
                className="flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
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
        <div className="mt-2 rounded-xl border border-slate-200 bg-slate-50 overflow-hidden">
          <div className="px-4 py-2 border-b border-slate-200 bg-white">
            <span className="text-xs font-medium text-slate-500">
              {hasExplanation ? 'Explanation' : executionError ? 'Error' : 'Output'}
            </span>
          </div>
          <div className="p-4 max-h-48 overflow-y-auto">
            {hasExplanation && (
              <p className="text-sm text-slate-700 whitespace-pre-wrap">{explanation}</p>
            )}
            {executionError && !hasExplanation && (
              <pre className="text-xs text-red-600 whitespace-pre-wrap font-mono">{executionError}</pre>
            )}
            {hasOutput && !hasExplanation && !executionError && (
              <div className="text-sm text-slate-700">
                {output.type === 'dataframe' && output.shape && (
                  <span>
                    Success: {output.shape[0]} rows × {output.shape[1]} columns
                    {output.columns && output.columns.length > 0 && (
                      <span className="text-slate-500 ml-2">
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
