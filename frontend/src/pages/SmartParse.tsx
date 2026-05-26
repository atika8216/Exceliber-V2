import { useCallback, useEffect, useState } from 'react';
import { useAppStore } from '../stores/appStore';
import { uploadFile, parseExcel, enhanceJob, exportParquet, undoEdit, normalizeJob, refineNormalization, getSettings } from '../api/client';
import FileUploader from '../components/FileUploader';
import SheetPreview from '../components/SheetPreview';
import TableDetector from '../components/TableDetector';
import ProgressBar from '../components/ProgressBar';
import ActivityLog from '../components/ActivityLog';
import SetupPanel from '../components/SetupPanel';
import AIInsights from '../components/AIInsights';
import UndoToast from '../components/UndoToast';
import LoadToTableDialog from '../components/LoadToTableDialog';
import NormalizedPreview from '../components/NormalizedPreview';
import IntelligenceTrace from '../components/IntelligenceTrace';
import QAChatPanel from '../components/QAChatPanel';
import BatchUpload from '../components/BatchUpload';
import type { ProgressStep } from '../components/ProgressBar';
import type { Job, UndoItem } from '../stores/appStore';

const STEPS: ProgressStep[] = [
  { id: 'upload', label: 'Uploading file', status: 'pending' },
  { id: 'parse', label: 'Parsing sheets', status: 'pending' },
  { id: 'detect', label: 'Detecting tables', status: 'pending' },
];

export default function SmartParse() {
  const {
    currentJob,
    isLoading,
    error,
    selectedModel,
    selectedSheet,
    selectedTable,
    setCurrentJob,
    addJob,
    updateJob,
    setLoading,
    setError,
    setSelectedSheet,
    undoStack,
    popUndo,
  } = useAppStore();

  const handleUndoFromToast = useCallback(async (item: UndoItem) => {
    try {
      await undoEdit(item.jobId, item.regionId, item.editId);
      const key = `${item.jobId}:${item.regionId}`;
      useAppStore.getState().updateSuggestion(key, item.editId, { applied: false });
      useAppStore.getState().removeEdit(key, item.editId);
      useAppStore.getState().bumpPreviewVersion(key);
      popUndo(item.id);
    } catch (e) {
      console.error('Undo from toast failed:', e);
    }
  }, [popUndo]);

  const [steps, setSteps] = useState<ProgressStep[]>([]);
  const [showProgress, setShowProgress] = useState(false);

  const updateStep = useCallback((id: string, status: ProgressStep['status']) => {
    setSteps((prev) => prev.map((s) => (s.id === id ? { ...s, status } : s)));
  }, []);

  const handleUpload = useCallback(
    async (file: File) => {
      setLoading(true);
      setError(null);
      setShowProgress(true);
      setSteps(STEPS.map((s) => ({ ...s, status: 'pending' })));

      try {
        updateStep('upload', 'active');
        const job = await uploadFile(file);
        updateStep('upload', 'completed');
        const jobData = job as Job;
        setCurrentJob(jobData);
        addJob(jobData);

        updateStep('parse', 'active');
        updateStep('detect', 'active');
        const parsed = (await parseExcel(jobData.id, true, selectedModel)) as Job;
        updateStep('parse', 'completed');
        updateStep('detect', 'completed');
        setCurrentJob(parsed);
        updateJob(parsed);

        if (parsed.sheets?.length > 0) {
          setSelectedSheet(parsed.sheets[0].name);
        }
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : 'Upload failed');
        setSteps((prev) =>
          prev.map((s) => (s.status === 'active' ? { ...s, status: 'failed' } : s))
        );
      } finally {
        setLoading(false);
      }
    },
    [
      selectedModel,
      setCurrentJob,
      addJob,
      updateJob,
      setLoading,
      setError,
      setSelectedSheet,
      updateStep,
    ]
  );

  const handleExportParquet = useCallback(
    async (regionId: string) => {
      if (!currentJob) return;
      try {
        const result = (await exportParquet(currentJob.id, regionId)) as { download_url?: string };
        if (result.download_url) {
          window.open(result.download_url, '_blank');
        }
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : 'Export failed');
      }
    },
    [currentJob, setError]
  );

  const [loadTarget, setLoadTarget] = useState<{ jobId: string; regionId: string; tableName?: string; sheetName?: string; sourceColumns?: string[] } | null>(null);
  const [normalizing, setNormalizing] = useState(false);
  const [normalizeError, setNormalizeError] = useState<string | null>(null);
  const [normalizedTables, setNormalizedTables] = useState<Record<string, any>>({});
  const [transformCode, setTransformCode] = useState('');
  const [isRefining, setIsRefining] = useState(false);
  const [normalizeValidation, setNormalizeValidation] = useState<{ valid: boolean; issues: string[] } | null>(null);
  const [skippedSheets, setSkippedSheets] = useState<string[]>([]);
  const [normalizePhase, setNormalizePhase] = useState<string>('');
  const [enriching, setEnriching] = useState(false);
  const [enrichError, setEnrichError] = useState<string | null>(null);
  const [qaEnabled, setQaEnabled] = useState(false);
  const [enterpriseMode, setEnterpriseMode] = useState(false);

  useEffect(() => {
    getSettings()
      .then((r) => {
        if (r.settings?.spreadsheet_qa) setQaEnabled(true);
        if (r.settings?.enterprise_mode) setEnterpriseMode(true);
      })
      .catch(() => {});
  }, []);

  const handleEnrich = useCallback(async () => {
    if (!currentJob) return;
    setEnriching(true);
    setEnrichError(null);
    try {
      const aiParsed = (await parseExcel(currentJob.id, true, selectedModel)) as Job;
      setCurrentJob(aiParsed);
      updateJob(aiParsed);
      const enriched = (await enhanceJob(currentJob.id, selectedModel)) as Job;
      setCurrentJob(enriched);
      updateJob(enriched);
    } catch (err: unknown) {
      setEnrichError(err instanceof Error ? err.message : 'AI enrichment failed');
    } finally {
      setEnriching(false);
    }
  }, [currentJob, selectedModel, setCurrentJob, updateJob]);

  const handleNormalizeEvent = useCallback((message: string) => {
    const lower = message.toLowerCase();
    if (lower.includes('phase 1') || lower.includes('scout')) {
      setNormalizePhase('scout');
    } else if (lower.includes('phase 2') || lower.includes('architect')) {
      setNormalizePhase('architect');
    } else if (lower.includes('phase 3') || lower.includes('worker')) {
      setNormalizePhase('workers');
    }
  }, []);

  const handleLoadToDelta = useCallback(
    (regionId: string) => {
      if (!currentJob) return;
      const table = currentJob.sheets
        .flatMap(s => s.tables)
        .find(t => t.region_id === regionId);
      setLoadTarget({
        jobId: currentJob.id,
        regionId,
        tableName: table?.suggested_name || table?.region_id,
      });
    },
    [currentJob]
  );

  const handleNormalize = useCallback(async () => {
    if (!currentJob) return;
    setNormalizing(true);
    setNormalizeError(null);
    setNormalizeValidation(null);
    setSkippedSheets([]);
    setNormalizePhase('scout');
    try {
      const result = (await normalizeJob(currentJob.id, selectedModel)) as {
        tables?: Record<string, unknown>;
        validation?: { valid: boolean; issues: string[] } | null;
        skipped_sheets?: string[];
        status?: string;
      };
      setNormalizedTables(result.tables || {});
      setNormalizeValidation(result.validation || null);
      setSkippedSheets(result.skipped_sheets || []);
      if (Object.values(result.tables || {}).length > 0) {
        const first = Object.values(result.tables || {})[0] as { transform_code?: string };
        setTransformCode(first?.transform_code || '');
      }
      if (result.status === 'failed' || Object.keys(result.tables || {}).length === 0) {
        const issues = result.validation?.issues || [];
        setNormalizeError(
          issues.length > 0
            ? `Normalization produced no results: ${issues.join('; ')}`
            : 'Normalization produced no results. Try a different model or check the file structure.'
        );
      }
    } catch (err: unknown) {
      setNormalizeError(err instanceof Error ? err.message : 'Normalization failed');
    } finally {
      setNormalizing(false);
      setNormalizePhase('');
    }
  }, [currentJob, selectedModel]);

  const handleRefine = useCallback(async (feedback: string) => {
    if (!currentJob) return;
    setIsRefining(true);
    try {
      const result = await refineNormalization(currentJob.id, feedback, selectedModel);
      setNormalizedTables(result.tables);
      if (Object.values(result.tables).length > 0) {
        const first = Object.values(result.tables)[0] as { transform_code?: string };
        setTransformCode(first?.transform_code || '');
      }
    } catch (err: unknown) {
      setNormalizeError(err instanceof Error ? err.message : 'Refinement failed');
    } finally {
      setIsRefining(false);
    }
  }, [currentJob, selectedModel]);

  const allTables =
    currentJob?.sheets?.flatMap((sheet) =>
      sheet.tables
        .filter((t) => (t.classification || 'table') === 'table')
        .map((t) => ({ ...t, sheet: sheet.name }))
    ) ?? [];

  const allStepsDone = steps.length > 0 && steps.every((s) => s.status === 'completed' || s.status === 'failed');
  const showProgressBar = showProgress && !allStepsDone;
  const hasResults = currentJob && currentJob.sheets.length > 0;
  const showAIInsights = hasResults && (currentJob.ai_summary || currentJob.ai_insights);

  return (
    <>
      <IntelligenceTrace active={isLoading || enriching || normalizing || isRefining} />
      <div className="space-y-12">
      <div>
        <h2
          className="text-2xl font-semibold"
          style={{ color: 'var(--color-on-surface)', letterSpacing: '-0.02em' }}
        >
          Smart Parse
        </h2>
        <p className="text-sm mt-2" style={{ color: 'var(--color-outline)' }}>
          Drop a complex Excel file &mdash; AI detects tables, exports to Parquet, or loads to Databricks.
        </p>
      </div>

      {error && (
        <div
          className="rounded px-4 py-3 text-sm"
          style={{ color: 'var(--color-danger)', backgroundColor: 'var(--color-error-container)' }}
        >
          {error}
        </div>
      )}

      {!currentJob && !showProgress && (
        <>
          <SetupPanel />
          {enterpriseMode ? (
            <BatchUpload />
          ) : (
            <FileUploader onUpload={handleUpload} isLoading={isLoading} />
          )}
        </>
      )}

      {showProgressBar && (
        <ProgressBar steps={steps} error={error} />
      )}

      {currentJob && showProgress && (
        <ActivityLog jobId={currentJob.id} active={!allStepsDone} />
      )}

      {hasResults && (
        <>
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-lg font-semibold" style={{ color: 'var(--color-on-surface)' }}>
                {currentJob.filename}
              </h3>
              <p className="text-xs flex items-center gap-2" style={{ color: 'var(--color-outline)' }}>
                {currentJob.sheets.length} sheet(s) &middot; Status: {currentJob.status}
                {selectedModel && (
                  <span
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-xs font-medium"
                    style={{
                      backgroundColor: 'var(--color-surface-high)',
                      color: 'var(--color-on-surface-variant)',
                    }}
                  >
                    <span
                      className="w-1.5 h-1.5 rounded-full"
                      style={{ backgroundColor: 'var(--color-success)' }}
                    />
                    {selectedModel.replace('databricks-', '').replace(/-/g, ' ')}
                  </span>
                )}
              </p>
            </div>
            <button
              onClick={() => {
                useAppStore.getState().reset();
                setShowProgress(false);
                setSteps([]);
                setNormalizedTables({});
                setTransformCode('');
                setNormalizeError(null);
                setNormalizing(false);
                setIsRefining(false);
                setNormalizeValidation(null);
                setSkippedSheets([]);
                setNormalizePhase('');
                setEnriching(false);
                setEnrichError(null);
              }}
              className="text-xs font-medium transition-colors"
              style={{ color: 'var(--color-outline)' }}
              onMouseEnter={(e) => {
                e.currentTarget.style.color = 'var(--color-on-surface)';
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.color = 'var(--color-outline)';
              }}
            >
              Upload another file
            </button>
          </div>

          {showAIInsights && (
            <AIInsights
              insights={
                currentJob.ai_insights
                  ? { ...currentJob.ai_insights, summary: currentJob.ai_summary || currentJob.ai_insights.summary || '' }
                  : currentJob.ai_summary
                    ? { summary: currentJob.ai_summary, purpose: '' }
                    : null
              }
            />
          )}

          <SheetPreview
            jobId={currentJob.id}
            sheets={currentJob.sheets}
            selectedSheet={selectedSheet}
            onSelectSheet={setSelectedSheet}
            selectedTable={selectedTable}
          />

          <TableDetector
            jobId={currentJob.id}
            tables={allTables}
            onExportParquet={handleExportParquet}
            onLoadToDelta={handleLoadToDelta}
          />

          {/* AI Workflow Cards */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* Card A: AI Enrich */}
            <div
              className="rounded p-6 flex flex-col"
              style={{ backgroundColor: 'var(--color-surface-lowest)' }}
            >
              <div className="flex-1">
                <h3 className="text-xs font-semibold uppercase tracking-widest flex items-center gap-2" style={{ color: 'var(--color-on-surface-variant)', letterSpacing: '0.08em' }}>
                  AI Enrich
                  {enriching && (
                    <span className="text-xs font-normal animate-pulse" style={{ color: 'var(--color-indigo)' }}>
                      Processing...
                    </span>
                  )}
                  {showAIInsights && !enriching && (
                    <span
                      className="text-xs font-normal px-1.5 py-0.5 rounded"
                      style={{ color: 'var(--color-success)', backgroundColor: 'var(--color-surface-high)' }}
                    >
                      Done
                    </span>
                  )}
                </h3>
                <p className="text-xs mt-1.5 leading-relaxed" style={{ color: 'var(--color-outline)' }}>
                  Enhance table detection with AI vision, generate insights, data quality suggestions, and relationship analysis.
                  Best when you want to <strong>export individual tables</strong> to Parquet or <strong>load specific tables</strong> to Databricks.
                </p>
              </div>
              <div className="mt-4">
                <button
                  onClick={handleEnrich}
                  disabled={enriching}
                  className="flex items-center gap-2 px-4 py-2 text-sm font-medium rounded transition-colors w-full justify-center text-white disabled:opacity-50 disabled:cursor-not-allowed"
                  style={{ backgroundColor: 'var(--color-indigo)' }}
                >
                  {enriching ? (
                    <>
                      <svg className="animate-spin w-4 h-4" viewBox="0 0 24 24" fill="none">
                        <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                        <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
                      </svg>
                      Enriching...
                    </>
                  ) : showAIInsights ? 'Re-Enrich' : 'Run AI Enrich'}
                </button>
              </div>
              {enriching && (
                <div className="mt-3">
                  <ActivityLog jobId={currentJob.id} active={true} />
                </div>
              )}
              {enrichError && (
                <div
                  className="mt-3 text-sm rounded px-3 py-2"
                  style={{ color: 'var(--color-danger)', backgroundColor: 'var(--color-error-container)' }}
                >
                  <p className="text-xs">{enrichError}</p>
                </div>
              )}
            </div>

            {/* Card B: AI Normalize */}
            <div
              className="rounded p-6 flex flex-col"
              style={{ backgroundColor: 'var(--color-surface-low)' }}
            >
              <div className="flex-1">
                <h3 className="text-xs font-semibold uppercase tracking-widest flex items-center gap-2" style={{ color: 'var(--color-on-surface-variant)', letterSpacing: '0.08em' }}>
                  AI Normalize
                  {normalizing && (
                    <span className="text-xs font-normal animate-pulse" style={{ color: 'var(--color-indigo)' }}>
                      Processing...
                    </span>
                  )}
                  {Object.keys(normalizedTables).length > 0 && !normalizing && (
                    <span
                      className="text-xs font-normal px-1.5 py-0.5 rounded"
                      style={{ color: 'var(--color-success)', backgroundColor: 'var(--color-surface-high)' }}
                    >
                      Done
                    </span>
                  )}
                </h3>
                <p className="text-xs mt-1.5 leading-relaxed" style={{ color: 'var(--color-outline)' }}>
                  Analyze sheet structure, detect repeating sections and patterns, then transform complex multi-section sheets
                  into <strong>clean normalized tables</strong> (e.g. Region, Metric, Year, Value).
                  Best for sheets with <strong>repeating data blocks</strong> that need wide-to-long reshaping.
                </p>
              </div>
              <div className="mt-4">
                <button
                  onClick={handleNormalize}
                  disabled={normalizing}
                  className="flex items-center gap-2 px-4 py-2 text-sm font-medium rounded transition-colors w-full justify-center text-white disabled:opacity-50 disabled:cursor-not-allowed"
                  style={{ backgroundColor: 'var(--color-indigo)' }}
                >
                  {normalizing ? (
                    <>
                      <svg className="animate-spin w-4 h-4" viewBox="0 0 24 24" fill="none">
                        <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                        <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
                      </svg>
                      Normalizing...
                    </>
                  ) : Object.keys(normalizedTables).length > 0 ? 'Re-Normalize' : 'Run AI Normalize'}
                </button>
              </div>
              {normalizing && (
                <div className="mt-3 space-y-3">
                  <div className="flex items-center gap-3 text-xs">
                    {([['scout', 'Scout'], ['architect', 'Architect'], ['workers', 'Workers']] as const).map(([key, label], i) => {
                      const phaseOrder = ['scout', 'architect', 'workers'];
                      const currentIdx = phaseOrder.indexOf(normalizePhase);
                      const isActive = i === currentIdx;
                      const isDone = i < currentIdx;
                      return (
                        <div key={key} className="flex items-center gap-1.5">
                          <div
                            className={`w-2 h-2 rounded-full ${isActive ? 'animate-pulse' : ''}`}
                            style={{
                              backgroundColor: isActive
                                ? 'var(--color-indigo)'
                                : isDone
                                  ? 'var(--color-success)'
                                  : 'var(--color-outline-variant)',
                            }}
                          />
                          <span
                            className={isActive ? 'font-medium' : ''}
                            style={{
                              color: isActive
                                ? 'var(--color-indigo)'
                                : isDone
                                  ? 'var(--color-success)'
                                  : 'var(--color-outline-variant)',
                            }}
                          >
                            {label}
                          </span>
                          {i < 2 && (
                            <span className="mx-1" style={{ color: 'var(--color-outline-variant)' }}>
                              &rarr;
                            </span>
                          )}
                        </div>
                      );
                    })}
                  </div>
                  <ActivityLog jobId={currentJob.id} active={true} onEvent={handleNormalizeEvent} />
                </div>
              )}
              {normalizeError && (
                <div
                  className="mt-3 text-sm rounded px-3 py-2"
                  style={{ color: 'var(--color-danger)', backgroundColor: 'var(--color-error-container)' }}
                >
                  <p className="font-medium text-xs">Normalization Issue</p>
                  <p className="mt-0.5 text-xs">{normalizeError}</p>
                </div>
              )}
              {normalizeValidation && !normalizeValidation.valid && normalizeValidation.issues.length > 0 && !normalizeError && (
                <div
                  className="mt-3 text-sm rounded px-3 py-2"
                  style={{ color: 'var(--color-warning)', backgroundColor: 'var(--color-surface-high)' }}
                >
                  <p className="font-medium text-xs">Completed with warnings</p>
                  <ul className="mt-1 text-xs space-y-0.5 list-disc list-inside">
                    {normalizeValidation.issues.map((issue, i) => (
                      <li key={i}>{issue}</li>
                    ))}
                  </ul>
                </div>
              )}
              {skippedSheets.length > 0 && (
                <div className="mt-2 text-xs" style={{ color: 'var(--color-outline)' }}>
                  Skipped: {skippedSheets.join(', ')}
                </div>
              )}
            </div>
          </div>

          {Object.keys(normalizedTables).length > 0 && currentJob && (
            <NormalizedPreview
              tables={normalizedTables}
              jobId={currentJob.id}
              transformCode={transformCode}
              onRefine={handleRefine}
              isRefining={isRefining}
              onLoadToDelta={(sheetName) => {
                const nt = normalizedTables[sheetName];
                setLoadTarget({
                  jobId: currentJob.id,
                  regionId: '',
                  tableName: sheetName.replace(/[^a-zA-Z0-9_]/g, '_').toLowerCase(),
                  sheetName,
                  sourceColumns: nt?.columns,
                });
              }}
            />
          )}
        </>
      )}
      </div>
      <UndoToast
        items={undoStack}
        onUndo={handleUndoFromToast}
        onDismiss={(id) => popUndo(id)}
      />
      {loadTarget && (
        <LoadToTableDialog
          jobId={loadTarget.jobId}
          regionId={loadTarget.regionId}
          tableName={loadTarget.tableName}
          sheetName={loadTarget.sheetName}
          sourceColumns={loadTarget.sourceColumns}
          onClose={() => setLoadTarget(null)}
        />
      )}
      {qaEnabled && currentJob && currentJob.sheets.length > 0 && (
        <QAChatPanel
          jobId={currentJob.id}
          sheetName={selectedSheet}
          tableName={selectedTable?.region_id}
          model={selectedModel}
        />
      )}
    </>
  );
}
