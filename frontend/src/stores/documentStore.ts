import { create } from 'zustand';
import type { DocumentJobData } from '../api/client';

interface DocumentActivity {
  ts: number;
  message: string;
  level: string;
}

interface DocumentStore {
  currentJob: DocumentJobData | null;
  recentJobs: DocumentJobData[];
  activity: DocumentActivity[];
  isUploading: boolean;
  isLoadingToDelta: boolean;

  setCurrentJob: (job: DocumentJobData | null) => void;
  setRecentJobs: (jobs: DocumentJobData[]) => void;
  addActivity: (event: DocumentActivity) => void;
  clearActivity: () => void;
  setUploading: (v: boolean) => void;
  setLoadingToDelta: (v: boolean) => void;
  reset: () => void;
}

export const useDocumentStore = create<DocumentStore>((set) => ({
  currentJob: null,
  recentJobs: [],
  activity: [],
  isUploading: false,
  isLoadingToDelta: false,

  setCurrentJob: (job) => set({ currentJob: job }),
  setRecentJobs: (jobs) => set({ recentJobs: jobs }),
  addActivity: (event) =>
    set((s) => ({ activity: [...s.activity.slice(-199), event] })),
  clearActivity: () => set({ activity: [] }),
  setUploading: (v) => set({ isUploading: v }),
  setLoadingToDelta: (v) => set({ isLoadingToDelta: v }),
  reset: () =>
    set({
      currentJob: null,
      activity: [],
      isUploading: false,
      isLoadingToDelta: false,
    }),
}));
