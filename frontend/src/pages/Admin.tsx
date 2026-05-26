import { useState, useEffect, useCallback } from 'react';
import {
  Settings, Database, Link2, Brain, HardDrive,
  RefreshCw, Loader2, Save,
  Zap, Eye, EyeOff, Plus, Trash2, Pencil, X,
  Cloud, Server, ExternalLink, Layers, BarChart3,
  ToggleLeft,
} from 'lucide-react';
import {
  getSettings,
  updateSettings,
  getLakebaseStatus,
  testSourceConnection,
  listWarehouses,
  listCatalogs,
  listSchemas,
  listModels,
  testModelConnection,
  listConnections,
  createConnection,
  updateConnection,
  deleteConnection,
  getFeatureAvailability,
  type WarehouseInfo,
  type Connection,
} from '../api/client';
import PatternLibrary from '../components/PatternLibrary';
import BenchmarkDashboard from '../components/BenchmarkDashboard';

type TabId = 'databricks' | 'connections' | 'models' | 'lakebase' | 'features' | 'patterns' | 'benchmarks';

const baseTabs: { id: TabId; label: string; icon: typeof Settings }[] = [
  { id: 'databricks', label: 'Databricks Config', icon: Database },
  { id: 'connections', label: 'Source Connections', icon: Link2 },
  { id: 'models', label: 'AI Models', icon: Brain },
  { id: 'lakebase', label: 'Lakebase Status', icon: HardDrive },
  { id: 'features', label: 'Feature Flags', icon: ToggleLeft },
];

const enterpriseTabs: { id: TabId; label: string; icon: typeof Settings }[] = [
  { id: 'patterns', label: 'Pattern Library', icon: Layers },
  { id: 'benchmarks', label: 'Benchmarks', icon: BarChart3 },
];

function StatusIndicator({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-xs font-medium" style={{ color: 'var(--color-on-surface-variant)' }}>
      <span
        className="w-2 h-2 rounded-full shrink-0"
        style={{ backgroundColor: ok ? 'var(--color-success)' : 'var(--color-danger)' }}
      />
      {label}
    </span>
  );
}

const inputUnderline =
  'w-full py-2 bg-transparent border-0 border-b outline-none transition-colors border-[var(--color-outline-variant)] focus:border-[var(--color-indigo)] text-sm';
const selectUnderline =
  'w-full py-2 bg-transparent border-0 border-b outline-none transition-colors border-[var(--color-outline-variant)] focus:border-[var(--color-indigo)] text-sm cursor-pointer';

function Spinner({ className = '' }: { className?: string }) {
  return <Loader2 className={`animate-spin ${className}`} />;
}

// ────────────────────────────── Tab 1: Databricks Config ──────────────────────
function DatabricksTab({
  settings, onChange, onSave, saving,
}: {
  settings: Record<string, any>;
  onChange: (key: string, val: any) => void;
  onSave: () => void;
  saving: boolean;
}) {
  const [warehouses, setWarehouses] = useState<WarehouseInfo[]>([]);
  const [catalogs, setCatalogs] = useState<string[]>([]);
  const [schemas, setSchemas] = useState<string[]>([]);
  const [loadingWh, setLoadingWh] = useState(false);
  const [loadingCat, setLoadingCat] = useState(false);
  const [loadingSch, setLoadingSch] = useState(false);
  const [testResult, setTestResult] = useState<{ success: boolean; host?: string; error?: string } | null>(null);
  const [testing, setTesting] = useState(false);

  useEffect(() => {
    setLoadingWh(true);
    listWarehouses().then(r => setWarehouses(r.warehouses)).catch(() => {}).finally(() => setLoadingWh(false));
    setLoadingCat(true);
    listCatalogs().then((r: any) => {
      const names = Array.isArray(r) ? r.map((c: any) => c.name || c) : (r.catalogs || []).map((c: any) => c.name || c);
      setCatalogs(names);
    }).catch(() => {}).finally(() => setLoadingCat(false));
  }, []);

  useEffect(() => {
    const cat = settings['databricks.default_catalog'];
    if (!cat) return;
    setLoadingSch(true);
    listSchemas(cat).then((r: any) => {
      const names = Array.isArray(r) ? r.map((s: any) => s.name || s) : (r.schemas || []).map((s: any) => s.name || s);
      setSchemas(names);
    }).catch(() => {}).finally(() => setLoadingSch(false));
  }, [settings['databricks.default_catalog']]);

  const handleTestDatabricks = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      const res = await testSourceConnection('databricks', {});
      setTestResult(res);
    } catch (e: any) {
      setTestResult({ success: false, error: e.message });
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="space-y-8">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-lg font-semibold" style={{ color: 'var(--color-on-surface)' }}>Databricks Configuration</h3>
          <p className="text-sm mt-1" style={{ color: 'var(--color-outline)' }}>Default workspace settings for loads and catalog operations.</p>
        </div>
        <button
          type="button"
          onClick={handleTestDatabricks}
          disabled={testing}
          className="flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg transition-colors disabled:opacity-50"
          style={{ color: 'var(--color-outline)' }}
        >
          {testing ? <Spinner className="w-4 h-4" /> : <Zap className="w-4 h-4" />}
          Test Connection
        </button>
      </div>

      {testResult && (
        <div
          className="rounded-lg px-4 py-3 text-sm"
          style={{
            backgroundColor: testResult.success ? 'var(--color-surface-container)' : 'var(--color-error-container)',
            color: testResult.success ? 'var(--color-success)' : 'var(--color-danger)',
          }}
        >
          {testResult.success
            ? `Connected to ${testResult.host || 'Databricks workspace'}`
            : `Connection failed: ${testResult.error}`}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div>
          <label className="block text-sm font-medium mb-1.5" style={{ color: 'var(--color-outline)' }}>Default SQL Warehouse</label>
          {loadingWh ? (
            <div className="flex items-center gap-2 text-sm" style={{ color: 'var(--color-outline)' }}><Spinner className="w-4 h-4" /> Loading...</div>
          ) : (
            <select
              value={settings['databricks.default_warehouse_id'] || ''}
              onChange={e => onChange('databricks.default_warehouse_id', e.target.value)}
              className={selectUnderline}
              style={{ color: 'var(--color-on-surface)' }}
            >
              <option value="">Select warehouse...</option>
              {warehouses.map(w => (
                <option key={w.id} value={w.id}>{w.name} ({w.state})</option>
              ))}
            </select>
          )}
        </div>

        <div>
          <label className="block text-sm font-medium mb-1.5" style={{ color: 'var(--color-outline)' }}>Workspace Profile</label>
          <input
            type="text"
            value={settings['databricks.workspace_profile'] || ''}
            onChange={e => onChange('databricks.workspace_profile', e.target.value)}
            placeholder="my-databricks-profile"
            className={inputUnderline}
            style={{ color: 'var(--color-on-surface)' }}
          />
        </div>

        <div>
          <label className="block text-sm font-medium mb-1.5" style={{ color: 'var(--color-outline)' }}>Default Catalog</label>
          {loadingCat ? (
            <div className="flex items-center gap-2 text-sm" style={{ color: 'var(--color-outline)' }}><Spinner className="w-4 h-4" /> Loading...</div>
          ) : (
            <select
              value={settings['databricks.default_catalog'] || ''}
              onChange={e => onChange('databricks.default_catalog', e.target.value)}
              className={selectUnderline}
              style={{ color: 'var(--color-on-surface)' }}
            >
              <option value="">Select catalog...</option>
              {catalogs.map(c => <option key={c} value={c}>{c}</option>)}
            </select>
          )}
        </div>

        <div>
          <label className="block text-sm font-medium mb-1.5" style={{ color: 'var(--color-outline)' }}>Default Schema</label>
          {loadingSch ? (
            <div className="flex items-center gap-2 text-sm" style={{ color: 'var(--color-outline)' }}><Spinner className="w-4 h-4" /> Loading...</div>
          ) : (
            <select
              value={settings['databricks.default_schema'] || ''}
              onChange={e => onChange('databricks.default_schema', e.target.value)}
              className={selectUnderline}
              style={{ color: 'var(--color-on-surface)' }}
            >
              <option value="">Select schema...</option>
              {schemas.map(s => <option key={s} value={s}>{s}</option>)}
            </select>
          )}
        </div>
      </div>

      <div className="flex justify-end pt-2">
        <button
          type="button"
          onClick={onSave}
          disabled={saving}
          className="flex items-center gap-2 px-5 py-2.5 text-sm font-medium rounded-lg disabled:opacity-50"
          style={{ backgroundColor: 'var(--color-indigo)', color: 'white' }}
        >
          {saving ? <Spinner className="w-4 h-4" /> : <Save className="w-4 h-4" />}
          Save Configuration
        </button>
      </div>
    </div>
  );
}

// ────────────────────────────── Tab 2: Connections ────────────────────────────
function ConnectionsTab({
  settings, onChange, onSave, saving,
}: {
  settings: Record<string, any>;
  onChange: (key: string, val: any) => void;
  onSave: () => void;
  saving: boolean;
}) {
  const [connections, setConnections] = useState<Connection[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [modalMode, setModalMode] = useState<'create' | 'edit'>('create');
  const [modalType, setModalType] = useState('sharepoint');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [formName, setFormName] = useState('');
  const [formConfig, setFormConfig] = useState<Record<string, string>>({});
  const [testResult, setTestResult] = useState<{ success: boolean; latency_ms?: number; error?: string } | null>(null);
  const [testing, setTesting] = useState(false);

  const loadConns = useCallback(async () => {
    try {
      const list = await listConnections();
      setConnections(list);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { loadConns(); }, [loadConns]);

  const getDefaultConfig = (type: string): Record<string, string> => {
    if (type === 'sharepoint') return { tenant_id: '', client_id: '', client_secret: '', site_url: '' };
    if (type === 'sftp') return { host: '', port: '22', username: '', password: '', key_path: '' };
    if (type === 'databricks_volume') return { catalog: '', schema: '', volume: '' };
    return {};
  };

  const openCreate = (type: string) => {
    setModalMode('create');
    setModalType(type);
    setEditingId(null);
    setFormName('');
    setFormConfig(getDefaultConfig(type));
    setTestResult(null);
    setModalOpen(true);
  };

  const openEdit = (conn: Connection) => {
    setModalMode('edit');
    setModalType(conn.type);
    setEditingId(conn.id);
    setFormName(conn.name);
    setFormConfig((conn.config as Record<string, string>) || {});
    setTestResult(null);
    setModalOpen(true);
  };

  const handleSave = async () => {
    setError(null);
    try {
      if (modalMode === 'edit' && editingId) {
        await updateConnection(editingId, { name: formName, type: modalType, config: formConfig });
      } else {
        await createConnection({ name: formName, type: modalType, config: formConfig });
      }
      setModalOpen(false);
      loadConns();
    } catch (e: any) {
      setError(e.message);
    }
  };

  const handleDelete = async (id: string) => {
    if (!confirm('Delete this connection?')) return;
    try {
      await deleteConnection(id);
      loadConns();
    } catch (e: any) {
      setError(e.message);
    }
  };

  const handleTest = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      const res = await testSourceConnection(modalType, formConfig);
      setTestResult(res);
    } catch (e: any) {
      setTestResult({ success: false, error: e.message });
    } finally {
      setTesting(false);
    }
  };

  const typeIcon = (t: string) => {
    if (t === 'sharepoint') return Cloud;
    if (t === 'sftp') return Server;
    return Database;
  };
  const typeLabel = (t: string) => {
    if (t === 'sharepoint') return 'SharePoint';
    if (t === 'sftp') return 'SFTP';
    return 'Databricks Volume';
  };

  const renderConfigFields = () => {
    const lab = 'block text-sm font-medium mb-1';
    const labStyle = { color: 'var(--color-outline)' } as const;
    const inpStyle = { color: 'var(--color-on-surface)' } as const;
    if (modalType === 'sharepoint') return (
      <>
        <div>
          <label className={lab} style={labStyle}>Tenant ID</label>
          <input type="text" value={formConfig.tenant_id || ''} onChange={e => setFormConfig({ ...formConfig, tenant_id: e.target.value })}
            className={inputUnderline} style={inpStyle} placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx" />
        </div>
        <div>
          <label className={lab} style={labStyle}>Client ID</label>
          <input type="text" value={formConfig.client_id || ''} onChange={e => setFormConfig({ ...formConfig, client_id: e.target.value })}
            className={inputUnderline} style={inpStyle} />
        </div>
        <div>
          <label className={lab} style={labStyle}>Client Secret</label>
          <input type="password" value={formConfig.client_secret || ''} onChange={e => setFormConfig({ ...formConfig, client_secret: e.target.value })}
            className={inputUnderline} style={inpStyle} />
        </div>
        <div>
          <label className={lab} style={labStyle}>Site URL</label>
          <input type="text" value={formConfig.site_url || ''} onChange={e => setFormConfig({ ...formConfig, site_url: e.target.value })}
            className={inputUnderline} style={inpStyle} placeholder="https://contoso.sharepoint.com/sites/mysite" />
        </div>
      </>
    );
    if (modalType === 'sftp') return (
      <>
        <div className="grid grid-cols-3 gap-3">
          <div className="col-span-2">
            <label className={lab} style={labStyle}>Host</label>
            <input type="text" value={formConfig.host || ''} onChange={e => setFormConfig({ ...formConfig, host: e.target.value })}
              className={inputUnderline} style={inpStyle} />
          </div>
          <div>
            <label className={lab} style={labStyle}>Port</label>
            <input type="number" value={formConfig.port || '22'} onChange={e => setFormConfig({ ...formConfig, port: e.target.value })}
              className={inputUnderline} style={inpStyle} />
          </div>
        </div>
        <div>
          <label className={lab} style={labStyle}>Username</label>
          <input type="text" value={formConfig.username || ''} onChange={e => setFormConfig({ ...formConfig, username: e.target.value })}
            className={inputUnderline} style={inpStyle} />
        </div>
        <div>
          <label className={lab} style={labStyle}>Password</label>
          <input type="password" value={formConfig.password || ''} onChange={e => setFormConfig({ ...formConfig, password: e.target.value })}
            className={inputUnderline} style={inpStyle} />
        </div>
      </>
    );
    return (
      <>
        <div>
          <label className={lab} style={labStyle}>Catalog</label>
          <input type="text" value={formConfig.catalog || ''} onChange={e => setFormConfig({ ...formConfig, catalog: e.target.value })}
            className={inputUnderline} style={inpStyle} placeholder="main" />
        </div>
        <div>
          <label className={lab} style={labStyle}>Schema</label>
          <input type="text" value={formConfig.schema || ''} onChange={e => setFormConfig({ ...formConfig, schema: e.target.value })}
            className={inputUnderline} style={inpStyle} placeholder="default" />
        </div>
        <div>
          <label className={lab} style={labStyle}>Volume</label>
          <input type="text" value={formConfig.volume || ''} onChange={e => setFormConfig({ ...formConfig, volume: e.target.value })}
            className={inputUnderline} style={inpStyle} placeholder="my_volume" />
        </div>
      </>
    );
  };

  return (
    <div className="space-y-8">
      <div className="rounded-xl p-5" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
        <div className="flex items-center justify-between">
          <div>
            <h4 className="font-semibold" style={{ color: 'var(--color-on-surface)' }}>SharePoint Ingestion Method</h4>
            <p className="text-xs mt-1" style={{ color: 'var(--color-outline)' }}>
              Choose between Databricks Lakeflow Connect (recommended) or custom MS Graph API client.
            </p>
          </div>
          <div className="flex items-center gap-3">
            <label className="relative inline-flex items-center cursor-pointer">
              <input type="checkbox" checked={!!settings['sharepoint.use_lakeflow_connect']}
                onChange={e => onChange('sharepoint.use_lakeflow_connect', e.target.checked)}
                className="sr-only peer" />
              <div
                className="w-11 h-6 rounded-full bg-[var(--color-surface-high)] peer-focus:ring-2 peer-focus:ring-[var(--color-indigo)] peer-focus:ring-offset-2
                peer-checked:bg-[var(--color-success)] peer-checked:after:translate-x-full peer-checked:after:border-white after:content-['']
                after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border after:rounded-full after:h-5 after:w-5 after:transition-all after:border-[var(--color-outline-variant)]"
              />
            </label>
            <span className="text-sm font-medium" style={{ color: 'var(--color-on-surface)' }}>
              {settings['sharepoint.use_lakeflow_connect'] ? 'Lakeflow Connect' : 'Custom Graph API'}
            </span>
          </div>
        </div>

        {settings['sharepoint.use_lakeflow_connect'] && (
          <div className="mt-4 pt-4 space-y-3" style={{ borderTop: '1px solid var(--color-outline-variant)' }}>
            <div>
              <label className="block text-sm font-medium mb-1" style={{ color: 'var(--color-outline)' }}>Unity Catalog Connection Name</label>
              <input type="text" value={settings['sharepoint.lakeflow_connection_name'] || ''}
                onChange={e => onChange('sharepoint.lakeflow_connection_name', e.target.value)}
                placeholder="e.g. sharepoint_connection"
                className={inputUnderline}
                style={{ color: 'var(--color-on-surface)' }}
              />
            </div>
            <div className="rounded-lg p-3 flex items-start gap-2.5" style={{ backgroundColor: 'var(--color-surface-container)' }}>
              <ExternalLink className="w-4 h-4 shrink-0 mt-0.5" style={{ color: 'var(--color-indigo)' }} />
              <div className="text-xs" style={{ color: 'var(--color-on-surface-variant)' }}>
                <p className="font-medium">Setup Lakeflow Connect for SharePoint</p>
                <p className="mt-1">Create a Unity Catalog connection of type SharePoint, then enter the connection name above.</p>
                <a href="https://learn.microsoft.com/en-us/azure/databricks/ingestion/lakeflow-connect/sharepoint-pipeline"
                  target="_blank" rel="noopener noreferrer" className="underline mt-1 inline-block" style={{ color: 'var(--color-indigo)' }}>
                  View documentation
                </a>
              </div>
            </div>
          </div>
        )}

        <div className="flex justify-end mt-4">
          <button type="button" onClick={onSave} disabled={saving}
            className="flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg disabled:opacity-50"
            style={{ backgroundColor: 'var(--color-indigo)', color: 'white' }}
          >
            {saving ? <Spinner className="w-4 h-4" /> : <Save className="w-4 h-4" />}
            Save SharePoint Settings
          </button>
        </div>
      </div>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <h3 className="text-lg font-semibold" style={{ color: 'var(--color-on-surface)' }}>Saved Connections</h3>
        <div className="flex flex-wrap gap-2">
          {['sharepoint', 'sftp', 'databricks_volume'].map(t => {
            const Icon = typeIcon(t);
            return (
              <button
                key={t}
                type="button"
                onClick={() => openCreate(t)}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg transition-colors"
                style={{ color: 'var(--color-outline)' }}
              >
                <Plus className="w-3.5 h-3.5" />
                <Icon className="w-3.5 h-3.5" />
                {typeLabel(t)}
              </button>
            );
          })}
        </div>
      </div>

      {error && (
        <div className="rounded-lg px-4 py-3 text-sm" style={{ backgroundColor: 'var(--color-error-container)', color: 'var(--color-danger)' }}>
          {error}
        </div>
      )}

      {loading ? (
        <div className="text-center py-8" style={{ color: 'var(--color-outline)' }}><Spinner className="w-5 h-5 mx-auto" /></div>
      ) : connections.length === 0 ? (
        <div className="text-center py-12 text-sm" style={{ color: 'var(--color-outline)' }}>No connections yet. Create one above.</div>
      ) : (
        <div className="rounded-xl overflow-hidden" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
          {connections.map(conn => {
            const Icon = typeIcon(conn.type);
            return (
              <div
                key={conn.id}
                className="flex items-center justify-between px-5 py-4 transition-colors"
                onMouseEnter={(e) => { e.currentTarget.style.backgroundColor = 'var(--color-surface-low)'; }}
                onMouseLeave={(e) => { e.currentTarget.style.backgroundColor = ''; }}
              >
                <div className="flex items-center gap-3">
                  <div className="w-9 h-9 rounded-lg flex items-center justify-center" style={{ backgroundColor: 'var(--color-surface-container)' }}>
                    <Icon className="w-4.5 h-4.5" style={{ color: 'var(--color-outline)' }} />
                  </div>
                  <div>
                    <p className="font-medium text-sm" style={{ color: 'var(--color-on-surface)' }}>{conn.name}</p>
                    <p className="text-xs" style={{ color: 'var(--color-outline)' }}>{typeLabel(conn.type)}</p>
                  </div>
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => openEdit(conn)}
                    className="p-2 rounded-lg transition-colors"
                    style={{ color: 'var(--color-outline)' }}
                    onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--color-on-surface)'; e.currentTarget.style.backgroundColor = 'var(--color-surface-high)'; }}
                    onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--color-outline)'; e.currentTarget.style.backgroundColor = ''; }}
                    title="Edit"
                  >
                    <Pencil className="w-4 h-4" />
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDelete(conn.id)}
                    className="p-2 rounded-lg transition-colors"
                    style={{ color: 'var(--color-outline)' }}
                    onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--color-on-surface)'; e.currentTarget.style.backgroundColor = 'var(--color-surface-high)'; }}
                    onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--color-outline)'; e.currentTarget.style.backgroundColor = ''; }}
                    title="Delete"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {modalOpen && (
        <div className="fixed inset-0 flex items-center justify-center z-50" style={{ backgroundColor: 'rgba(0, 0, 0, 0.15)' }}>
          <div
            className="rounded-xl max-w-md w-full mx-4 max-h-[85vh] overflow-y-auto"
            style={{ backgroundColor: 'var(--color-surface-lowest)', boxShadow: 'var(--shadow-modal)' }}
          >
            <div className="px-6 py-4 flex items-center justify-between">
              <h3 className="font-semibold" style={{ color: 'var(--color-on-surface)' }}>
                {modalMode === 'edit' ? 'Edit' : 'New'} {typeLabel(modalType)} Connection
              </h3>
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="p-2 rounded-lg transition-colors"
                style={{ color: 'var(--color-outline)' }}
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="px-6 pb-6 space-y-4">
              <div>
                <label className="block text-sm font-medium mb-1" style={{ color: 'var(--color-outline)' }}>Connection Name</label>
                <input type="text" value={formName} onChange={e => setFormName(e.target.value)}
                  className={inputUnderline} style={{ color: 'var(--color-on-surface)' }} placeholder="My connection" />
              </div>
              {renderConfigFields()}

              {testResult && (
                <div
                  className="rounded-lg px-4 py-3 text-sm"
                  style={{
                    backgroundColor: testResult.success ? 'var(--color-surface-container)' : 'var(--color-error-container)',
                    color: testResult.success ? 'var(--color-success)' : 'var(--color-danger)',
                  }}
                >
                  {testResult.success
                    ? `Connection OK (${testResult.latency_ms}ms)`
                    : `Failed: ${testResult.error}`}
                </div>
              )}
            </div>
            <div className="px-6 py-4 flex justify-between">
              <button type="button" onClick={handleTest} disabled={testing}
                className="flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg disabled:opacity-50"
                style={{ color: 'var(--color-outline)' }}
              >
                {testing ? <Spinner className="w-4 h-4" /> : <Zap className="w-4 h-4" />}
                Test
              </button>
              <div className="flex gap-2">
                <button type="button" onClick={() => setModalOpen(false)} className="px-4 py-2 text-sm font-medium rounded-lg" style={{ color: 'var(--color-outline)' }}>
                  Cancel
                </button>
                <button type="button" onClick={handleSave} className="px-4 py-2 text-sm font-medium rounded-lg" style={{ backgroundColor: 'var(--color-indigo)', color: 'white' }}>
                  {modalMode === 'edit' ? 'Update' : 'Create'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ────────────────────────────── Tab 3: AI Models ─────────────────────────────
function ModelsTab({
  settings, onChange, onSave, saving,
}: {
  settings: Record<string, any>;
  onChange: (key: string, val: any) => void;
  onSave: () => void;
  saving: boolean;
}) {
  const [models, setModels] = useState<Array<{ id: string; name: string; provider: string; tier: string; supports_vision: boolean }>>([]);
  const [testResult, setTestResult] = useState<{ success: boolean; latency_ms?: number; reply?: string; error?: string } | null>(null);
  const [testing, setTesting] = useState(false);

  useEffect(() => {
    listModels().then(r => setModels(r.models)).catch(() => {});
  }, []);

  const handleTest = async () => {
    const model = settings['models.default_model'];
    if (!model) return;
    setTesting(true);
    setTestResult(null);
    try {
      const res = await testModelConnection(model);
      setTestResult(res);
    } catch (e: any) {
      setTestResult({ success: false, error: e.message });
    } finally {
      setTesting(false);
    }
  };

  const tierDotColor = (tier: string) => {
    if (tier === 'premium') return 'var(--color-warning)';
    if (tier === 'balanced') return 'var(--color-indigo)';
    if (tier === 'fast') return 'var(--color-success)';
    if (tier === 'open-source') return 'var(--color-outline)';
    return 'var(--color-outline-variant)';
  };

  return (
    <div className="space-y-8">
      <div>
        <h3 className="text-lg font-semibold" style={{ color: 'var(--color-on-surface)' }}>AI Model Preferences</h3>
        <p className="text-sm mt-1" style={{ color: 'var(--color-outline)' }}>Set the default model and toggle vision table detection.</p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div>
          <label className="block text-sm font-medium mb-1.5" style={{ color: 'var(--color-outline)' }}>Default Model</label>
          <select
            value={settings['models.default_model'] || ''}
            onChange={e => onChange('models.default_model', e.target.value)}
            className={selectUnderline}
            style={{ color: 'var(--color-on-surface)' }}
          >
            {models.map(m => (
              <option key={m.id} value={m.id}>{m.name} ({m.provider})</option>
            ))}
          </select>
        </div>

        <div className="flex items-center gap-3 pt-6">
          <label className="relative inline-flex items-center cursor-pointer">
            <input type="checkbox" checked={!!settings['models.use_vision']}
              onChange={e => onChange('models.use_vision', e.target.checked)}
              className="sr-only peer" />
            <div
              className="w-11 h-6 rounded-full bg-[var(--color-surface-high)] peer-focus:ring-2 peer-focus:ring-[var(--color-indigo)] peer-focus:ring-offset-2
              peer-checked:bg-[var(--color-success)] peer-checked:after:translate-x-full peer-checked:after:border-white after:content-['']
              after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border after:rounded-full after:h-5 after:w-5 after:transition-all after:border-[var(--color-outline-variant)]"
            />
          </label>
          <div>
            <p className="text-sm font-medium" style={{ color: 'var(--color-on-surface)' }}>Vision Table Detection</p>
            <p className="text-xs" style={{ color: 'var(--color-outline)' }}>Use vision-capable models for screenshot-based table boundary detection</p>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
        {models.map(m => {
          const selected = settings['models.default_model'] === m.id;
          return (
            <button
              key={m.id}
              type="button"
              onClick={() => onChange('models.default_model', m.id)}
              className="text-left p-4 rounded-xl transition-colors"
              style={{
                backgroundColor: selected ? 'var(--color-surface-container)' : 'var(--color-surface-lowest)',
                borderBottom: selected ? '2px solid var(--color-indigo)' : '2px solid transparent',
              }}
            >
              <div className="flex items-center justify-between mb-2">
                <span className="font-medium text-sm" style={{ color: 'var(--color-on-surface)' }}>{m.name}</span>
                <span className="inline-flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-wider" style={{ color: 'var(--color-on-surface-variant)' }}>
                  <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ backgroundColor: tierDotColor(m.tier) }} />
                  {m.tier}
                </span>
              </div>
              <p className="text-xs" style={{ color: 'var(--color-outline)' }}>{m.provider}</p>
              <div className="mt-2 flex items-center gap-1.5 text-xs" style={{ color: 'var(--color-outline)' }}>
                {m.supports_vision ? <Eye className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
                {m.supports_vision ? 'Vision' : 'Text only'}
              </div>
            </button>
          );
        })}
      </div>

      <div className="flex items-center justify-between pt-2">
        <button
          type="button"
          onClick={handleTest}
          disabled={testing || !settings['models.default_model']}
          className="flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg disabled:opacity-50"
          style={{ color: 'var(--color-outline)' }}
        >
          {testing ? <Spinner className="w-4 h-4" /> : <Zap className="w-4 h-4" />}
          Test Model
        </button>
        <button
          type="button"
          onClick={onSave}
          disabled={saving}
          className="flex items-center gap-2 px-5 py-2.5 text-sm font-medium rounded-lg disabled:opacity-50"
          style={{ backgroundColor: 'var(--color-indigo)', color: 'white' }}
        >
          {saving ? <Spinner className="w-4 h-4" /> : <Save className="w-4 h-4" />}
          Save Preferences
        </button>
      </div>

      {testResult && (
        <div
          className="rounded-lg px-4 py-3 text-sm"
          style={{
            backgroundColor: testResult.success ? 'var(--color-surface-container)' : 'var(--color-error-container)',
            color: testResult.success ? 'var(--color-success)' : 'var(--color-danger)',
          }}
        >
          {testResult.success
            ? `Model responded in ${testResult.latency_ms}ms: "${testResult.reply}"`
            : `Test failed: ${testResult.error}`}
        </div>
      )}
    </div>
  );
}

// ────────────────────────────── Tab 4: Lakebase Status ───────────────────────
function LakebaseTab() {
  const [status, setStatus] = useState<{
    connected: boolean;
    demo_mode: boolean;
    tables: Record<string, number | string>;
    message: string;
  } | null>(null);
  const [loading, setLoading] = useState(true);

  const fetchStatus = useCallback(async () => {
    setLoading(true);
    try {
      const res = await getLakebaseStatus();
      setStatus(res);
    } catch {
      setStatus({ connected: false, demo_mode: true, tables: {}, message: 'Failed to fetch status' });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetchStatus(); }, [fetchStatus]);

  if (loading) return <div className="text-center py-12" style={{ color: 'var(--color-outline)' }}><Spinner className="w-6 h-6 mx-auto" /></div>;
  if (!status) return null;

  return (
    <div className="space-y-8">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-lg font-semibold" style={{ color: 'var(--color-on-surface)' }}>Lakebase Status</h3>
          <p className="text-sm mt-1" style={{ color: 'var(--color-outline)' }}>Managed Postgres backend for settings and job persistence.</p>
        </div>
        <button
          type="button"
          onClick={fetchStatus}
          className="flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg transition-colors"
          style={{ color: 'var(--color-outline)' }}
        >
          <RefreshCw className="w-4 h-4" />
          Refresh
        </button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="rounded-xl p-5" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
          <div className="flex items-center justify-between mb-3">
            <h4 className="font-semibold" style={{ color: 'var(--color-on-surface)' }}>Connection</h4>
            <StatusIndicator ok={status.connected} label={status.connected ? 'Connected' : 'Disconnected'} />
          </div>
          <p className="text-sm" style={{ color: 'var(--color-outline)' }}>{status.message}</p>
          {status.demo_mode && (
            <div className="mt-3 rounded-lg p-3 text-xs" style={{ backgroundColor: 'var(--color-surface-container)', color: 'var(--color-warning)' }}>
              Running in demo mode. Data is stored in memory and will be lost on restart.
              Set PGHOST, PGDATABASE, PGUSER environment variables to connect to Lakebase.
            </div>
          )}
        </div>

        <div className="rounded-xl p-5" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
          <h4 className="font-semibold mb-3" style={{ color: 'var(--color-on-surface)' }}>Table Statistics</h4>
          {Object.keys(status.tables).length === 0 ? (
            <p className="text-sm" style={{ color: 'var(--color-outline)' }}>No tables available in demo mode.</p>
          ) : (
            <div className="space-y-2">
              {Object.entries(status.tables).map(([name, count]) => (
                <div
                  key={name}
                  className="flex items-center justify-between py-1.5 px-3 rounded-lg"
                  style={{ backgroundColor: 'var(--color-surface-low)' }}
                >
                  <span className="text-sm font-medium" style={{ color: 'var(--color-on-surface-variant)' }}>{name}</span>
                  <span
                    className="text-sm font-mono"
                    style={{ color: count === 'error' ? 'var(--color-danger)' : 'var(--color-on-surface)' }}
                  >
                    {count === 'error' ? 'Error' : String(count)}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

// ────────────────────────────── Tab 5: Feature Flags ─────────────────────────
interface FeatureFlag {
  key: string;
  label: string;
  description: string;
  badge?: 'BETA' | 'GA';
  requiresBuild?: string;
}

const FEATURE_FLAGS: FeatureFlag[] = [
  {
    key: 'enterprise_mode',
    label: 'Enterprise Mode',
    description: 'Enables batch multi-file processing, pattern library, and benchmark dashboard.',
  },
  {
    key: 'enhanced_detection_v2',
    label: 'Enhanced Detection v2',
    description: 'Use advanced cell features, chunking, and RRF retrieval for smarter table detection.',
  },
  {
    key: 'spreadsheet_qa',
    label: 'Spreadsheet Q&A',
    description: 'Enable the AI-powered Q&A chat panel for asking questions about uploaded spreadsheets.',
  },
  {
    key: 'document_intelligence_beta',
    label: 'Document Intelligence (Beta)',
    description: 'Extract a description, structured JSON, and form objects from Excel forms with embedded images, checkboxes, and controls. Writes to a Delta table ready for RAG and Knowledge Assistant. Beta — output schema may change.',
    badge: 'BETA',
    requiresBuild: 'doc_intel',
  },
];

function FeatureFlagsTab({
  settings, onChange, onSave, saving, availability,
}: {
  settings: Record<string, any>;
  onChange: (key: string, val: any) => void;
  onSave: () => void;
  saving: boolean;
  availability: Record<string, boolean>;
}) {
  return (
    <div className="space-y-8">
      <div>
        <h3 className="text-lg font-semibold" style={{ color: 'var(--color-on-surface)' }}>Feature Flags</h3>
        <p className="text-sm mt-1" style={{ color: 'var(--color-outline)' }}>
          Toggle experimental and enterprise features. Changes take effect after saving.
        </p>
      </div>

      <div className="space-y-4">
        {FEATURE_FLAGS.map(flag => {
          const buildAvailable = !flag.requiresBuild || availability[flag.requiresBuild] === true;
          const disabled = !buildAvailable;
          return (
            <div
              key={flag.key}
              className="flex items-center justify-between rounded-xl p-5"
              style={{ backgroundColor: 'var(--color-surface-lowest)', opacity: disabled ? 0.6 : 1 }}
            >
              <div className="flex-1 mr-4">
                <div className="flex items-center gap-2">
                  <p className="text-sm font-semibold" style={{ color: 'var(--color-on-surface)' }}>{flag.label}</p>
                  {flag.badge && (
                    <span
                      className="text-[10px] font-bold px-1.5 py-0.5 rounded"
                      style={{
                        backgroundColor: flag.badge === 'BETA' ? 'var(--color-warning)' : 'var(--color-success)',
                        color: 'white',
                      }}
                    >
                      {flag.badge}
                    </span>
                  )}
                </div>
                <p className="text-xs mt-1" style={{ color: 'var(--color-outline)' }}>{flag.description}</p>
                {disabled && (
                  <p className="text-xs mt-1 italic" style={{ color: 'var(--color-danger)' }}>
                    Not available in this deployment. Set the corresponding env var in app.yaml to enable.
                  </p>
                )}
              </div>
              <label className={`relative inline-flex items-center shrink-0 ${disabled ? 'cursor-not-allowed' : 'cursor-pointer'}`}>
                <input
                  type="checkbox"
                  checked={!!settings[flag.key]}
                  disabled={disabled}
                  onChange={e => onChange(flag.key, e.target.checked)}
                  className="sr-only peer"
                />
                <div
                  className="w-11 h-6 rounded-full bg-[var(--color-surface-high)] peer-focus:ring-2 peer-focus:ring-[var(--color-indigo)] peer-focus:ring-offset-2
                  peer-checked:bg-[var(--color-success)] peer-checked:after:translate-x-full peer-checked:after:border-white after:content-['']
                  after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border after:rounded-full after:h-5 after:w-5 after:transition-all after:border-[var(--color-outline-variant)]"
                />
              </label>
            </div>
          );
        })}
      </div>

      <div className="flex justify-end pt-2">
        <button
          type="button"
          onClick={onSave}
          disabled={saving}
          className="flex items-center gap-2 px-5 py-2.5 text-sm font-medium rounded-lg disabled:opacity-50"
          style={{ backgroundColor: 'var(--color-indigo)', color: 'white' }}
        >
          {saving ? <Spinner className="w-4 h-4" /> : <Save className="w-4 h-4" />}
          Save Feature Flags
        </button>
      </div>
    </div>
  );
}

// ────────────────────────────── Main Admin Page ──────────────────────────────
export default function Admin() {
  const [activeTab, setActiveTab] = useState<TabId>('databricks');
  const [settings, setSettings] = useState<Record<string, any>>({});
  const [availability, setAvailability] = useState<Record<string, boolean>>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saveMsg, setSaveMsg] = useState<string | null>(null);
  const enterpriseMode = !!settings['enterprise_mode'];
  const tabs = enterpriseMode ? [...baseTabs, ...enterpriseTabs] : baseTabs;

  useEffect(() => {
    getSettings().then(r => setSettings(r.settings)).catch(() => {}).finally(() => setLoading(false));
    getFeatureAvailability().then(setAvailability).catch(() => {});
  }, []);

  const handleChange = (key: string, val: any) => {
    setSettings(prev => ({ ...prev, [key]: val }));
    setSaveMsg(null);
  };

  const handleSave = async () => {
    setSaving(true);
    setSaveMsg(null);
    try {
      await updateSettings(settings);
      setSaveMsg('Settings saved successfully');
      setTimeout(() => setSaveMsg(null), 3000);
    } catch (e: any) {
      setSaveMsg(`Failed to save: ${e.message}`);
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20">
        <Spinner className="w-8 h-8 text-[var(--color-outline)]" />
      </div>
    );
  }

  return (
    <div className="space-y-12">
      <div className="flex items-center gap-3">
        <div className="w-10 h-10 rounded-xl flex items-center justify-center" style={{ backgroundColor: 'var(--color-surface-container)' }}>
          <Settings className="w-5 h-5" style={{ color: 'var(--color-outline)' }} />
        </div>
        <div>
          <h2
            className="text-2xl font-semibold"
            style={{ color: 'var(--color-on-surface)', letterSpacing: '-0.02em' }}
          >
            Admin Settings
          </h2>
          <p className="text-sm mt-1" style={{ color: 'var(--color-outline)' }}>
            Configure Databricks workspace, connections, models, and persistence.
          </p>
        </div>
      </div>

      {saveMsg && (
        <div
          className="rounded-lg px-4 py-3 text-sm transition-all"
          style={{
            backgroundColor: saveMsg.startsWith('Failed') ? 'var(--color-error-container)' : 'var(--color-surface-container)',
            color: saveMsg.startsWith('Failed') ? 'var(--color-danger)' : 'var(--color-success)',
          }}
        >
          {saveMsg}
        </div>
      )}

      <div>
        <nav className="flex gap-1 flex-wrap">
          {tabs.map(tab => {
            const Icon = tab.icon;
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className="flex items-center gap-2 px-4 py-3 text-sm font-medium transition-colors bg-transparent"
                style={{
                  borderBottom: active ? '2px solid var(--color-indigo)' : '2px solid transparent',
                  color: active ? 'var(--color-on-surface)' : 'var(--color-outline)',
                }}
              >
                <Icon className="w-4 h-4" />
                {tab.label}
              </button>
            );
          })}
        </nav>
      </div>

      <div className="rounded-xl p-6" style={{ backgroundColor: 'var(--color-surface-low)' }}>
        {activeTab === 'databricks' && (
          <DatabricksTab settings={settings} onChange={handleChange} onSave={handleSave} saving={saving} />
        )}
        {activeTab === 'connections' && (
          <ConnectionsTab settings={settings} onChange={handleChange} onSave={handleSave} saving={saving} />
        )}
        {activeTab === 'models' && (
          <ModelsTab settings={settings} onChange={handleChange} onSave={handleSave} saving={saving} />
        )}
        {activeTab === 'lakebase' && <LakebaseTab />}
        {activeTab === 'features' && (
          <FeatureFlagsTab
            settings={settings}
            onChange={handleChange}
            onSave={handleSave}
            saving={saving}
            availability={availability}
          />
        )}
        {activeTab === 'patterns' && enterpriseMode && <PatternLibrary />}
        {activeTab === 'benchmarks' && enterpriseMode && <BenchmarkDashboard />}
      </div>
    </div>
  );
}
