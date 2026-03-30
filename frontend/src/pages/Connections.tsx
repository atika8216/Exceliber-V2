import { useState, useEffect, useCallback } from 'react';
import { Link2, Server, Cloud, Database, Plus, FolderOpen, FileSpreadsheet, Download, Pencil, Trash2, X } from 'lucide-react';
import {
  listConnections,
  createConnection,
  updateConnection,
  deleteConnection,
  browseConnection,
  downloadFromConnection,
  type Connection,
} from '../api/client';

const connectorTypes = [
  { type: 'sharepoint', name: 'SharePoint', description: 'Connect to Microsoft SharePoint document libraries', icon: Cloud },
  { type: 'sftp', name: 'SFTP Server', description: 'Connect to SFTP/SSH file servers', icon: Server },
  { type: 'databricks_volume', name: 'Databricks Volume', description: 'Browse Unity Catalog Volumes for Excel files', icon: Database },
];

const inputUnderline =
  'w-full py-2 bg-transparent border-0 border-b outline-none transition-colors border-[var(--color-outline-variant)] focus:border-[var(--color-indigo)]';

type ModalMode = 'create' | 'edit' | null;

interface FileEntry {
  name: string;
  size?: number;
  modified_at?: number | string;
  is_folder?: boolean;
  path?: string;
}

export default function Connections() {
  const [connections, setConnections] = useState<Connection[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [modalMode, setModalMode] = useState<ModalMode>(null);
  const [modalType, setModalType] = useState<string>('sharepoint');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [selectedConn, setSelectedConn] = useState<Connection | null>(null);
  const [browsePath, setBrowsePath] = useState('/');
  const [files, setFiles] = useState<FileEntry[]>([]);
  const [browseLoading, setBrowseLoading] = useState(false);
  const [downloadLoading, setDownloadLoading] = useState<string | null>(null);

  const [formName, setFormName] = useState('');
  const [formConfig, setFormConfig] = useState<Record<string, string>>({});

  const loadConnections = useCallback(async () => {
    try {
      const list = await listConnections();
      setConnections(list);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to load connections');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadConnections();
  }, [loadConnections]);

  const openCreateModal = (type: string) => {
    setModalMode('create');
    setModalType(type);
    setEditingId(null);
    setFormName('');
    setFormConfig(getDefaultConfig(type));
    setModalOpen(true);
  };

  const openEditModal = (conn: Connection) => {
    setModalMode('edit');
    setModalType(conn.type);
    setEditingId(conn.id);
    setFormName(conn.name);
    setFormConfig((conn.config as Record<string, string>) || {});
    setModalOpen(true);
  };

  const getDefaultConfig = (type: string): Record<string, string> => {
    if (type === 'sharepoint') return { tenant_id: '', client_id: '', client_secret: '', site_url: '' };
    if (type === 'sftp') return { host: '', port: '22', username: '', password: '', key_path: '' };
    if (type === 'databricks_volume') return { catalog: '', schema: '', volume: '' };
    return {};
  };

  const handleSaveConnection = async () => {
    setError(null);
    try {
      if (modalMode === 'edit' && editingId) {
        await updateConnection(editingId, { name: formName, type: modalType, config: formConfig });
      } else {
        await createConnection({ name: formName, type: modalType, config: formConfig });
      }
      setModalOpen(false);
      loadConnections();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to save connection');
    }
  };

  const handleDeleteConnection = async (id: string) => {
    if (!confirm('Delete this connection?')) return;
    try {
      await deleteConnection(id);
      if (selectedConn?.id === id) setSelectedConn(null);
      loadConnections();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to delete');
    }
  };

  const handleBrowse = useCallback(async (conn: Connection, path: string) => {
    setBrowseLoading(true);
    setError(null);
    try {
      const res = await browseConnection(conn.id, path);
      setFiles(res.files);
      setBrowsePath(res.path);
      setSelectedConn(conn);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Browse failed');
    } finally {
      setBrowseLoading(false);
    }
  }, []);

  const handleNavigateFolder = (entry: FileEntry) => {
    if (!entry.is_folder || !selectedConn) return;
    const newPath = entry.path || `${browsePath.replace(/\/$/, '')}/${entry.name}`;
    handleBrowse(selectedConn, newPath);
  };

  const handleDownload = async (entry: FileEntry) => {
    if (entry.is_folder || !selectedConn) return;
    const filePath = entry.path || `${browsePath.replace(/\/$/, '')}/${entry.name}`;
    setDownloadLoading(entry.name);
    try {
      const res = await downloadFromConnection(selectedConn.id, filePath);
      setError(null);
      alert(`Downloaded to ${res.filename}. Use Smart Parse to process the file.`);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Download failed');
    } finally {
      setDownloadLoading(null);
    }
  };

  const formatSize = (bytes: number | undefined) => {
    if (bytes == null) return '-';
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  };

  const formatDate = (v: number | string | undefined) => {
    if (v == null) return '-';
    if (typeof v === 'number') return new Date(v * 1000).toLocaleString();
    return new Date(v).toLocaleString();
  };

  const formatTypeLabel = (type: string) => {
    const t = connectorTypes.find((c) => c.type === type);
    return t?.name ?? type;
  };

  return (
    <div className="space-y-12">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2
            className="text-2xl font-semibold"
            style={{ color: 'var(--color-on-surface)', letterSpacing: '-0.02em' }}
          >
            Connections
          </h2>
          <p className="text-sm mt-2" style={{ color: 'var(--color-outline)' }}>
            Manage data source connections for importing Excel files.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {connectorTypes.map((ct) => (
            <button
              key={ct.type}
              type="button"
              onClick={() => openCreateModal(ct.type)}
              className="flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg"
              style={{ backgroundColor: 'var(--color-indigo)', color: 'white' }}
            >
              <Plus className="w-4 h-4" />
              {ct.name}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="rounded-xl px-4 py-3 text-sm" style={{ backgroundColor: 'var(--color-error-container)', color: 'var(--color-danger)' }}>
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {connectorTypes.map((connector) => (
          <div
            key={connector.type}
            className="rounded p-5 flex flex-col items-center text-center transition-colors cursor-default"
            style={{ backgroundColor: 'var(--color-surface-lowest)' }}
            onMouseEnter={(e) => {
              e.currentTarget.style.backgroundColor = 'var(--color-surface-low)';
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.backgroundColor = 'var(--color-surface-lowest)';
            }}
          >
            <div
              className="w-12 h-12 rounded-xl flex items-center justify-center mb-4"
              style={{ backgroundColor: 'var(--color-surface-container)' }}
            >
              <connector.icon className="w-6 h-6" style={{ color: 'var(--color-outline)' }} />
            </div>
            <h3 className="font-semibold" style={{ color: 'var(--color-on-surface)' }}>{connector.name}</h3>
            <p className="text-xs mt-1" style={{ color: 'var(--color-outline)' }}>{connector.description}</p>
            <span className="mt-3 inline-flex items-center gap-1.5 text-xs font-medium" style={{ color: 'var(--color-success)' }}>
              <span className="w-1.5 h-1.5 rounded-full" style={{ backgroundColor: 'var(--color-success)' }} />
              Available
            </span>
          </div>
        ))}
      </div>

      <div className="rounded overflow-hidden" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
        <h3 className="px-6 py-4 font-semibold" style={{ color: 'var(--color-on-surface)', backgroundColor: 'var(--color-surface-container)' }}>
          Saved Connections
        </h3>
        {loading ? (
          <div className="p-8 text-center" style={{ color: 'var(--color-outline)' }}>Loading...</div>
        ) : connections.length === 0 ? (
          <div className="p-8 text-center" style={{ color: 'var(--color-outline)' }}>No connections yet. Create one above.</div>
        ) : (
          <div>
            {connections.map((conn) => (
              <div
                key={conn.id}
                className="flex items-center justify-between px-6 py-4 transition-colors"
                onMouseEnter={(e) => {
                  e.currentTarget.style.backgroundColor = 'var(--color-surface-low)';
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.backgroundColor = '';
                }}
              >
                <div className="flex items-center gap-3">
                  <div
                    className="w-10 h-10 rounded-lg flex items-center justify-center"
                    style={{ backgroundColor: 'var(--color-surface-container)' }}
                  >
                    {conn.type === 'sharepoint' && <Cloud className="w-5 h-5" style={{ color: 'var(--color-outline)' }} />}
                    {conn.type === 'sftp' && <Server className="w-5 h-5" style={{ color: 'var(--color-outline)' }} />}
                    {conn.type === 'databricks_volume' && <Database className="w-5 h-5" style={{ color: 'var(--color-outline)' }} />}
                  </div>
                  <div>
                    <p className="font-medium" style={{ color: 'var(--color-on-surface)' }}>{conn.name}</p>
                    <p className="text-xs" style={{ color: 'var(--color-outline)' }}>{formatTypeLabel(conn.type)}</p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => handleBrowse(conn, '/')}
                    className="p-2 rounded-lg transition-colors"
                    style={{ color: 'var(--color-outline)' }}
                    onMouseEnter={(e) => {
                      e.currentTarget.style.color = 'var(--color-on-surface)';
                      e.currentTarget.style.backgroundColor = 'var(--color-surface-high)';
                    }}
                    onMouseLeave={(e) => {
                      e.currentTarget.style.color = 'var(--color-outline)';
                      e.currentTarget.style.backgroundColor = '';
                    }}
                    title="Browse files"
                  >
                    <FolderOpen className="w-4 h-4" />
                  </button>
                  <button
                    type="button"
                    onClick={() => openEditModal(conn)}
                    className="p-2 rounded-lg transition-colors"
                    style={{ color: 'var(--color-outline)' }}
                    onMouseEnter={(e) => {
                      e.currentTarget.style.color = 'var(--color-on-surface)';
                      e.currentTarget.style.backgroundColor = 'var(--color-surface-high)';
                    }}
                    onMouseLeave={(e) => {
                      e.currentTarget.style.color = 'var(--color-outline)';
                      e.currentTarget.style.backgroundColor = '';
                    }}
                    title="Edit"
                  >
                    <Pencil className="w-4 h-4" />
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDeleteConnection(conn.id)}
                    className="p-2 rounded-lg transition-colors"
                    style={{ color: 'var(--color-outline)' }}
                    onMouseEnter={(e) => {
                      e.currentTarget.style.color = 'var(--color-on-surface)';
                      e.currentTarget.style.backgroundColor = 'var(--color-surface-high)';
                    }}
                    onMouseLeave={(e) => {
                      e.currentTarget.style.color = 'var(--color-outline)';
                      e.currentTarget.style.backgroundColor = '';
                    }}
                    title="Delete"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {selectedConn && (
        <div className="rounded overflow-hidden" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
          <div className="px-6 py-4 flex items-center justify-between" style={{ backgroundColor: 'var(--color-surface-container)' }}>
            <div>
              <h3 className="font-semibold" style={{ color: 'var(--color-on-surface)' }}>{selectedConn.name} - File Browser</h3>
              <p className="text-xs mt-0.5" style={{ color: 'var(--color-outline)' }}>{browsePath}</p>
            </div>
            <button
              type="button"
              onClick={() => setSelectedConn(null)}
              className="p-2 rounded-lg transition-colors"
              style={{ color: 'var(--color-outline)' }}
              onMouseEnter={(e) => {
                e.currentTarget.style.color = 'var(--color-on-surface)';
                e.currentTarget.style.backgroundColor = 'var(--color-surface-high)';
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.color = 'var(--color-outline)';
                e.currentTarget.style.backgroundColor = '';
              }}
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className="p-4">
            {browseLoading ? (
              <div className="py-8 text-center" style={{ color: 'var(--color-outline)' }}>Loading...</div>
            ) : (
              <div className="rounded overflow-hidden" style={{ backgroundColor: 'var(--color-surface-low)' }}>
                <table className="w-full text-sm">
                  <thead>
                    <tr style={{ backgroundColor: 'var(--color-surface-container)' }}>
                      {['Name', 'Size', 'Modified', ''].map((h) => (
                        <th
                          key={h || 'actions'}
                          className={`text-left px-4 py-2 text-xs font-semibold uppercase tracking-widest ${h === '' ? 'w-12' : ''}`}
                          style={{ color: 'var(--color-on-surface-variant)', letterSpacing: '0.08em' }}
                        >
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {files.map((entry) => (
                      <tr
                        key={entry.name}
                        className="transition-colors"
                        onMouseEnter={(e) => {
                          e.currentTarget.style.backgroundColor = 'var(--color-surface-lowest)';
                        }}
                        onMouseLeave={(e) => {
                          e.currentTarget.style.backgroundColor = '';
                        }}
                      >
                        <td className="px-4 py-2">
                          {entry.is_folder ? (
                            <button
                              type="button"
                              onClick={() => handleNavigateFolder(entry)}
                              className="flex items-center gap-2 hover:underline"
                              style={{ color: 'var(--color-success)' }}
                            >
                              <FolderOpen className="w-4 h-4" />
                              {entry.name}
                            </button>
                          ) : (
                            <span className="flex items-center gap-2" style={{ color: 'var(--color-on-surface)' }}>
                              <FileSpreadsheet className="w-4 h-4" style={{ color: 'var(--color-outline)' }} />
                              {entry.name}
                            </span>
                          )}
                        </td>
                        <td className="px-4 py-2" style={{ color: 'var(--color-outline)' }}>{formatSize(entry.size)}</td>
                        <td className="px-4 py-2" style={{ color: 'var(--color-outline)' }}>{formatDate(entry.modified_at)}</td>
                        <td className="px-4 py-2">
                          {!entry.is_folder && (
                            <button
                              type="button"
                              onClick={() => handleDownload(entry)}
                              disabled={!!downloadLoading}
                              className="p-2 rounded transition-colors disabled:opacity-50"
                              style={{ color: 'var(--color-outline)' }}
                              onMouseEnter={(e) => {
                                if (!e.currentTarget.disabled) {
                                  e.currentTarget.style.color = 'var(--color-on-surface)';
                                  e.currentTarget.style.backgroundColor = 'var(--color-surface-high)';
                                }
                              }}
                              onMouseLeave={(e) => {
                                e.currentTarget.style.color = 'var(--color-outline)';
                                e.currentTarget.style.backgroundColor = '';
                              }}
                              title="Download"
                            >
                              <Download className="w-4 h-4" />
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {files.length === 0 && !browseLoading && (
                  <div className="py-8 text-center" style={{ color: 'var(--color-outline)' }}>No Excel files in this folder</div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      <div className="rounded-xl p-4" style={{ backgroundColor: 'var(--color-surface-container)' }}>
        <div className="flex items-start gap-3">
          <Link2 className="w-5 h-5 shrink-0 mt-0.5" style={{ color: 'var(--color-indigo)' }} />
          <div>
            <p className="text-sm font-medium" style={{ color: 'var(--color-on-surface)' }}>Local Upload Available</p>
            <p className="text-xs mt-1" style={{ color: 'var(--color-outline)' }}>
              You can also upload Excel files directly from your computer in the Smart Parse and
              Combine & Transform pages.
            </p>
          </div>
        </div>
      </div>

      {modalOpen && (
        <div
          className="fixed inset-0 flex items-center justify-center z-50"
          style={{ backgroundColor: 'rgba(0, 0, 0, 0.15)' }}
        >
          <div
            className="rounded-xl max-w-md w-full mx-4 max-h-[90vh] overflow-y-auto"
            style={{ backgroundColor: 'var(--color-surface-lowest)', boxShadow: 'var(--shadow-modal)' }}
          >
            <div className="px-6 py-4 flex items-center justify-between">
              <h3 className="font-semibold" style={{ color: 'var(--color-on-surface)' }}>
                {modalMode === 'edit' ? 'Edit' : 'New'} Connection
              </h3>
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="p-2 rounded-lg transition-colors"
                style={{ color: 'var(--color-outline)' }}
                onMouseEnter={(e) => {
                  e.currentTarget.style.backgroundColor = 'var(--color-surface-high)';
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.backgroundColor = '';
                }}
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="px-6 pb-6 space-y-4">
              <div>
                <label className="block text-sm font-medium mb-1" style={{ color: 'var(--color-outline)' }}>Name</label>
                <input
                  type="text"
                  value={formName}
                  onChange={(e) => setFormName(e.target.value)}
                  placeholder="My connection"
                  className={inputUnderline}
                />
              </div>

              {modalType === 'sharepoint' && (
                <>
                  <div>
                    <label className="block text-sm font-medium mb-1" style={{ color: 'var(--color-outline)' }}>Tenant ID</label>
                    <input
                      type="text"
                      value={formConfig.tenant_id || ''}
                      onChange={(e) => setFormConfig({ ...formConfig, tenant_id: e.target.value })}
                      placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
                      className={inputUnderline}
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium mb-1" style={{ color: 'var(--color-outline)' }}>Client ID</label>
                    <input
                      type="text"
                      value={formConfig.client_id || ''}
                      onChange={(e) => setFormConfig({ ...formConfig, client_id: e.target.value })}
                      placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
                      className={inputUnderline}
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium mb-1" style={{ color: 'var(--color-outline)' }}>Client Secret</label>
                    <input
                      type="password"
                      value={formConfig.client_secret || ''}
                      onChange={(e) => setFormConfig({ ...formConfig, client_secret: e.target.value })}
                      placeholder="••••••••"
                      className={inputUnderline}
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium mb-1" style={{ color: 'var(--color-outline)' }}>Site URL</label>
                    <input
                      type="text"
                      value={formConfig.site_url || ''}
                      onChange={(e) => setFormConfig({ ...formConfig, site_url: e.target.value })}
                      placeholder="https://contoso.sharepoint.com/sites/mysite"
                      className={inputUnderline}
                    />
                  </div>
                </>
              )}

              {modalType === 'sftp' && (
                <>
                  <div>
                    <label className="block text-sm font-medium mb-1" style={{ color: 'var(--color-outline)' }}>Host</label>
                    <input
                      type="text"
                      value={formConfig.host || ''}
                      onChange={(e) => setFormConfig({ ...formConfig, host: e.target.value })}
                      placeholder="sftp.example.com"
                      className={inputUnderline}
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium mb-1" style={{ color: 'var(--color-outline)' }}>Port</label>
                    <input
                      type="number"
                      value={formConfig.port || '22'}
                      onChange={(e) => setFormConfig({ ...formConfig, port: e.target.value })}
                      placeholder="22"
                      className={inputUnderline}
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium mb-1" style={{ color: 'var(--color-outline)' }}>Username</label>
                    <input
                      type="text"
                      value={formConfig.username || ''}
                      onChange={(e) => setFormConfig({ ...formConfig, username: e.target.value })}
                      placeholder="user"
                      className={inputUnderline}
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium mb-1" style={{ color: 'var(--color-outline)' }}>Password (optional)</label>
                    <input
                      type="password"
                      value={formConfig.password || ''}
                      onChange={(e) => setFormConfig({ ...formConfig, password: e.target.value })}
                      placeholder="••••••••"
                      className={inputUnderline}
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium mb-1" style={{ color: 'var(--color-outline)' }}>Key path (optional)</label>
                    <input
                      type="text"
                      value={formConfig.key_path || ''}
                      onChange={(e) => setFormConfig({ ...formConfig, key_path: e.target.value })}
                      placeholder="/path/to/private_key"
                      className={inputUnderline}
                    />
                  </div>
                </>
              )}

              {modalType === 'databricks_volume' && (
                <>
                  <div>
                    <label className="block text-sm font-medium mb-1" style={{ color: 'var(--color-outline)' }}>Catalog</label>
                    <input
                      type="text"
                      value={formConfig.catalog || ''}
                      onChange={(e) => setFormConfig({ ...formConfig, catalog: e.target.value })}
                      placeholder="main"
                      className={inputUnderline}
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium mb-1" style={{ color: 'var(--color-outline)' }}>Schema</label>
                    <input
                      type="text"
                      value={formConfig.schema || ''}
                      onChange={(e) => setFormConfig({ ...formConfig, schema: e.target.value })}
                      placeholder="default"
                      className={inputUnderline}
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium mb-1" style={{ color: 'var(--color-outline)' }}>Volume</label>
                    <input
                      type="text"
                      value={formConfig.volume || ''}
                      onChange={(e) => setFormConfig({ ...formConfig, volume: e.target.value })}
                      placeholder="my_volume"
                      className={inputUnderline}
                    />
                  </div>
                </>
              )}
            </div>
            <div className="px-6 py-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="px-4 py-2 text-sm font-medium rounded-lg transition-colors"
                style={{ color: 'var(--color-outline)' }}
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleSaveConnection}
                className="px-4 py-2 text-sm font-medium rounded-lg"
                style={{ backgroundColor: 'var(--color-indigo)', color: 'white' }}
              >
                {modalMode === 'edit' ? 'Update' : 'Create'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
