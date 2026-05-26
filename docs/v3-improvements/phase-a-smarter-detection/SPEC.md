# Phase A: Smarter Structure Parsing

**Status:** Implemented  
**Toggle:** "Enhanced Detection v2" in Settings > AI Models  
**Depends on:** Nothing (foundation phase)  
**Goal:** Improve table detection accuracy and LLM prompt efficiency using research-backed techniques while keeping existing detection as the default fallback.

---

## 1. Problem Statement

The current detection pipeline (GridGulp + formatting-aware + heuristic + LLM classification) works well for simple-to-moderate sheets but has known limitations:

- **Token bloat**: Large sheets (391x46) produce 16K+ tokens in the encoded representation, approaching context limits and degrading LLM accuracy
- **One-shot prompting**: The entire encoded sheet is sent in a single LLM call — no iterative evidence gathering for cross-sheet or multi-region reasoning
- **Limited cell features**: ~15 signals per cell vs. 40+ in state-of-the-art systems (LlamaSheets, TableSense)
- **No structural anchoring**: The encoder treats all rows/columns equally rather than preserving boundary-relevant regions

## 2. Solution Overview

Five improvements, each independently useful, composable, and toggled as a group:

```
┌─────────────────────────────────────────────────────────┐
│                 Enhanced Detection v2                     │
│                                                          │
│  ┌──────────────┐  ┌──────────────┐  ┌───────────────┐  │
│  │ 1. Anchor    │  │ 2. Inverted  │  │ 3. Enriched   │  │
│  │ Compression  │──▶│ Index Enc.   │──▶│ Cell Features │  │
│  │              │  │              │  │ (40+)         │  │
│  └──────────────┘  └──────────────┘  └───────┬───────┘  │
│                                              │          │
│  ┌──────────────┐  ┌──────────────┐          │          │
│  │ 4. Chunk     │◀─│ 5. Vision    │          │          │
│  │ Retriever    │  │ Auxiliary    │◀─────────┘          │
│  │ (BRTR-style) │  │ (opt-in)    │                     │
│  └──────────────┘  └──────────────┘                     │
└─────────────────────────────────────────────────────────┘
```

## 3. Component Details

### 3.1 Anchor-Based Compression

**Source:** SpreadsheetLLM SheetCompressor Module 1 (arXiv:2407.09025)

**What it does:** Identifies "structural anchors" — rows and columns at likely table boundaries (heterogeneous content transitions) — and keeps a k-cell neighborhood around each. Homogeneous bulk rows/columns far from any anchor are dropped. Coordinates are remapped to a continuous smaller grid.

**Implementation:**
- New function `find_structural_anchors(grid, k=3)` in `lib/excel/encoder.py`
- A row/column is an anchor if its content-type distribution differs significantly from its neighbors (e.g., text-to-number transition, empty-to-filled)
- Keep k=3 rows/cols around each anchor; drop the rest
- Remap coordinates for the compressed grid

**Expected impact:** ~75% row/column reduction on large sheets (SpreadsheetLLM reports keeping ~97% of boundary-relevant content)

**File changes:**
- `lib/excel/encoder.py` — add `find_structural_anchors()`, `anchor_compress_grid()`
- `server/services/sheet_encoder.py` — call anchor compression when toggle is ON

### 3.2 Inverted-Index Encoding

**Source:** SpreadsheetLLM SheetCompressor Module 2

**What it does:** Instead of row-major serialization where repeated values appear many times, creates a `value → [addresses]` dictionary. Empty cells are omitted entirely. This is lossless.

**Implementation:**
- New function `encode_inverted_index(grid)` returns a compact JSON dict: `{"Revenue": ["B2", "B15", "B28"], "2024": ["C1:F1"], ...}`
- Merge adjacent same-value cells into range notation (e.g., `C1:F1`)
- Skip empty cells entirely

**Expected impact:** 4x additional compression on top of anchor compression (SpreadsheetLLM: 4.41x → 14.91x with inverted index)

**File changes:**
- `lib/excel/encoder.py` — add `encode_inverted_index()`
- `server/services/sheet_encoder.py` — new encoding mode `"v2_anchored"` alongside existing `"sampled"` and `"compressed"`

### 3.3 Enriched Cell Features (40+)

**Source:** LlamaSheets, TableSense (arXiv:2106.13500)

**Current state:** `cell_features.py` extracts ~15 signals: font bold, font size, border presence, fill color, merge range, number format, cell value, data type, row, column.

**New features to add (reaching 40+):**

| Category | New Features |
|----------|-------------|
| **Position** | `is_first_row`, `is_first_col`, `is_last_row`, `is_last_col`, `relative_row_pct`, `relative_col_pct` |
| **Neighbor** | `above_is_empty`, `below_is_empty`, `left_is_empty`, `right_is_empty`, `above_type_differs`, `left_type_differs` |
| **Formatting cluster** | `format_group_id` (cells with identical bold+fill+border+alignment get same ID), `is_header_like` (bold + non-numeric + first-row-ish) |
| **Data type** | `is_date_like`, `is_percentage`, `is_currency`, `is_integer`, `is_float`, `is_formula`, `is_boolean` |
| **Semantic hints** | `is_total_row` (contains "total"/"sum"/"subtotal"), `is_label_cell` (text in otherwise numeric column), `is_unit_cell` (contains "%", "$", "USD", "kg") |
| **Density** | `row_fill_ratio` (fraction of non-empty cells in this row), `col_fill_ratio` |

**Implementation:**
- Extend `extract_cell_features()` in `lib/excel/cell_features.py` to compute all new signals
- Add `extract_cell_features_v2()` that returns the full 40+ dict
- Existing `extract_cell_features()` unchanged for backward compat

**File changes:**
- `lib/excel/cell_features.py` — add `extract_cell_features_v2()`
- `server/services/cell_features.py` — delegate to v2 when toggle ON

### 3.4 Chunk Retriever (BRTR-style)

**Source:** BRTR (arXiv:2603.06503), FRTR (arXiv:2601.08741)

**What it does:** For large workbooks (>200 rows or >10 columns), instead of sending the entire sheet to the LLM, chunk it into row-blocks, column-blocks, and rectangular windows. Use hybrid BM25 + embedding retrieval to find the most relevant chunks for a given task (detection, Q&A, normalization).

**Implementation:**
- New service: `server/services/chunk_retriever.py`
- `chunk_sheet(grid, features)` → list of `SheetChunk(type, sheet, row_range, col_range, text, embedding)`
- Chunk types: `row_block` (10-row windows), `col_block` (5-col windows), `region` (detected table + context)
- `retrieve_chunks(query, chunks, top_k=10)` → ranked list using BM25 + cosine similarity with Reciprocal Rank Fusion (RRF, k=60)
- BM25 over chunk text; embedding via Databricks FMAPI embedding endpoint (or fallback to TF-IDF)

**Activation threshold:** Only used when sheet has >200 rows or >10 columns. Below that, full-sheet encoding is fine.

**File changes:**
- New: `server/services/chunk_retriever.py`
- New: `lib/data/chunk_utils.py` (reusable chunking logic)
- `server/routes/parse.py` — use retriever when toggle ON and sheet exceeds threshold

### 3.5 Vision Auxiliary

**Source:** Microsoft VLMs for Spreadsheets (arXiv:2405.16234)

**What it does:** For sheets where text-only detection has low confidence (<0.7), render a screenshot and send to a multimodal LLM as supplementary evidence. Uses boundary-decoding trick: ask LLM to identify boundary cell values, then map back to coordinates deterministically.

**Current state:** `sheet_renderer.py` already has `render_sheet_to_html()` and `should_use_vision()`. This extends it with the boundary-decoding post-processing.

**Implementation:**
- Add `decode_vision_boundaries(vision_response, grid)` to `server/services/sheet_renderer.py`
- Instead of asking the LLM for "A1:D10" coordinates directly (error-prone), ask for the text content of cells at the four corners of each table
- Map corner values back to `(row, col)` using grid search — deterministic and accurate

**File changes:**
- `server/services/sheet_renderer.py` — add `decode_vision_boundaries()`
- `lib/excel/renderer.py` — add reusable `map_values_to_coordinates()`

## 4. Toggle Behavior

**Setting key:** `enhanced_detection_v2` (boolean, default: `false`)

**When OFF:**
- All existing code paths execute unchanged
- `sheet_encoder.py` uses current `encode_sheet_sampled()` / `encode_sheet_compressed()`
- `cell_features.py` uses current `extract_cell_features()`
- No chunk retrieval
- Vision path unchanged

**When ON:**
- `sheet_encoder.py` uses new `encode_v2_anchored()` (anchor + inverted index)
- `cell_features.py` uses `extract_cell_features_v2()` (40+ signals)
- Chunk retriever activates for sheets above threshold
- Vision auxiliary uses boundary-decoding post-processing
- Detection pipeline merges v2 signals into existing ensemble

**Toggle location:** Settings > AI Models tab, new "Detection" section

## 5. Testing Strategy

- Unit tests for each new function in `tests/lib/`
- Integration test: run benchmark file (`PE_SCG_MTP_2_MOCKUP_v5.xlsx`) with toggle ON vs OFF, compare detection F1
- Token count comparison: measure tokens before/after anchor compression
- Regression: ensure toggle OFF produces identical results to current behavior

## 6. Success Metrics

| Metric | Current | Target |
|--------|---------|--------|
| Token count (391x46 sheet) | ~17K | <5K |
| Detection F1 (benchmark file) | Baseline | +10% |
| Parse latency (4-sheet workbook) | ~64s | <50s |
| LLM calls per enhance | 32 | <20 (fewer redundant) |

## 7. Files Changed (Summary)

| File | Change |
|------|--------|
| `lib/excel/encoder.py` | Add anchor compression, inverted index |
| `lib/excel/cell_features.py` | Add `extract_cell_features_v2()` |
| `lib/excel/renderer.py` | Add `map_values_to_coordinates()` |
| `lib/data/chunk_utils.py` | **New**: chunking logic |
| `server/services/sheet_encoder.py` | Use v2 encoding when toggle ON |
| `server/services/cell_features.py` | Delegate to v2 features when toggle ON |
| `server/services/chunk_retriever.py` | **New**: BRTR-style retriever |
| `server/services/sheet_renderer.py` | Add boundary-decoding |
| `server/routes/parse.py` | Gate on toggle |
| `server/routes/settings.py` | Expose toggle |
| Frontend Settings page | Toggle switch UI |
| Frontend SmartParse page | Detection mode badge |
