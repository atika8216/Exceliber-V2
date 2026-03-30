import { useEffect, useState, useCallback } from 'react';
import {
  Sparkles,
  ChevronDown,
  Plug,
  Loader2,
  XCircle,
  Server,
} from 'lucide-react';
import { listModels, testModelConnection } from '../api/client';
import { useAppStore } from '../stores/appStore';

interface Model {
  id: string;
  name: string;
  provider: string;
  tier: string;
  supports_vision: boolean;
}

type TestStatus = 'idle' | 'testing' | 'success' | 'error';

const PROVIDER_ORDER = ['OpenAI', 'Anthropic', 'Google', 'Meta', 'Databricks', 'Other'];

const labelStyle = {
  color: 'var(--color-on-surface-variant)',
  letterSpacing: '0.08em',
} as const;

export default function SetupPanel() {
  const { selectedModel, setSelectedModel } = useAppStore();

  const [models, setModels] = useState<Model[]>([]);
  const [workspaceHost, setWorkspaceHost] = useState<string | null>(null);
  const [loadingModels, setLoadingModels] = useState(true);
  const [open, setOpen] = useState(false);
  const [selectFocused, setSelectFocused] = useState(false);

  const [testStatus, setTestStatus] = useState<TestStatus>('idle');
  const [testLatency, setTestLatency] = useState<number | null>(null);
  const [testError, setTestError] = useState<string | null>(null);
  const [testReply, setTestReply] = useState<string | null>(null);
  const [modelLoadError, setModelLoadError] = useState<string | null>(null);

  useEffect(() => {
    listModels()
      .then((res) => {
        setModels(res.models);
        setWorkspaceHost(res.workspace_host ?? null);
        setModelLoadError(null);
        const current = useAppStore.getState().selectedModel;
        if (!current && res.default) {
          setSelectedModel(res.default);
        }
      })
      .catch((e) => {
        setModelLoadError(e instanceof Error ? e.message : 'Failed to load models');
      })
      .finally(() => setLoadingModels(false));
  }, [setSelectedModel]);

  useEffect(() => {
    setTestStatus('idle');
    setTestLatency(null);
    setTestError(null);
    setTestReply(null);
  }, [selectedModel]);

  const handleTest = useCallback(async () => {
    if (!selectedModel) return;
    setTestStatus('testing');
    setTestError(null);
    setTestReply(null);
    try {
      const result = await testModelConnection(selectedModel);
      if (result.success) {
        setTestStatus('success');
        setTestLatency(result.latency_ms ?? null);
        setTestReply(result.reply ?? null);
      } else {
        setTestStatus('error');
        setTestError(result.error ?? 'Unknown error');
        setTestLatency(result.latency_ms ?? null);
      }
    } catch (e) {
      setTestStatus('error');
      setTestError(e instanceof Error ? e.message : 'Connection failed');
    }
  }, [selectedModel]);

  const grouped = models.reduce<Record<string, Model[]>>((acc, m) => {
    const p = m.provider || 'Other';
    if (!acc[p]) acc[p] = [];
    acc[p].push(m);
    return acc;
  }, {});

  const sortedProviders = Object.keys(grouped).sort(
    (a, b) => PROVIDER_ORDER.indexOf(a) - PROVIDER_ORDER.indexOf(b) || a.localeCompare(b)
  );

  const selected = models.find((m) => m.id === selectedModel);

  const triggerBorderColor =
    selectFocused || open ? 'var(--color-indigo)' : 'var(--color-surface-highest)';

  return (
    <div>
      <div className="flex flex-wrap items-center gap-6">
        {/* Model selection */}
        <div className="flex flex-wrap items-center gap-3 min-w-0">
          <span className="text-xs font-semibold uppercase shrink-0" style={labelStyle}>
            AI Model
          </span>
          {loadingModels ? (
            <div
              className="flex items-center gap-2 py-1.5 text-sm min-w-[12rem]"
              style={{ color: 'var(--color-outline)' }}
            >
              <Loader2 className="w-4 h-4 animate-spin shrink-0" />
              Loading models...
            </div>
          ) : modelLoadError ? (
            <div
              className="flex items-center gap-2 py-1.5 text-sm min-w-0 max-w-md"
              style={{ color: 'var(--color-danger)', backgroundColor: 'var(--color-error-container)' }}
            >
              <XCircle className="w-4 h-4 shrink-0" />
              <span className="truncate">{modelLoadError}</span>
            </div>
          ) : (
            <div className="relative min-w-[12rem] max-w-md">
              <button
                type="button"
                onClick={() => setOpen(!open)}
                onFocus={() => setSelectFocused(true)}
                onBlur={() => setSelectFocused(false)}
                className="w-full flex items-center gap-2 bg-transparent border-b border-solid py-1.5 text-sm font-medium outline-none text-left min-w-0"
                style={{
                  borderBottomColor: triggerBorderColor,
                  color: 'var(--color-on-surface)',
                }}
              >
                <Sparkles className="w-4 h-4 shrink-0" style={{ color: 'var(--color-indigo)' }} />
                <span className="truncate flex-1 font-medium">
                  {selected?.name || selectedModel || 'Select model'}
                </span>
                {selected && (
                  <span className="shrink-0 text-xs" style={{ color: 'var(--color-outline-variant)' }}>
                    {selected.tier}
                  </span>
                )}
                <ChevronDown
                  className={`w-4 h-4 shrink-0 transition-transform ${
                    open ? 'rotate-180' : ''
                  }`}
                  style={{ color: 'var(--color-outline)' }}
                />
              </button>

              {open && (
                <>
                  <div className="fixed inset-0 z-10" onClick={() => setOpen(false)} aria-hidden />
                  <div
                    className="absolute top-full left-0 mt-1 z-20 w-full max-h-72 overflow-y-auto rounded-lg py-2 dark-scrollbar"
                    style={{
                      backgroundColor: 'var(--color-surface-lowest)',
                      boxShadow: 'var(--shadow-modal)',
                    }}
                    onMouseDown={(e) => e.preventDefault()}
                  >
                    {sortedProviders.map((provider) => (
                      <div key={provider} className="px-2 py-1">
                        <div
                          className="px-2 py-1 text-xs font-semibold uppercase"
                          style={{ ...labelStyle }}
                        >
                          {provider}
                        </div>
                        {grouped[provider]?.map((m) => (
                          <button
                            key={m.id}
                            type="button"
                            onClick={() => {
                              setSelectedModel(m.id);
                              setOpen(false);
                            }}
                            className="w-full flex items-center gap-2 px-3 py-2 rounded-lg text-left text-sm transition-colors min-w-0"
                            style={{
                              backgroundColor:
                                selectedModel === m.id ? 'var(--color-surface-high)' : 'transparent',
                              color: 'var(--color-on-surface)',
                              fontWeight: selectedModel === m.id ? 600 : 400,
                            }}
                            onMouseEnter={(e) => {
                              if (selectedModel !== m.id) {
                                e.currentTarget.style.backgroundColor = 'var(--color-surface-low)';
                              }
                            }}
                            onMouseLeave={(e) => {
                              if (selectedModel !== m.id) {
                                e.currentTarget.style.backgroundColor = 'transparent';
                              }
                            }}
                          >
                            <span className="flex-1 truncate">{m.name}</span>
                            {m.supports_vision && (
                              <span className="text-[10px] shrink-0" style={{ color: 'var(--color-outline)' }}>
                                vision
                              </span>
                            )}
                            <span className="shrink-0 text-xs" style={{ color: 'var(--color-outline-variant)' }}>
                              {m.tier}
                            </span>
                          </button>
                        ))}
                      </div>
                    ))}
                  </div>
                </>
              )}
            </div>
          )}
        </div>

        {/* Connection test */}
        <div className="flex flex-wrap items-center gap-3 min-w-0">
          <span className="text-xs font-semibold uppercase shrink-0" style={labelStyle}>
            Connection
          </span>
          <div className="flex items-center gap-3 min-w-0 flex-wrap">
            {testStatus === 'idle' && (
              <button
                type="button"
                onClick={handleTest}
                disabled={!selectedModel || loadingModels}
                className="text-xs font-medium px-3 py-1.5 rounded transition-colors disabled:opacity-50 disabled:cursor-not-allowed hover:bg-[var(--color-surface-high)]"
                style={{ color: 'var(--color-on-surface-variant)' }}
              >
                <span className="inline-flex items-center gap-1.5">
                  <Plug className="w-3.5 h-3.5" />
                  Test Connection
                </span>
              </button>
            )}

            {testStatus === 'testing' && (
              <div className="flex items-center gap-2 text-sm" style={{ color: 'var(--color-indigo)' }}>
                <span
                  className="w-2 h-2 rounded-full shrink-0"
                  style={{
                    backgroundColor: 'var(--color-indigo)',
                    animation: 'pulseIndigo 1s ease-in-out infinite',
                  }}
                />
                <span className="font-medium">Testing...</span>
              </div>
            )}

            {testStatus === 'success' && (
              <div className="flex items-center gap-3 min-w-0 flex-wrap">
                <div className="flex items-center gap-2 text-sm" style={{ color: 'var(--color-success)' }}>
                  <span
                    className="w-2 h-2 rounded-full shrink-0"
                    style={{ backgroundColor: 'var(--color-success)' }}
                  />
                  <span className="font-medium">Connected</span>
                  {testLatency != null && (
                    <span className="text-xs font-mono opacity-90">{testLatency}ms</span>
                  )}
                </div>
                {testReply && (
                  <span
                    className="text-xs italic truncate max-w-[12rem]"
                    style={{ color: 'var(--color-outline)' }}
                  >
                    &ldquo;{testReply}&rdquo;
                  </span>
                )}
              </div>
            )}

            {testStatus === 'error' && (
              <div className="flex items-center gap-3 min-w-0 flex-wrap">
                <div className="flex items-center gap-2 text-sm min-w-0" style={{ color: 'var(--color-danger)' }}>
                  <span
                    className="w-2 h-2 rounded-full shrink-0"
                    style={{ backgroundColor: 'var(--color-danger)' }}
                  />
                  <span className="font-medium truncate">{testError || 'Failed'}</span>
                </div>
                <button
                  type="button"
                  onClick={handleTest}
                  className="text-xs font-medium px-3 py-1.5 rounded transition-colors shrink-0 hover:bg-[var(--color-surface-high)]"
                  style={{ color: 'var(--color-on-surface-variant)' }}
                >
                  Retry
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      {workspaceHost && (
        <div
          className="mt-3 pt-2 flex items-center gap-2 text-xs min-w-0"
          style={{
            borderTop: '1px solid var(--color-surface-highest)',
            color: 'var(--color-outline)',
          }}
        >
          <Server className="w-3.5 h-3.5 shrink-0" />
          <span>Workspace:</span>
          <span className="font-mono truncate" style={{ color: 'var(--color-on-surface-variant)' }}>
            {workspaceHost.replace('https://', '')}
          </span>
        </div>
      )}
    </div>
  );
}
