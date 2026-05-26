# Exceliber

AI-powered Excel intelligence platform deployed on Databricks. Automatically detects tables in complex multi-sheet workbooks, enriches them with AI-driven insights, and loads data into Delta tables or exports to Parquet.

## Features

- **Smart Parse** -- Drop any Excel file; AI detects tables across merged cells, irregular layouts, and formula-heavy sheets
- **4-Layer Detection** -- openpyxl raw parsing, GridGulp table boundaries, LLM classification, and optional vision detection
- **AI Enrichment** -- Workbook summarization, semantic type inference, data quality scoring, table naming, and relationship discovery
- **Real-Time Activity Log** -- SSE-streamed log showing exactly what the AI is doing during processing
- **AI Suggestions & Auto-Edit** -- Accept or undo AI-recommended data cleansing with before/after previews
- **Load to Table** -- Browse Unity Catalog (catalog/schema/table), validate schema, AI auto-fill target, select compute warehouse
- **Parquet Export** -- One-click export of any detected table to Parquet
- **Combine & Transform** -- Connect Excel files from SharePoint, SFTP, or Databricks Volumes; generate Python transforms with AI; edit in Monaco editor
- **Source Connectors** -- SharePoint (MS Graph / Lakeflow Connect), SFTP, Databricks Volumes
- **Admin Settings** -- Databricks config, source connections, AI model selection, Lakebase status
- **Persistent State** -- All jobs and settings stored in Lakebase Autoscale (managed Postgres)

## Quick Start

### Prerequisites

- Python 3.11+
- Node.js 20+
- Databricks CLI configured with a profile (set `DATABRICKS_PROFILE` to its name)

### Backend

```bash
# Install Python dependencies
pip install -r requirements.txt

# Set Lakebase connection (copy and edit)
cp .env.local.example .env.local

# Start the server
set -a && source .env.local && set +a
python -m uvicorn app:app --host 0.0.0.0 --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev          # development (port 5173, proxied to 8000)
npm run build        # production build -> dist/
```

The production build is served automatically by the FastAPI backend at `http://localhost:8000`.

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Frontend | React 19, TypeScript, Vite, TailwindCSS, Zustand, Monaco Editor |
| Backend | FastAPI, Python 3.11, uvicorn, Pydantic |
| AI | Databricks Foundation Model API (GPT-5.4, Claude Sonnet 4.6), tenacity retries |
| Parsing | openpyxl, GridGulp, LLM boundary detection |
| Storage | Lakebase Autoscale (asyncpg), Parquet (PyArrow) |
| Streaming | Server-Sent Events (SSE) for real-time activity |
| Deployment | Databricks Apps, Databricks Asset Bundles |
| Catalog | Unity Catalog (catalogs, schemas, tables, columns) |

## Project Structure

```
exceliber/
├── app.py                    # FastAPI entry point
├── app.yaml                  # Databricks Apps config
├── databricks.yml            # DAB bundle definition
├── server/
│   ├── config.py             # Settings, auth, model defaults
│   ├── db.py                 # Lakebase connection pool + token refresh
│   ├── llm.py                # All LLM calls (classify, summarize, infer, suggest)
│   ├── routes/               # API endpoints
│   │   ├── upload.py         # File upload + job management
│   │   ├── parse.py          # Parsing, AI detection, enrichment, SSE activity
│   │   ├── transform.py      # Code generation + execution
│   │   ├── schema.py         # Schema matching + validation
│   │   ├── export.py         # Parquet + Delta export
│   │   ├── catalog.py        # Unity Catalog browsing + warehouse selection
│   │   ├── connectors.py     # SharePoint, SFTP, Volumes
│   │   ├── settings.py       # Admin settings CRUD
│   │   ├── models.py         # Available AI model listing
│   │   ├── edits.py          # AI suggestions, apply, undo
│   │   └── analytics.py      # Usage analytics
│   ├── services/             # Business logic
│   │   ├── excel_parser.py   # openpyxl workbook parsing
│   │   ├── table_detector.py # Heuristic + GridGulp detection
│   │   ├── activity_log.py   # Per-job SSE activity streaming
│   │   ├── job_store.py      # Lakebase-backed job persistence
│   │   ├── edit_engine.py    # DataFrame edits with undo/redo
│   │   ├── schema_matcher.py # Column matching logic
│   │   └── ...
│   └── models/               # Pydantic data models
├── frontend/
│   ├── src/
│   │   ├── pages/            # SmartParse, CombineTransform, Connections, History, Admin
│   │   ├── components/       # UI components (40+)
│   │   ├── stores/           # Zustand state management
│   │   └── api/              # API client
│   └── dist/                 # Production build (served by FastAPI)
├── docs/                     # Product brief, architecture, phase tracker
└── tests/                    # pytest test suite
```

## Deployment

Deploy to Databricks Apps using Asset Bundles:

```bash
databricks bundle deploy -t dev
databricks bundle run exceliber -t dev
```

## License

Internal Databricks project.
