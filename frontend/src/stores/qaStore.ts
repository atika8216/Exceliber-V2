import { create } from 'zustand';
import {
  askQuestion as apiAskQuestion,
  subscribeQAStream,
  type QAEvidenceCell,
  type QAToolTraceEntry,
  type QAStreamEvent,
} from '../api/client';

export interface QAMessage {
  id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  evidence?: QAEvidenceCell[];
  toolTrace?: QAToolTraceEntry[];
  confidence?: number;
  verified?: boolean;
  timestamp: number;
}

interface QAState {
  messages: QAMessage[];
  isStreaming: boolean;
  streamEvents: QAStreamEvent[];
  error: string | null;

  askQuestion: (jobId: string, question: string, sheetName?: string, tableName?: string, model?: string) => Promise<void>;
  clearMessages: () => void;
  clearError: () => void;
}

let _nextId = 0;
function uid(): string {
  return `qa-${Date.now()}-${++_nextId}`;
}

export const useQAStore = create<QAState>((set, get) => ({
  messages: [],
  isStreaming: false,
  streamEvents: [],
  error: null,

  askQuestion: async (jobId, question, sheetName, tableName, model) => {
    const userMsg: QAMessage = {
      id: uid(),
      role: 'user',
      content: question,
      timestamp: Date.now(),
    };

    set((s) => ({
      messages: [...s.messages, userMsg],
      isStreaming: true,
      streamEvents: [],
      error: null,
    }));

    const es = subscribeQAStream(jobId, (event) => {
      set((s) => ({ streamEvents: [...s.streamEvents, event] }));
    });

    try {
      const response = await apiAskQuestion(jobId, question, sheetName, tableName, model);
      const assistantMsg: QAMessage = {
        id: uid(),
        role: 'assistant',
        content: response.answer,
        evidence: response.evidence_cells,
        toolTrace: response.tool_trace,
        confidence: response.confidence,
        verified: response.verified,
        timestamp: Date.now(),
      };
      set((s) => ({
        messages: [...s.messages, assistantMsg],
        isStreaming: false,
      }));
    } catch (e: any) {
      const errMsg: QAMessage = {
        id: uid(),
        role: 'system',
        content: e.message || 'Failed to get answer',
        timestamp: Date.now(),
      };
      set((s) => ({
        messages: [...s.messages, errMsg],
        isStreaming: false,
        error: e.message || 'Unknown error',
      }));
    } finally {
      es.close();
    }
  },

  clearMessages: () => set({ messages: [], streamEvents: [], error: null }),

  clearError: () => set({ error: null }),
}));
