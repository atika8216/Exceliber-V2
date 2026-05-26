# Exceliber — AI-Powered Excel Intelligence Platform

## Problem

Organizations waste thousands of hours manually processing complex Excel files:

- **Irregular layouts** — Multi-sheet workbooks with merged cells, mixed data regions, and inconsistent headers
- **Manual data entry** — Copy-paste from Excel into databases with no validation
- **No governance** — Spreadsheet-sourced data bypasses lineage tracking and access controls
- **Repetitive transforms** — Ad-hoc transformations with no version control or reproducibility

## Solution

Exceliber is an AI-powered application deployed natively on Databricks that transforms how organizations work with Excel files. It combines multi-layer table detection, LLM-powered enrichment, and one-click loading into Unity Catalog — all with real-time observability.

```mermaid
flowchart LR
    subgraph Sources["Data Sources"]
        XL[Excel Files]
        SP[SharePoint]
        SF[SFTP]
        VOL[Volumes]
    end

    subgraph Exceliber["Exceliber"]
        direction TB
        FA["Flow A<br/>Combine & Transform"]
        FB["Flow B<br/>Smart Parse & Load"]
        FC["Flow C (BETA)<br/>Document Intelligence"]
    end

    subgraph Target["Databricks"]
        DT[(Delta Tables)]
        UC[Unity Catalog]
        PQ[Parquet Export]
    end

    Sources --> Exceliber --> Target
```

### Flow A: Combine & Transform

Connect multiple data sources, describe the transformation in natural language, review and edit the AI-generated Python code in an inline editor, then export.

```mermaid
flowchart LR
    A1["Connect<br/>Sources"] --> A2["Describe<br/>Transform"]
    A2 --> A3["AI Generates<br/>Python Code"]
    A3 --> A4["Edit in<br/>Monaco Editor"]
    A4 --> A5["Execute &<br/>Preview"]
    A5 --> A6["Export<br/>Excel / Volume"]

    A5 -.->|Refine| A3
```

### Flow B: Smart Parse & Load

Drop a complex Excel file. AI detects tables, enriches with semantic types and quality scores, normalizes data, and loads to Unity Catalog with one click.

```mermaid
flowchart LR
    B1["Upload<br/>Excel"] --> B2["Detect<br/>Tables"]
    B2 --> B3["AI Enrich<br/>Types, Quality"]
    B3 --> B4["Normalize<br/>& Preview"]
    B4 --> B5["Schema<br/>Match"]
    B5 --> B6["Load to<br/>Delta Table"]

    B3 -.->|AI Edit| B4
    B4 -.->|Refine| B4
```

### Flow C: Document Intelligence (BETA)

For Excel **forms** rather than tables — workbooks containing embedded
images, checkboxes, option buttons, dropdowns, and free-text fields.
Produces a natural-language summary, schema-free `VARIANT` JSON of every
visible field, and pre-chunked RAG rows ready for Vector Search or a
Knowledge Assistant. Uses native Databricks AI Functions
(`ai_query` multimodal) under the hood.

```mermaid
flowchart LR
    C1["Upload<br/>Excel form"] --> C2["Inventory<br/>objects"]
    C2 --> C3["Render<br/>PNG"]
    C3 --> C4["Stage on<br/>UC Volume"]
    C4 --> C5["ai_query<br/>(vision JSON)"]
    C5 --> C6["Preview<br/>summary + JSON"]
    C6 --> C7["INSERT to<br/>VARIANT Delta"]
    C7 --> C8(["RAG / KA<br/>ready"])
```

Gated by `EXCELIBER_DOC_INTEL_ENABLED` env var **and** the
`document_intelligence_beta` admin toggle. See
[`docs/DOCUMENT_INTELLIGENCE.md`](./DOCUMENT_INTELLIGENCE.md) for the
schema, enable steps, and RAG recipe.

## Key Capabilities

### Multi-Layer Table Detection

Four detection layers work together through a confidence-gated ensemble:

```mermaid
flowchart TD
    GG["GridGulp<br/>(structural boundaries)"] --> GATE{Confidence ≥ 85%?}
    GATE -->|Yes| RESULT([Fast path: tables ready])
    GATE -->|No| FMT["Formatting-Aware<br/>(visual cues)"]
    FMT --> HEU["Heuristic<br/>(pattern rules)"]
    HEU --> MERGE["Ensemble Merge<br/>(IoU-weighted)"]
    MERGE --> RESULT
```

- GridGulp detects boundaries via empty row/column gaps
- Formatting-aware uses borders, fills, and fonts as signals
- Heuristic applies rule-based pattern matching
- LLM classifies regions as table, metadata, or notes
- Optional vision path for visually complex layouts

### AI Enrichment Pipeline

After detection, the AI enrichment pipeline runs 32 concurrent LLM calls (capped at top 15 tables) to produce:

| Enrichment | Description |
|------------|-------------|
| Workbook Summary | High-level purpose and structure analysis |
| Table Naming | Semantic names and descriptions per table |
| Relationship Discovery | Cross-table and cross-sheet relationships |
| Semantic Types | Column-level type inference (currency, date, identifier, etc.) |
| Data Quality | Per-table quality score with issue categorization |
| Cleansing Suggestions | AI-recommended fixes with before/after previews |

### Intelligent Optimizations

| Optimization | Impact |
|-------------|--------|
| Confidence gating | Skips 3 expensive detectors when GridGulp is confident (96s saved) |
| Structural sheet dedup | Detects once per unique structure, clones to siblings (75% fewer detections) |
| Table cap (15 for enrich) | Reduces LLM calls from 162 to 32 (80% reduction) |
| Adaptive concurrency | Auto-tunes 8–16 parallel LLM calls based on API latency |
| WorkbookCache | Single openpyxl open per job (eliminates redundant I/O) |
| Model routing | SKIP / CHEAP / EXPENSIVE based on sheet complexity score |
| LLM response cache | Content-addressed cache avoids redundant calls on re-runs |
| Bulk cell extraction | `iter_rows()` instead of per-cell reads (10–50x faster) |

### Three-Phase Normalization

```mermaid
flowchart LR
    SCOUT["Scout<br/>Analyze structure<br/>& group patterns"] --> ARCHITECT["Architect<br/>Plan transforms<br/>per pattern group"]
    ARCHITECT --> EXECUTE["Execute<br/>Run pandas code<br/>& validate"]
    EXECUTE --> PREVIEW["Preview &<br/>Refine"]
```

- **Scout** agents analyze each sheet and group similar structures
- **Architect** agent generates one transformation plan per pattern group
- **Executor** runs plans in parallel with type-safe code patching and validation

### Load to Table

- Browse Unity Catalog (catalogs → schemas → tables)
- AI suggests target table name, schema, and reasoning
- Schema compatibility validation before loading
- Select compute warehouse for execution
- Supports both detected regions and normalized sheets

### Real-Time Observability

Every AI operation streams progress via Server-Sent Events:

```
▸ Starting AI enrichment...
▸ Capped to top 15 tables by confidence (skipped 33)
▸ Preparing 15 table(s) for semantic analysis...
▸ Prep complete (10143ms). Launching 32 LLM call(s)...
▸ All LLM calls returned (109909ms), processing results...
▸ Enhancement complete (120867ms total: prep 10143ms, LLM 109909ms, post 175ms)
```

### Interactive AI Editing

- AI suggests data cleansing actions per table
- Accept individual suggestions or apply all
- Full undo stack with before/after previews
- Inline AI edit via natural language prompt

## Technology Stack

```mermaid
graph TB
    subgraph Frontend
        REACT["React 19 + TypeScript"]
        VITE[Vite]
        TW[TailwindCSS]
        ZU[Zustand State]
        MON[Monaco Editor]
    end

    subgraph Backend
        FAST[FastAPI + asyncio]
        OPX[openpyxl + GridGulp]
        PA[PyArrow]
        PD[pandas]
    end

    subgraph Databricks
        FMAPI[Foundation Model API<br/>GPT-5.4 / Claude Sonnet 4.6]
        UC2[Unity Catalog]
        LB2[(Lakebase Autoscale)]
        VOL2[Volumes]
        APPS[Databricks Apps]
    end

    Frontend -->|REST + SSE| Backend
    Backend --> Databricks
```

## Differentiation

| Capability | Exceliber | Alternatives |
|-----------|-----------|--------------|
| End-to-end pipeline | Source → detect → enrich → transform → load | Typically only 1–2 steps |
| Databricks-native | Unity Catalog, Delta, FMAPI, Volumes | External tools with connectors |
| AI transparency | Real-time activity log + undo stack | Black-box processing |
| Multi-source connectors | SharePoint, SFTP, Volumes in one UI | Separate tools per source |
| Vibe coding | AI-generated code with inline editing | No-code or code-only |
| Optimization pipeline | Confidence gating, dedup, caching, routing | Brute-force processing |
| Governed AI | All LLM calls via Foundation Model API | Direct API calls, no audit |

## Performance Benchmarks

Test file: `PE_SCG_MTP_2_MOCKUP_v5.xlsx` (4 sheets, 391×47 each, ~80 detected tables)

| Phase | Before Optimization | After Optimization |
|-------|--------------------|--------------------|
| Detection | ~140s | ~3s |
| LLM Classification | ~28s | ~12s (dedup) |
| Full Parse | ~210s | ~64s |
| AI Enrichment | est. 10+ min (162 calls) | ~2 min (32 calls) |
