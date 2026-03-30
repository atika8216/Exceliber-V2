import { useEffect, useRef, useState } from 'react';
import { ChevronDown, ChevronRight, Terminal, Clock, CheckCircle2 } from 'lucide-react';

interface ActivityEvent {
  ts: number;
  message: string;
  level: 'info' | 'detail' | 'error' | 'done';
}

interface Props {
  jobId: string;
  active: boolean;
  onEvent?: (message: string, level: string) => void;
}

function formatElapsed(startTs: number): string {
  const elapsed = Math.round(Date.now() / 1000 - startTs);
  if (elapsed < 60) return `${elapsed}s`;
  const m = Math.floor(elapsed / 60);
  const s = elapsed % 60;
  return `${m}m ${s}s`;
}

const SSE_BACKOFF_BASE = 1000;
const SSE_BACKOFF_MAX = 16000;
const SSE_MAX_RETRIES = 6;

export default function ActivityLog({ jobId, active, onEvent }: Props) {
  const [events, setEvents] = useState<ActivityEvent[]>([]);
  const [expanded, setExpanded] = useState(false);
  const [elapsed, setElapsed] = useState('');
  const scrollRef = useRef<HTMLDivElement>(null);
  const esRef = useRef<EventSource | null>(null);
  const startTsRef = useRef<number>(0);
  const connectedJobRef = useRef<string>('');
  const retryCountRef = useRef(0);
  const retryTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;

  useEffect(() => {
    if (!jobId || !active) {
      if (esRef.current) {
        esRef.current.close();
        esRef.current = null;
      }
      if (retryTimerRef.current) {
        clearTimeout(retryTimerRef.current);
        retryTimerRef.current = null;
      }
      return;
    }

    if (connectedJobRef.current === jobId && esRef.current) {
      return;
    }

    function connect() {
      connectedJobRef.current = jobId;
      const es = new EventSource(`/api/parse/${jobId}/activity`);
      esRef.current = es;

      es.onmessage = (e) => {
        try {
          const evt: ActivityEvent = JSON.parse(e.data);
          retryCountRef.current = 0;
          if (evt.level === 'done') {
            es.close();
            esRef.current = null;
            return;
          }
          setEvents((prev) => {
            const isDupe = prev.length > 0 && prev[prev.length - 1].ts === evt.ts && prev[prev.length - 1].message === evt.message;
            if (isDupe) return prev;
            return [...prev, evt];
          });
          if (!startTsRef.current) {
            startTsRef.current = evt.ts;
          }
          onEventRef.current?.(evt.message, evt.level);
        } catch {
          // ignore parse errors
        }
      };

      es.onerror = () => {
        if (esRef.current === es) {
          es.close();
          esRef.current = null;
        }
        if (active && retryCountRef.current < SSE_MAX_RETRIES) {
          const delay = Math.min(SSE_BACKOFF_BASE * 2 ** retryCountRef.current, SSE_BACKOFF_MAX);
          retryCountRef.current += 1;
          retryTimerRef.current = setTimeout(connect, delay);
        }
      };
    }

    connect();

    return () => {
      if (esRef.current) {
        esRef.current.close();
        esRef.current = null;
      }
      if (retryTimerRef.current) {
        clearTimeout(retryTimerRef.current);
        retryTimerRef.current = null;
      }
    };
  }, [jobId, active]);

  useEffect(() => {
    if (!active && startTsRef.current) {
      setElapsed(formatElapsed(startTsRef.current));
      return;
    }
    if (!active || !startTsRef.current) return;
    const timer = setInterval(() => {
      if (startTsRef.current) {
        setElapsed(formatElapsed(startTsRef.current));
      }
    }, 1000);
    return () => clearInterval(timer);
  }, [active, events.length]);

  useEffect(() => {
    if (expanded && scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [events, expanded]);

  if (events.length === 0) {
    if (!active) return null;
    return (
      <div
        className="p-3 font-mono text-xs"
        style={{ backgroundColor: 'var(--color-sidebar)', color: 'var(--color-surface-highest)', borderRadius: '4px' }}
      >
        <div className="flex items-center gap-2" style={{ color: 'var(--color-outline)' }}>
          <svg className="animate-spin w-4 h-4" viewBox="0 0 24 24" fill="none" style={{ color: 'var(--color-outline)' }}>
            <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
            <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
          </svg>
          Connecting to activity stream...
        </div>
      </div>
    );
  }

  const latestEvent = events[events.length - 1];

  return (
    <div
      className="overflow-hidden font-mono text-xs"
      style={{ backgroundColor: 'var(--color-sidebar)', color: 'var(--color-surface-highest)', borderRadius: '4px' }}
    >
      <button
        type="button"
        onClick={() => setExpanded(!expanded)}
        className="w-full flex items-center gap-2 px-4 py-2.5 text-left transition-colors hover:bg-white/5"
        style={{ color: 'var(--color-surface-highest)' }}
      >
        {expanded ? (
          <ChevronDown className="w-3.5 h-3.5 shrink-0" style={{ color: 'var(--color-outline-variant)' }} />
        ) : (
          <ChevronRight className="w-3.5 h-3.5 shrink-0" style={{ color: 'var(--color-outline-variant)' }} />
        )}
        {active ? (
          <Terminal className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
        ) : (
          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
        )}
        <span
          className="truncate flex-1 font-mono text-xs"
          style={{ color: active ? 'var(--color-surface-highest)' : 'var(--color-outline)' }}
        >
          {active ? latestEvent.message : `Completed — ${events.length} event(s) in ${elapsed || '0s'}`}
        </span>
        {elapsed && (
          <span className="flex items-center gap-1 shrink-0 font-mono text-xs" style={{ color: 'var(--color-outline)' }}>
            <Clock className="w-3 h-3" />
            {elapsed}
          </span>
        )}
        <span className="shrink-0 font-mono text-xs" style={{ color: 'var(--color-on-surface-variant)' }}>
          {events.length} event(s)
        </span>
      </button>

      {expanded && (
        <div
          ref={scrollRef}
          className="max-h-40 overflow-y-auto px-4 pb-3 space-y-0.5 dark-scrollbar font-mono text-xs"
        >
          {events.map((evt, i) => {
            const levelColor =
              evt.level === 'error'
                ? 'text-red-400'
                : evt.level === 'detail'
                  ? 'text-[color:var(--color-indigo)]'
                  : 'text-[color:var(--color-surface-highest)]';
            const prefix =
              evt.level === 'error'
                ? '✗'
                : evt.level === 'detail'
                  ? '  ↳'
                  : '▸';
            return (
              <div key={i} className={`${levelColor} leading-5 font-mono text-xs`}>
                <span className="mr-2" style={{ color: 'var(--color-outline)' }}>
                  {new Date(evt.ts * 1000).toLocaleTimeString()}
                </span>
                <span className="mr-1.5">{prefix}</span>
                {evt.message}
              </div>
            );
          })}
          {active ? (
            <div className="text-emerald-500 leading-5 animate-pulse font-mono text-xs">
              ▸ Waiting for next event...
            </div>
          ) : (
            <div className="leading-5 mt-1 pt-1 font-mono text-xs" style={{ color: 'var(--color-outline)' }}>
              ✓ All AI processing complete
            </div>
          )}
        </div>
      )}
    </div>
  );
}
