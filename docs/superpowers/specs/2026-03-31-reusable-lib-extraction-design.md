# Reusable Library Extraction -- Design Spec

## Goal

Extract ~90 reusable Python functions from the Exceliber v2 codebase into a standalone `lib/` folder organized by capability. The library covers Excel/spreadsheet processing and data engineering utilities, is copy-paste friendly, and has zero dependency on Exceliber's app infrastructure (no `server.config`, `server.db`, `server.llm`, `job_store`, or `activity_log`).

## Scope

**In scope:**
- Excel processing: parsing, cell features, rendering, encoding, workbook caching, style utilities
- Data engineering: type inference, column utilities, schema matching, data quality analysis, Parquet export
- Table detection: heuristic + formatting-aware + ensemble detection, complexity scoring
- Transform: safe code validation, sandboxed DataFrame execution
- Common: string utilities, generic LRU+TTL cache, complexity-based model routing

**Out of scope:**
- Databricks infrastructure (auth, workspace client, Lakebase pool, middleware)
- LLM prompt functions (domain-specific prompt engineering)
- App state management (job store, activity log, edit sessions, batch processor)
- External connectors (SharePoint, SFTP, Volumes -- credential-coupled)
- Route handlers (HTTP layer)
- Frontend components

## Architecture

### Folder Structure

```
lib/
  __init__.py
  excel/
    __init__.py
    parser.py           -- workbook parsing, sheet reading, merged cells, formula eval
    cell_features.py    -- per-cell feature extraction (types, formatting, borders)
    renderer.py         -- HTML table + PNG image rendering
    encoder.py          -- sheet-to-LLM-text encoding (sampled, compressed, full)
    workbook_cache.py   -- thread-safe openpyxl workbook cache
    style_utils.py      -- CONSOLIDATED: color->hex, border scoring, merge span, IoU
  data/
    __init__.py
    type_inference.py   -- numeric/date/currency detection, DataFrame type coercion
    column_utils.py     -- header dedup, Delta-safe column sanitization
    schema_matcher.py   -- Levenshtein, name similarity, type compatibility, mapping candidates
    data_quality.py     -- column stats, mixed types, date-string detection, quality analysis
    parquet_utils.py    -- Parquet metadata, DataFrame->Parquet, type coercion
  detection/
    __init__.py
    table_detector.py   -- heuristic + formatting-aware + ensemble detection
    complexity.py       -- complexity scoring + signal extraction
  transform/
    __init__.py
    code_validator.py   -- regex-based safe code validation
    executor.py         -- sandboxed DataFrame execution with timeout
  common/
    __init__.py
    string_utils.py     -- pattern normalization, char-overlap similarity
    cache.py            -- generic LRU+TTL cache
    model_router.py     -- complexity-tier model selection
```

### Internal Dependency Graph

Dependency flow is strictly top-down with no circular imports:

```
Leaf modules (no internal deps):
  common/string_utils.py
  common/cache.py
  common/model_router.py
  transform/code_validator.py
  data/column_utils.py (uses only stdlib + pandas)

Level 1 (depends on leaves):
  excel/style_utils.py (uses only openpyxl)
  data/type_inference.py (uses pandas)
  data/schema_matcher.py (uses only re, stdlib -- self-contained similarity logic)

Level 2:
  excel/cell_features.py -> excel/style_utils
  excel/parser.py -> data/column_utils
  data/parquet_utils.py -> data/column_utils, data/type_inference
  data/data_quality.py (uses only pandas)
  detection/complexity.py -> excel/style_utils

Level 3:
  excel/encoder.py -> excel/cell_features, excel/style_utils
  excel/renderer.py -> excel/style_utils
  excel/workbook_cache.py (standalone, openpyxl only)
  detection/table_detector.py -> excel/cell_features, excel/style_utils, excel/parser
  transform/executor.py (uses pandas, openpyxl, signal -- standalone)
```

### De-duplication Map

These functions exist in multiple files in the original codebase. They will be consolidated into one canonical implementation:

| Consolidated function | Original locations |
|---|---|
| `style_utils.color_to_hex` | `cell_features._color_to_rgb`, `sheet_renderer._color_to_hex` |
| `style_utils.merge_col_span` | `table_detector._merge_col_span`, `sheet_encoder._parse_merge_span`, `complexity_scorer._parse_merge_col_span` |
| `style_utils.is_merge_top_left` | `table_detector._is_merge_top_left`, `sheet_encoder._is_merge_top_left` |
| `style_utils.compute_iou` | `sheet_renderer._compute_iou`, `table_detector._compute_table_iou` |

### External Dependencies

| Package | Required by | Version constraint |
|---|---|---|
| `openpyxl` | excel/* , detection/* | >=3.1 |
| `pandas` | data/* , transform/executor | >=2.0 |
| `pyarrow` | data/parquet_utils | >=14.0 |
| `numpy` | transform/executor, data/* | >=1.24 |
| `Pillow` | excel/renderer (PNG only) | Optional |
| `gridgulp` | detection/table_detector | Optional |

All are already in the project's `pyproject.toml`.

## Function Inventory

### lib/excel/style_utils.py (~10 functions)

| Public name | Source | Signature |
|---|---|---|
| `BORDER_STYLE_SCORES` | cell_features | `dict[str, int]` constant |
| `color_to_hex` | cell_features + sheet_renderer | `(color) -> Optional[str]` |
| `hex_to_rgb` | sheet_renderer | `(hex_color: Optional[str]) -> Optional[tuple]` |
| `border_style_score` | cell_features | `(cell) -> int` |
| `has_border` | cell_features | `(cell) -> bool` |
| `has_formatting` | cell_features | `(cell) -> bool` |
| `merge_col_span` | 3 sources | `(merge_range: str) -> int` |
| `is_merge_top_left` | 2 sources | `(merge_range: str, row: int, col: int) -> bool` |
| `parse_location` | sheet_renderer | `(loc: str) -> tuple[int, int, int, int]` |
| `compute_iou` | 2 sources | `(box1, box2) -> float` |

### lib/excel/parser.py (~7 functions)

| Public name | Source | Signature |
|---|---|---|
| `parse_workbook` | excel_parser | `(file_path, wb_cache=None) -> list[SheetInfo]` |
| `read_sheet_data` | excel_parser | `(file_path, sheet_name, ...) -> list[list]` |
| `get_cell_range_data` | excel_parser | `(file_path, sheet_name, cell_range, wb_cache=None) -> list[list]` |
| `get_merged_cells` | excel_parser | `(file_path, sheet_name, ...) -> list` |
| `read_sheet_with_merged_cells` | excel_parser | `(file_path, sheet_name, ...) -> list[list]` |
| `serialize_value` | excel_parser | `(value) -> Optional[str \| int \| float \| bool]` |
| `eval_simple_formula` | excel_parser | `(formula, ...) -> float \| None` |

### lib/excel/cell_features.py (~12 functions)

| Public name | Source | Signature |
|---|---|---|
| `sample_rows` | cell_features | `(total: int, budget: int = 200) -> list[int]` |
| `infer_data_type` | cell_features | `(value, number_format) -> str` |
| `number_format_category` | cell_features | `(number_format) -> str` |
| `is_date_like` | cell_features | `(value, number_format) -> bool` |
| `is_percentage` | cell_features | `(number_format) -> bool` |
| `is_currency` | cell_features | `(number_format) -> bool` |
| `has_special_chars` | cell_features | `(value) -> bool` |
| `cell_value_str` | cell_features | `(value, max_len=100) -> Optional[str]` |
| `extract_cell_features` | cell_features | `(file_path, sheet_name, ...) -> list[dict]` |
| `extract_cell_features_light` | cell_features | `(file_path, sheet_name, ...) -> list[dict]` |
| `simple_data_type_light` | cell_features | `(value, number_format) -> str` |
| `format_cell_value` | cell_features/sheet_encoder | `(val) -> str` |

### lib/excel/renderer.py (~10 functions)

| Public name | Source | Signature |
|---|---|---|
| `render_sheet_to_html` | sheet_renderer | `(file_path, sheet_name, max_rows=80, max_cols=30) -> str` |
| `render_sheet_to_image` | sheet_renderer | `(file_path, sheet_name, ...) -> bytes \| None` |
| `should_use_vision` | sheet_renderer | `(merged_count, colored_count, text_tables, text_confidence) -> bool` |
| `merge_detection_results` | sheet_renderer | `(text_tables, vision_tables, overlap_threshold=0.3) -> list` |
| Image helpers: `img_cell_display_value`, `img_load_fonts`, `img_text_length`, `img_truncate_text` | sheet_renderer | Various |

### lib/excel/encoder.py (~15 functions)

| Public name | Source | Signature |
|---|---|---|
| `encode_sheet` | sheet_encoder | `(file_path, sheet_name, ...) -> str` |
| `encode_sheet_sampled` | sheet_encoder | `(file_path, sheet_name, ...) -> str` |
| `encode_sheet_compressed` | sheet_encoder | `(file_path, sheet_name, ...) -> str` |
| `classify_row` | sheet_encoder | `(row_idx, row_data, total_rows, total_cols) -> str` |
| `row_to_display` | sheet_encoder | `(row_data, row_idx=1) -> str` |
| `cell_value_kind` | sheet_encoder | `(val, info) -> str` |
| `row_kind_pattern` | sheet_encoder | `(row_data) -> tuple[str, ...]` |
| `find_structural_anchors` | sheet_encoder | `(grid, row_types) -> list[int]` |
| `build_inverse_index` | sheet_encoder | `(grid, col_count, anchor_rows, row_types) -> dict` |
| `resolve_headers_and_data_start` | sheet_encoder | `(grid, row_types) -> tuple` |
| `aggregate_column_types` | sheet_encoder | `(grid, headers, data_start, row_types) -> str` |
| Additional compression helpers | sheet_encoder | Various |

### lib/excel/workbook_cache.py (1 class)

| Public name | Source | Interface |
|---|---|---|
| `WorkbookCache` | workbook_cache | `__init__(file_path)`, `open`, `close`, `get_workbook`, `get_sheet`, `get_sheet_names`, `get_values_grid`, `get_merged_map`, context manager |

### lib/data/column_utils.py (3 functions)

| Public name | Source | Signature |
|---|---|---|
| `deduplicate_headers` | excel_parser | `(headers: list[str]) -> list[str]` |
| `sanitize_col_name` | parquet_exporter | `(name: str) -> str` |
| `sanitize_column_names` | parquet_exporter | `(df: pd.DataFrame) -> pd.DataFrame` |

### lib/data/type_inference.py (2 functions)

| Public name | Source | Signature |
|---|---|---|
| `infer_and_coerce_types` | parquet_exporter | `(df: pd.DataFrame) -> pd.DataFrame` |
| `apply_schema_overrides` | parquet_exporter | `(df: pd.DataFrame, overrides: dict) -> pd.DataFrame` |

### lib/data/schema_matcher.py (6 functions)

| Public name | Source | Signature |
|---|---|---|
| `levenshtein` | schema_matcher | `(s1: str, s2: str) -> int` |
| `normalize_name` | schema_matcher | `(name: str) -> str` |
| `normalize_type` | schema_matcher | `(type_str: str) -> str` |
| `compute_name_similarity` | schema_matcher | `(source: str, target: str) -> float` |
| `compute_type_compatibility` | schema_matcher | `(source_type: str, target_type: str) -> float` |
| `build_mapping_candidates` | schema_matcher | `(source_columns, target_columns) -> list[dict]` |

### lib/data/data_quality.py (4 functions)

| Public name | Source | Signature |
|---|---|---|
| `get_column_statistics` | data_cleanser | `(df: pd.DataFrame) -> list[dict]` |
| `detect_mixed_types` | data_cleanser | `(col_series: pd.Series) -> Optional[dict]` |
| `detect_potential_date_strings` | data_cleanser | `(col_series: pd.Series) -> Optional[dict]` |
| `analyze_data_quality` | data_cleanser | `(df: pd.DataFrame) -> list[dict]` |

### lib/data/parquet_utils.py (2 functions)

| Public name | Source | Signature |
|---|---|---|
| `get_parquet_metadata` | parquet_exporter | `(file_path: str) -> dict` |
| `export_dataframe_to_parquet` | parquet_exporter (refactored) | `(df: pd.DataFrame, output_path: str, sanitize_for_delta: bool = False) -> str` |

### lib/detection/table_detector.py (~20 functions)

Key public API:
- `detect_tables(file_path, sheet_name, wb_cache=None) -> list[DetectedTable]`
- `hydrate_table_preview(file_path, table, max_preview=20, wb_cache=None)`

Plus internal detection helpers: `border_components_bboxes`, `section_header_rows`, `color_break_rows`, `contiguous_row_runs`, `row_has_any_value`, `split_into_regions`, `detect_header_row`, `format_location`, etc.

### lib/detection/complexity.py (2 functions)

| Public name | Source | Signature |
|---|---|---|
| `score_sheet_complexity` | complexity_scorer | `(sheet_name, row_count, col_count, detected_tables, ...) -> float` |
| `extract_complexity_signals` | complexity_scorer | `(sheet_name, row_count, col_count, detected_tables, ...) -> dict` |

### lib/transform/code_validator.py (1 function + 2 constants)

| Public name | Source |
|---|---|
| `validate_code(code: str) -> tuple[bool, str]` | code_executor |
| `BLOCKED_MODULES` | code_executor |
| `DANGEROUS_PATTERNS` | code_executor |

### lib/transform/executor.py (2 functions)

| Public name | Source | Signature |
|---|---|---|
| `execute_in_sandbox` | transform_executor | `(code, file_path, sheet_name) -> dict` |
| `patch_transform_code` | transform_executor | `(code: str) -> str` |

### lib/common/string_utils.py (2 functions)

| Public name | Source | Signature |
|---|---|---|
| `normalize_pattern` | auto_mapper | `(s: str) -> str` |
| `pattern_similarity` | auto_mapper | `(a: str, b: str) -> float` |

### lib/common/cache.py (1 class)

| Public name | Source | Interface |
|---|---|---|
| `LRUTTLCache` | llm_cache.LLMCache (renamed) | `__init__(max_size, ttl_seconds)`, `get(key)`, `put(key, value)`, `clear()`, `stats()` |

### lib/common/model_router.py (2 functions)

| Public name | Source | Signature |
|---|---|---|
| `select_model` | model_router | `(complexity_score, user_model=None, force_ai=True) -> tuple[str, Optional[str]]` |
| `get_routing_stats` | model_router | `() -> dict` |

## Testing

### Test structure

```
tests/lib/
  conftest.py            -- shared fixtures: temp workbook builders
  test_style_utils.py
  test_parser.py
  test_cell_features.py
  test_workbook_cache.py
  test_renderer.py
  test_encoder.py
  test_column_utils.py
  test_type_inference.py
  test_schema_matcher.py
  test_data_quality.py
  test_parquet_utils.py
  test_table_detector.py
  test_complexity.py
  test_code_validator.py
  test_executor.py
  test_cache.py
  test_model_router.py
  test_string_utils.py
```

### Strategy

- Adapt existing tests from `tests/test_matcher.py`, `tests/test_complexity_scorer.py`, `tests/test_code_executor.py`, `tests/test_exporter.py`, `tests/test_parser.py`, `tests/test_table_detection.py`, `tests/test_sheet_compressor.py`
- Consolidate temp workbook fixtures into `conftest.py`
- Add tests for newly-public de-duplicated functions (`style_utils`)

## Naming Convention

Many source functions are prefixed with `_` (private). The library promotes them to public API by dropping the underscore. For example:
- `_infer_data_type` -> `infer_data_type`
- `_normalize_name` -> `normalize_name`
- `_levenshtein` -> `levenshtein`
- `_format_cell_value` -> `format_cell_value` (source: `sheet_encoder` and `sheet_renderer`)
- `_pattern_similarity` -> `pattern_similarity`
- `_execute_in_sandbox` -> `execute_in_sandbox`
- `_patch_transform_code` -> `patch_transform_code`

This is intentional. The original functions were only private because they were implementation details of their host module; as library functions, they are the public API.

## Split Modules (Partial Extraction)

Some source files contain both reusable functions and app-coupled functions. Only the reusable subset is extracted:

| Source file | Extracted to lib | Stays in server/ |
|---|---|---|
| `schema_matcher.py` | `levenshtein`, `normalize_name`, `normalize_type`, `compute_name_similarity`, `compute_type_compatibility`, `build_mapping_candidates` | `get_target_columns` (requires `server.config.get_workspace_client`) |
| `parquet_exporter.py` | `get_parquet_metadata`, `export_dataframe_to_parquet` (refactored API) | `export_table_to_parquet` (requires `EXPORT_DIR`, job IDs) |
| `data_cleanser.py` | `get_column_statistics`, `detect_mixed_types`, `detect_potential_date_strings`, `analyze_data_quality` | `analyze_with_ai` (requires `server.llm`), `apply_cleansing` (fragile) |
| `code_executor.py` | `validate_code`, `BLOCKED_MODULES`, `DANGEROUS_PATTERNS` | `execute_python_code`, `execute_excel_export` (require job store) |
| `transform_executor.py` | `execute_in_sandbox` (from `_execute_in_sandbox`), `patch_transform_code` (from `_patch_transform_code`) | `execute_all_sheets` (requires activity_log), `validate_outputs` (app-specific) |

## Refactored APIs

Some functions have their signatures changed to remove app coupling:

| Function | Original signature | Library signature | Change |
|---|---|---|---|
| `export_dataframe_to_parquet` | `(df, job_id, name, sanitize_for_delta=False) -> str` | `(df, output_path, sanitize_for_delta=False) -> str` | Caller provides output path instead of `EXPORT_DIR` + job_id |
| `LRUTTLCache` (was `LLMCache`) | `get(content, model, function_name)` / `put(content, model, value, function_name)` | `get(key)` / `put(key, value)` | Generic string-key API; caller hashes if needed |

## Risks and Mitigations

| Risk | Mitigation |
|---|---|
| Extraction breaks Exceliber's original imports | Phase 2 (optional): update original files to import from `lib/` instead of inlining |
| Detection module is large and complex | Extract incrementally; start with leaf modules first |
| `DetectedTable` model needed in detection | Include a minimal dataclass in `detection/models.py` -- not the full Pydantic model |
| gridgulp optional import | Wrap in try/except as original code does |
| `signal.SIGALRM` in sandbox executor is Unix-only | Document limitation; executor tests skip on Windows |
| `parse_workbook` returns `SheetInfo` from `server.models` | Define minimal `SheetInfo` dataclass in `lib/excel/models.py` |
| `numpy` needed by transform executor | Add to external dependency table |
