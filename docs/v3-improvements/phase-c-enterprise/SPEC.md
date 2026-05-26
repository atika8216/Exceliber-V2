# Phase C: Enterprise Scale-up

**Status:** Implemented  
**Toggle:** "Enterprise Mode" in Settings > General  
**Depends on:** Phase A detection improvements (for better fingerprinting and pattern matching)  
**Goal:** Make Exceliber handle enterprise workloads: batch multi-file processing, pattern reuse, accuracy benchmarking, and learning from user corrections.

---

## 1. Problem Statement

Exceliber currently processes one file at a time. Enterprise customers have:

- **Hundreds of similar files** (monthly bordereaux, regional sales reports, quarterly ERP exports) that need the same transformation applied
- **No memory** — successful transformations are not reused on similar future files
- **No accuracy tracking** — no way to know if detection/normalization quality is improving or regressing
- **No learning** — user corrections (accept/reject/edit) are discarded after each session

## 2. Solution Overview

Four subsystems, all gated behind a single "Enterprise Mode" toggle:

```
┌─────────────────────────────────────────────────────────────┐
│                      Enterprise Mode                         │
│                                                              │
│  ┌──────────────────┐    ┌──────────────────┐               │
│  │  Batch Processor  │───▶│  Pattern Library  │               │
│  │                   │    │                   │               │
│  │  • Multi-file     │    │  • Fingerprint    │               │
│  │  • Parallel       │    │  • Store/retrieve │               │
│  │  • Per-file DLQ   │    │  • Version mgmt  │               │
│  │  • Progress table │    │  • Confidence     │               │
│  └──────────────────┘    └──────────────────┘               │
│                                                              │
│  ┌──────────────────┐    ┌──────────────────┐               │
│  │  Benchmark Suite  │    │  Correction Loop  │               │
│  │                   │    │                   │               │
│  │  • Golden files   │    │  • Audit log      │               │
│  │  • Detection F1   │    │  • Few-shot RAG   │               │
│  │  • Norm. accuracy │    │  • Preference     │               │
│  │  • Regression     │    │    pairs          │               │
│  └──────────────────┘    └──────────────────┘               │
└─────────────────────────────────────────────────────────────┘
```

## 3. Component Details

### 3.1 Batch Multi-File Processing

**Design principle:** One file = one unit of work. No cross-file shared mutable state. Idempotent per-file loads.

**Control table** (Lakebase):

```sql
CREATE TABLE batch_jobs (
    id TEXT PRIMARY KEY,
    user_email TEXT,
    status TEXT DEFAULT 'pending',  -- pending, running, completed, failed
    file_count INT,
    completed_count INT DEFAULT 0,
    failed_count INT DEFAULT 0,
    template_id TEXT,  -- optional: apply a known pattern
    created_at TIMESTAMPTZ DEFAULT now(),
    finished_at TIMESTAMPTZ
);

CREATE TABLE batch_files (
    id TEXT PRIMARY KEY,
    batch_id TEXT REFERENCES batch_jobs(id),
    file_path TEXT,
    file_name TEXT,
    status TEXT DEFAULT 'pending',  -- pending, processing, completed, failed, skipped
    job_id TEXT,  -- links to existing jobs table
    fingerprint TEXT,
    pattern_id TEXT,
    error_detail TEXT,
    row_count INT,
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ
);
```

**Processing flow:**
1. User drops multiple files into batch upload zone
2. Backend creates `batch_jobs` row + one `batch_files` row per file
3. Worker processes files with configurable concurrency (default: 3 parallel)
4. Each file goes through: fingerprint → pattern lookup → detect → normalize → export
5. If a pattern match is found, skip detection/normalization and apply cached transform
6. Failed files go to dead-letter status with error detail; batch continues
7. Frontend polls batch progress via SSE

**API:**
- `POST /api/batch/create` — upload multiple files, create batch
- `GET /api/batch/{batch_id}/status` — batch progress
- `GET /api/batch/{batch_id}/files` — per-file status
- `POST /api/batch/{batch_id}/retry/{file_id}` — retry failed file
- `GET /api/batch/{batch_id}/activity` — SSE stream

### 3.2 Pattern Library

**Structural fingerprint:**

```python
def compute_fingerprint(workbook_info: dict) -> str:
    """Hash of structural signals that identify a file's 'template'."""
    signals = {
        "sheet_names": sorted(workbook_info["sheet_names"]),
        "header_texts": [normalize(h) for h in workbook_info["headers"]],
        "col_count": workbook_info["col_count"],
        "row_count_band": round_to_band(workbook_info["row_count"]),  # 0-50, 50-200, 200-1000, 1000+
        "merge_summary": workbook_info["merge_count_band"],
    }
    return hashlib.sha256(json.dumps(signals, sort_keys=True).encode()).hexdigest()[:16]
```

**Pattern storage** (Lakebase):

```sql
CREATE TABLE patterns (
    id TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL,
    name TEXT,
    description TEXT,
    version INT DEFAULT 1,
    transform_code TEXT,  -- pandas normalization code
    expected_columns JSONB,
    source_file_hash TEXT,  -- file that created this pattern
    confidence FLOAT DEFAULT 0.8,
    use_count INT DEFAULT 0,
    success_count INT DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
);
```

**Matching flow:**
1. Compute fingerprint for new file
2. Exact match: if `fingerprint` matches a pattern with `confidence > 0.7`, apply directly
3. Near match: if no exact match, compute similarity against all patterns (Levenshtein on header texts + structural distance). If best match > 0.8 similarity, suggest to user
4. No match: proceed with normal detection pipeline, offer to save result as new pattern

**Version management:** Patterns are immutable once published. Edits create a new version. Old versions kept for audit trail.

### 3.3 Accuracy Benchmarking

**Golden suite structure:**

```
tests/benchmarks/
├── golden/
│   ├── template_001/
│   │   ├── input.xlsx
│   │   ├── expected_tables.json     # expected detected regions
│   │   ├── expected_normalized.csv  # expected normalization output
│   │   └── metadata.json            # template info, metrics
│   ├── template_002/
│   │   └── ...
│   └── ...
├── run_benchmark.py
└── results/
    └── YYYY-MM-DD-HH-MM.json
```

**Metrics tracked:**
- **Detection F1**: IoU-based precision/recall/F1 on detected table regions vs expected
- **Normalization accuracy**: Column alignment accuracy, row count preservation
- **Data loss**: Checksum on canonicalized values (UNF-style), missing key columns
- **Regression detection**: Compare against previous benchmark run, flag regressions

**Storage:** Benchmark results stored in Lakebase `benchmark_results` table with run_id, timestamp, per-template metrics, aggregate scores.

**UI:** Admin page shows benchmark history chart (F1 over time), per-template breakdown, regression alerts.

### 3.4 Learning from Corrections

**Audit trail:** Every user action on normalization results is logged:

```sql
CREATE TABLE correction_log (
    id TEXT PRIMARY KEY,
    fingerprint TEXT,
    pattern_id TEXT,
    action TEXT,  -- 'accept', 'reject', 'edit'
    proposed_mapping JSONB,  -- what the system suggested
    user_diff JSONB,  -- what the user changed
    user_email TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);
```

**Short-term learning (RAG):**
- When processing a new file, retrieve the k=5 most similar past corrections (by fingerprint family)
- Include accepted corrections as few-shot examples in the LLM prompt for normalization
- This requires no model training — pure prompt augmentation

**Medium-term learning (preference pairs):**
- Accumulate (rejected_plan, accepted_plan) pairs per fingerprint family
- Use for future DPO/reward model training when volume is sufficient
- Store in Lakebase for offline analysis

**Guardrails:**
- Only promote patterns that pass the offline golden suite after update
- Corrections from a single user do not override patterns used by multiple users
- Admin can review and approve/reject promoted patterns

## 4. Toggle Behavior

**Setting key:** `enterprise_mode` (boolean, default: `false`)

**When OFF:**
- Single-file upload only (current behavior)
- No batch endpoints, no pattern library, no benchmark UI
- Correction logging still happens (lightweight, useful for audit)

**When ON:**
- Batch upload zone appears in Smart Parse (drag multiple files)
- Pattern Library section in Admin page
- Benchmark dashboard in Admin page
- "Save as Pattern" button appears after successful normalization

## 5. Testing Strategy

- Unit tests for fingerprinting (deterministic, same file = same fingerprint)
- Integration test: batch of 3 files, one succeeds, one fails, one uses pattern — verify all states
- Pattern matching test: create pattern from file A, verify file B (same template) matches
- Benchmark runner test: golden suite with known expected outputs, verify metrics computation
- Correction logging test: verify audit trail captures all actions

## 6. Success Metrics

| Metric | Target |
|--------|--------|
| Batch throughput (files/min) | >10 |
| Pattern match rate (similar files) | >70% |
| Pattern reuse accuracy (correct transform) | >90% |
| Benchmark regression detection | 100% (never miss a regression) |
| Correction log completeness | 100% of user actions logged |

## 7. Files Changed (Summary)

| File | Change |
|------|--------|
| `server/services/batch_processor.py` | **New**: batch orchestration |
| `server/services/pattern_library.py` | **New**: fingerprint + pattern CRUD |
| `server/routes/batch.py` | **New**: batch API endpoints |
| `server/models/batch.py` | **New**: BatchJob, BatchFile, PatternRecord |
| `server/db.py` | New tables: batch_jobs, batch_files, patterns, benchmark_results, correction_log |
| `server/routes/settings.py` | Expose Enterprise Mode toggle |
| `tests/benchmarks/run_benchmark.py` | **New**: benchmark runner |
| `tests/benchmarks/golden/` | **New**: golden test files |
| `frontend/src/components/BatchUpload.tsx` | **New**: multi-file upload zone |
| `frontend/src/components/PatternLibrary.tsx` | **New**: admin pattern browser |
| `frontend/src/components/BenchmarkDashboard.tsx` | **New**: admin benchmark chart |
| `frontend/src/pages/AdminPage.tsx` | Add Pattern Library and Benchmark tabs |
