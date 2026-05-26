import { useCallback, useEffect, useRef, useState } from 'react';
import { useQAStore, type QAMessage } from '../stores/qaStore';
import type { QAStreamEvent } from '../api/client';

interface Props {
  jobId: string;
  sheetName?: string | null;
  tableName?: string | null;
  model?: string;
}

function ConfidenceBadge({ value }: { value: number }) {
  const pct = Math.round(value * 100);
  const color =
    pct >= 80
      ? 'var(--color-success)'
      : pct >= 50
        ? 'var(--color-warning, #e6a700)'
        : 'var(--color-danger)';
  return (
    <span
      className="inline-flex items-center gap-1 text-xs font-medium px-1.5 py-0.5 rounded"
      style={{ color, backgroundColor: 'var(--color-surface-high)' }}
    >
      {pct}% confidence
    </span>
  );
}

function ToolTraceBlock({ trace }: { trace: QAMessage['toolTrace'] }) {
  const [open, setOpen] = useState(false);
  if (!trace || trace.length === 0) return null;
  return (
    <div className="mt-2">
      <button
        className="text-xs font-medium flex items-center gap-1"
        style={{ color: 'var(--color-outline)' }}
        onClick={() => setOpen(!open)}
      >
        <svg
          className={`w-3 h-3 transition-transform ${open ? 'rotate-90' : ''}`}
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={2}
        >
          <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
        </svg>
        {trace.length} tool call{trace.length > 1 ? 's' : ''}
      </button>
      {open && (
        <div className="mt-1 space-y-1">
          {trace.map((t, i) => (
            <div
              key={i}
              className="text-xs rounded px-2 py-1"
              style={{ backgroundColor: 'var(--color-surface-lowest)', color: 'var(--color-on-surface-variant)' }}
            >
              <span className="font-mono font-medium">{t.tool_name}</span>
              <span className="opacity-60 ml-1">({t.duration_ms}ms)</span>
              <div className="truncate opacity-70 mt-0.5">{t.result_summary}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function EvidenceBlock({ evidence }: { evidence: QAMessage['evidence'] }) {
  const [open, setOpen] = useState(false);
  if (!evidence || evidence.length === 0) return null;
  const displayed = open ? evidence : evidence.slice(0, 3);
  return (
    <div className="mt-2">
      <button
        className="text-xs font-medium flex items-center gap-1"
        style={{ color: 'var(--color-outline)' }}
        onClick={() => setOpen(!open)}
      >
        <svg
          className={`w-3 h-3 transition-transform ${open ? 'rotate-90' : ''}`}
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={2}
        >
          <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
        </svg>
        {evidence.length} evidence cell{evidence.length > 1 ? 's' : ''}
      </button>
      <div className="mt-1 flex flex-wrap gap-1">
        {displayed.map((e, i) => (
          <span
            key={i}
            className="text-xs font-mono px-1.5 py-0.5 rounded"
            style={{ backgroundColor: 'var(--color-surface-lowest)', color: 'var(--color-indigo)' }}
            title={`${e.sheet} ${e.cell_ref} = ${e.value}`}
          >
            {e.sheet}!{e.cell_ref}
          </span>
        ))}
        {!open && evidence.length > 3 && (
          <span className="text-xs opacity-50">+{evidence.length - 3} more</span>
        )}
      </div>
    </div>
  );
}

function MessageBubble({ msg }: { msg: QAMessage }) {
  if (msg.role === 'user') {
    return (
      <div className="flex justify-end mb-3">
        <div
          className="max-w-[85%] rounded-lg px-3 py-2 text-sm text-white"
          style={{ backgroundColor: 'var(--color-indigo)' }}
        >
          {msg.content}
        </div>
      </div>
    );
  }

  if (msg.role === 'system') {
    return (
      <div className="flex justify-start mb-3">
        <div
          className="max-w-[85%] rounded-lg px-3 py-2 text-sm"
          style={{ backgroundColor: 'var(--color-error-container)', color: 'var(--color-danger)' }}
        >
          {msg.content}
        </div>
      </div>
    );
  }

  return (
    <div className="flex justify-start mb-3">
      <div
        className="max-w-[85%] rounded-lg px-3 py-2 text-sm"
        style={{ backgroundColor: 'var(--color-surface-lowest)', color: 'var(--color-on-surface)' }}
      >
        <p className="whitespace-pre-wrap">{msg.content}</p>
        <div className="flex items-center gap-2 mt-1.5">
          {msg.confidence !== undefined && <ConfidenceBadge value={msg.confidence} />}
          {msg.verified && (
            <span
              className="text-xs px-1.5 py-0.5 rounded"
              style={{ color: 'var(--color-success)', backgroundColor: 'var(--color-surface-high)' }}
            >
              Verified
            </span>
          )}
        </div>
        <EvidenceBlock evidence={msg.evidence} />
        <ToolTraceBlock trace={msg.toolTrace} />
      </div>
    </div>
  );
}

export default function QAChatPanel({ jobId, sheetName, tableName, model }: Props) {
  const { messages, isStreaming, streamEvents, askQuestion, clearMessages } = useQAStore();
  const [expanded, setExpanded] = useState(false);
  const [input, setInput] = useState('');
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [messages, streamEvents]);

  const handleSend = useCallback(() => {
    const q = input.trim();
    if (!q || isStreaming) return;
    setInput('');
    askQuestion(jobId, q, sheetName ?? undefined, tableName ?? undefined, model);
  }, [input, isStreaming, jobId, sheetName, tableName, model, askQuestion]);

  if (!expanded) {
    return (
      <button
        onClick={() => setExpanded(true)}
        className="fixed bottom-6 right-6 z-50 flex items-center gap-2 px-4 py-2.5 rounded-full shadow-lg text-sm font-medium text-white transition-transform hover:scale-105"
        style={{ backgroundColor: 'var(--color-indigo)' }}
      >
        <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
          <path strokeLinecap="round" strokeLinejoin="round" d="M8 10h.01M12 10h.01M16 10h.01M9 16H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-5l-5 5v-5z" />
        </svg>
        Ask AI
      </button>
    );
  }

  return (
    <div
      className="fixed bottom-6 right-6 z-50 flex flex-col rounded-xl shadow-2xl overflow-hidden"
      style={{
        width: 380,
        height: 520,
        backgroundColor: 'var(--color-surface-low)',
        border: '1px solid var(--color-outline-variant)',
      }}
    >
      {/* Header */}
      <div
        className="flex items-center justify-between px-4 py-2.5"
        style={{ borderBottom: '1px solid var(--color-outline-variant)' }}
      >
        <div className="flex items-center gap-2">
          <svg className="w-4 h-4" style={{ color: 'var(--color-indigo)' }} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z" />
          </svg>
          <span className="text-sm font-semibold" style={{ color: 'var(--color-on-surface)' }}>
            Ask AI
          </span>
          {isStreaming && (
            <span className="text-xs animate-pulse" style={{ color: 'var(--color-indigo)' }}>
              Thinking...
            </span>
          )}
        </div>
        <div className="flex items-center gap-1">
          {messages.length > 0 && (
            <button
              onClick={clearMessages}
              className="p-1 rounded hover:opacity-80 text-xs"
              style={{ color: 'var(--color-outline)' }}
              title="Clear conversation"
            >
              Clear
            </button>
          )}
          <button
            onClick={() => setExpanded(false)}
            className="p-1 rounded hover:opacity-80"
            style={{ color: 'var(--color-outline)' }}
          >
            <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
            </svg>
          </button>
        </div>
      </div>

      {/* Messages */}
      <div ref={listRef} className="flex-1 overflow-y-auto px-3 py-3">
        {messages.length === 0 && !isStreaming && (
          <div className="text-center py-8">
            <p className="text-sm" style={{ color: 'var(--color-outline)' }}>
              Ask a question about your spreadsheet data.
            </p>
            <div className="mt-3 space-y-1.5">
              {[
                'What is the total of column B?',
                'Which row has the highest value?',
                'Compare Q1 vs Q2 revenue',
              ].map((suggestion) => (
                <button
                  key={suggestion}
                  onClick={() => {
                    setInput(suggestion);
                  }}
                  className="block w-full text-left text-xs rounded px-2.5 py-1.5 transition-colors"
                  style={{
                    color: 'var(--color-on-surface-variant)',
                    backgroundColor: 'var(--color-surface-lowest)',
                  }}
                >
                  {suggestion}
                </button>
              ))}
            </div>
          </div>
        )}
        {messages.map((msg) => (
          <MessageBubble key={msg.id} msg={msg} />
        ))}
        {isStreaming && streamEvents.length > 0 && (
          <div className="mb-3">
            <div
              className="rounded-lg px-3 py-2 text-xs space-y-0.5 max-h-28 overflow-y-auto"
              style={{ backgroundColor: 'var(--color-surface-lowest)', color: 'var(--color-outline)' }}
            >
              {streamEvents.slice(-5).map((ev, i) => (
                <p key={i} className="truncate">{ev.message}</p>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Input */}
      <div
        className="px-3 py-2.5"
        style={{ borderTop: '1px solid var(--color-outline-variant)' }}
      >
        <div className="flex gap-2">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                handleSend();
              }
            }}
            placeholder="Ask about your data..."
            disabled={isStreaming}
            className="flex-1 text-sm rounded-lg px-3 py-2 outline-none disabled:opacity-50"
            style={{
              backgroundColor: 'var(--color-surface-lowest)',
              color: 'var(--color-on-surface)',
              border: '1px solid var(--color-outline-variant)',
            }}
          />
          <button
            onClick={handleSend}
            disabled={isStreaming || !input.trim()}
            className="px-3 py-2 rounded-lg text-white text-sm font-medium disabled:opacity-40 transition-colors"
            style={{ backgroundColor: 'var(--color-indigo)' }}
          >
            <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 19V5m0 0l-7 7m7-7l7 7" />
            </svg>
          </button>
        </div>
      </div>
    </div>
  );
}
