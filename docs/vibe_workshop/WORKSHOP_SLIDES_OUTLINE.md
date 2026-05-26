# Exceliber Vibe Coding Workshop - Slides Outline

Slide-by-slide outline for the facilitator presentation. Each slide has a title, key content, and speaker notes.

---

## Opening (2 slides)

### Slide 1: Title Slide

**Title:** Build an AI-Powered Databricks App with Vibe Coding
**Subtitle:** From architecture to deployment in 8 prompts
**Visual:** Exceliber logo or screenshot of the finished app

### Slide 2: What We'll Build Today

**Content:**
- Exceliber: AI-Powered Excel Intelligence Platform
- Upload messy Excel -> Detect tables -> AI enrichment -> Load to Delta
- Full-stack: React + FastAPI + Lakebase + Foundation Model API
- Deployed as a Databricks App

**Speaker Notes:** Set expectations. This is a real production app, not a toy demo. By the end, participants will have the exact prompts to rebuild it.

---

## Act 1: The Destination (3 slides)

### Slide 3: Live Demo - Upload & Parse

**Content:** Live demo screenshot or screen share
**Demo Flow:** Drag Excel file -> Watch SSE activity stream -> See detected tables appear

**Speaker Notes:** Upload `PE_SCG_MTP_2_MOCKUP_v5.xlsx` or similar messy file. Point out: multi-table sheets, merged cells handled correctly, real-time progress via SSE.

### Slide 4: Live Demo - AI Enrich & Load

**Content:** Live demo screenshot
**Demo Flow:** Click AI Enrich -> Show insights panel + relationship graph -> Click Load to Table -> Browse catalog -> Auto-match columns -> Load

**Speaker Notes:** Emphasize the AI capabilities: workbook summary, semantic types, quality scores, relationship detection. Then show the full Delta load flow.

### Slide 5: Live Demo - Combine & Transform

**Content:** Live demo screenshot
**Demo Flow:** Upload 2 files -> Type natural language prompt -> AI generates pandas code -> Run -> Preview results

**Speaker Notes:** This is the "wow" feature. Natural language to working code. Show explain and refine flow.

---

## The Vibe Coding Approach (3 slides)

### Slide 6: What Is Vibe Coding?

**Content:**
- You are the **architect**, not the coder
- Describe **capabilities**, not implementation
- Leverage **skills** for specialized knowledge
- Use **rules** for consistent standards
- Loop: **Prompt -> Verify -> Iterate**

**Speaker Notes:** This isn't "let AI write random code." It's a disciplined approach: design first, describe capabilities, verify results, iterate on specifics.

### Slide 7: Your Toolkit

**Content:**
- **Cursor Agent Mode** - AI that can read, write, and run code
- **Skills** - Specialized knowledge packs (databricks-apps, databricks-lakebase, brainstorming)
- **Rules** - `.cursor/rules/` files that enforce standards on every prompt
- **@file References** - Point the AI at specific files for targeted edits
- **MCPs** - External tool integrations (Databricks CLI, etc.)

**Speaker Notes:** Quick tour of each tool. Show where skills live, how rules are loaded, what @file does.

### Slide 8: The 8 Modules

**Content:** Visual timeline or numbered list:
1. Design the App (brainstorming)
2. Scaffold & Connect (project setup)
3. Upload & Detect (core feature)
4. AI Enrichment (LLM insights)
5. Load to Databricks (Delta export)
6. Power Features (edits, normalization, transform)
7. Connectors & Admin (enterprise)
8. Review, Test & Iterate (refinement)

**Speaker Notes:** Each module is one prompt. We'll go through them in order. Reference the WORKSHOP_CURRICULUM.md for the exact prompt text.

---

## Module Transitions (8 slides, one per module)

### Slide 9: Module 1 - "Design the App"

**Content:**
- Use `/brainstorming` skill before any code
- Describe the full vision: capabilities, tech stack, constraints
- The skill asks clarifying questions, proposes approaches, presents design
- Output: A written design spec

**Key Prompt Excerpt:**
> "I want to build a Databricks App called Exceliber - an AI-Powered Excel Intelligence Platform..."

**Speaker Notes:** Demo the brainstorming dialogue. Show how it asks questions, proposes options, and gets approval before any code.

### Slide 10: Module 2 - "Scaffold & Connect"

**Content:**
- Reference `databricks-apps` and `databricks-lakebase` skills by name
- Describe the project structure, not file-by-file details
- Skills handle: app.yaml, databricks.yml, Lakebase pool, FMAPI client, middleware

**Key Tip:** "Mentioning skills by name activates specialized knowledge."

**Checkpoint:** `uvicorn app:app` starts. `/api/health` returns green.

### Slide 11: Module 3 - "Upload & Detect"

**Content:**
- Describe the user flow: drag file -> parse -> see tables
- Mention specific libraries when you have a preference (openpyxl, GridGulp)
- Let AI decide async patterns, error handling, data structures

**Key Tip:** "Describe the data flow, not the implementation."

**Checkpoint:** Upload Excel file, see detected tables with correct boundaries.

### Slide 12: Module 4 - "AI Enrichment"

**Content:**
- Describe what enrichment DOES, not how it works internally
- Five capabilities: summarize, semantic types, quality, relationships, naming
- Frontend: insights panel, relationship graph, quality badges

**Key Tip:** "The AI writes the LLM prompts for you. Iterate on the RESULTS, not the code."

**Checkpoint:** Click "AI Enrich", see summary + quality badges + relationship graph.

### Slide 13: Module 5 - "Load to Databricks"

**Content:**
- Catalog browsing + schema matching + Parquet export + Delta load
- AI suggests column mappings
- Full end-to-end: detected table -> Unity Catalog Delta table

**Key Tip:** "Let the AI figure out the SQL statement execution API details."

**Checkpoint:** Load a table to Delta, verify data in Databricks.

### Slide 14: Module 6 - "Power Features"

**Content:**
- Three separate prompts for three features
- AI Edits: natural language data transforms with undo
- Normalization: multi-agent pipeline for inconsistent layouts
- Combine & Transform: NL to pandas code with Monaco editor

**Key Tip:** "Break complex features into separate prompts. Don't overload one prompt."

### Slide 15: Module 7 - "Connectors & Admin"

**Content:**
- Enterprise data source connectors (SharePoint, SFTP, Volumes)
- Admin settings with tabs
- Health monitoring banner
- History page for past jobs

**Key Tip:** "Enterprise features are the glue. Describe them together."

### Slide 16: Module 8 - "Review, Test & Iterate"

**Content:**
- Small, specific iteration prompts beat large rewrites
- Use `@file` to point at specific files
- Write tests alongside features: "Write pytest tests for X"
- Common iteration patterns: bug fixes, adding layers, tightening prompts

**Key Tip:** "Prompt, verify, iterate. Every cycle is minutes, not hours."

---

## Act 3: Ship It (4 slides)

### Slide 17: Deployment Demo

**Content:**
- Step 1: `cd frontend && npm run build`
- Step 2: `databricks bundle deploy -t dev`
- Step 3: `databricks bundle run exceliber -t dev`
- Step 4: Open the URL, upload a file, verify it works

**Speaker Notes:** Live demo. Show each step. Emphasize how simple deployment is with DABs.

### Slide 18: DevOps Best Practices

**Content:**
- **Environment config:** `app.yaml` for prod, `.env.local` for dev, `IS_DATABRICKS_APP` pattern
- **Secrets:** Never hardcode. Managed identity on Apps, CLI profile locally
- **Frontend:** Build to `dist/`, serve from FastAPI, don't gitignore `dist/`
- **Migrations:** Idempotent `init_schema()` on every startup
- **Monitoring:** `/api/health`, audit log, request logging middleware

**Speaker Notes:** Walk through each practice with concrete examples from Exceliber code.

### Slide 19: CI/CD Recommendations

**Content:**
- Branch strategy: feature branches -> PR -> main -> auto-deploy dev
- Pipeline: Lint (ruff) -> Test (pytest) -> Build (npm) -> Deploy (bundle)
- Pre-commit hooks: ruff format, ruff check, TypeScript type-check
- Multi-target: dev / staging / production in databricks.yml

**Speaker Notes:** This isn't set up in the repo yet - it's a recommendation for production readiness.

### Slide 20: The Vibe Coding Mindset (Recap)

**Content:**
1. Start with design (`/brainstorming`), not code
2. Describe capabilities, not implementation
3. Reference skills and rules for leverage
4. Checkpoint after every module
5. Iterate with small, specific prompts
6. You are the architect. The AI is the builder.

**Speaker Notes:** Reinforce the core principles. These transfer to any project, not just Exceliber.

---

## Closing (2 slides)

### Slide 21: Resources

**Content:**
- Workshop curriculum: `docs/WORKSHOP_CURRICULUM.md` (full prompt playbook)
- Architecture doc: `docs/ARCHITECTURE.md`
- Product brief: `docs/PRODUCT_BRIEF.md`
- Cursor rules templates: `.cursor/rules/`
- Sample Excel file: `testing_file/PE_SCG_MTP_2_MOCKUP_v5.xlsx`

### Slide 22: Q&A

**Content:** Open discussion
**Speaker Notes:** Common questions to prepare for:
- "How do you handle when the AI generates wrong code?" -> Iterate with specific feedback, use @file
- "How long did the real app take?" -> Share your experience
- "Does this work with other IDEs?" -> Skills and rules are Cursor-specific, but the prompting approach transfers
- "What about testing?" -> Module 8 covers this. Tests validate AI-generated code.
- "Can I use this for non-Databricks apps?" -> The prompting approach works for any stack. The Databricks skills are specific to this platform.
