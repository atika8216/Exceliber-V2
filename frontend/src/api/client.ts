const BASE_URL = '/api';

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    headers: { 'Content-Type': 'application/json', ...options?.headers },
    ...options,
  });
  if (!res.ok) {
    const error = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(error.detail || `Request failed: ${res.status}`);
  }
  return res.json();
}

export async function uploadFile(file: File) {
  const formData = new FormData();
  formData.append('file', file);
  const res = await fetch(`${BASE_URL}/upload/`, {
    method: 'POST',
    body: formData,
  });
  if (!res.ok) {
    const error = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(error.detail || 'Upload failed');
  }
  return res.json();
}

export async function listModels() {
  return request<{
    models: Array<{ id: string; name: string; provider: string; tier: string; supports_vision: boolean }>;
    default: string;
    workspace_host?: string;
  }>('/models/');
}

export async function testModelConnection(model: string) {
  return request<{
    success: boolean;
    model: string;
    latency_ms?: number;
    reply?: string;
    error?: string;
  }>('/models/test', { method: 'POST', body: JSON.stringify({ model }) });
}

export async function parseExcel(jobId: string, useAi = true, model?: string) {
  const params = new URLSearchParams({ use_ai: String(useAi) });
  if (model) params.set('model', model);
  return request(`/parse/${jobId}?${params}`, { method: 'POST' });
}

export async function enhanceJob(jobId: string, model?: string) {
  const params = model ? `?model=${encodeURIComponent(model)}` : '';
  return request(`/parse/${jobId}/enhance${params}`, { method: 'POST' });
}

export interface NormalizedTableData {
  sheet_name: string;
  columns: string[];
  row_count: number;
  preview_rows: Record<string, unknown>[];
  transform_code: string;
  pattern_group: string;
  description: string;
}

export interface NormalizeResult {
  status: string;
  tables: Record<string, NormalizedTableData>;
  validation: {
    valid: boolean;
    issues: string[];
    sheet_results: Record<string, { success: boolean; columns?: string[]; row_count?: number; error?: string }>;
  };
}

export async function normalizeJob(jobId: string, model?: string) {
  const params = model ? `?model=${encodeURIComponent(model)}` : '';
  return request<NormalizeResult>(`/parse/${jobId}/normalize${params}`, { method: 'POST' });
}

export async function getNormalizedPreview(jobId: string, sheetName: string, maxRows = 50) {
  return request<{
    sheet_name: string;
    columns: string[];
    rows: Record<string, unknown>[];
    total_rows: number;
    transform_code: string;
    pattern_group: string;
  }>(`/parse/${jobId}/normalized/${encodeURIComponent(sheetName)}/preview?max_rows=${maxRows}`);
}

export async function refineNormalization(jobId: string, feedback: string, model?: string) {
  const params = new URLSearchParams();
  if (feedback) params.set('feedback', feedback);
  if (model) params.set('model', model);
  return request<NormalizeResult>(`/parse/${jobId}/normalize/refine?${params}`, { method: 'POST' });
}

export async function getJob(jobId: string) {
  return request(`/upload/jobs/${jobId}`);
}

export async function listJobs() {
  return request<any[]>('/upload/jobs');
}

export async function getSheets(jobId: string) {
  return request(`/parse/${jobId}/sheets`);
}

export async function getSheetPreview(jobId: string, sheetName: string, maxRows = 50) {
  return request<{
    sheet_name: string;
    headers: string[];
    rows: Record<string, unknown>[];
    total_rows: number;
  }>(`/parse/${jobId}/preview/${encodeURIComponent(sheetName)}?max_rows=${maxRows}`);
}

export async function getDetectedTables(jobId: string) {
  return request(`/parse/${jobId}/tables`);
}

export async function getTablePreview(jobId: string, regionId: string, maxRows = 10) {
  return request<{
    headers: string[];
    rows: Record<string, unknown>[];
    total_rows: number;
    table_name: string;
    location: string;
    sheet_name: string;
  }>(`/parse/${jobId}/tables/${encodeURIComponent(regionId)}/preview?max_rows=${maxRows}`);
}

export async function exportParquet(jobId: string, regionId: string) {
  return request('/export/parquet', {
    method: 'POST',
    body: JSON.stringify({ job_id: jobId, region_id: regionId }),
  });
}

export async function generateTransformCode(description: string, fileInfo: any[]) {
  return request('/transform/generate', {
    method: 'POST',
    body: JSON.stringify({ description, file_info: fileInfo }),
  });
}

export async function executeCode(code: string, jobIds: string[]) {
  return request('/transform/execute', {
    method: 'POST',
    body: JSON.stringify({ code, job_ids: jobIds }),
  });
}

export async function validateCode(code: string) {
  return request<{ valid: boolean; error: string | null }>('/transform/validate', {
    method: 'POST',
    body: JSON.stringify({ code }),
  });
}

export async function explainCode(code: string) {
  return request<{ explanation: string }>('/transform/explain', {
    method: 'POST',
    body: JSON.stringify({ code }),
  });
}

export async function refineCode(code: string, feedback: string) {
  return request<{ code: string }>('/transform/refine', {
    method: 'POST',
    body: JSON.stringify({ code, feedback }),
  });
}

export async function exportAsExcel(code: string, jobIds: string[]) {
  return request<{ success: boolean; download_url: string | null; error: string | null }>(
    '/transform/export-excel',
    {
      method: 'POST',
      body: JSON.stringify({ code, job_ids: jobIds }),
    }
  );
}

export async function matchSchema(
  jobId: string, regionId: string,
  catalog: string, schema: string, table: string,
) {
  const params = new URLSearchParams({
    job_id: jobId, region_id: regionId,
    target_catalog: catalog, target_schema: schema, target_table: table,
  });
  return request(`/schema/match?${params}`, { method: 'POST' });
}

export async function listCatalogs() {
  return request('/catalog/catalogs');
}

export async function listSchemas(catalog: string) {
  return request(`/catalog/schemas/${catalog}`);
}

export async function listTables(catalog: string, schema: string) {
  return request(`/catalog/tables/${catalog}/${schema}`);
}

export async function getColumns(catalog: string, schema: string, table: string) {
  return request(`/catalog/columns/${catalog}/${schema}/${table}`);
}

export interface WarehouseInfo {
  id: string;
  name: string;
  state: string;
  size: string | null;
  type: string | null;
}

export async function listWarehouses() {
  return request<{ warehouses: WarehouseInfo[] }>('/catalog/warehouses');
}

export async function suggestTarget(
  jobId: string,
  regionId: string,
  catalogs: string[],
  sheetName?: string,
  columns?: string[],
) {
  return request<{
    catalog: string;
    schema: string;
    table_name: string;
    reasoning: string;
  }>('/catalog/suggest-target', {
    method: 'POST',
    body: JSON.stringify({
      job_id: jobId,
      region_id: regionId,
      catalogs,
      sheet_name: sheetName,
      columns,
    }),
  });
}

export interface HealthCheckResult {
  status: 'ok' | 'degraded';
  app: string;
  version: string;
  checks: Record<string, string>;
}

export async function healthCheck() {
  return request<HealthCheckResult>('/health');
}

export interface SchemaViolation {
  column: string;
  target_column?: string;
  issue: string;
  severity: 'error' | 'warning';
  fixable?: boolean;
}

export interface ColumnMappingEntry {
  source: string;
  target: string | null;
  score: number;
  source_type?: string;
}

export interface ValidateSchemaResult {
  valid: boolean;
  mappings: ColumnMappingEntry[];
  violations: SchemaViolation[];
  ai_suggestions: Array<{ source: string; target: string; combined_score: number; name_score: number; type_score: number }>;
  source_columns: Array<{ name: string; type: string }>;
  target_columns: Array<{ name: string; type: string; comment?: string; nullable?: boolean }>;
  create_recommended?: boolean;
}

export async function validateSchema(params: {
  job_id: string;
  region_id: string;
  target_catalog: string;
  target_schema: string;
  target_table: string;
}) {
  return request<ValidateSchemaResult>('/schema/validate', {
    method: 'POST',
    body: JSON.stringify(params),
  });
}

export interface LoadStep {
  step: string;
  status: 'ok' | 'failed' | 'warning';
  detail: string;
  elapsed_ms: number;
}

export interface LoadResult {
  status: string;
  message?: string;
  detail?: string;
  target: string;
  volume_path: string;
  load_method: string;
  sql: string;
  steps?: LoadStep[];
}

export async function loadToDelta(params: {
  job_id: string;
  region_id: string;
  target_catalog: string;
  target_schema: string;
  target_table: string;
  mappings: Array<{ source: string; target: string }>;
  create_if_missing: boolean;
  warehouse_id?: string;
}): Promise<LoadResult> {
  const res = await fetch(`${BASE_URL}/export/delta`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  const body = await res.json();
  return body as LoadResult;
}

export async function getLoadMethod(jobId: string, regionId: string) {
  return request<{ method: 'native_excel' | 'parquet' }>(
    `/export/load-method/${jobId}/${encodeURIComponent(regionId)}`
  );
}

export async function exportNormalizedParquet(jobId: string, sheetName: string) {
  return request<{ file_path: string; download_url: string; row_count: number; col_count: number }>(
    '/export/normalized/parquet',
    { method: 'POST', body: JSON.stringify({ job_id: jobId, sheet_name: sheetName }) },
  );
}

export async function loadNormalizedToDelta(params: {
  job_id: string;
  sheet_name: string;
  target_catalog: string;
  target_schema: string;
  target_table: string;
  mappings: Array<{ source: string; target: string }>;
  create_if_missing: boolean;
  warehouse_id?: string;
}): Promise<LoadResult> {
  const res = await fetch(`${BASE_URL}/export/normalized/delta`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  const body = await res.json();
  return body as LoadResult;
}

// Edits API
export async function suggestEdits(jobId: string, regionId: string, model?: string) {
  const params = model ? `?model=${encodeURIComponent(model)}` : '';
  return request<{
    suggestions: Array<{
      edit_id: string;
      action_type: string;
      column: string;
      issue: string;
      description: string;
      severity: 'high' | 'medium' | 'low';
      auto_fixable: boolean;
      affected_rows: number;
      before_after?: { before: Record<string, unknown>[]; after: Record<string, unknown>[] };
    }>;
    table_name: string;
    total_rows: number;
  }>(`/edits/${jobId}/${encodeURIComponent(regionId)}/suggest${params}`, { method: 'POST' });
}

export async function applyEdit(jobId: string, regionId: string, editId: string) {
  return request<{
    success: boolean;
    edit_id: string;
    description: string;
    preview: { headers: string[]; rows: Record<string, unknown>[]; total_rows: number };
    history_count: number;
  }>(`/edits/${jobId}/${encodeURIComponent(regionId)}/apply`, {
    method: 'POST',
    body: JSON.stringify({ edit_id: editId }),
  });
}

export async function applyAllEdits(jobId: string, regionId: string, suggestionIds?: string[]) {
  return request<{
    applied_count: number;
    preview: { headers: string[]; rows: Record<string, unknown>[]; total_rows: number };
    history: Array<{ edit_id: string; description: string }>;
  }>(`/edits/${jobId}/${encodeURIComponent(regionId)}/apply-all`, {
    method: 'POST',
    body: JSON.stringify({ suggestion_ids: suggestionIds }),
  });
}

export async function undoEdit(jobId: string, regionId: string, editId?: string) {
  return request<{
    success: boolean;
    undone_edit: string;
    preview: { headers: string[]; rows: Record<string, unknown>[]; total_rows: number };
    history_count: number;
  }>(`/edits/${jobId}/${encodeURIComponent(regionId)}/undo`, {
    method: 'POST',
    body: JSON.stringify({ edit_id: editId ?? null }),
  });
}

export async function getEditHistory(jobId: string, regionId: string) {
  return request<{
    edits: Array<{
      edit_id: string;
      action_type: string;
      column: string | null;
      description: string;
      timestamp: string;
      affected_rows: number;
    }>;
    total_edits: number;
  }>(`/edits/${jobId}/${encodeURIComponent(regionId)}/history`);
}

export async function getEditedPreview(jobId: string, regionId: string, maxRows = 20) {
  return request<{
    headers: string[];
    rows: Record<string, unknown>[];
    total_rows: number;
    table_name: string;
    location: string;
    edits_applied: number;
  }>(`/edits/${jobId}/${encodeURIComponent(regionId)}/preview?max_rows=${maxRows}`);
}

export async function aiEdit(jobId: string, regionId: string, instruction: string, model?: string) {
  return request<{
    success: boolean;
    edit_id: string;
    description: string;
    code: string;
    preview: { headers: string[]; rows: Record<string, unknown>[]; total_rows: number };
  }>(`/edits/${jobId}/${encodeURIComponent(regionId)}/ai-edit`, {
    method: 'POST',
    body: JSON.stringify({ instruction, model }),
  });
}

// Connectors API
export interface Connection {
  id: string;
  name: string;
  type: 'local' | 'sharepoint' | 'sftp' | 'databricks_volume';
  config: Record<string, unknown>;
  created_at?: string;
  last_used?: string;
  is_active?: boolean;
}

export async function listConnections() {
  return request<Connection[]>('/connectors/');
}

export async function getConnection(id: string) {
  return request<Connection>(`/connectors/${id}`);
}

export async function createConnection(data: { name: string; type: string; config: Record<string, unknown> }) {
  return request<Connection>('/connectors/', {
    method: 'POST',
    body: JSON.stringify(data),
  });
}

export async function updateConnection(id: string, data: { name: string; type: string; config: Record<string, unknown> }) {
  return request<Connection>(`/connectors/${id}`, {
    method: 'PUT',
    body: JSON.stringify(data),
  });
}

export async function deleteConnection(id: string) {
  return request<{ status: string }>(`/connectors/${id}`, { method: 'DELETE' });
}

export async function browseConnection(connectionId: string, path = '/') {
  return request<{ files: Array<{ name: string; size?: number; modified_at?: number | string; is_folder?: boolean; path?: string }>; path: string }>(
    `/connectors/${connectionId}/browse`,
    {
      method: 'POST',
      body: JSON.stringify({ path }),
    },
  );
}

export async function downloadFromConnection(connectionId: string, filePath: string) {
  return request<{ local_path: string; filename: string }>(`/connectors/${connectionId}/download`, {
    method: 'POST',
    body: JSON.stringify({ file_path: filePath }),
  });
}

export async function browseVolumes(catalog: string, schema: string, volume: string, path = '') {
  const params = new URLSearchParams({ catalog, schema, volume });
  if (path) params.set('path', path);
  return request<{ files: Array<{ name: string; size?: number; modified_at?: number | string; is_folder?: boolean; path?: string }>; path: string }>(
    `/connectors/volumes/browse?${params}`,
  );
}

export async function listVolumes(catalog: string, schema: string) {
  const params = new URLSearchParams({ catalog, schema });
  return request<{ volumes: Array<{ name: string; full_name?: string; comment?: string }> }>(
    `/connectors/volumes/list?${params}`,
  );
}

// ── Admin Settings API ──────────────────────────────────────────────────────

export async function getSettings() {
  return request<{ settings: Record<string, any> }>('/settings/');
}

export async function getFeatureAvailability() {
  return request<Record<string, boolean>>('/settings/feature-availability');
}

export async function updateSettings(settings: Record<string, any>) {
  return request<{ status: string; errors?: Array<{ key: string; error: string }> }>('/settings/', {
    method: 'PUT',
    body: JSON.stringify({ settings }),
  });
}

export async function getLakebaseStatus() {
  return request<{
    connected: boolean;
    demo_mode: boolean;
    tables: Record<string, number | string>;
    message: string;
  }>('/settings/lakebase-status');
}

export async function testSourceConnection(type: string, config: Record<string, any>) {
  return request<{
    success: boolean;
    type: string;
    latency_ms?: number;
    host?: string;
    error?: string;
  }>('/settings/test-connection', {
    method: 'POST',
    body: JSON.stringify({ type, config }),
  });
}

// ── Spreadsheet Q&A API ─────────────────────────────────────────────────────

export interface QAEvidenceCell {
  sheet: string;
  row: number;
  col: number;
  value: string;
  cell_ref: string;
}

export interface QAToolTraceEntry {
  turn: number;
  tool_name: string;
  args: Record<string, any>;
  result_summary: string;
  duration_ms: number;
}

export interface QAResponse {
  answer: string;
  explanation: string;
  confidence: number;
  evidence_cells: QAEvidenceCell[];
  tool_trace: QAToolTraceEntry[];
  verified: boolean;
}

export interface QAStreamEvent {
  ts: number;
  message: string;
  level: string;
}

export async function askQuestion(
  jobId: string,
  question: string,
  sheetName?: string,
  tableName?: string,
  model?: string,
): Promise<QAResponse> {
  return request<QAResponse>(`/qa/${jobId}/ask`, {
    method: 'POST',
    body: JSON.stringify({
      question,
      sheet_name: sheetName ?? null,
      table_name: tableName ?? null,
      model: model ?? null,
    }),
  });
}

export function subscribeQAStream(
  jobId: string,
  onEvent: (event: QAStreamEvent) => void,
): EventSource {
  const es = new EventSource(`${BASE_URL}/qa/${jobId}/stream`);
  es.onmessage = (msg) => {
    try {
      const data = JSON.parse(msg.data) as QAStreamEvent;
      onEvent(data);
    } catch {
      // ignore unparseable keepalive lines
    }
  };
  return es;
}

// ── Batch Processing API ────────────────────────────────────────────────────

export interface BatchJobData {
  id: string;
  user_email: string | null;
  status: string;
  file_count: number;
  completed_count: number;
  failed_count: number;
  template_id: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface BatchFileData {
  id: string;
  batch_id: string;
  file_path: string | null;
  file_name: string | null;
  status: string;
  job_id: string | null;
  fingerprint: string | null;
  pattern_id: string | null;
  error_detail: string | null;
  row_count: number | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface PatternData {
  id: string;
  fingerprint: string;
  name: string | null;
  description: string | null;
  version: number;
  transform_code: string | null;
  expected_columns: string[] | null;
  confidence: number;
  use_count: number;
  success_count: number;
  created_at: string;
  updated_at: string;
}

export interface BenchmarkResultData {
  id: string;
  run_id: string;
  timestamp: string | null;
  template_name: string | null;
  detection_f1: number | null;
  normalization_accuracy: number | null;
  data_loss_score: number | null;
  aggregate_score: number | null;
  details: Record<string, unknown> | null;
}

export async function createBatch(files: File[], templateId?: string): Promise<{ data: BatchJobData }> {
  const formData = new FormData();
  files.forEach((f) => formData.append('files', f));
  if (templateId) formData.append('template_id', templateId);
  const res = await fetch(`${BASE_URL}/batch/create${templateId ? `?template_id=${encodeURIComponent(templateId)}` : ''}`, {
    method: 'POST',
    body: formData,
  });
  if (!res.ok) {
    const error = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(error.detail || 'Batch creation failed');
  }
  return res.json();
}

export async function getBatchStatus(batchId: string) {
  return request<{ data: BatchJobData }>(`/batch/${batchId}/status`);
}

export async function getBatchFiles(batchId: string) {
  return request<{ data: BatchFileData[] }>(`/batch/${batchId}/files`);
}

export async function retryBatchFile(batchId: string, fileId: string) {
  return request<{ status: string }>(`/batch/${batchId}/retry/${fileId}`, { method: 'POST' });
}

export function subscribeBatchActivity(
  batchId: string,
  onEvent: (event: { ts: number; message: string; level: string }) => void,
): EventSource {
  const es = new EventSource(`${BASE_URL}/batch/${batchId}/activity`);
  es.onmessage = (msg) => {
    try {
      onEvent(JSON.parse(msg.data));
    } catch { /* ignore */ }
  };
  return es;
}

export async function listPatterns() {
  return request<{ data: PatternData[] }>('/batch/patterns');
}

export async function savePattern(params: {
  fingerprint: string;
  name: string;
  transform_code?: string;
  expected_columns?: string;
  description?: string;
}) {
  const qs = new URLSearchParams();
  qs.set('fingerprint', params.fingerprint);
  qs.set('name', params.name);
  if (params.transform_code) qs.set('transform_code', params.transform_code);
  if (params.expected_columns) qs.set('expected_columns', params.expected_columns);
  if (params.description) qs.set('description', params.description);
  return request<{ data: PatternData }>(`/batch/patterns?${qs}`, { method: 'POST' });
}

export async function getBenchmarkHistory(limit = 50) {
  return request<{ data: BenchmarkResultData[] }>(`/batch/benchmarks?limit=${limit}`);
}

export async function runBenchmark() {
  return request<{ data: Array<{ template_name: string; detection_f1: number; normalization_accuracy: number; data_loss_score: number; aggregate_score: number }> }>(
    '/batch/benchmarks/run', { method: 'POST' },
  );
}

// ────────────────────────────── Document Intelligence (BETA) ──────────────────
export type DocumentJobStatus =
  | 'pending'
  | 'rendering'
  | 'inventorying'
  | 'extracting'
  | 'ready_for_preview'
  | 'loading'
  | 'completed'
  | 'failed';

export interface ObjectRow {
  type: string;
  anchor?: string | null;
  label?: string | null;
  value?: string | null;
  description?: string | null;
}

export interface DocumentChunkRow {
  chunk_id: string;
  chunk_type: string;
  text: string;
  metadata: Record<string, unknown>;
}

export interface DocumentResult {
  doc_id: string;
  sheet_name: string;
  title?: string | null;
  summary: string;
  extracted: Record<string, unknown>;
  objects: ObjectRow[];
  chunks: DocumentChunkRow[];
  rendered_volume_path?: string | null;
  model_used: string;
  extraction_status: 'ok' | 'partial' | 'error';
  extraction_error?: string | null;
  latency_ms: number;
}

export interface DocumentIngestRequest {
  warehouse_id: string;
  target_catalog: string;
  target_schema: string;
  target_table?: string;
  chunk_table?: string;
  inbox_volume: string;
  write_chunks?: boolean;
  prompt_override?: string | null;
  endpoint?: string | null;
}

export interface DocumentJobData {
  id: string;
  filename: string;
  mode: 'document_intelligence';
  status: DocumentJobStatus;
  created_at: string;
  updated_at?: string | null;
  result?: DocumentResult | null;
  error?: string | null;
  metadata: Record<string, unknown>;
  ingest_request?: DocumentIngestRequest | null;
}

export async function uploadDocumentIntel(
  file: File,
  req: DocumentIngestRequest,
): Promise<DocumentJobData> {
  const formData = new FormData();
  formData.append('file', file);
  formData.append('warehouse_id', req.warehouse_id);
  formData.append('target_catalog', req.target_catalog);
  formData.append('target_schema', req.target_schema);
  formData.append('inbox_volume', req.inbox_volume);
  if (req.target_table) formData.append('target_table', req.target_table);
  if (req.chunk_table) formData.append('chunk_table', req.chunk_table);
  if (req.write_chunks !== undefined) formData.append('write_chunks', String(req.write_chunks));
  if (req.prompt_override) formData.append('prompt_override', req.prompt_override);
  if (req.endpoint) formData.append('endpoint', req.endpoint);
  const res = await fetch(`${BASE_URL}/documents/upload`, { method: 'POST', body: formData });
  if (!res.ok) {
    const error = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(error.detail || 'Document upload failed');
  }
  return res.json();
}

export async function getDocumentJob(jobId: string) {
  return request<DocumentJobData>(`/documents/${jobId}`);
}

export async function listDocumentJobs(limit = 50) {
  return request<DocumentJobData[]>(`/documents/?limit=${limit}`);
}

export async function loadDocumentToDelta(jobId: string) {
  return request<{ status: string; job_id: string; delta_status: string }>(
    `/documents/${jobId}/load`,
    { method: 'POST' },
  );
}

export interface DocumentTelemetry {
  total: number;
  by_status: Record<string, number>;
  extraction_status: Record<string, number>;
  avg_latency_ms: number;
  p95_latency_ms: number;
  models_used: Record<string, number>;
}

export async function getDocumentTelemetry() {
  return request<DocumentTelemetry>('/documents/_telemetry/summary');
}

export function subscribeDocumentActivity(
  jobId: string,
  onEvent: (event: { ts: number; message: string; level: string }) => void,
): EventSource {
  const es = new EventSource(`${BASE_URL}/documents/${jobId}/activity`);
  es.onmessage = (msg) => {
    try {
      onEvent(JSON.parse(msg.data));
    } catch { /* ignore */ }
  };
  return es;
}
