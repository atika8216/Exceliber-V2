# Phase C Implementation Plan: Enterprise Scale-up

## Stitch Mockup

- **Batch Upload + Pattern Library Screen**: `a59af90ab16145f7885a86aab4203e31` in Stitch project "Smart Parse"
  - Shows batch file processing dashboard with progress bar, per-file status, pattern matching, and pattern library cards

## Implementation Order

Database schema first, then core services, then routes, then frontend.

### Step 1: Database Schema

**Files:**
- `server/db.py`

**Tasks:**
1. Add schema creation for new tables:
   - `batch_jobs` — batch orchestration state
   - `batch_files` — per-file tracking within a batch
   - `patterns` — pattern library with fingerprint, transform code, confidence
   - `benchmark_results` — accuracy tracking over time
   - `correction_log` — user accept/reject/edit audit trail
2. Add these to `init_schema()` called at app startup
3. Index on `patterns.fingerprint` for fast lookup

### Step 2: Pattern Library Service

**Files:**
- `server/services/pattern_library.py` (new)
- `server/models/batch.py` (new)

**Tasks:**
1. Pydantic models:
   - `PatternRecord(id, fingerprint, name, description, version, transform_code, expected_columns, confidence, use_count, success_count)`
   - `PatternMatch(pattern_id, fingerprint, similarity, confidence)`
2. `compute_fingerprint(workbook_info) -> str`
   - Hash of: sorted sheet names, normalized header texts, col count, row count band, merge count band
   - Deterministic: same structural file -> same fingerprint
3. `async def find_matching_pattern(fingerprint, headers) -> Optional[PatternMatch]`
   - Exact match on fingerprint
   - Fuzzy match: Levenshtein on header texts + structural distance
   - Return best match with similarity score
4. `async def save_pattern(fingerprint, name, transform_code, expected_columns) -> PatternRecord`
5. `async def update_pattern_stats(pattern_id, success: bool)`
6. Unit tests for fingerprinting (deterministic) and matching (exact + fuzzy)

### Step 3: Batch Processor Service

**Files:**
- `server/services/batch_processor.py` (new)

**Tasks:**
1. `async def create_batch(files, user_email, template_id?) -> BatchJob`
   - Insert batch_jobs row + batch_files rows
   - Return batch with ID
2. `async def process_batch(batch_id)`
   - Semaphore for concurrency (default 3)
   - For each file:
     a. Compute fingerprint
     b. Check pattern library for match
     c. If match with confidence > 0.7: apply cached transform, mark completed
     d. If no match: run full detect -> normalize pipeline
     e. On success: offer to save as pattern
     f. On failure: mark as failed with error detail, continue batch
   - Update batch progress after each file
   - Emit SSE events for progress
3. `async def retry_file(batch_id, file_id)`
   - Reset file status to pending, re-process
4. Integration test: batch of 3 files with mixed outcomes

### Step 4: Correction Logging

**Files:**
- `server/services/correction_logger.py` (new, lightweight)

**Tasks:**
1. `async def log_correction(fingerprint, pattern_id, action, proposed, user_diff, user_email)`
   - Insert into correction_log table
2. `async def get_recent_corrections(fingerprint, limit=5) -> list[CorrectionEntry]`
   - For few-shot RAG: retrieve similar past corrections
3. Wire into existing normalization accept/reject/edit handlers
4. Always active (even when Enterprise Mode is OFF — it is lightweight audit)

### Step 5: Benchmark Suite

**Files:**
- `tests/benchmarks/run_benchmark.py` (new)
- `tests/benchmarks/golden/` directory structure

**Tasks:**
1. Golden suite structure:
   - `golden/template_NNN/input.xlsx` + `expected_tables.json` + `expected_normalized.csv`
2. `run_benchmark()`:
   - For each golden template: run detection, compute IoU-based F1
   - For each golden template: run normalization, compare output CSV
   - Compute aggregate scores
   - Store results in Lakebase `benchmark_results` table
   - Print summary + flag regressions vs previous run
3. Create initial golden suite from `testing_file/PE_SCG_MTP_2_MOCKUP_v5.xlsx` + expected outputs
4. Add `pytest` marker so benchmarks run separately from unit tests

### Step 6: API Routes

**Files:**
- `server/routes/batch.py` (new)

**Tasks:**
1. `POST /api/batch/create` — multi-file upload, returns batch ID
2. `GET /api/batch/{batch_id}/status` — batch progress summary
3. `GET /api/batch/{batch_id}/files` — per-file status list
4. `POST /api/batch/{batch_id}/retry/{file_id}` — retry failed file
5. `GET /api/batch/{batch_id}/activity` — SSE stream for batch progress
6. `GET /api/patterns` — list all patterns
7. `POST /api/patterns` — create pattern from successful normalization
8. `GET /api/benchmarks` — benchmark history
9. Gate: batch/pattern routes only registered when `enterprise_mode` toggle is ON
10. Register router in `app.py`

### Step 7: Frontend — Batch Upload

**Files:**
- `frontend/src/components/BatchUpload.tsx` (new)
- `frontend/src/stores/batchStore.ts` (new)

**Tasks:**
1. Multi-file drop zone (extends existing upload zone)
2. Batch progress dashboard:
   - Overall progress bar
   - Per-file status table with status badges
   - Pattern match indicators
   - Retry button for failed files
3. SSE connection for live progress updates
4. Conditional render: only when Enterprise Mode toggle ON

### Step 8: Frontend — Pattern Library & Benchmarks

**Files:**
- `frontend/src/components/PatternLibrary.tsx` (new)
- `frontend/src/components/BenchmarkDashboard.tsx` (new)
- `frontend/src/pages/AdminPage.tsx` (new or extend)

**Tasks:**
1. Pattern Library:
   - Card grid showing patterns with name, usage stats, success rate
   - "Apply" button to use pattern on current file
   - "Save as Pattern" button after successful normalization
2. Benchmark Dashboard:
   - Chart showing F1 over time (using lightweight chart library)
   - Per-template breakdown table
   - Regression alert banner
3. Admin page with tabs: Pattern Library, Benchmarks

### Step 9: Integration Testing

**Tasks:**
1. Batch test: upload 3 files (2 similar template, 1 different), verify pattern matching
2. Pattern reuse test: create pattern from file A, verify file B auto-applies
3. Correction logging test: accept/reject/edit normalization, verify audit trail
4. Benchmark regression test: verify metrics computation against known expected values
5. Toggle test: verify Enterprise Mode OFF hides all new UI and routes

## Dependencies

- `python-Levenshtein` or `rapidfuzz` for fuzzy string matching in pattern library
- Frontend: lightweight chart library (e.g., `recharts` or `chart.js`) for benchmark dashboard
- No other new dependencies

## Estimated Effort

| Step | Effort |
|------|--------|
| 1 (schema) | 0.5 day |
| 2 (pattern library) | 2 days |
| 3 (batch processor) | 3 days |
| 4 (correction logging) | 1 day |
| 5 (benchmark suite) | 2 days |
| 6 (API routes) | 1 day |
| 7-8 (frontend) | 3 days |
| 9 (testing) | 1.5 days |
| **Total** | **~14 days** |
