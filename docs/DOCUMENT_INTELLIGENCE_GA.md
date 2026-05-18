# Document Intelligence — Beta → GA Graduation Plan

This document captures the gate criteria, migration steps, and operational
changes required to take Flow C (Document Intelligence) from BETA to GA.

## Exit Criteria (must all be true)

| Dimension          | Target                                                 | Source of truth                    |
|--------------------|--------------------------------------------------------|------------------------------------|
| Functional success | ≥ 95% `extraction_status = 'ok'` over rolling 200 runs | `_telemetry/summary`               |
| Schema stability   | No breaking change to `extracted`/`objects` shape in 30 days | docs/DOCUMENT_INTELLIGENCE.md      |
| Latency            | P95 < 30s end-to-end                                   | `_telemetry/summary.p95_latency_ms`|
| Cost               | ≤ $0.10/doc for 80% of runs                            | Vision endpoint usage              |
| Customer signoff   | ≥ 3 internal users + 2 customers using it weekly       | Email / Slack confirmations        |
| Docs               | Full coverage of: enable, schema, RAG recipe, troubleshooting | `docs/DOCUMENT_INTELLIGENCE*.md`   |
| Tests              | ≥ 90% line coverage on `lib/vision/`                   | `pytest --cov`                     |
| Persisted state    | Job store on Lakebase (not in-memory)                  | code review                        |
| Telemetry          | Dashboard with weekly trend lines                      | Benchmarks tab                     |

## Migration Steps (BETA → GA)

### 1. Persist jobs to Lakebase
*Replace `server.services.document_extractor._jobs` dict with a Lakebase
write-through, mirroring `server.services.job_store.JobStore`. Schema:*

```sql
CREATE TABLE IF NOT EXISTS document_jobs (
    id              UUID PRIMARY KEY,
    filename        TEXT NOT NULL,
    status          TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL,
    updated_at      TIMESTAMPTZ NOT NULL,
    request_json    JSONB,
    result_json     JSONB,
    error           TEXT,
    metadata_json   JSONB
);
```

### 2. Promote the runtime flag
Move `document_intelligence_beta` from the Feature Flags tab to the GA
settings cluster. The env-var gate (`EXCELIBER_DOC_INTEL_ENABLED`) **stays**
so we can still disable the feature in a degraded environment.

### 3. Drop the BETA badge
- `frontend/src/pages/Admin.tsx` — remove `badge: 'BETA'` from the row.
- `frontend/src/pages/DocumentMode.tsx` — `<BetaHeader>` → `<DocHeader>`.
- `frontend/src/components/Sidebar.tsx` — drop the `β` overlay.
- `docs/PRODUCT_BRIEF.md` — rename "Flow C (BETA)" to "Flow C".

### 4. Open the SLA
Promise ≥ 95% extraction success and P95 latency < 30s in the
PRODUCT_BRIEF + customer-facing docs.

### 5. Wire into batch
Add document-intelligence as an opt-in mode to `server/services/batch_processor`
so customers can drop a folder of forms and get a Delta load in one go.

### 6. Cost dashboards
Add per-document cost to the `exceliber_documents` table. Aggregate it in
the Benchmarks tab for weekly customer reviews.

## Rollback Plan

If a regression is found post-GA:

1. Flip `EXCELIBER_DOC_INTEL_ENABLED=false` in `app.yaml` and redeploy.
2. The router unmounts, the UI nav entry hides, but Delta data remains.
3. Roll the app image back to the previous tag.
4. Open an incident ticket.

Data in `exceliber_documents` and `exceliber_document_chunks` is
non-destructive — rollback only affects new ingestion.

## Sunset Criteria (post-GA decision points)

We reserve the right to **deprecate or replace** Flow C if any of the
following hold:

- Native Databricks `ai_parse_document` reaches parity with the bespoke
  ai_query pipeline for forms (Office docs + images + form controls).
- A first-party UC product ships an "Excel form ingest → Vector Search"
  experience.
- Cost per document exceeds 3× the comparable manual ETL flow.

In those cases we publish a 90-day deprecation notice, write a migration
guide, and freeze the schema for read-only access.
