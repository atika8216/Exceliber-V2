# Excel Pipeline Optimization Design Spec

**Date:** 2026-03-30
**Status:** Approved
**Goal:** Improve Exceliber v2's Excel processing pipeline for better accuracy (multi-table, merged cells, mixed content) and speed (40-60% parse time reduction).

## Problem Statement

The current 4-layer detection pipeline has two core issues:

1. **Speed:** Each parse job opens the same workbook 3-5 times across `excel_parser.py`, `cell_features.py`, `sheet_encoder.py`, and `table_detector.py`. For large files (50+ sheets, 10K+ rows), this I/O overhead dominates parse time.

2. **Accuracy:** The heuristic detector (`_detect_heuristic` in `table_detector.py`) relies only on empty-row splitting to find table boundaries. This misses:
   - Multiple tables on one sheet separated by metadata rows
   - Hierarchical headers with merged cells spanning multiple rows/columns
   - Mixed content (tables + notes + charts interleaved)

## Architecture: Before and After

### Current Flow

```
Upload -> parse_workbook(openpyxl open #1)
       -> detect_tables(openpyxl open #2 via GridGulp + #3 via heuristic)
       -> extract_cell_features(openpyxl open #4, non-read-only)
       -> encode_sheet(openpyxl open #5, non-read-only)
       -> LLM detect_table_boundaries
       -> merge_heuristic_with_llm
       -> hydrate_table_preview(openpyxl open #6)
```

### Optimized Flow

```
Upload -> WorkbookCache.open(file_path)  [ONE open, non-read-only]
       -> parse_workbook(cache)
       -> detect_tables(cache)
            -> GridGulp (unchanged)
            -> _detect_formatting_aware(cache, cell_features_light)  [NEW]
            -> _detect_heuristic(cache)  [fallback]
       -> extract_cell_features(cache)
       -> encode_sheet_compressed(cache)  [NEW: SheetCompressor]
       -> LLM detect_table_boundaries  [same prompts, fewer tokens]
       -> merge_heuristic_with_llm
       -> vision_fallback(if confidence < 0.6)  [NEW]
       -> hydrate_table_preview(cache)
       -> WorkbookCache.close()
```

## Workstream Details

### A. WorkbookCache

**New file:** `server/services/workbook_cache.py`

```python
class WorkbookCache:
    def __init__(self, file_path: str):
        self.file_path = file_path
        self._wb = None  # openpyxl Workbook (non-read-only, data_only=True)
        self._sheet_grids: dict[str, list[list]] = {}  # cached value grids
        self._merged_maps: dict[str, dict] = {}  # cached merge info

    def open(self) -> None: ...
    def close(self) -> None: ...
    def get_workbook(self) -> Workbook: ...
    def get_sheet(self, name: str) -> Worksheet: ...
    def get_sheet_names(self) -> list[str]: ...
    def get_values_grid(self, sheet_name: str, ...) -> list[list]: ...
    def get_merged_map(self, sheet_name: str) -> dict: ...

    def __enter__(self): ...
    def __exit__(self, ...): ...
```

All existing service functions gain an optional `wb_cache: WorkbookCache | None = None` parameter. When provided, they use the cache instead of opening a new workbook. When `None`, they fall back to current behavior (backwards compatible).

### B. Formatting-Aware Heuristic Detector

**Modified file:** `server/services/table_detector.py`

New `_detect_formatting_aware()` method that uses lightweight cell features:

- **Border regions:** Contiguous cells with borders form candidate table regions
- **Bold/size breaks:** Rows with bold + large font (>14pt) or wide merges = section headers, not data
- **Color transitions:** Background color changes between adjacent rows signal table boundaries
- **Merge patterns:** Merged cells spanning 3+ columns above non-merged rows = hierarchical header
- **Confidence scoring:** Each region scored 0.0-1.0 based on signal agreement

**New in `cell_features.py`:** `extract_cell_features_light()` -- extracts only bold, border, merge, bg_color (4 features vs 30+). ~5x faster than full extraction.

**Detection chain update:**
```
GridGulp -> formatting_aware (with confidence) -> heuristic (fallback)
```

### C. SheetCompressor Encoding

**Modified file:** `server/services/sheet_encoder.py`

New `encode_sheet_compressed()` implementing three SpreadsheetLLM compression modules:

1. **Structural-anchor compression:** Identify anchor rows (headers, section breaks, format changes). Keep anchors + first/last data row + rows where type/format changes. Drop homogeneous interior rows.

2. **Inverse index translation:** Map repeated column values to address ranges:
   ```
   INV: "USD" -> C5:C500 | "Active" -> D5,D8,D12:D50
   ```

3. **Data-format aggregation:** Encode column types once with samples:
   ```
   COLS: A=text(name,max=40) B=currency(USD) C=date(YYYY-MM-DD) D=int(0-99999)
   SAMPLE_R5: John Smith | $1,234.56 | 2024-01-15 | 42
   ```

**Target:** Reduce encoding from ~4K tokens to <2K tokens while preserving structural information for LLM table detection.

### D. Vision Fallback

**Modified file:** `server/services/sheet_renderer.py`

Implement `render_sheet_to_image()` using Pillow:
- Draw grid with cell values, formatting (bold, colors, borders)
- Render at ~1200px width for vision model readability
- Return base64-encoded PNG

**Trigger condition:** When formatting-aware detection confidence < 0.6 AND `USE_VISION_TABLE_DETECTION` is enabled.

Wire into existing `vision_detect_tables()` in `llm.py` and `merge_detection_results()` in `sheet_renderer.py`.

## File Ownership (Parallel Safety)

| Workstream | Primary files (exclusive) | Shared files (additive) |
|------------|--------------------------|------------------------|
| A: WorkbookCache | `workbook_cache.py` (new) | `excel_parser.py`, `cell_features.py`, `sheet_encoder.py`, `table_detector.py` (add `wb_cache` param) |
| B: Formatting Heuristic | `table_detector.py` (new method) | `cell_features.py` (new `_light` fn) |
| C: SheetCompressor | `sheet_encoder.py` (new method) | none |
| D: Vision Fallback | `sheet_renderer.py`, `llm.py` | none |

Shared file changes are additive (new params, new functions) and merge without conflict.

## What We Are NOT Changing

- LLM prompts and system messages
- Frontend components or API contract
- Job/DetectedTable/SheetInfo Pydantic models (DetectedTable already has `confidence` field)
- Normalize/transform pipeline
- Export pipeline
- Route structure or middleware
