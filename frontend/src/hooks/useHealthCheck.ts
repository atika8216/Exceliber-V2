import { useEffect, useRef, useState, useCallback } from 'react';
import { healthCheck, type HealthCheckResult } from '../api/client';

export type ConnectionState = 'connecting' | 'connected' | 'degraded' | 'disconnected';

const POLL_INTERVAL = 10_000; // 10 seconds
const FAILURE_THRESHOLD = 2;

export function useHealthCheck() {
  const [state, setState] = useState<ConnectionState>('connecting');
  const [checks, setChecks] = useState<Record<string, string>>({});
  const [lastOk, setLastOk] = useState<number>(0);
  const failCountRef = useRef(0);
  const prevStateRef = useRef<ConnectionState>('connecting');

  const poll = useCallback(async () => {
    try {
      const res: HealthCheckResult = await healthCheck();
      failCountRef.current = 0;
      setChecks(res.checks);
      setLastOk(Date.now());

      const next = res.status === 'ok' ? 'connected' : 'degraded';
      if (prevStateRef.current !== next) prevStateRef.current = next;
      setState(next);
    } catch {
      failCountRef.current += 1;
      if (failCountRef.current >= FAILURE_THRESHOLD) {
        setState('disconnected');
        prevStateRef.current = 'disconnected';
      }
    }
  }, []);

  useEffect(() => {
    poll();
    const id = setInterval(poll, POLL_INTERVAL);
    return () => clearInterval(id);
  }, [poll]);

  return { state, checks, lastOk, retry: poll };
}
