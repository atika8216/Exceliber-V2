# Exceliber Reusable Library (`lib/`)

Standalone, copy-paste-friendly Python utilities extracted from the Exceliber v2
application. Every module in this folder is **self-contained** — it depends only
on other `lib/` modules and standard third-party packages (openpyxl, pandas,
pyarrow, numpy). Nothing imports from `server/`.

## Quick Start

```python
# Add the project root to PYTHONPATH (or install as editable package)
import sys; sys.path.insert(0, "/path/to/exceliber-v2")

from lib.excel import parse_workbook, extract_cell_features, encode_sheet_compressed
from lib.data import sanitize_column_names, infer_and_coerce_types, export_dataframe_to_parquet
from lib.detection import score_sheet_complexity
from lib.transform import validate_code
```

## Package Structure

```
lib/
├── __init__.py
├── README.md               ← you are here
├── common/                 ← General-purpose utilities
│   ├── cache.py            Thread-safe LRU+TTL cache
│   ├── model_router.py     Complexity-based LLM model tier selection
│   └── string_utils.py     Fuzzy string matching (normalize, similarity)
├── data/                   ← Data engineering
│   ├── column_utils.py     Header dedup, Delta Lake column sanitization
│   ├── data_quality.py     Rule-based quality analysis (nulls, types, outliers)
│   ├── parquet_utils.py    DataFrame → Parquet export with type inference
│   ├── schema_matcher.py   Levenshtein, name similarity, type compatibility
│   └── type_inference.py   Auto type detection & coercion, schema overrides
├── detection/              ← Spreadsheet table detection
│   ├── complexity.py       Sheet complexity scoring (0.0–1.0)
│   └── heuristics.py       Border components, section headers, region splitting
├── excel/                  ← Excel/spreadsheet processing
│   ├── cell_features.py    Per-cell feature extraction (full + light modes)
│   ├── encoder.py          SpreadsheetLLM text encoding (SKEL, FMT, HINTS)
│   ├── models.py           Minimal dataclass (SheetInfo)
│   ├── parser.py           Workbook parsing, merged cells, formula eval
│   ├── renderer.py         Sheet → HTML table, vision decision, merge results
│   ├── style_utils.py      Colors, borders, merges, IoU (de-duplicated)
│   └── workbook_cache.py   Thread-safe openpyxl workbook + grid cache
└── transform/              ← Code execution
    ├── code_validator.py   Blocked modules + dangerous pattern checking
    └── executor.py         Sandboxed pandas transform execution
```

**19 modules · 67 public API symbols · 18 test files**

## Module Reference

### `lib.common` — General Utilities

| Symbol | Description |
|--------|-------------|
| `LRUTTLCache` | Thread-safe in-memory LRU cache with per-entry TTL expiration |
| `select_model` | Choose skip/cheap/expensive model tier from complexity score |
| `ModelDecision` | Constants: SKIP, CHEAP, EXPENSIVE |
| `normalize_pattern` | Lowercase + strip for fuzzy matching |
| `pattern_similarity` | Character overlap ratio (0.0–1.0) |

### `lib.data` — Data Engineering

| Symbol | Description |
|--------|-------------|
| `deduplicate_headers` | Append `_1`, `_2` suffixes to duplicate column names |
| `sanitize_col_name` | Clean a single column name for Delta Lake |
| `sanitize_column_names` | Clean + deduplicate a DataFrame's columns |
| `infer_and_coerce_types` | Auto-detect numeric/datetime columns, fallback to StringDtype |
| `apply_schema_overrides` | Force column types via explicit override dict |
| `levenshtein` | Edit distance between two strings |
| `normalize_name` | Normalize column name for comparison |
| `normalize_type` | Map type strings to canonical forms |
| `compute_name_similarity` | Normalized Levenshtein similarity (0.0–1.0) |
| `compute_type_compatibility` | Type compatibility score (0.0–1.0) |
| `build_mapping_candidates` | Ranked source→target column mappings |
| `get_column_statistics` | Min, max, unique, null, mode per column |
| `analyze_data_quality` | Rule-based quality issues (nulls, mixed types, outliers) |
| `detect_mixed_types` | Check if a Series has mixed Python types |
| `export_dataframe_to_parquet` | DataFrame → Parquet with type inference + optional Delta sanitization |
| `get_parquet_metadata` | Read schema info from existing Parquet file |

### `lib.excel` — Excel Processing

| Symbol | Description |
|--------|-------------|
| `parse_workbook` | List sheet metadata (name, index, dimensions) |
| `read_sheet_data` | Read raw cell values with optional formula evaluation |
| `read_sheet_with_merged_cells` | Read with merged cell values filled down/right |
| `get_cell_range_data` | Read a specific cell range like `A1:D10` |
| `get_merged_cells` | List merged cell ranges |
| `serialize_value` | Convert cell values to JSON-safe types |
| `extract_cell_features` | Rich per-cell feature dict (font, color, border, type, …) |
| `extract_cell_features_light` | Fast structural features only (bold, border, merge, bg) |
| `sample_rows` | Smart row sampling: first 80 + last 40 + stratified middle |
| `infer_data_type` | Classify cell value as number/text/date/bool/empty |
| `encode_sheet` | Compact text encoding with SKEL/FMT/HINTS sections |
| `encode_sheet_sampled` | Sampled encoding for structure analysis |
| `encode_sheet_compressed` | SpreadsheetLLM SheetCompressor with inverse index |
| `render_sheet_to_html` | Styled HTML table preserving fonts/colors/borders |
| `should_use_vision` | Decide if vision detection adds value over text-only |
| `SheetInfo` | Dataclass: name, index, row_count, col_count |
| `WorkbookCache` | Thread-safe openpyxl workbook cache (context manager) |
| `color_to_hex` | openpyxl color → `#rrggbb` |
| `hex_to_rgb` | `#rrggbb` → (r, g, b) tuple |
| `has_border` / `has_formatting` | Cell formatting checks |
| `border_style_score` | Score 0–3 based on border thickness |
| `merge_col_span` | Column span of a merge range |
| `compute_iou` | Intersection over Union for bounding boxes |
| `parse_location` | Cell range string → (min_row, min_col, max_row, max_col) |

### `lib.detection` — Table Detection

| Symbol | Description |
|--------|-------------|
| `score_sheet_complexity` | Score 0.0–1.0 from dimensions, tables, merges, gaps |
| `extract_complexity_signals` | Extract all signals needed by the scorer |
| `build_light_grid` | Index light features by (row, col) |
| `border_components_bboxes` | 4-connected components on bordered cells |
| `section_header_rows` | Find bold merged section title rows |
| `color_break_rows` | Find rows with background color transitions |
| `hierarchical_header_pattern` | Detect merged parent + sub-column patterns |
| `row_has_header_signal` | Check for bold + bordered header formatting |
| `formatting_confidence` | Score table confidence from formatting signals |
| `contiguous_row_runs` | Group row indices into (start, end) runs |
| `split_into_regions` | Split sheet into regions by empty-row gaps |
| `detect_header_row` | Find likely header row (≥80% non-null) |

### `lib.transform` — Code Execution

| Symbol | Description |
|--------|-------------|
| `validate_code` | Check for blocked imports and dangerous patterns |
| `BLOCKED_MODULES` | List of blocked module names |
| `DANGEROUS_PATTERNS` | List of (regex, message) tuples |
| `patch_transform_code` | Inject preamble, fix `applymap` → `map` |
| `execute_in_sandbox` | Run transform code in restricted namespace with timeout |

## Dependencies

| Package | Required | Used By |
|---------|----------|---------|
| `openpyxl` | Yes | excel/, detection/ |
| `pandas` | Yes | data/, transform/ |
| `pyarrow` | Yes | data/parquet_utils |
| `numpy` | Yes | transform/executor |
| `Pillow` | Optional | excel/renderer (PNG rendering) |

## Testing

```bash
# Run all lib tests
PYTHONPATH=. pytest tests/lib/ -v

# Run a specific module's tests
PYTHONPATH=. pytest tests/lib/test_encoder.py -v
```

## Design Principles

1. **No server imports** — Every module depends only on `lib/` and third-party packages
2. **Top-down dependency graph** — `common ← data ← excel ← detection ← transform` (no cycles)
3. **Thread-safe** — WorkbookCache and LRUTTLCache use locks for concurrent access
4. **Copy-paste friendly** — Grab any sub-package and drop it into another project
5. **Tested** — 18 test files covering all public API surface
