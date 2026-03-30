import { create } from 'zustand';

interface TransformState {
  code: string;
  output: any | null;
  isExecuting: boolean;
  executionError: string | null;
  errorLine: number | null;
  explanation: string | null;
  isExplaining: boolean;

  setCode: (code: string) => void;
  setOutput: (output: any | null) => void;
  setExecuting: (executing: boolean) => void;
  setExecutionError: (error: string | null) => void;
  setErrorLine: (line: number | null) => void;
  setExplanation: (explanation: string | null) => void;
  setExplaining: (explaining: boolean) => void;
  reset: () => void;
}

export const useTransformStore = create<TransformState>((set) => ({
  code: '',
  output: null,
  isExecuting: false,
  executionError: null,
  errorLine: null,
  explanation: null,
  isExplaining: false,

  setCode: (code) => set({ code }),
  setOutput: (output) => set({ output }),
  setExecuting: (executing) => set({ isExecuting: executing }),
  setExecutionError: (error) => set({ executionError: error }),
  setErrorLine: (line) => set({ errorLine: line }),
  setExplanation: (explanation) => set({ explanation }),
  setExplaining: (explaining) => set({ isExplaining: explaining }),
  reset: () =>
    set({
      code: '',
      output: null,
      isExecuting: false,
      executionError: null,
      errorLine: null,
      explanation: null,
      isExplaining: false,
    }),
}));
