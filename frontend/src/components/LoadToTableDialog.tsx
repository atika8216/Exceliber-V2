import { useState, useEffect, useCallback } from 'react';
import {
  X,
  Database,
  ChevronRight,
  ChevronLeft,
  Loader2,
  CheckCircle2,
  AlertTriangle,
  AlertCircle,
  Zap,
  FileSpreadsheet,
  FileBox,
  Sparkles,
  ArrowRight,
  Server,
} from 'lucide-react';
import {
  listCatalogs,
  listSchemas,
  listTables,
  listWarehouses,
  suggestTarget,
  validateSchema,
  loadToDelta,
  loadNormalizedToDelta,
  getLoadMethod,
  matchSchema,
} from '../api/client';
import type { ValidateSchemaResult, ColumnMappingEntry, WarehouseInfo, LoadResult, LoadStep } from '../api/client';

interface Props {
  jobId: string;
  regionId: string;
  tableName?: string;
  sheetName?: string;
  sourceColumns?: string[];
  onClose: () => void;
}

type Step = 'select' | 'validate' | 'review';

export default function LoadToTableDialog({ jobId, regionId, tableName, sheetName, sourceColumns, onClose }: Props) {
  const isNormalized = !!sheetName;
  const [step, setStep] = useState<Step>('select');

  const [catalogs, setCatalogs] = useState<Array<{ name: string; comment?: string }>>([]);
  const [schemas, setSchemas] = useState<Array<{ name: string; comment?: string }>>([]);
  const [tables, setTables] = useState<Array<{ name: string; type?: string; comment?: string }>>([]);

  const [selectedCatalog, setSelectedCatalog] = useState('');
  const [selectedSchema, setSelectedSchema] = useState('');
  const [selectedTable, setSelectedTable] = useState('');
  const [createNew, setCreateNew] = useState(false);
  const [newTableName, setNewTableName] = useState('');

  const [loadMethod, setLoadMethod] = useState<'native_excel' | 'parquet'>('native_excel');
  const [catalogLoading, setCatalogLoading] = useState(false);
  const [schemaLoading, setSchemaLoading] = useState(false);
  const [tableLoading, setTableLoading] = useState(false);

  const [warehouses, setWarehouses] = useState<WarehouseInfo[]>([]);
  const [selectedWarehouse, setSelectedWarehouse] = useState('');
  const [warehouseLoading, setWarehouseLoading] = useState(false);

  const [aiSuggesting, setAiSuggesting] = useState(false);
  const [aiReasoning, setAiReasoning] = useState<string | null>(null);

  const [validation, setValidation] = useState<ValidateSchemaResult | null>(null);
  const [mappings, setMappings] = useState<ColumnMappingEntry[]>([]);
  const [validating, setValidating] = useState(false);

  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<LoadResult | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    setCatalogLoading(true);
    listCatalogs()
      .then((data: any) => setCatalogs(data.catalogs || []))
      .catch(() => setCatalogs([]))
      .finally(() => setCatalogLoading(false));

    setWarehouseLoading(true);
    listWarehouses()
      .then((data) => {
        setWarehouses(data.warehouses || []);
        const running = (data.warehouses || []).find((w: WarehouseInfo) =>
          w.state?.includes('RUNNING')
        );
        if (running) setSelectedWarehouse(running.id);
      })
      .catch(() => setWarehouses([]))
      .finally(() => setWarehouseLoading(false));

    if (isNormalized) {
      setLoadMethod('parquet');
    } else {
      getLoadMethod(jobId, regionId)
        .then((r) => setLoadMethod(r.method))
        .catch(() => {});
    }
  }, [jobId, regionId, isNormalized]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const handleCatalogChange = useCallback(async (name: string) => {
    setSelectedCatalog(name);
    setSelectedSchema('');
    setSelectedTable('');
    setTables([]);
    if (!name) { setSchemas([]); return; }
    setSchemaLoading(true);
    try {
      const data: any = await listSchemas(name);
      setSchemas(data.schemas || []);
    } catch {
      setSchemas([]);
    }
    setSchemaLoading(false);
  }, []);

  const handleSchemaChange = useCallback(async (name: string) => {
    setSelectedSchema(name);
    setSelectedTable('');
    if (!name) { setTables([]); return; }
    setTableLoading(true);
    try {
      const data: any = await listTables(selectedCatalog, name);
      setTables(data.tables || []);
    } catch {
      setTables([]);
    }
    setTableLoading(false);
  }, [selectedCatalog]);

  const handleAiSuggest = useCallback(async () => {
    if (catalogs.length === 0) return;
    setAiSuggesting(true);
    setAiReasoning(null);
    try {
      const result = await suggestTarget(
        jobId,
        regionId,
        catalogs.map(c => c.name),
        sheetName,
        sourceColumns,
      );
      if (result.catalog) {
        await handleCatalogChange(result.catalog);
        if (result.schema) {
          setTimeout(async () => {
            await handleSchemaChange(result.schema);
          }, 300);
        }
      }
      if (result.table_name) {
        setCreateNew(true);
        setNewTableName(result.table_name);
      }
      if (result.reasoning) {
        setAiReasoning(result.reasoning);
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Unknown error';
      setAiReasoning(`AI suggestion failed: ${msg}. Please select manually.`);
    }
    setAiSuggesting(false);
  }, [catalogs, jobId, regionId, sheetName, sourceColumns, handleCatalogChange, handleSchemaChange]);

  const targetTable = createNew ? newTableName : selectedTable;
  const canProceedToValidate = selectedCatalog && selectedSchema && targetTable && selectedWarehouse;

  const handleValidate = useCallback(async () => {
    if (!canProceedToValidate) return;
    setValidating(true);
    setStep('validate');
    try {
      if (createNew) {
        const srcCols = isNormalized && sourceColumns
          ? sourceColumns.map(c => ({ name: c, type: 'string' }))
          : [];
        setValidation({
          valid: true,
          mappings: [],
          violations: [],
          ai_suggestions: [],
          source_columns: srcCols,
          target_columns: [],
          create_recommended: true,
        });
        setMappings([]);
      } else if (isNormalized && sourceColumns) {
        const result = await validateSchema({
          job_id: jobId,
          region_id: regionId || '__normalized__',
          target_catalog: selectedCatalog,
          target_schema: selectedSchema,
          target_table: targetTable,
        });
        setValidation(result);
        setMappings(result.mappings);
      } else {
        const result = await validateSchema({
          job_id: jobId,
          region_id: regionId,
          target_catalog: selectedCatalog,
          target_schema: selectedSchema,
          target_table: targetTable,
        });
        setValidation(result);
        setMappings(result.mappings);
      }
    } catch (err: any) {
      setValidation({
        valid: false,
        mappings: [],
        violations: [{ column: '', issue: err.message || 'Validation failed', severity: 'error' }],
        ai_suggestions: [],
        source_columns: [],
        target_columns: [],
      });
    }
    setValidating(false);
  }, [canProceedToValidate, createNew, isNormalized, sourceColumns, jobId, regionId, selectedCatalog, selectedSchema, targetTable]);

  const handleMappingChange = useCallback((index: number, newTarget: string) => {
    setMappings(prev => {
      const updated = [...prev];
      updated[index] = { ...updated[index], target: newTarget || null };
      return updated;
    });
  }, []);

  const handleAiMatch = useCallback(async () => {
    if (!selectedCatalog || !selectedSchema || !targetTable) return;
    setValidating(true);
    try {
      const result: any = await matchSchema(jobId, regionId, selectedCatalog, selectedSchema, targetTable);
      if (result.mappings) {
        const newMappings: ColumnMappingEntry[] = result.mappings.map((m: any) => ({
          source: m.source,
          target: m.target || null,
          score: m.confidence || 0.8,
          source_type: m.type_coercion?.split('->')[0] || 'string',
        }));
        setMappings(newMappings);
      }
    } catch {
      // keep current mappings
    }
    setValidating(false);
  }, [jobId, regionId, selectedCatalog, selectedSchema, targetTable]);

  const activeMappings = mappings.filter(m => m.target);
  const violations = validation?.violations || [];
  const errorCount = violations.filter(v => v.severity === 'error').length;
  const warningCount = violations.filter(v => v.severity === 'warning').length;

  const handleLoad = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    setResult(null);
    try {
      const mappingPayload = activeMappings
        .filter(m => m.target)
        .map(m => ({ source: m.source, target: m.target! }));

      let res: LoadResult;
      if (isNormalized && sheetName) {
        res = await loadNormalizedToDelta({
          job_id: jobId,
          sheet_name: sheetName,
          target_catalog: selectedCatalog,
          target_schema: selectedSchema,
          target_table: targetTable,
          mappings: mappingPayload,
          create_if_missing: createNew,
          warehouse_id: selectedWarehouse,
        });
      } else {
        res = await loadToDelta({
          job_id: jobId,
          region_id: regionId,
          target_catalog: selectedCatalog,
          target_schema: selectedSchema,
          target_table: targetTable,
          mappings: mappingPayload,
          create_if_missing: createNew,
          warehouse_id: selectedWarehouse,
        });
      }
      setResult(res);
      if (res.status === 'failed') {
        setLoadError(res.detail || res.message || 'Load failed');
      }
    } catch (err: any) {
      setLoadError(err.message || 'Load failed');
    }
    setLoading(false);
  }, [jobId, regionId, sheetName, isNormalized, selectedCatalog, selectedSchema, targetTable, activeMappings, createNew, selectedWarehouse]);

  const stepIndex = step === 'select' ? 0 : step === 'validate' ? 1 : 2;

  const stepLabels = ['Select Target', 'Validate & Map', 'Review & Load'];

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ backgroundColor: 'rgba(0, 0, 0, 0.15)' }}
    >
      <div
        className="relative rounded p-8 w-full max-w-2xl max-h-[80vh] overflow-y-auto flex flex-col"
        style={{ backgroundColor: 'var(--color-surface-lowest)', boxShadow: 'var(--shadow-modal)' }}
      >
        <button
          type="button"
          onClick={onClose}
          className="absolute top-6 right-6 p-1.5 rounded-lg transition-colors hover:bg-[var(--color-surface-high)]"
          aria-label="Close"
          style={{ color: 'var(--color-outline)' }}
        >
          <X className="w-5 h-5" />
        </button>

        {/* Header */}
        <div className="flex items-start justify-between pr-10 mb-6">
          <div className="flex items-center gap-3">
            <Database className="w-5 h-5 shrink-0" style={{ color: 'var(--color-indigo)' }} />
            <div>
              <h2 className="text-base font-semibold" style={{ color: 'var(--color-on-surface)' }}>
                Load to Table
              </h2>
              <p className="text-xs mt-0.5" style={{ color: 'var(--color-on-surface-variant)' }}>
                {isNormalized ? `Normalized: ${sheetName}` : (tableName || regionId)}
              </p>
            </div>
          </div>
          <span
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium shrink-0"
            style={
              loadMethod === 'native_excel'
                ? { backgroundColor: 'color-mix(in srgb, var(--color-success) 12%, transparent)', color: 'var(--color-success)' }
                : { backgroundColor: 'color-mix(in srgb, var(--color-warning) 12%, transparent)', color: 'var(--color-warning)' }
            }
          >
            {loadMethod === 'native_excel'
              ? <><Zap className="w-3 h-3" /> Native Excel (fast)</>
              : <><FileBox className="w-3 h-3" /> Parquet (edited)</>
            }
          </span>
        </div>

        {/* Step indicators */}
        <div className="flex items-center justify-center gap-2 mb-8">
          {stepLabels.map((label, i) => (
            <div key={label} className="flex items-center">
              {i > 0 && (
                <ChevronRight className="w-4 h-4 mx-2 shrink-0" style={{ color: 'var(--color-outline-variant)' }} />
              )}
              <div className="flex flex-col items-center gap-2 min-w-0">
                {i < stepIndex && (
                  <span
                    className="h-2.5 w-2.5 rounded-full shrink-0"
                    style={{ backgroundColor: 'var(--color-success)' }}
                    aria-hidden
                  />
                )}
                {i === stepIndex && (
                  <span
                    className="h-2.5 w-2.5 rounded-full shrink-0 animate-pulse"
                    style={{ backgroundColor: 'var(--color-indigo)', boxShadow: '0 0 0 3px color-mix(in srgb, var(--color-indigo) 35%, transparent)' }}
                    aria-hidden
                  />
                )}
                {i > stepIndex && (
                  <span
                    className="h-2.5 w-2.5 rounded-full shrink-0 border-2 box-border"
                    style={{ borderColor: 'var(--color-outline-variant)', backgroundColor: 'transparent' }}
                    aria-hidden
                  />
                )}
                <span
                  className="text-xs font-semibold uppercase tracking-widest text-center leading-tight max-w-[7rem]"
                  style={{
                    color:
                      i === stepIndex
                        ? 'var(--color-on-surface)'
                        : i < stepIndex
                          ? 'var(--color-success)'
                          : 'var(--color-outline)',
                  }}
                >
                  {label}
                </span>
              </div>
            </div>
          ))}
        </div>

        {/* Body */}
        <div className="flex-1 min-h-0">
          {step === 'select' && (
            <SelectTargetStep
              catalogs={catalogs}
              schemas={schemas}
              tables={tables}
              selectedCatalog={selectedCatalog}
              selectedSchema={selectedSchema}
              selectedTable={selectedTable}
              createNew={createNew}
              newTableName={newTableName}
              catalogLoading={catalogLoading}
              schemaLoading={schemaLoading}
              tableLoading={tableLoading}
              warehouses={warehouses}
              selectedWarehouse={selectedWarehouse}
              warehouseLoading={warehouseLoading}
              aiSuggesting={aiSuggesting}
              aiReasoning={aiReasoning}
              onCatalogChange={handleCatalogChange}
              onSchemaChange={handleSchemaChange}
              onTableChange={setSelectedTable}
              onCreateNewChange={setCreateNew}
              onNewTableNameChange={setNewTableName}
              onWarehouseChange={setSelectedWarehouse}
              onAiSuggest={handleAiSuggest}
            />
          )}

          {step === 'validate' && (
            <ValidateMapStep
              validation={validation}
              mappings={mappings}
              validating={validating}
              targetColumns={validation?.target_columns || []}
              onMappingChange={handleMappingChange}
              onAiMatch={handleAiMatch}
              createNew={createNew}
            />
          )}

          {step === 'review' && (
            <ReviewLoadStep
              selectedCatalog={selectedCatalog}
              selectedSchema={selectedSchema}
              targetTable={targetTable}
              createNew={createNew}
              loadMethod={loadMethod}
              activeMappings={activeMappings}
              errorCount={errorCount}
              warningCount={warningCount}
              loading={loading}
              result={result}
              loadError={loadError}
              warehouseName={warehouses.find(w => w.id === selectedWarehouse)?.name || selectedWarehouse}
            />
          )}
        </div>

        {/* Footer */}
        {(!result || result.status === 'failed') && (
          <div className="flex items-center justify-between mt-8 pt-2">
            <button
              type="button"
              onClick={() => {
                if (step === 'validate') setStep('select');
                else if (step === 'review') setStep('validate');
                else onClose();
              }}
              className="flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded-lg transition-colors hover:bg-[var(--color-surface-high)]"
              style={{ color: 'var(--color-on-surface-variant)' }}
            >
              <ChevronLeft className="w-4 h-4" />
              {step === 'select' ? 'Cancel' : 'Back'}
            </button>
            <button
              type="button"
              onClick={() => {
                if (step === 'select') handleValidate();
                else if (step === 'validate') setStep('review');
                else handleLoad();
              }}
              disabled={
                (step === 'select' && !canProceedToValidate) ||
                (step === 'validate' && validating) ||
                loading
              }
              className="flex items-center gap-1.5 px-5 py-2 text-sm font-semibold rounded-lg hover:opacity-90 transition-opacity disabled:opacity-50 disabled:cursor-not-allowed"
              style={{ backgroundColor: 'var(--color-indigo)', color: 'white' }}
            >
              {step === 'review' ? (
                loading ? <><Loader2 className="w-4 h-4 animate-spin" /> Loading...</> : <>Load Data <ArrowRight className="w-4 h-4" /></>
              ) : (
                <>Next <ChevronRight className="w-4 h-4" /></>
              )}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}


/* ─────────────── Step 1: Select Target ─────────────── */

function SelectTargetStep({
  catalogs, schemas, tables,
  selectedCatalog, selectedSchema, selectedTable,
  createNew, newTableName,
  catalogLoading, schemaLoading, tableLoading,
  warehouses, selectedWarehouse, warehouseLoading,
  aiSuggesting, aiReasoning,
  onCatalogChange, onSchemaChange, onTableChange,
  onCreateNewChange, onNewTableNameChange,
  onWarehouseChange, onAiSuggest,
}: {
  catalogs: Array<{ name: string }>;
  schemas: Array<{ name: string }>;
  tables: Array<{ name: string; type?: string }>;
  selectedCatalog: string;
  selectedSchema: string;
  selectedTable: string;
  createNew: boolean;
  newTableName: string;
  catalogLoading: boolean;
  schemaLoading: boolean;
  tableLoading: boolean;
  warehouses: WarehouseInfo[];
  selectedWarehouse: string;
  warehouseLoading: boolean;
  aiSuggesting: boolean;
  aiReasoning: string | null;
  onCatalogChange: (v: string) => void;
  onSchemaChange: (v: string) => void;
  onTableChange: (v: string) => void;
  onCreateNewChange: (v: boolean) => void;
  onNewTableNameChange: (v: string) => void;
  onWarehouseChange: (v: string) => void;
  onAiSuggest: () => void;
}) {
  const underlineField =
    'w-full bg-transparent border-0 border-b py-1.5 text-sm outline-none rounded-none border-b-[var(--color-surface-highest)] focus:border-b-[var(--color-indigo)] transition-colors';

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm" style={{ color: 'var(--color-on-surface-variant)' }}>
          Choose the Unity Catalog destination for your data.
        </p>
        <button
          type="button"
          onClick={onAiSuggest}
          disabled={aiSuggesting || catalogLoading || catalogs.length === 0}
          className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg transition-colors hover:bg-[var(--color-surface-high)] disabled:opacity-50 disabled:cursor-not-allowed shrink-0"
          style={{ color: 'var(--color-indigo)' }}
        >
          {aiSuggesting
            ? <Loader2 className="w-3 h-3 animate-spin" />
            : <Sparkles className="w-3 h-3" />
          }
          {aiSuggesting ? 'Suggesting...' : 'AI Suggest'}
        </button>
      </div>

      {aiReasoning && (
        <div
          className="flex items-start gap-2 px-3 py-2.5 rounded-lg text-xs"
          style={{
            backgroundColor: 'color-mix(in srgb, var(--color-indigo) 8%, var(--color-surface-lowest))',
            color: 'var(--color-indigo)',
          }}
        >
          <Sparkles className="w-3.5 h-3.5 shrink-0 mt-0.5" />
          <span>{aiReasoning}</span>
        </div>
      )}

      <div className="grid grid-cols-2 gap-4">
        <div>
          <label className="text-xs font-medium mb-1.5 block" style={{ color: 'var(--color-on-surface-variant)' }}>
            Catalog
          </label>
          {catalogLoading ? (
            <div className="flex items-center gap-2 text-sm py-2" style={{ color: 'var(--color-outline)' }}>
              <Loader2 className="w-4 h-4 animate-spin" /> Loading catalogs...
            </div>
          ) : (
            <select
              value={selectedCatalog}
              onChange={(e) => onCatalogChange(e.target.value)}
              className={underlineField}
              style={{ color: 'var(--color-on-surface)' }}
            >
              <option value="">Select catalog...</option>
              {catalogs.map((c) => (
                <option key={c.name} value={c.name}>{c.name}</option>
              ))}
            </select>
          )}
        </div>

        <div>
          <label className="text-xs font-medium mb-1.5 block" style={{ color: 'var(--color-on-surface-variant)' }}>
            Schema
          </label>
          {schemaLoading ? (
            <div className="flex items-center gap-2 text-sm py-2" style={{ color: 'var(--color-outline)' }}>
              <Loader2 className="w-4 h-4 animate-spin" /> Loading schemas...
            </div>
          ) : (
            <select
              value={selectedSchema}
              onChange={(e) => onSchemaChange(e.target.value)}
              disabled={!selectedCatalog}
              className={`${underlineField} disabled:opacity-50 disabled:cursor-not-allowed`}
              style={{ color: 'var(--color-on-surface)' }}
            >
              <option value="">Select schema...</option>
              {schemas.map((s) => (
                <option key={s.name} value={s.name}>{s.name}</option>
              ))}
            </select>
          )}
        </div>
      </div>

      {selectedSchema && (
        <div>
          <div className="flex items-center justify-between mb-1.5">
            <label className="text-xs font-medium" style={{ color: 'var(--color-on-surface-variant)' }}>
              Table
            </label>
            <label className="flex items-center gap-2 text-xs cursor-pointer" style={{ color: 'var(--color-on-surface-variant)' }}>
              <input
                type="checkbox"
                checked={createNew}
                onChange={(e) => onCreateNewChange(e.target.checked)}
                className="rounded accent-[var(--color-indigo)]"
              />
              Create new table
            </label>
          </div>

          {createNew ? (
            <input
              type="text"
              value={newTableName}
              onChange={(e) => onNewTableNameChange(e.target.value.replace(/[^a-zA-Z0-9_]/g, ''))}
              placeholder="my_new_table"
              className={underlineField}
              style={{ color: 'var(--color-on-surface)' }}
            />
          ) : tableLoading ? (
            <div className="flex items-center gap-2 text-sm py-2" style={{ color: 'var(--color-outline)' }}>
              <Loader2 className="w-4 h-4 animate-spin" /> Loading tables...
            </div>
          ) : (
            <div className="rounded-lg max-h-48 overflow-y-auto" style={{ backgroundColor: 'var(--color-surface-low)' }}>
              {tables.length > 0 ? tables.map((t) => (
                <button
                  key={t.name}
                  type="button"
                  onClick={() => onTableChange(t.name)}
                  className={`w-full flex items-center gap-2 px-3 py-2.5 text-sm text-left transition-colors ${
                    selectedTable === t.name
                      ? 'font-medium'
                      : 'hover:bg-[var(--color-surface-high)]'
                  }`}
                  style={{
                    color: selectedTable === t.name ? 'var(--color-indigo)' : 'var(--color-on-surface)',
                    backgroundColor:
                      selectedTable === t.name ? 'color-mix(in srgb, var(--color-indigo) 8%, transparent)' : undefined,
                  }}
                >
                  <Database className="w-3.5 h-3.5 shrink-0" style={{ color: 'var(--color-outline)' }} />
                  <span className="truncate">{t.name}</span>
                  {t.type && (
                    <span className="ml-auto text-xs" style={{ color: 'var(--color-outline)' }}>
                      {t.type.replace('TABLE_TYPE.', '')}
                    </span>
                  )}
                  {selectedTable === t.name && (
                    <CheckCircle2 className="w-4 h-4 ml-auto shrink-0" style={{ color: 'var(--color-indigo)' }} />
                  )}
                </button>
              )) : (
                <p className="text-xs py-3 text-center" style={{ color: 'var(--color-outline)' }}>
                  No tables found in this schema
                </p>
              )}
            </div>
          )}
        </div>
      )}

      {/* Warehouse / Compute selector */}
      <div>
        <label
          className="text-xs font-medium mb-1.5 block flex items-center gap-1.5"
          style={{ color: 'var(--color-on-surface-variant)' }}
        >
          <Server className="w-3.5 h-3.5" />
          SQL Warehouse (Compute)
        </label>
        {warehouseLoading ? (
          <div className="flex items-center gap-2 text-sm py-2" style={{ color: 'var(--color-outline)' }}>
            <Loader2 className="w-4 h-4 animate-spin" /> Loading warehouses...
          </div>
        ) : warehouses.length > 0 ? (
          <select
            value={selectedWarehouse}
            onChange={(e) => onWarehouseChange(e.target.value)}
            className={underlineField}
            style={{ color: 'var(--color-on-surface)' }}
          >
            <option value="">Select warehouse...</option>
            {warehouses.map((w) => {
              const isRunning = w.state?.includes('RUNNING');
              return (
                <option key={w.id} value={w.id}>
                  {isRunning ? '\u{1F7E2}' : '\u{26AA}'} {w.name} ({w.size || 'auto'}) - {w.state?.replace('State.', '')}
                </option>
              );
            })}
          </select>
        ) : (
          <p className="text-xs py-2" style={{ color: 'var(--color-warning)' }}>
            No SQL warehouses found. Check workspace permissions.
          </p>
        )}
      </div>

      {selectedCatalog && selectedSchema && (createNew ? newTableName : selectedTable) && (
        <div className="mt-2 px-4 py-3 rounded-lg" style={{ backgroundColor: 'var(--color-surface-low)' }}>
          <p className="text-xs" style={{ color: 'var(--color-on-surface-variant)' }}>Target:</p>
          <p className="text-sm font-mono font-semibold mt-0.5" style={{ color: 'var(--color-on-surface)' }}>
            {selectedCatalog}.{selectedSchema}.{createNew ? newTableName : selectedTable}
          </p>
        </div>
      )}
    </div>
  );
}


/* ─────────────── Step 2: Validate & Map ─────────────── */

function ValidateMapStep({
  validation, mappings, validating, targetColumns,
  onMappingChange, onAiMatch, createNew,
}: {
  validation: ValidateSchemaResult | null;
  mappings: ColumnMappingEntry[];
  validating: boolean;
  targetColumns: Array<{ name: string; type: string }>;
  onMappingChange: (index: number, target: string) => void;
  onAiMatch: () => void;
  createNew: boolean;
}) {
  if (validating) {
    return (
      <div className="flex flex-col items-center justify-center py-12 gap-3">
        <Loader2 className="w-8 h-8 animate-spin" style={{ color: 'var(--color-indigo)' }} />
        <p className="text-sm" style={{ color: 'var(--color-on-surface-variant)' }}>
          Validating schema compatibility...
        </p>
      </div>
    );
  }

  if (!validation) return null;

  if (createNew || validation.create_recommended) {
    return (
      <div className="space-y-4">
        <div
          className="flex items-center gap-2 px-4 py-3 rounded-lg"
          style={{
            backgroundColor: 'color-mix(in srgb, var(--color-success) 10%, var(--color-surface-lowest))',
            color: 'var(--color-success)',
          }}
        >
          <CheckCircle2 className="w-5 h-5 shrink-0" />
          <div>
            <p className="text-sm font-medium" style={{ color: 'var(--color-on-surface)' }}>New table will be created</p>
            <p className="text-xs mt-0.5" style={{ color: 'var(--color-on-surface-variant)' }}>
              Schema will be inferred automatically from the source data. No mapping needed.
            </p>
          </div>
        </div>

        {validation.source_columns.length > 0 && (
          <div>
            <h4
              className="text-xs font-semibold uppercase tracking-wider mb-2"
              style={{ color: 'var(--color-on-surface-variant)' }}
            >
              Source Columns
            </h4>
            <div className="rounded-lg overflow-hidden" style={{ backgroundColor: 'var(--color-surface-low)' }}>
              <table className="w-full text-sm">
                <thead style={{ backgroundColor: 'var(--color-surface-container)' }}>
                  <tr>
                    <th
                      className="px-3 py-2 text-left text-xs font-medium"
                      style={{ color: 'var(--color-on-surface-variant)' }}
                    >
                      Column
                    </th>
                    <th
                      className="px-3 py-2 text-left text-xs font-medium"
                      style={{ color: 'var(--color-on-surface-variant)' }}
                    >
                      Type
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {validation.source_columns.map((c) => (
                    <tr key={c.name}>
                      <td className="px-3 py-2 font-mono" style={{ color: 'var(--color-on-surface)' }}>
                        {c.name}
                      </td>
                      <td className="px-3 py-2" style={{ color: 'var(--color-on-surface-variant)' }}>
                        {c.type}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    );
  }

  const violations = validation.violations;
  const errorCount = violations.filter(v => v.severity === 'error').length;
  const warningCount = violations.filter(v => v.severity === 'warning').length;

  const mapSelectClass =
    'w-full bg-transparent border-0 border-b py-1.5 text-sm outline-none rounded-none border-b-[var(--color-surface-highest)] focus:border-b-[var(--color-indigo)] transition-colors';

  return (
    <div className="space-y-4">
      {/* Status banner */}
      {validation.valid ? (
        <div
          className="flex items-center gap-2 px-4 py-3 rounded-lg"
          style={{
            backgroundColor: 'color-mix(in srgb, var(--color-success) 10%, var(--color-surface-lowest))',
            color: 'var(--color-success)',
          }}
        >
          <CheckCircle2 className="w-5 h-5 shrink-0" />
          <p className="text-sm font-medium" style={{ color: 'var(--color-on-surface)' }}>Schema is compatible</p>
        </div>
      ) : (
        <div
          className="flex items-center gap-2 px-4 py-3 rounded-lg"
          style={{
            backgroundColor: 'color-mix(in srgb, var(--color-danger) 10%, var(--color-surface-lowest))',
            color: 'var(--color-danger)',
          }}
        >
          <AlertCircle className="w-5 h-5 shrink-0" />
          <div>
            <p className="text-sm font-medium" style={{ color: 'var(--color-on-surface)' }}>Schema issues detected</p>
            <p className="text-xs mt-0.5" style={{ color: 'var(--color-on-surface-variant)' }}>
              {errorCount} error{errorCount !== 1 ? 's' : ''}, {warningCount} warning{warningCount !== 1 ? 's' : ''}
            </p>
          </div>
        </div>
      )}

      {/* Violations */}
      {violations.length > 0 && (
        <div className="space-y-1.5">
          {violations.map((v, i) => (
            <div
              key={i}
              className="flex items-start gap-2 px-3 py-2 rounded-lg text-xs"
              style={{
                backgroundColor:
                  v.severity === 'error'
                    ? 'color-mix(in srgb, var(--color-danger) 10%, var(--color-surface-lowest))'
                    : 'color-mix(in srgb, var(--color-warning) 10%, var(--color-surface-lowest))',
                color: v.severity === 'error' ? 'var(--color-danger)' : 'var(--color-warning)',
              }}
            >
              {v.severity === 'error'
                ? <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                : <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
              }
              <span>
                {v.column && <span className="font-semibold font-mono">{v.column}</span>}
                {v.column ? ': ' : ''}{v.issue}
              </span>
            </div>
          ))}
        </div>
      )}

      {/* Mapping table */}
      <div className="flex items-center justify-between gap-2">
        <h4
          className="text-xs font-semibold uppercase tracking-wider"
          style={{ color: 'var(--color-on-surface-variant)' }}
        >
          Column Mapping
        </h4>
        <button
          type="button"
          onClick={onAiMatch}
          disabled={validating}
          className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg transition-colors hover:bg-[var(--color-surface-high)] disabled:opacity-50"
          style={{ color: 'var(--color-indigo)' }}
        >
          {validating
            ? <Loader2 className="w-3 h-3 animate-spin" />
            : <Sparkles className="w-3 h-3" />
          }
          AI Match
        </button>
      </div>

      <div className="rounded-lg overflow-hidden" style={{ backgroundColor: 'var(--color-surface-low)' }}>
        <table className="w-full text-sm">
          <thead style={{ backgroundColor: 'var(--color-surface-container)' }}>
            <tr>
              <th
                className="px-3 py-2 text-left text-xs font-medium w-2/5"
                style={{ color: 'var(--color-on-surface-variant)' }}
              >
                Source Column
              </th>
              <th
                className="px-3 py-2 text-center text-xs font-medium w-1/5"
                style={{ color: 'var(--color-on-surface-variant)' }}
              >
                Score
              </th>
              <th
                className="px-3 py-2 text-left text-xs font-medium w-2/5"
                style={{ color: 'var(--color-on-surface-variant)' }}
              >
                Target Column
              </th>
            </tr>
          </thead>
          <tbody>
            {mappings.map((m, i) => (
              <tr
                key={m.source}
                style={{
                  backgroundColor: !m.target
                    ? 'color-mix(in srgb, var(--color-warning) 8%, transparent)'
                    : m.score >= 0.8
                      ? 'color-mix(in srgb, var(--color-success) 8%, transparent)'
                      : undefined,
                }}
              >
                <td className="px-3 py-2">
                  <div className="flex items-center gap-1.5">
                    <FileSpreadsheet className="w-3.5 h-3.5 shrink-0" style={{ color: 'var(--color-outline)' }} />
                    <span className="font-mono truncate" style={{ color: 'var(--color-on-surface)' }}>{m.source}</span>
                    {m.source_type && (
                      <span
                        className="text-[10px] px-1.5 py-0.5 rounded"
                        style={{
                          color: 'var(--color-outline)',
                          backgroundColor: 'var(--color-surface-container)',
                        }}
                      >
                        {m.source_type}
                      </span>
                    )}
                  </div>
                </td>
                <td className="px-3 py-2 text-center">
                  {m.target ? (
                    <span
                      className="inline-block px-2 py-0.5 rounded-full text-xs font-medium"
                      style={{
                        backgroundColor:
                          m.score >= 0.8
                            ? 'color-mix(in srgb, var(--color-success) 18%, transparent)'
                            : m.score >= 0.5
                              ? 'color-mix(in srgb, var(--color-warning) 18%, transparent)'
                              : 'color-mix(in srgb, var(--color-danger) 18%, transparent)',
                        color:
                          m.score >= 0.8
                            ? 'var(--color-success)'
                            : m.score >= 0.5
                              ? 'var(--color-warning)'
                              : 'var(--color-danger)',
                      }}
                    >
                      {Math.round(m.score * 100)}%
                    </span>
                  ) : (
                    <span className="text-xs" style={{ color: 'var(--color-outline-variant)' }}>&mdash;</span>
                  )}
                </td>
                <td className="px-3 py-2">
                  <select
                    value={m.target || ''}
                    onChange={(e) => onMappingChange(i, e.target.value)}
                    className={mapSelectClass}
                    style={{ color: 'var(--color-on-surface)' }}
                  >
                    <option value="">(unmapped)</option>
                    {targetColumns.map((tc) => (
                      <option key={tc.name} value={tc.name}>
                        {tc.name} ({tc.type})
                      </option>
                    ))}
                  </select>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* AI suggestions */}
      {validation.ai_suggestions.length > 0 && (
        <div>
          <h4
            className="text-xs font-semibold uppercase tracking-wider mb-2"
            style={{ color: 'var(--color-on-surface-variant)' }}
          >
            AI Suggestions
          </h4>
          <div className="flex flex-wrap gap-2">
            {validation.ai_suggestions.slice(0, 6).map((s, i) => (
              <button
                key={i}
                type="button"
                onClick={() => {
                  const idx = mappings.findIndex(m => m.source === s.source);
                  if (idx >= 0) onMappingChange(idx, s.target);
                }}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-full transition-colors hover:bg-[var(--color-surface-high)]"
                style={{ color: 'var(--color-indigo)' }}
              >
                <Sparkles className="w-3 h-3" />
                {s.source} → {s.target}
                <span style={{ opacity: 0.7 }}>({Math.round(s.combined_score * 100)}%)</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}


/* ─────────────── Step 3: Review & Load ─────────────── */

function StepLog({ steps }: { steps: LoadStep[] }) {
  return (
    <details className="w-full max-w-md" open={steps.some(s => s.status === 'failed')}>
      <summary
        className="text-xs cursor-pointer flex items-center gap-1"
        style={{ color: 'var(--color-outline)' }}
      >
        <Server className="w-3 h-3" /> Load activity ({steps.length} step{steps.length !== 1 ? 's' : ''})
      </summary>
      <div
        className="mt-2 rounded-lg overflow-hidden font-mono text-xs"
        style={{ backgroundColor: 'var(--color-sidebar)', color: 'var(--color-surface-lowest)' }}
      >
        {steps.map((s, i) => {
          const icon = s.status === 'ok' ? '✓' : s.status === 'warning' ? '⚠' : '✗';
          const color =
            s.status === 'ok'
              ? 'var(--color-success)'
              : s.status === 'warning'
                ? 'var(--color-warning)'
                : 'var(--color-danger)';
          const elapsed = s.elapsed_ms > 0 ? `${(s.elapsed_ms / 1000).toFixed(1)}s` : '';
          return (
            <div
              key={i}
              className={`px-3 py-1.5 ${i > 0 ? 'mt-px' : ''}`}
              style={{
                backgroundColor:
                  s.status === 'failed'
                    ? 'color-mix(in srgb, var(--color-danger) 15%, var(--color-sidebar))'
                    : undefined,
              }}
            >
              <div className="flex items-center gap-2">
                <span style={{ color }}>{icon}</span>
                <span className="flex-1" style={{ color: 'var(--color-surface-lowest)' }}>{s.step}</span>
                {elapsed && <span style={{ color: 'var(--color-outline-variant)' }}>{elapsed}</span>}
              </div>
              {s.detail && (
                <div
                  className="ml-5 mt-0.5 truncate"
                  style={{ color: s.status === 'failed' ? 'var(--color-danger)' : 'var(--color-outline-variant)' }}
                  title={s.detail}
                >
                  {s.detail}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </details>
  );
}


function ReviewLoadStep({
  selectedCatalog, selectedSchema, targetTable,
  createNew, loadMethod, activeMappings,
  errorCount, warningCount,
  loading, result, loadError,
  warehouseName,
}: {
  selectedCatalog: string;
  selectedSchema: string;
  targetTable: string;
  createNew: boolean;
  loadMethod: 'native_excel' | 'parquet';
  activeMappings: ColumnMappingEntry[];
  errorCount: number;
  warningCount: number;
  loading: boolean;
  result: LoadResult | null;
  loadError: string | null;
  warehouseName: string;
}) {
  const isFailed = result?.status === 'failed';

  if (result && !isFailed) {
    return (
      <div className="flex flex-col items-center py-8 gap-4">
        <div
          className="w-16 h-16 rounded-full flex items-center justify-center"
          style={{ backgroundColor: 'color-mix(in srgb, var(--color-success) 15%, var(--color-surface-lowest))' }}
        >
          <CheckCircle2 className="w-8 h-8" style={{ color: 'var(--color-success)' }} />
        </div>
        <div className="text-center">
          <h3 className="text-lg font-semibold" style={{ color: 'var(--color-on-surface)' }}>
            Data Loaded Successfully
          </h3>
          <p className="text-sm mt-1" style={{ color: 'var(--color-on-surface-variant)' }}>
            Loaded to <span className="font-mono font-medium">{result.target}</span>
          </p>
          <p className="text-xs mt-1" style={{ color: 'var(--color-outline)' }}>
            Method: {result.load_method === 'native_excel' ? 'Native Excel Reader' : 'Parquet Upload'}
          </p>
        </div>
        {result.steps && result.steps.length > 0 && (
          <StepLog steps={result.steps} />
        )}
        <details className="w-full max-w-md mt-2">
          <summary className="text-xs cursor-pointer" style={{ color: 'var(--color-outline)' }}>
            View SQL
          </summary>
          <pre
            className="mt-2 text-xs rounded-lg p-3 overflow-x-auto whitespace-pre-wrap"
            style={{
              backgroundColor: 'var(--color-surface-low)',
              color: 'var(--color-on-surface-variant)',
            }}
          >
            {result.sql}
          </pre>
        </details>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <p className="text-sm" style={{ color: 'var(--color-on-surface-variant)' }}>
        Review the configuration before loading data.
      </p>

      <div className="grid grid-cols-2 gap-4">
        <div className="px-4 py-3 rounded-lg" style={{ backgroundColor: 'var(--color-surface-low)' }}>
          <p className="text-xs" style={{ color: 'var(--color-on-surface-variant)' }}>Target Table</p>
          <p className="text-sm font-mono font-semibold mt-0.5" style={{ color: 'var(--color-on-surface)' }}>
            {selectedCatalog}.{selectedSchema}.{targetTable}
          </p>
        </div>
        <div className="px-4 py-3 rounded-lg" style={{ backgroundColor: 'var(--color-surface-low)' }}>
          <p className="text-xs" style={{ color: 'var(--color-on-surface-variant)' }}>Load Method</p>
          <div className="flex items-center gap-1.5 mt-0.5">
            {loadMethod === 'native_excel'
              ? (
                <>
                  <Zap className="w-4 h-4" style={{ color: 'var(--color-success)' }} />
                  <span className="text-sm font-medium" style={{ color: 'var(--color-success)' }}>Native Excel</span>
                </>
              )
              : (
                <>
                  <FileBox className="w-4 h-4" style={{ color: 'var(--color-warning)' }} />
                  <span className="text-sm font-medium" style={{ color: 'var(--color-warning)' }}>Parquet</span>
                </>
              )}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="px-4 py-3 rounded-lg text-center" style={{ backgroundColor: 'var(--color-surface-low)' }}>
          <p className="text-xs" style={{ color: 'var(--color-on-surface-variant)' }}>Operation</p>
          <p className="text-sm font-semibold" style={{ color: 'var(--color-on-surface)' }}>
            {createNew ? 'CREATE TABLE' : 'INSERT INTO'}
          </p>
        </div>
        <div className="px-4 py-3 rounded-lg text-center" style={{ backgroundColor: 'var(--color-surface-low)' }}>
          <p className="text-xs" style={{ color: 'var(--color-on-surface-variant)' }}>Warehouse</p>
          <p className="text-sm font-semibold truncate" style={{ color: 'var(--color-on-surface)' }}>
            {warehouseName || 'N/A'}
          </p>
        </div>
        <div className="px-4 py-3 rounded-lg text-center" style={{ backgroundColor: 'var(--color-surface-low)' }}>
          <p className="text-xs" style={{ color: 'var(--color-on-surface-variant)' }}>Mapped Columns</p>
          <p className="text-sm font-semibold" style={{ color: 'var(--color-on-surface)' }}>
            {activeMappings.length || 'Auto'}
          </p>
        </div>
        <div
          className="px-4 py-3 rounded-lg text-center"
          style={{
            backgroundColor: errorCount > 0
              ? 'color-mix(in srgb, var(--color-danger) 12%, var(--color-surface-lowest))'
              : warningCount > 0
                ? 'color-mix(in srgb, var(--color-warning) 12%, var(--color-surface-lowest))'
                : 'color-mix(in srgb, var(--color-success) 12%, var(--color-surface-lowest))',
          }}
        >
          <p className="text-xs" style={{ color: 'var(--color-on-surface-variant)' }}>Issues</p>
          <p
            className="text-sm font-semibold"
            style={{
              color: errorCount > 0
                ? 'var(--color-danger)'
                : warningCount > 0
                  ? 'var(--color-warning)'
                  : 'var(--color-success)',
            }}
          >
            {errorCount > 0 ? `${errorCount} error(s)` : warningCount > 0 ? `${warningCount} warning(s)` : 'None'}
          </p>
        </div>
      </div>

      {activeMappings.length > 0 && (
        <div>
          <h4
            className="text-xs font-semibold uppercase tracking-wider mb-2"
            style={{ color: 'var(--color-on-surface-variant)' }}
          >
            Column Mapping Summary
          </h4>
          <div
            className="rounded-lg max-h-40 overflow-y-auto"
            style={{ backgroundColor: 'var(--color-surface-low)' }}
          >
            {activeMappings.map((m) => (
              <div key={m.source} className="flex items-center gap-2 px-3 py-2 text-xs">
                <span className="font-mono" style={{ color: 'var(--color-on-surface-variant)' }}>{m.source}</span>
                <ArrowRight className="w-3 h-3 shrink-0" style={{ color: 'var(--color-outline)' }} />
                <span className="font-mono font-medium" style={{ color: 'var(--color-on-surface)' }}>{m.target}</span>
                <span
                  className="ml-auto px-1.5 py-0.5 rounded text-[10px] font-medium"
                  style={{
                    backgroundColor:
                      m.score >= 0.8
                        ? 'color-mix(in srgb, var(--color-success) 18%, transparent)'
                        : m.score >= 0.5
                          ? 'color-mix(in srgb, var(--color-warning) 18%, transparent)'
                          : 'color-mix(in srgb, var(--color-on-surface-variant) 12%, transparent)',
                    color:
                      m.score >= 0.8
                        ? 'var(--color-success)'
                        : m.score >= 0.5
                          ? 'var(--color-warning)'
                          : 'var(--color-on-surface-variant)',
                  }}
                >
                  {Math.round(m.score * 100)}%
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {loadError && (
        <div className="space-y-3">
          <div
            className="flex items-start gap-2 px-4 py-3 rounded-lg"
            style={{
              backgroundColor: 'color-mix(in srgb, var(--color-danger) 10%, var(--color-surface-lowest))',
              color: 'var(--color-danger)',
            }}
          >
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
            <div>
              <p className="text-sm font-medium" style={{ color: 'var(--color-on-surface)' }}>Load Failed</p>
              <p className="text-xs mt-0.5" style={{ color: 'var(--color-on-surface-variant)' }}>{loadError}</p>
            </div>
          </div>
          {result?.steps && result.steps.length > 0 && (
            <StepLog steps={result.steps} />
          )}
        </div>
      )}

      {loading && (
        <div className="flex items-center justify-center gap-3 py-4">
          <Loader2 className="w-5 h-5 animate-spin" style={{ color: 'var(--color-indigo)' }} />
          <p className="text-sm" style={{ color: 'var(--color-on-surface-variant)' }}>
            Loading data to Databricks...
          </p>
        </div>
      )}
    </div>
  );
}
