# Phase A Implementation Plan: Smarter Structure Parsing

## Stitch Mockup

- **Settings Toggle Screen**: `1b9fea68b6b74ada8931f23588e65417` in Stitch project "Smart Parse"
  - Shows Detection / Q&A / Enterprise toggle switches with NEW badges

## Implementation Order

Work proceeds bottom-up: library layer first, then server services, then routes, then frontend.

### Step 1: Anchor-Based Compression (lib layer)

**Files:**
- `lib/excel/encoder.py`

**Tasks:**
1. Add `find_structural_anchors(grid: list[list], k: int = 3) -> set[int]`
   - Iterate rows/columns, compute content-type histogram per row/col
   - Mark as anchor if chi-squared divergence from neighbor > threshold
   - Return set of anchor row/column indices
2. Add `anchor_compress_grid(grid, anchors, k=3) -> tuple[list[list], dict]`
   - Keep k rows/cols around each anchor, drop the rest
   - Return compressed grid + coordinate remap dict
3. Unit tests in `tests/lib/test_encoder.py`
   - Test with a 100-row grid with 3 tables: verify anchors found at boundaries
   - Test empty grid, single-cell grid
   - Test coordinate remapping round-trip

### Step 2: Inverted-Index Encoding (lib layer)

**Files:**
- `lib/excel/encoder.py`

**Tasks:**
1. Add `encode_inverted_index(grid: list[list]) -> str`
   - Build value -> address-list dict
   - Merge adjacent same-value cells into range notation (e.g., "Revenue" -> ["B2", "B15:B28"])
   - Skip empty cells
   - Return compact JSON string
2. Add `encode_v2(grid, features=None) -> str` composite function
   - Chain: anchor_compress -> inverted_index encode
   - Measure and log token count
3. Unit tests:
   - Known grid → known inverted index output
   - Verify token count < original row-major encoding
   - Verify lossless: can reconstruct grid from inverted index + remap

### Step 3: Enriched Cell Features (lib layer)

**Files:**
- `lib/excel/cell_features.py`

**Tasks:**
1. Add helper functions for new feature categories:
   - `_position_features(row, col, max_row, max_col) -> dict`
   - `_neighbor_features(grid, row, col) -> dict`
   - `_formatting_cluster(cell, all_cells) -> dict`
   - `_data_type_features(value, number_format) -> dict`
   - `_semantic_hints(value) -> dict`
   - `_density_features(grid, row, col) -> dict`
2. Add `extract_cell_features_v2(cell, grid, row, col, max_row, max_col) -> dict`
   - Calls existing `extract_cell_features()` + all new helpers
   - Returns 40+ feature dict
3. Unit tests in `tests/lib/test_cell_features.py`:
   - Test each feature category independently
   - Test full v2 extraction on a mock cell
   - Verify v1 output unchanged

### Step 4: Server Integration — Encoder & Features

**Files:**
- `server/services/sheet_encoder.py`
- `server/services/cell_features.py`
- `server/config.py`

**Tasks:**
1. Add setting lookup: `get_setting("enhanced_detection_v2", default=False)`
2. In `sheet_encoder.py`: add `encode_sheet_v2()` that uses anchor compression + inverted index
3. Gate: if toggle ON, use `encode_sheet_v2()`; if OFF, existing `encode_sheet_sampled()`
4. In `cell_features.py`: delegate to `extract_cell_features_v2()` when toggle ON

### Step 5: Chunk Retriever (new service)

**Files:**
- `lib/data/chunk_utils.py` (new)
- `server/services/chunk_retriever.py` (new)

**Tasks:**
1. In `lib/data/chunk_utils.py`:
   - `chunk_by_rows(grid, window=10, overlap=2) -> list[Chunk]`
   - `chunk_by_cols(grid, window=5, overlap=1) -> list[Chunk]`
   - `chunk_by_region(grid, regions) -> list[Chunk]`
   - `Chunk` dataclass: `type, sheet, row_range, col_range, text`
2. In `server/services/chunk_retriever.py`:
   - `async def retrieve_chunks(query, chunks, top_k=10) -> list[ScoredChunk]`
   - BM25 scoring via rank_bm25 library
   - Optional: embedding via FMAPI `/serving-endpoints/databricks-bge-large-en/invocations`
   - RRF fusion: `1 / (k + rank_bm25) + 1 / (k + rank_embed)` with k=60
3. Activation: only for sheets with >200 rows or >10 columns
4. Unit tests + integration test with benchmark file

### Step 6: Vision Auxiliary Improvement

**Files:**
- `server/services/sheet_renderer.py`
- `lib/excel/renderer.py`

**Tasks:**
1. Add `decode_vision_boundaries(vision_response: str, grid: list[list]) -> list[TableRegion]`
   - Parse LLM output for corner cell values (not coordinates)
   - Map values to (row, col) via grid search
   - Return detected table regions
2. Add `map_values_to_coordinates(grid, values) -> list[tuple[int,int]]` in lib
3. Integration: when confidence < 0.7 and toggle ON, use boundary-decoding post-processing

### Step 7: Frontend Toggle

**Files:**
- `frontend/src/components/SettingsPage.tsx` (or equivalent)
- `frontend/src/api/client.ts`

**Tasks:**
1. Add "Detection" section to Settings page
2. Toggle switch for "Enhanced Detection v2" with description
3. Wire to `PUT /api/settings` endpoint
4. Add detection mode badge on Smart Parse page showing "v2" when active

### Step 8: Integration Testing & Benchmarking

**Tasks:**
1. Run benchmark file (`PE_SCG_MTP_2_MOCKUP_v5.xlsx`) with toggle ON and OFF
2. Compare: detection F1, token count, LLM call count, latency
3. Document results in `docs/v3-improvements/phase-a-smarter-detection/BENCHMARK_RESULTS.md`

## Dependencies

- `rank_bm25` Python package (for BM25 scoring in chunk retriever)
- No other new external dependencies

## Estimated Effort

| Step | Effort |
|------|--------|
| 1-3 (lib layer) | 2-3 days |
| 4 (server integration) | 1 day |
| 5 (chunk retriever) | 2 days |
| 6 (vision improvement) | 1 day |
| 7 (frontend toggle) | 0.5 day |
| 8 (testing & benchmark) | 1 day |
| **Total** | **~8 days** |
