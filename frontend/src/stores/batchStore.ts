import { create } from 'zustand';
import type { BatchJobData, BatchFileData } from '../api/client';

interface BatchActivity {
  ts: number;
  message: string;
  level: string;
}

interface BatchStore {
  batchJob: BatchJobData | null;
  batchFiles: BatchFileData[];
  activity: BatchActivity[];
  isProcessing: boolean;

  setBatchJob: (job: BatchJobData | null) => void;
  setBatchFiles: (files: BatchFileData[]) => void;
  addActivity: (event: BatchActivity) => void;
  clearActivity: () => void;
  setProcessing: (v: boolean) => void;
  reset: () => void;
}

export const useBatchStore = create<BatchStore>((set) => ({
  batchJob: null,
  batchFiles: [],
  activity: [],
  isProcessing: false,

  setBatchJob: (job) => set({ batchJob: job }),
  setBatchFiles: (files) => set({ batchFiles: files }),
  addActivity: (event) =>
    set((s) => ({ activity: [...s.activity.slice(-199), event] })),
  clearActivity: () => set({ activity: [] }),
  setProcessing: (v) => set({ isProcessing: v }),
  reset: () =>
    set({
      batchJob: null,
      batchFiles: [],
      activity: [],
      isProcessing: false,
    }),
}));
