import { useState } from 'react';
import { Sparkles, Loader2 } from 'lucide-react';

interface Props {
  onSubmit: (prompt: string) => Promise<void>;
  isLoading: boolean;
  placeholder?: string;
}

export default function PromptBar({ onSubmit, isLoading, placeholder }: Props) {
  const [prompt, setPrompt] = useState('');

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!prompt.trim() || isLoading) return;
    await onSubmit(prompt.trim());
  };

  return (
    <form onSubmit={handleSubmit} className="relative">
      <div className="flex items-end gap-3">
        <Sparkles className="w-5 h-5 shrink-0 mb-2.5" style={{ color: 'var(--color-indigo)' }} />
        <input
          type="text"
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          placeholder={placeholder || 'Describe your transformation in plain English...'}
          className="flex-1 bg-transparent border-x-0 border-t-0 border-b-2 py-2 text-base outline-none w-full rounded-none transition-colors placeholder:text-[color:var(--color-outline)] focus:border-[color:var(--color-indigo)]"
          style={{ borderBottomColor: 'var(--color-surface-highest)', color: 'var(--color-on-surface)' }}
          disabled={isLoading}
        />
        <button
          type="submit"
          disabled={!prompt.trim() || isLoading}
          className="flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded transition-colors text-white hover:opacity-90 disabled:opacity-50 disabled:cursor-not-allowed shrink-0"
          style={{ backgroundColor: 'var(--color-indigo)' }}
        >
          {isLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
          Generate
        </button>
      </div>
    </form>
  );
}
