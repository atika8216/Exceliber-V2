# Exceliber Vibe Coding Workshop

**Title:** Build an AI-Powered Databricks App with Vibe Coding
**Duration:** Half day (~3.5 hours)
**Format:** Hybrid - instructor-led demo with self-paced prompt playbook
**Audience:** Intermediate Cursor users who want to learn architecture-first AI development

---

## Pre-Requisites Checklist

### Tools (install before the workshop)

- [ ] **Cursor IDE** with agent mode enabled
- [ ] **Node.js 20+** and **npm**
- [ ] **Python 3.11+** and **uv** package manager
- [ ] **Databricks CLI** configured with a workspace profile (`databricks auth login --profile <your-profile>`)
- [ ] **Git** initialized in your project directory

### Databricks Environment

- [ ] Databricks workspace with Unity Catalog enabled
- [ ] SQL warehouse (serverless recommended)
- [ ] Lakebase database provisioned (or plan to use demo mode without persistence)
- [ ] Foundation Model API access (e.g., `databricks-claude-sonnet-4-5` serving endpoint)

### Cursor Configuration

- [ ] Superpowers skills available: `brainstorming`, `writing-plans`, `executing-plans`
- [ ] Databricks skills available: `databricks-apps`, `databricks-lakebase`, `databricks-authentication`, `databricks-asset-bundles`
- [ ] Cursor rules set up in `.cursor/rules/` for coding standards and repo structure (provided as templates)

### Sample Data

- [ ] A messy Excel workbook for testing (we provide one, or bring your own)

---

## Workshop Agenda

| Time | Section | Activity |
|------|---------|----------|
| 0:00 - 0:15 | **Act 1: The Destination** | Live demo of the finished app |
| 0:15 - 0:35 | Module 1: Design the App | Brainstorming skill-driven design |
| 0:35 - 0:50 | Module 2: Scaffold & Connect | Project setup with databricks-apps skill |
| 0:50 - 1:10 | Module 3: Upload & Detect | Core upload and table detection |
| 1:10 - 1:25 | Module 4: AI Enrichment | LLM-powered insights |
| 1:25 - 1:40 | Module 5: Load to Databricks | Schema matching and Delta load |
| 1:40 - 2:00 | Module 6: Power Features | AI edits, normalization, combine & transform |
| 2:00 - 2:10 | Module 7: Connectors & Admin | Enterprise features and settings |
| 2:10 - 2:25 | Module 8: Review, Test & Iterate | Refinement patterns |
| 2:25 - 2:55 | **Act 3: Ship It** | Deployment demo + DevOps best practices |
| 2:55 - 3:15 | Q&A + Wrap-up | Open discussion |

---

## Act 1: "The Destination" (15 min)

### What to Demo

Walk through the finished Exceliber app live. Upload a real messy Excel file and show:

1. **Upload & Parse** - Drag an xlsx into the app, watch the SSE activity log stream progress in real time
2. **Table Detection** - Multiple tables detected across sheets, even on messy layouts with merged cells and multi-table sheets
3. **AI Enrich** - Click the button, watch AI generate a workbook summary, quality scores, semantic column types, and a relationship graph
4. **Load to Delta** - Pick a detected table, browse Unity Catalog, see AI-suggested column mappings, load into a Delta table
5. **Combine & Transform** - Upload two files, type a natural language instruction, see AI-generated pandas code in a Monaco editor, run it, preview results
6. **Admin** - Show the settings panel, model configuration, Lakebase health

### Key Talking Point

> "Everything you just saw was built using ~8 high-level prompts in Cursor. We didn't write implementation details - we described capabilities and let the AI figure out the architecture. The skills and rules did the heavy lifting."

---

## Act 2: "The Prompt Chain" (2.5 hours)

Each module below is a self-contained prompt (or small set of prompts) that you give to Cursor in agent mode. The prompts describe *what the app should do* - not how to implement it.

### How to Use These Prompts

1. Open Cursor agent mode (Cmd+L or the chat panel)
2. Copy the prompt for the current module
3. Submit it and let Cursor work
4. When Cursor finishes, run the **Checkpoint** to verify it works
5. If something isn't right, use the **Iteration Examples** to fix it
6. Move to the next module

---

### Module 1: "Design the App" (20 min)

**Goal:** Use the brainstorming skill to design the full application before writing any code.

**Cursor Command:** Type `/brainstorming` to activate the skill, then enter:

```
I want to build a Databricks App called Exceliber - an AI-Powered Excel Intelligence
Platform. The app helps business users upload messy Excel workbooks and intelligently
parse them into clean, structured tables.

Key capabilities:
1. Upload Excel files (xlsx, xls, csv) and detect all tables in every sheet - even
   messy ones with multiple tables per sheet, merged cells, and headers in odd positions
2. AI enrichment: summarize workbooks, infer semantic column types, score data quality,
   discover relationships between tables
3. Schema matching: browse Unity Catalog, auto-map source columns to target tables,
   validate, and load to Delta
4. AI-powered data editing with undo
5. Multi-file Combine & Transform with AI-generated pandas code
6. Enterprise connectors (SharePoint, SFTP, Databricks Volumes)
7. Admin settings panel

Tech stack: React 19 + Vite + TypeScript + TailwindCSS + Zustand frontend,
FastAPI + asyncpg backend, Lakebase for persistence, Foundation Model API for AI,
deployed as a Databricks App via DABs.
```

**What Happens:**
- The brainstorming skill asks clarifying questions one at a time
- It proposes 2-3 architectural approaches with trade-offs
- It presents the design section by section for your approval
- It writes a design spec document

**Facilitator Notes:**
- Answer the brainstorming questions out loud so participants see the design dialogue
- Emphasize: "Start with design, not code. The AI is your architecture partner."
- Show how the skill prevents premature coding - it won't let you skip to implementation

**Checkpoint:** A design spec document exists. You understand the architecture, module boundaries, and data flows before any code is written.

---

### Module 2: "Scaffold & Connect" (15 min)

**Goal:** Set up the full project structure, database, and AI client.

**Prompt:**

```
Using the databricks-apps skill, scaffold Exceliber as a Databricks App with:

- FastAPI backend entry point at app.py with CORS, error handling, and request
  logging middleware
- React + Vite + TypeScript + TailwindCSS v4 frontend in a frontend/ directory
- Lakebase (Postgres) connection pool with auto-reconnect and token refresh for
  Databricks auth
- Foundation Model API client using OpenAI-compatible SDK pointing at the serving
  endpoint
- App configuration that detects whether we're running locally or on Databricks Apps
  (IS_DATABRICKS_APP)
- DAB bundle config (databricks.yml) with dev/staging/production targets
- app.yaml with Lakebase env vars from database resource and SERVING_ENDPOINT
- Database schema init that creates tables: jobs, connections, audit_log, app_settings

The backend should be in server/ with separate modules for config.py, db.py, llm.py,
and middleware.py.
```

**What Gets Created:**
- `app.py` - FastAPI entry point with middleware stack
- `app.yaml` - Databricks Apps config with Lakebase env vars
- `databricks.yml` - DAB bundle with dev/staging/prod targets
- `pyproject.toml` - Python project with all dependencies
- `server/config.py` - Environment detection, workspace client, settings
- `server/db.py` - asyncpg pool, schema init, token refresh
- `server/llm.py` - Foundation Model API client with retries
- `server/middleware.py` - Logging, error handling, rate limit headers
- `frontend/` - Vite + React + Tailwind skeleton

**Tips to Highlight:**
- Mentioning skills by name (`databricks-apps`, `databricks-lakebase`) activates specialized knowledge
- Cursor rules in `.cursor/rules/` enforce coding standards automatically
- The `IS_DATABRICKS_APP` pattern lets the same code run locally and on Databricks

**Checkpoint:**
```bash
# Backend starts
uvicorn app:app --reload
# Visit http://localhost:8000/api/health -> should return JSON

# Frontend starts (in a separate terminal)
cd frontend && npm install && npm run dev
# Visit http://localhost:5173 -> should show empty app shell
```

---

### Module 3: "Upload & Detect" (20 min)

**Goal:** Build the core feature - upload an Excel file and detect tables in it.

**Prompt:**

```
Build the core upload and table detection flow for Exceliber:

Users should be able to drag-and-drop an Excel file, and the app should automatically
detect all tables in every sheet - even messy ones with multiple tables per sheet,
merged cells, and headers in odd positions.

The backend needs:
- An upload endpoint accepting xlsx/xls/xlsm/csv files, creating a Job in Lakebase
- An Excel parser that reads workbooks with openpyxl and handles merged cells
- Table detection with two layers: GridGulp library for structural detection, plus a
  heuristic fallback that analyzes cell patterns to find table boundaries
- A job store that keeps jobs in memory with Lakebase write-through
- An SSE endpoint for real-time progress updates during parsing

The frontend needs:
- A drag-and-drop file uploader with file type validation
- Real-time progress with step indicators
- An activity log that streams SSE events
- Sheet tabs showing previews of each sheet's data
- A table list showing all detected tables per sheet with expandable previews

Wire it all together on the main Smart Parse page as the default route.
```

**Iteration Examples (if needed):**
- "The table detector misses tables that start below row 10. Scan the full sheet."
- "Headers with merged cells aren't detected properly. Unmerge before detecting."
- "The SSE connection drops after 30 seconds. Add a keep-alive ping."

**Checkpoint:** Upload a messy Excel file. See multiple detected tables across sheets with correct boundaries, headers, and data previews.

---

### Module 4: "AI Enrichment" (15 min)

**Goal:** Add AI-powered insights using Foundation Model API.

**Prompt:**

```
Add AI enrichment to Exceliber using Foundation Model API.

When users click "AI Enrich" on a parsed workbook, the app should:
1. Summarize the entire workbook - its purpose, content overview, and key insights
2. Infer semantic column types for each table (email, currency, date, phone, URL,
   categorical, etc.)
3. Score data quality per table (completeness, consistency, uniqueness) with specific
   issues listed
4. Detect relationships between tables across sheets (foreign key candidates, shared
   columns)
5. Suggest meaningful names for detected tables based on their content

Stream enrichment progress via the existing SSE activity log so users see real-time
updates.

On the frontend, add:
- An "AI Enrich" button on the Smart Parse page
- An insights panel showing the workbook summary, purpose, and key findings
- A visual relationship graph (SVG) showing tables as nodes and relationships as edges
- Quality badges on each table (green/yellow/red) with expandable issue details
- Semantic type icons on column headers in table previews
```

**Iteration Examples:**
- "The quality scores are too generous. Flag any column with >5% nulls as an issue."
- "The relationship detection misses obvious foreign keys. Compare column names more aggressively."
- "The summary is too long. Keep it under 3 sentences."

**Checkpoint:** Click "AI Enrich" on an uploaded workbook. See the summary appear, quality badges update, and the relationship graph draw connections between tables.

---

### Module 5: "Load to Databricks" (15 min)

**Goal:** Let users load their detected tables into Unity Catalog Delta tables.

**Prompt:**

```
Add the ability to load detected tables into Unity Catalog Delta tables:

Backend:
- Catalog browser endpoints that list catalogs, schemas, tables, columns, and
  warehouses from the connected Databricks workspace
- A schema matching service with heuristic name similarity plus LLM-powered intelligent
  mapping that suggests source-to-target column mappings
- A Parquet export service that converts detected table regions to Parquet with proper
  type inference and Delta-safe column names
- A Delta load endpoint that uploads Parquet to a UC Volume, then executes CREATE TABLE
  or INSERT via SQL statement execution API
- A suggest-target endpoint that uses the LLM to recommend which UC table best matches

Frontend:
- "Load to Table" button on each detected table
- A modal dialog with steps: browse catalog to pick target, auto-match columns with AI,
  review and adjust the mapping, validate and load
- Success/failure status with row count confirmation
```

**Checkpoint:** Select a detected table, click "Load to Table", browse to a catalog/schema, see auto-matched columns, click Load, verify the data appears in the Delta table.

---

### Module 6: "Power Features" (20 min)

**Goal:** Add three advanced features. Use three separate prompts.

#### Prompt 6a - AI Edits

```
Add AI-powered data editing to detected tables in Exceliber.

Users should be able to:
- Click on a table and type a natural language instruction like "split the Name column
  into First Name and Last Name" or "convert all dates to YYYY-MM-DD format"
- See a diff preview showing before and after for each affected cell
- Accept individual suggestions or accept all at once
- Undo any edit with a toast notification showing what was undone
- See full edit history per table with rollback capability

The edit engine should generate pandas code from the AI instruction, execute it in a
sandbox, and return the diff.
```

#### Prompt 6b - Normalization

```
Add a multi-agent normalization pipeline for really messy workbooks where sheets have
inconsistent layouts across the same workbook.

The pipeline should:
- Analyze all sheets to identify structural patterns and group similar layouts
- Generate pandas normalization code for each pattern group
- Execute the transforms safely and validate outputs match expected schemas
- Show progress with phase indicators (Analyzing -> Planning -> Executing -> Validating)
- Display normalized output tables with the option to refine instructions
```

#### Prompt 6c - Combine & Transform

```
Add a Combine & Transform page (route: /transform) where users can:
- Upload multiple Excel files that become named DataFrames (df_0, df_1, etc.)
- Describe what they want in natural language via a prompt bar (e.g., "merge these
  files on customer ID and calculate total revenue per region")
- See AI-generated pandas code in a Monaco editor with syntax highlighting
- Run the code and see results in a data preview table
- Ask the AI to explain what the code does
- Refine the code with follow-up prompts
- Export results to a new Excel file
```

**Checkpoint:** Test each sub-feature with one operation end-to-end.

---

### Module 7: "Connectors & Admin" (10 min)

**Goal:** Add enterprise connectors and an admin settings page.

**Prompt:**

```
Add enterprise features to Exceliber:

A Connectors page (route: /connections) for managing data sources:
- Create, edit, and delete connections for SharePoint, SFTP, and Databricks Volumes
- Browse remote directories and download files into Smart Parse or Combine & Transform
- Test each connection before saving

An Admin page (route: /admin) with tabs:
- Databricks config: warehouse selection, default catalog and schema
- Source connections management
- AI Models: list available Foundation Model API models, set the default, test
  connectivity
- Lakebase: show connection health and database info

Also add:
- A History page (route: /history) showing all past upload jobs
- A connection health banner at the top of the app that polls /api/health every 10
  seconds
- An error boundary wrapping all routes for graceful crash recovery
```

**Checkpoint:** Full app with all routes working. Admin shows Lakebase as connected. Volumes are browsable from Connections.

---

### Module 8: "Review, Test & Iterate" (15 min)

**Goal:** Show the iterative refinement process and how to write tests.

This module is facilitator-led. Demonstrate these patterns:

**Pattern 1: Targeted Bug Fixes**
```
The file upload accepts files over 100MB which is too slow. Add a 50MB file size
limit with a friendly error message in the FileUploader component.
```

**Pattern 2: Adding Detection Layers**
```
The table detector misses some complex tables. Add LLM-powered boundary detection
as a third layer - send a compact encoding of the sheet to the LLM and ask it to
identify table regions.
```

**Pattern 3: Writing Tests**
```
Write pytest tests for the core services: excel parser, table detector, schema
matcher, and parquet exporter. Use temporary xlsx fixtures created with openpyxl.
Include edge cases like empty sheets, sheets with only one cell, and merged cell
headers.
```

**Pattern 4: Using @file for Targeted Edits**
```
@server/llm.py The summarize_workbook prompt is too verbose. Make it return a
3-sentence max summary focused on business purpose and data contents.
```

**Key Lessons:**
- Small, specific iteration prompts get better results than rewriting everything
- `@file` references focus Cursor on the right context
- Tests validate that your AI-generated code actually works
- Checkpoint after every change, not after batching three changes

---

## Act 3: "Ship It" (30 min)

### Deployment Demo (facilitator-led)

Walk through deploying Exceliber to Databricks Apps:

**Step 1: Build the frontend**
```bash
cd frontend && npm run build
```
This creates `frontend/dist/` with the production React build. The FastAPI app serves these files as static assets.

**Step 2: Deploy with DABs**
```bash
databricks bundle deploy -t dev
```
This pushes the code to the Databricks workspace using the `databricks.yml` config.

**Step 3: Run the app**
```bash
databricks bundle run exceliber -t dev
```
This starts the Databricks App. Open the URL printed in the output.

**Step 4: Verify end-to-end**
Upload an Excel file in the deployed app. Parse it, enrich it, load to Delta - everything should work exactly as it did locally.

---

### DevOps Best Practices

#### 1. Environment Configuration

**The `IS_DATABRICKS_APP` Pattern**

The app detects its runtime environment in `server/config.py`:
- When running on Databricks Apps: uses managed identity for auth, Lakebase env vars come from `app.yaml`
- When running locally: uses CLI profile auth, env vars come from `.env.local`

**Multi-Target DAB Config**

```yaml
# databricks.yml
targets:
  dev:
    default: true
    mode: development
  staging:
    mode: development
  production:
    mode: production
```

Deploy to any target: `databricks bundle deploy -t staging`

**Environment Variables**

| Where | What | Example |
|-------|------|---------|
| `app.yaml` | Production config | `PGHOST`, `SERVING_ENDPOINT` |
| `.env.local` | Local dev config | Same vars, pointing to dev resources |
| DAB targets | Per-environment overrides | Different workspace profiles |

#### 2. Secrets & Authentication

- **Never hardcode tokens.** Use Databricks Apps managed identity or workspace client.
- **Lakebase auth:** Token refresh loop in `db.py` using `generate_db_credential()`. Tokens expire after ~1 hour, so the loop refreshes every ~50 minutes.
- **Foundation Model API:** OAuth token via `get_oauth_token()` from the workspace client. The OpenAI-compatible SDK handles token injection.
- **Local development:** Databricks CLI profile auth (`databricks auth login`). The SDK reads `~/.databrickscfg` automatically.

#### 3. Frontend Deployment Strategy

- Build frontend into `frontend/dist/` and serve as static files from FastAPI
- **Do NOT gitignore `frontend/dist/`** - Databricks Apps needs these files at deploy time
- FastAPI mounts `/assets` for static resources and uses a catch-all route for SPA routing (serves `index.html` for all non-API paths)
- Vite dev server proxies `/api` to `localhost:8000` during development

#### 4. Database Migrations

The `init_schema()` function in `server/db.py` runs on every app startup:
- Uses `CREATE TABLE IF NOT EXISTS` for initial schema
- Uses `ALTER TABLE ADD COLUMN IF NOT EXISTS` for schema evolution
- Fully idempotent - safe to run repeatedly
- Falls back to demo mode (in-memory) when no database is configured

This pattern works well for single-instance apps. For multi-instance production apps, consider a dedicated migration tool like Alembic.

#### 5. Testing Strategy

| Test Type | What It Covers | How to Run |
|-----------|---------------|------------|
| Unit tests | Parser, detector, matcher, exporter | `pytest tests/ -v` |
| Code validation | Sandbox security (blocks dangerous imports) | `pytest tests/test_code_executor.py` |
| E2E normalization | Full pipeline against real Excel files | `pytest tests/test_normalize_e2e.py` |

Write tests alongside features, not after. The prompt "Write pytest tests for X" works well with Cursor.

#### 6. CI/CD Recommendations

While the current repo uses manual deployment, here's a recommended GitHub Actions setup:

**Branch Strategy:**
- Feature branches for development
- PR to `main` with required checks
- Auto-deploy `main` to dev target
- Manual promotion to staging and production

**Pipeline Stages:**
1. **Lint:** `ruff check server/ tests/` and TypeScript type-check
2. **Test:** `pytest tests/ -v`
3. **Build:** `cd frontend && npm run build`
4. **Deploy:** `databricks bundle deploy -t dev`

**Pre-Commit Hooks (recommended):**
- `ruff format` - Auto-format Python
- `ruff check` - Lint Python
- `npx tsc --noEmit` - TypeScript type-check

#### 7. Monitoring & Observability

- **Health endpoint:** `GET /api/health` checks Databricks auth, Lakebase connectivity, and LLM token validity. Cached for ~10 seconds.
- **Audit log:** Every user action is recorded in the Lakebase `audit_log` table.
- **Request logging:** `RequestLoggingMiddleware` logs method, path, status code, and duration for every API call.
- **Frontend health banner:** `ConnectionBanner` component polls `/api/health` every 10 seconds and shows degraded/disconnected state to users.

---

## Tips & Tricks for Vibe Coding

### Prompt Engineering Principles

1. **Describe capabilities, not implementation.**
   - Good: "Users should be able to drag-and-drop Excel files and see detected tables."
   - Avoid: "Create a function called `detectTables` that takes a `DataFrame` and returns a list of `DetectedTable` objects."

2. **Name your tech stack explicitly.**
   - Say "React 19, Vite, TailwindCSS v4, Zustand" so Cursor uses the right versions and patterns, not outdated ones.

3. **Reference skills by name.**
   - Saying "Using the databricks-apps skill" activates specialized knowledge about app.yaml, Lakebase, and Foundation Model API patterns.

4. **Use Cursor rules for standards.**
   - Rules in `.cursor/rules/` are automatically loaded. They enforce coding conventions, import ordering, and module boundaries without you having to mention them in every prompt.

5. **Iterate with small, specific prompts.**
   - "The quality scores are too generous" is better than re-prompting the whole AI enrichment feature. Point Cursor at the specific file with `@server/llm.py`.

6. **Checkpoint after every module.**
   - Test before moving on. Stacking three features before checking creates compounding errors that are hard to debug.

7. **Let the AI make decisions you don't care about.**
   - If you don't have a preference for how async handlers are structured, don't specify it. Save your specificity for things that matter.

8. **Be specific when you DO care.**
   - "Use GridGulp for table detection" or "Use SSE, not WebSockets" when you have a preference.

9. **Use brainstorming before building.**
   - The `/brainstorming` skill prevents premature coding and forces good design.

10. **Use @file references for targeted edits.**
    - `@server/llm.py make the summarize prompt more concise` focuses Cursor on the right file.

### Common Gotchas

| Issue | Cause | Fix |
|-------|-------|-----|
| Cursor generates one huge file | No module boundaries specified | Ask it to split per the repo structure rules |
| API returns inconsistent formats | No envelope convention | Remind about `{ data, error, metadata }` pattern |
| SSE activity log doesn't connect | CORS or EventSource URL wrong | Check CORS middleware allows the frontend origin |
| Lakebase connection dies after 1hr | Token not refreshed | Ensure the token refresh loop is running in `db.py` |
| Deployed app serves stale frontend | Forgot to rebuild | Always `npm run build` before `databricks bundle deploy` |
| LLM calls fail on Databricks Apps | Wrong auth path | Check `IS_DATABRICKS_APP` uses managed identity, not CLI token |
| Table detection misses regions | Heuristic too conservative | Add LLM-powered boundary detection as a fallback layer |

### The Vibe Coding Mindset

- **You are the architect, not the coder.** Your job is to describe what the system should do and how the pieces fit together. The AI writes the implementation.
- **Prompt, verify, iterate.** The loop is: describe a capability -> check if it works -> refine what's wrong. Each cycle takes minutes, not hours.
- **Skills are your leverage.** Every skill you activate is hundreds of lines of specialized context that makes the AI dramatically better at that specific task.
- **Rules are your guardrails.** Cursor rules enforce your standards across every prompt without you having to repeat yourself.
- **Good enough, then better.** Get the feature working first, then iterate on quality. Don't try to get it perfect on the first prompt.

---

## Appendix: Cursor Rules Templates

Participants should set up these two rules before starting Module 2. Copy these into your project's `.cursor/rules/` directory.

### `repo-structure.mdc`

Defines the monorepo layout, file naming conventions, module boundaries, and import ordering for both Python and TypeScript. Ensures Cursor creates files in the right places with the right patterns.

### `coding-standards.mdc`

Defines Python coding standards (PEP 8, type hints, Pydantic patterns, async route handlers), TypeScript standards (strict mode, functional components, Zustand stores, TailwindCSS), and shared conventions (no `any` types, JSON envelope, UTC timestamps).

These rules are automatically loaded by Cursor for every prompt, enforcing consistency without explicit reminders.
