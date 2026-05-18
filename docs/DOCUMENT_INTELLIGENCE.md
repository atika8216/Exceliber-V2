# Document Intelligence (Flow C) — BETA

Flow C turns Excel **forms** — workbooks full of checkboxes, embedded
images, dropdowns, and free-text fields — into:

1. A natural-language **summary** of what the document is about.
2. A schema-free **VARIANT JSON** payload capturing every observable field
   and value.
3. A **list of detected objects** (checkbox state, label, anchor, etc.).
4. A set of **pre-chunked RAG rows** ready for Databricks Vector Search or
   a Knowledge Assistant.

Under the hood it uses native Databricks AI Functions
([`ai_query`](https://docs.databricks.com/aws/en/sql/language-manual/functions/ai_query)
in multimodal mode + optional [`ai_parse_document`](https://docs.databricks.com/aws/en/sql/language-manual/functions/ai_parse_document)).

> **BETA.** Schema and prompts may change between releases.

## Pipeline

```mermaid
flowchart LR
    C1["Upload<br/>.xlsx"] --> C2["Inventory<br/>(openpyxl + raw XML)"]
    C2 --> C3["Render<br/>PNG"]
    C3 --> C4["Stage on<br/>UC Volume"]
    C4 --> C5["ai_query<br/>multimodal"]
    C5 --> C6["Preview<br/>(summary + JSON)"]
    C6 --> C7["INSERT to<br/>VARIANT Delta"]
    C7 --> C8(["RAG / KA<br/>ready"])
```

Code path:

| Step      | Module                                          |
|-----------|-------------------------------------------------|
| Inventory | `lib/vision/object_inventory.py`                |
| Render    | `server/services/sheet_renderer.py` (reused)    |
| Stage     | `lib/vision/volume_io.py`                       |
| Extract   | `lib/vision/ai_describe.py`                     |
| Persist   | `lib/vision/delta_writer.py`                    |
| Orchestrate | `server/services/document_extractor.py`       |
| HTTP      | `server/routes/documents.py`                    |
| UI        | `frontend/src/pages/DocumentMode.tsx`           |

## Enable Steps

The feature is gated by **two independent switches**. Both must be on.

### 1. Build-time (env var)

Set `EXCELIBER_DOC_INTEL_ENABLED=true` in `app.yaml` so the FastAPI app
registers the `/api/documents/*` router on startup:

```yaml
env:
  - name: EXCELIBER_DOC_INTEL_ENABLED
    value: "true"
  - name: EXCELIBER_VISION_MODEL
    value: "databricks-llama-4-maverick"   # optional override
  - name: EXCELIBER_DOC_INBOX_VOLUME
    value: "/Volumes/<cat>/<sch>/inbox"    # optional UI prefill
```

Re-deploy the app for the env vars to take effect.

### 2. Runtime (admin toggle)

In the app: **Admin → Feature Flags → Document Intelligence (Beta)** → toggle on.
This sets `document_intelligence_beta = true` in the Lakebase
`app_settings` table.

When the toggle is off the routes return **403**; when the env var is off
the routes are never registered and return **404**.

## Delta Schema

The pipeline writes to two tables in the user-chosen catalog/schema:

```sql
-- Primary: one row per source document
CREATE TABLE IF NOT EXISTS <cat>.<sch>.exceliber_documents (
    doc_id               STRING NOT NULL,
    source_file          STRING NOT NULL,
    sheet_name           STRING,
    title                STRING,
    summary              STRING,
    extracted            VARIANT,    -- schema-free JSON payload
    objects              VARIANT,    -- [{type, anchor, label, value, ...}]
    rendered_volume_path STRING,
    model_used           STRING,
    extraction_status    STRING,     -- ok | partial | error
    extraction_error     STRING,
    ingested_at          TIMESTAMP DEFAULT current_timestamp()
) USING DELTA
TBLPROPERTIES ('delta.enableChangeDataFeed' = 'true');

-- Sidecar: one row per RAG-ready chunk
CREATE TABLE IF NOT EXISTS <cat>.<sch>.exceliber_document_chunks (
    chunk_id       STRING NOT NULL,
    doc_id         STRING NOT NULL,
    chunk_type     STRING,     -- summary | section | object | field_group
    chunk_text     STRING NOT NULL,
    chunk_metadata VARIANT,
    ingested_at    TIMESTAMP DEFAULT current_timestamp()
) USING DELTA;
```

Both tables are provisioned idempotently by `lib.vision.delta_writer`. On
older warehouses that reject the `VARIANT` type, the writer falls back to
`STRING` automatically and logs a warning. (RAG path **requires** VARIANT
because Vector Search uses JSON path expressions to filter chunks.)

## Querying

```sql
-- All documents extracted today
SELECT doc_id, source_file, title, summary
FROM <cat>.<sch>.exceliber_documents
WHERE ingested_at::date = current_date();

-- Pull a specific extracted field with a JSON path
SELECT
    doc_id,
    extracted:customer_name::STRING       AS customer,
    extracted:order_total::DOUBLE         AS total,
    objects:[*]:type                      AS object_types
FROM <cat>.<sch>.exceliber_documents;

-- Get RAG chunks for a document
SELECT chunk_id, chunk_type, chunk_text
FROM <cat>.<sch>.exceliber_document_chunks
WHERE doc_id = 'abc-123'
ORDER BY ingested_at;
```

## Telemetry

Each pipeline run logs an activity event to the standard
`server.services.activity_log` SSE stream and writes a row to
`exceliber_documents` with `extraction_status`, `model_used`, and the
total latency captured in `metadata`.

The Admin > Benchmarks tab will surface aggregated counts during graduation
(Phase 9 in the plan).

## RAG Recipe

See [`docs/DOCUMENT_INTELLIGENCE_RAG.md`](./DOCUMENT_INTELLIGENCE_RAG.md)
for the one-shot recipe to plug the `exceliber_document_chunks` table into
Databricks Vector Search and a Knowledge Assistant.

## Limitations (BETA)

- **One-sheet-per-workbook** in v1. The most content-rich sheet is picked
  automatically.
- **Image size**: rendered PNG is capped at 80×30 cells. Very wide forms
  will be cropped; the inventory still captures full text out-of-band.
- **No persistence yet for jobs** — the in-memory job store resets on
  restart. Final results in Delta survive restarts; the preview UX does not.
- **Cost**: one `ai_query` call per upload (~$0.01-0.05/call on
  `databricks-llama-4-maverick`).
- **Encrypted workbooks** are not supported (openpyxl cannot read them).

## Rollback

Set `EXCELIBER_DOC_INTEL_ENABLED=false` in `app.yaml` and redeploy. The
routes disappear (return 404) and the UI nav entry hides. No data is
deleted; the Delta tables remain.

To purge: `DROP TABLE` both tables explicitly.
