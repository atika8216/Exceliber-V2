# Exceliber Architecture

## System Overview

```mermaid
graph TB
    subgraph Frontend["React Frontend (Vite + TypeScript)"]
        direction LR
        SP[SmartParse Page]
        CT[CombineTransform Page]
        CN[Connections Page]
        AD[Admin Page]
        HI[History Page]
    end

    subgraph API["FastAPI Backend (/api)"]
        direction LR
        R_UP[Upload Routes]
        R_PA[Parse Routes + SSE]
        R_TR[Transform Routes]
        R_SC[Schema Routes]
        R_EX[Export Routes]
        R_CA[Catalog Routes]
        R_ED[Edits Routes]
        R_CO[Connectors Routes]
        R_MO[Models Routes]
        R_SE[Settings Routes]
        R_AN[Analytics Routes]
    end

    subgraph Services["Service Layer"]
        direction LR
        SVC_EP[Excel Parser]
        SVC_TD[Table Detector]
        SVC_WC[WorkbookCache]
        SVC_CF[Cell Features]
        SVC_SE[Sheet Encoder]
        SVC_SR[Sheet Renderer]
        SVC_SA[Structure Analyzer]
        SVC_TP[Transform Planner]
        SVC_TE[Transform Executor]
        SVC_SM[Schema Matcher]
        SVC_DC[Data Cleanser]
        SVC_EE[Edit Engine]
        SVC_PE[Parquet Exporter]
        SVC_CE[Code Executor]
        SVC_AL[Activity Log]
        SVC_JS[Job Store]
    end

    subgraph Intelligence["AI & Optimization Layer"]
        direction LR
        LLM[LLM Engine]
        LC[LLM Cache]
        CS[Complexity Scorer]
        MR[Model Router]
        AC[Adaptive Concurrency]
    end

    subgraph Platform["Databricks Platform"]
        direction LR
        LB[(Lakebase Autoscale)]
        FM[Foundation Model API]
        UC[Unity Catalog]
        VOL[Volumes]
    end

    Frontend -->|REST + SSE| API
    API --> Services
    Services --> Intelligence
    Intelligence --> FM
    API --> LB
    Services --> UC
    Services --> VOL
```

## Detection Pipeline

The table detection system uses a 4-layer ensemble with confidence gating to balance speed and accuracy.

```mermaid
flowchart TD
    START([Excel Sheet]) --> GG[GridGulp Detection]
    GG --> CONF{Avg confidence<br/>≥ 0.85?}

    CONF -->|Yes: High confidence| CAP1[Cap to top 20 tables]
    CAP1 --> DONE([Return tables])

    CONF -->|No: Need more signal| FMT[Formatting-Aware Detection]
    FMT --> HEU[Heuristic Detection]
    HEU --> ENS[Ensemble Merge<br/>IoU-weighted voting]
    ENS --> CAP2[Cap to top 20 tables]
    CAP2 --> DONE

    style GG fill:#4CAF50,color:#fff
    style CONF fill:#FF9800,color:#fff
    style ENS fill:#2196F3,color:#fff
```

**Layer details:**

| Layer | Source | Weight | Purpose |
|-------|--------|--------|---------|
| GridGulp | `gridgulp` library | 0.8 | Structural gap-based boundary detection |
| Formatting-Aware | `cell_features.py` | 0.6 | Visual cue detection (borders, fills, fonts) |
| Heuristic | `table_detector.py` | 0.4 | Rule-based pattern matching |
| LLM Classification | Foundation Model API | — | Table vs metadata vs notes (post-detection) |
| Vision (optional) | Sheet screenshot + LLM | — | Complex layouts with visual ambiguity |

## Smart Parse Flow (Flow B)

The primary flow for extracting structured data from complex Excel files.

```mermaid
sequenceDiagram
    actor User
    participant FE as Frontend
    participant UP as /upload
    participant PA as /parse
    participant TD as Table Detector
    participant LLM as Foundation Model API
    participant SSE as Activity Log (SSE)

    User->>FE: Drop Excel file
    FE->>UP: POST /upload/
    UP-->>FE: job_id

    FE->>PA: POST /parse/{job_id}?use_ai=true
    FE->>SSE: GET /parse/{job_id}/activity
    
    Note over PA,TD: Phase 1: Detection
    PA->>PA: Open WorkbookCache
    PA->>PA: Fingerprint sheets (structural dedup)
    loop For each unique sheet structure
        PA->>TD: detect_tables(sheet)
        TD->>TD: GridGulp → confidence gate
        TD-->>PA: detected tables
        PA->>PA: Clone results to structural duplicates
    end

    Note over PA,LLM: Phase 2: LLM Classification
    PA->>PA: Score complexity per sheet
    PA->>PA: Model router: SKIP / CHEAP / EXPENSIVE
    loop For each unique sheet (deduplicated)
        PA->>LLM: detect_table_boundaries(encoded_sheet)
        LLM-->>PA: classified regions
        PA->>PA: Merge with detection results
    end
    PA->>PA: Clone LLM results to duplicates
    PA-->>FE: parsed job with sheets + tables

    Note over PA,LLM: Phase 3: AI Enrichment
    FE->>PA: POST /parse/{job_id}/enhance
    PA->>PA: Cap to top 15 tables by confidence
    PA->>PA: Open WorkbookCache (single read per table)
    par Concurrent LLM calls (8-16 semaphore)
        PA->>LLM: summarize_workbook
        PA->>LLM: name_tables_and_relationships
        PA->>LLM: infer_semantic_types (×15)
        PA->>LLM: suggest_cleansing (×15)
    end
    PA-->>FE: enriched job (summary, types, quality, names)
    SSE-->>FE: real-time progress updates
```

## Structural Sheet Deduplication

Identical sheet structures are detected once and results cloned — critical for workbooks with repeated layouts.

```mermaid
flowchart LR
    subgraph Input["4 Sheets"]
        S1["PE<br/>391×46"]
        S2["LDPE<br/>391×46"]
        S3["LLDPE<br/>391×46"]
        S4["HDPE<br/>390×47"]
    end

    subgraph Fingerprint["Fingerprinting"]
        FP1["Group A<br/>(400, 46)"]
        FP2["Group B<br/>(400, 47)"]
    end

    subgraph Detection["Detection"]
        D1["Detect PE<br/>(leader)"]
        D2["Detect HDPE<br/>(leader)"]
    end

    subgraph Output["Results"]
        R1["PE: 12 tables"]
        R2["LDPE: 12 tables ↲ cloned"]
        R3["LLDPE: 12 tables ↲ cloned"]
        R4["HDPE: 12 tables"]
    end

    S1 & S2 & S3 --> FP1
    S4 --> FP2
    FP1 --> D1
    FP2 --> D2
    D1 --> R1
    D1 -.->|clone| R2
    D1 -.->|clone| R3
    D2 --> R4
```

## Normalize Pipeline

Three-phase agentic pipeline for transforming raw Excel data into clean, structured tables.

```mermaid
flowchart TD
    subgraph Phase1["Phase 1: Scout"]
        SC[Structure Analyzer]
        SC --> |Analyze each sheet| PAT[Pattern Groups]
        PAT --> |Similar structures grouped| GRP["Group A: Sales sheets<br/>Group B: Summary sheets"]
    end

    subgraph Phase2["Phase 2: Architect"]
        TP[Transform Planner]
        TP --> |One plan per group| CODE["Generated pandas code<br/>with validation rules"]
    end

    subgraph Phase3["Phase 3: Execute"]
        TE[Transform Executor]
        TE --> |Parallel execution| OUT["Normalized DataFrames<br/>+ quality checks"]
    end

    Phase1 --> Phase2 --> Phase3

    OUT --> PREVIEW[Preview in UI]
    PREVIEW --> REFINE{User satisfied?}
    REFINE -->|No| TP
    REFINE -->|Yes| EXPORT[Export / Load to Table]
```

## Combine & Transform Flow (Flow A)

AI-assisted code generation for multi-source data transformation.

```mermaid
sequenceDiagram
    actor User
    participant FE as Frontend
    participant TR as /transform
    participant CE as Code Executor

    User->>FE: Connect sources (SharePoint/SFTP/Volumes)
    User->>FE: Enter natural language prompt
    FE->>TR: POST /transform/generate
    TR-->>FE: generated Python code
    
    FE->>FE: Display in Monaco Editor
    User->>FE: Edit / refine code
    
    FE->>TR: POST /transform/execute
    TR->>CE: Sandboxed subprocess
    CE-->>TR: DataFrame result or error
    TR-->>FE: preview data

    opt Explain
        FE->>TR: POST /transform/explain
        TR-->>FE: code explanation
    end

    opt Refine
        FE->>TR: POST /transform/refine
        TR-->>FE: updated code
    end

    FE->>TR: POST /transform/export-excel
    TR-->>FE: download link
```

## AI Intelligence Layer

### Model Routing

```mermaid
flowchart LR
    SHEET[Sheet Data] --> CS[Complexity Scorer<br/>0.0 – 1.0]
    CS -->|< 0.1| SKIP[SKIP<br/>No LLM needed]
    CS -->|< 0.4| CHEAP[CHEAP Model<br/>Fast, low cost]
    CS -->|≥ 0.4| EXP[EXPENSIVE Model<br/>Full capability]

    SKIP --> DET[Detection only]
    CHEAP --> LLM1[LLM boundaries]
    EXP --> LLM2[LLM boundaries]
```

**Complexity signals:** row/column count, table density, merged cell ratio, empty-row gaps, multi-row header patterns.

### Adaptive Concurrency

The LLM semaphore auto-tunes based on API response characteristics:

```mermaid
flowchart LR
    CALL[LLM Call] --> SEM["Semaphore<br/>(8–16 slots)"]
    SEM --> API[Foundation Model API]
    API --> REC[Record latency + errors]
    REC --> ADJ{Adjust?}
    ADJ -->|p95 < 3s, errors < 10%| UP["Increase slots"]
    ADJ -->|p95 > 12s or errors > 30%| DOWN["Decrease slots"]
    ADJ -->|Within range| HOLD["Hold steady"]
    UP & DOWN & HOLD --> SEM
```

### LLM Response Cache

Content-addressed SHA256 cache keyed on `function_name:model:content`. Avoids redundant calls when re-parsing or re-enhancing the same data.

- **Capacity:** 200 entries (LRU eviction)
- **TTL:** 1 hour
- **Hit rate:** Tracked and exposed via `/api/health`

## SSE Activity Streaming

Real-time progress updates from backend to frontend during long-running operations.

```mermaid
sequenceDiagram
    participant BE as Backend (parse/enhance)
    participant Q as asyncio.Queue
    participant SSE as GET /parse/{job_id}/activity
    participant FE as ActivityLog Component

    BE->>Q: emit(job_id, "Detecting tables...", "info")
    BE->>Q: emit(job_id, "GridGulp: 12 tables, 1.8s", "detail")
    BE->>Q: emit(job_id, "LLM classification...", "info")
    
    loop SSE stream
        Q-->>SSE: dequeue message
        SSE-->>FE: data: {"ts": ..., "message": ..., "level": ...}
    end

    BE->>Q: emit(job_id, "done", "done")
    Q-->>SSE: done event
    SSE-->>FE: stream closes
```

**Levels:** `info` (user-visible), `detail` (expandable), `error`, `done` (terminal).

## Lakebase Autoscale Architecture

```mermaid
flowchart TD
    STARTUP([App Startup]) --> CRED[generate_db_credential<br/>Databricks SDK]
    CRED --> POOL[asyncpg.create_pool<br/>SSL required]
    POOL --> SCHEMA[init_schema<br/>Create tables + migrations]
    SCHEMA --> REFRESH[Background token refresh<br/>Every 50 min]

    subgraph Tables
        T1[(jobs<br/>id, data JSONB)]
        T2[(app_settings<br/>key, value_json)]
        T3[(connectors<br/>id, data JSONB)]
        T4[(audit_log<br/>action, detail, ts)]
        T5[(transform_history<br/>job_id, code, ts)]
    end

    POOL --> Tables
```

**Key behaviors:**
- OAuth token-based auth with automatic pool recreation on refresh
- DNS resolution fallback (`dig`) for long Lakebase hostnames on macOS
- Demo mode (in-memory) when `PGHOST` is not set
- Write-through caching: in-memory job store backed by Lakebase persistence

## Project Structure

```
exceliber/
├── app.py                    # FastAPI entry + middleware + health + static SPA
├── app.yaml                  # Databricks Apps deployment config
├── databricks.yml            # DAB bundle config
├── server/
│   ├── config.py             # Auth, env detection, workspace client cache
│   ├── db.py                 # Lakebase connection pool + token refresh
│   ├── llm.py                # Foundation Model API + adaptive concurrency
│   ├── routes/
│   │   ├── upload.py         # File upload + job management
│   │   ├── parse.py          # Parse + detect + enhance + normalize + SSE
│   │   ├── transform.py      # Code generation + execution
│   │   ├── schema.py         # Schema matching + validation
│   │   ├── export.py         # Parquet/Delta export + load methods
│   │   ├── catalog.py        # Unity Catalog browse + AI suggest
│   │   ├── edits.py          # AI edit suggestions + undo
│   │   ├── connectors.py     # SharePoint/SFTP/Volumes CRUD
│   │   ├── models.py         # Available LLM models
│   │   ├── settings.py       # App settings + Lakebase status
│   │   └── analytics.py      # Usage summary
│   ├── services/
│   │   ├── table_detector.py # 4-layer ensemble + confidence gating
│   │   ├── excel_parser.py   # openpyxl parsing + data extraction
│   │   ├── workbook_cache.py # Cached workbook handle (single open)
│   │   ├── cell_features.py  # Per-cell feature extraction (bulk iter_rows)
│   │   ├── sheet_encoder.py  # SpreadsheetLLM-style compact encoding
│   │   ├── sheet_renderer.py # HTML/PIL rendering for vision path
│   │   ├── complexity_scorer.py  # Sheet complexity 0.0–1.0
│   │   ├── model_router.py       # SKIP / CHEAP / EXPENSIVE routing
│   │   ├── llm_cache.py          # Content-addressed LLM response cache
│   │   ├── structure_analyzer.py # Normalize Scout phase
│   │   ├── transform_planner.py  # Normalize Architect phase
│   │   ├── transform_executor.py # Normalize Execute phase
│   │   ├── schema_matcher.py     # UC column alignment
│   │   ├── data_cleanser.py      # Quality analysis + cleansing
│   │   ├── edit_engine.py        # Edit sessions + undo stack
│   │   ├── parquet_exporter.py   # PyArrow Parquet export
│   │   ├── code_executor.py      # Sandboxed subprocess execution
│   │   ├── activity_log.py       # Per-job SSE activity stream
│   │   ├── job_store.py          # In-memory + Lakebase persistence
│   │   └── ...connectors (SharePoint, SFTP, Volumes)
│   └── models/
│       ├── job.py            # Job, SheetInfo, DetectedTable, NormalizedTable
│       ├── connection.py     # Connection, SharePointConfig, etc.
│       └── mapping.py        # ColumnMapping, SchemaMapping, CleansingAction
├── frontend/
│   ├── src/
│   │   ├── pages/            # SmartParse, CombineTransform, Connections, Admin, History
│   │   ├── components/       # FileUploader, TableDetector, ActivityLog, LoadToTable, etc.
│   │   ├── stores/           # appStore (Zustand), transformStore
│   │   └── api/client.ts     # Typed API client for all endpoints
│   └── dist/                 # Built output (served by FastAPI in production)
├── tests/
└── docs/
```

## Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| Server-side execution | Python transforms in sandboxed subprocess, not browser WASM |
| Parquet intermediate format | All tables convert to Parquet before export/load |
| LLM via Databricks proxy | Foundation Model API for governance and auditability |
| Databricks native Excel | `spark.read.excel` (Runtime 17.1+) for Delta ingestion |
| SSE over WebSockets | Simpler one-directional streaming; auto-reconnect via EventSource |
| Confidence gating | Skip expensive detectors when GridGulp confidence ≥ 0.85 |
| Structural deduplication | Detect once per unique sheet structure, clone to siblings |
| Table cap (15 enhance, 20 detect) | Reduces noise and LLM cost for dense workbooks |
| Adaptive concurrency (8–16) | Auto-tunes LLM parallelism based on API latency |
| WorkbookCache | Single openpyxl open per job, cached value grids |
| Lakebase Autoscale | OAuth token refresh every 50 min for persistent state |
