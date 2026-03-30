import { useEffect, useRef, useState } from 'react';
import { Undo2, X } from 'lucide-react';
import type { UndoItem } from '../stores/appStore';

interface Props {
  items: UndoItem[];
  onUndo: (item: UndoItem) => void;
  onDismiss: (id: string) => void;
}

const DISMISS_MS = 8000;
const MAX_VISIBLE = 3;

export default function UndoToast({ items, onUndo, onDismiss }: Props) {
  const visible = items.slice(0, MAX_VISIBLE);

  if (visible.length === 0) return null;

  return (
    <div className="fixed bottom-6 left-1/2 -translate-x-1/2 z-50 flex flex-col gap-2 items-center">
      {visible.map((item) => (
        <ToastPill
          key={item.id}
          item={item}
          onUndo={onUndo}
          onDismiss={onDismiss}
        />
      ))}
    </div>
  );
}

function ToastPill({
  item,
  onUndo,
  onDismiss,
}: {
  item: UndoItem;
  onUndo: (item: UndoItem) => void;
  onDismiss: (id: string) => void;
}) {
  const [progress, setProgress] = useState(100);
  const startRef = useRef(Date.now());
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => {
    const elapsed = () => Date.now() - startRef.current;
    const updateProgress = () => {
      const p = Math.max(0, 100 - (elapsed() / DISMISS_MS) * 100);
      setProgress(p);
      if (p <= 0) {
        if (timerRef.current) clearInterval(timerRef.current);
        onDismiss(item.id);
      }
    };

    timerRef.current = setInterval(updateProgress, 50);

    const timeout = setTimeout(() => {
      onDismiss(item.id);
    }, DISMISS_MS);

    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
      clearTimeout(timeout);
    };
  }, [item.id, onDismiss]);

  return (
    <div
      className="relative flex items-center gap-3 px-4 py-3 rounded-full shadow-lg min-w-[280px] max-w-[400px] animate-[toastSlideIn_0.3s_ease-out]"
      role="status"
      style={{ backgroundColor: 'var(--color-sidebar)', color: 'var(--color-surface-lowest)' }}
    >
      <span className="text-sm truncate flex-1">
        Applied: {item.description}
      </span>
      <button
        type="button"
        onClick={() => onUndo(item)}
        className="shrink-0 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium transition-colors hover:bg-transparent hover:opacity-90 bg-transparent"
        style={{ color: 'var(--color-indigo)' }}
      >
        <Undo2 className="w-3.5 h-3.5" />
        Undo
      </button>
      <button
        type="button"
        onClick={() => onDismiss(item.id)}
        className="shrink-0 p-1 rounded-full transition-opacity opacity-60 hover:opacity-100"
        aria-label="Dismiss"
        style={{ color: 'var(--color-surface-lowest)' }}
      >
        <X className="w-4 h-4" />
      </button>
      <div
        className="absolute bottom-0 left-0 right-0 h-0.5 rounded-b-full overflow-hidden"
        style={{ backgroundColor: 'color-mix(in srgb, var(--color-surface-lowest) 15%, transparent)' }}
      >
        <div
          className="h-full transition-all duration-75 ease-linear"
          style={{
            width: `${progress}%`,
            backgroundColor: 'var(--color-indigo)',
          }}
        />
      </div>
    </div>
  );
}
