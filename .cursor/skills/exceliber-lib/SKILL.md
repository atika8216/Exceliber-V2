---
name: exceliber-lib
description: API reference and composition recipes for the Exceliber reusable library (lib/). Covers Excel parsing, cell features, sheet encoding, table detection, data quality, schema matching, Parquet export, and sandboxed code execution. Use when working with spreadsheets, Excel files, workbooks, column sanitization, type inference, schema mapping, data quality analysis, parquet export, table detection, or code validation in this project.
---

# Exceliber Reusable Library

67 public symbols across 5 sub-packages. Zero `server/` dependencies. Import from `lib.*`.

## Setup

```python
# Ensure project root is on PYTHONPATH
import sys; sys.path.insert(0, "/path/to/exceliber-v2")
```

## Composition Recipes

### Excel-to-LLM Pipeline

Parse a workbook, extract features, and encode sheets as compact text for LLM consumption.

```python
from lib.excel import parse_workbook, extract_cell_features, encode_sheet_compressed, WorkbookCache

with WorkbookCache(file_path) as cache:
    sheets = parse_workbook(file_path, wb_cache=cache)
    for sheet in sheets:
        features = extract_cell_features(file_path, sheet.name, wb_cache=cache)
        text = encode_sheet_compressed(file_path, sheet.name, cell_features=features, wb_cache=cache)
```

Choose encoding mode by sheet size:
- `encode_sheet` -- full SKEL/FMT/HINTS (small sheets, <100 rows)
- `encode_sheet_sampled` -- sampled rows (medium sheets, structure analysis)
- `encode_sheet_compressed` -- structural anchors + inverse index (large sheets, most token-efficient)

### Table Detection Pipeline

Detect table regions from formatting signals.

```python
from lib.excel import extract_cell_features_light
from lib.detection import build_light_grid, border_components_bboxes, formatting_confidence, detect_header_row

features = extract_cell_features_light(file_path, sheet_name)
grid, max_r, max_c = build_light_grid(features)
bboxes = border_components_bboxes(grid)
for min_r, max_r, min_c, max_c in bboxes:
    hdr = detect_header_row(raw_rows, min_r, max_r, min_c, max_c)
    conf = formatting_confidence(grid, min_r, max_r, min_c, max_c, hdr, hdr + 1, False, set())
```

### Data Cleanup Pipeline

Clean columns, infer types, check quality, export to Parquet.

```python
from lib.data import sanitize_column_names, infer_and_coerce_types, analyze_data_quality, export_dataframe_to_parquet

df = sanitize_column_names(df)
df = infer_and_coerce_types(df)
issues = analyze_data_quality(df)
export_dataframe_to_parquet(df, "/tmp/output.parquet", sanitize_for_delta=True)
```

### Schema Mapping Pipeline

Match source columns to a target schema by name similarity and type compatibility.

```python
from lib.data import build_mapping_candidates

source_cols = [{"name": "cust_name", "type": "string"}, {"name": "amt", "type": "float"}]
target_cols = [{"name": "customer_name", "type": "string"}, {"name": "amount", "type": "double"}]
candidates = build_mapping_candidates(source_cols, target_cols)
# Returns list sorted by combined_score descending
```

### Safe Code Execution

Validate user-provided Python code, then execute in a sandbox.

```python
from lib.transform import validate_code, patch_transform_code, execute_in_sandbox

ok, err = validate_code(code)
if ok:
    result = execute_in_sandbox(code, file_path, sheet_name)
    # result: {"success": bool, "data": [...], "columns": [...], "row_count": int}
```

---

## API Quick Reference

### lib.excel (25 symbols)

| Function | Use when... |
|----------|-------------|
| `parse_workbook(path)` | listing sheets and dimensions |
| `read_sheet_data(path, sheet, ...)` | reading raw cell values |
| `read_sheet_with_merged_cells(...)` | merged values need filling down/right |
| `get_cell_range_data(path, sheet, "A1:D10")` | reading a specific range |
| `extract_cell_features(path, sheet)` | full per-cell analysis (font, color, border, type) |
| `extract_cell_features_light(path, sheet)` | fast structural scan (bold, border, merge only) |
| `encode_sheet(path, sheet)` | compact LLM text (small sheets) |
| `encode_sheet_compressed(path, sheet)` | token-efficient LLM text (large sheets) |
| `render_sheet_to_html(path, sheet)` | visual HTML preview |
| `WorkbookCache(path)` | reusing one workbook across multiple calls |
| `sample_rows(total, budget)` | smart row sampling for large sheets |
| `should_use_vision(merged, colored, tables, conf)` | deciding text vs. vision detection |

### lib.data (16 symbols)

| Function | Use when... |
|----------|-------------|
| `sanitize_column_names(df)` | cleaning columns for Delta Lake |
| `deduplicate_headers(headers)` | making column names unique |
| `infer_and_coerce_types(df)` | auto-detecting numeric/date columns |
| `apply_schema_overrides(df, overrides)` | forcing explicit column types |
| `analyze_data_quality(df)` | finding nulls, mixed types, outliers |
| `get_column_statistics(df)` | per-column min/max/unique/null stats |
| `build_mapping_candidates(src, tgt)` | ranked column-to-column mappings |
| `compute_name_similarity(a, b)` | fuzzy column name match (0.0-1.0) |
| `export_dataframe_to_parquet(df, path)` | Parquet export with type inference |
| `get_parquet_metadata(path)` | reading schema from existing Parquet |

### lib.detection (15 symbols)

| Function | Use when... |
|----------|-------------|
| `score_sheet_complexity(name, rows, cols, tables, ...)` | deciding model tier (skip/cheap/expensive) |
| `extract_complexity_signals(name, rows, cols, tables)` | gathering inputs for the scorer |
| `build_light_grid(features)` | indexing features by (row, col) |
| `border_components_bboxes(grid)` | finding bordered table regions |
| `section_header_rows(grid, ...)` | finding bold merged title rows |
| `formatting_confidence(grid, ...)` | scoring table confidence (0.0-1.0) |
| `split_into_regions(raw_rows, start, max_col)` | splitting by empty-row gaps |
| `detect_header_row(raw_rows, ...)` | finding the header row |

### lib.transform (5 symbols)

| Function | Use when... |
|----------|-------------|
| `validate_code(code)` | checking user code for dangerous patterns |
| `patch_transform_code(code)` | injecting safety preamble |
| `execute_in_sandbox(code, path, sheet)` | running transform code safely |

### lib.common (6 symbols)

| Function | Use when... |
|----------|-------------|
| `LRUTTLCache(max_size, ttl)` | caching expensive results |
| `select_model(complexity, user_model, force_ai)` | choosing LLM model tier |
| `pattern_similarity(a, b)` | quick fuzzy string matching |

## Dependencies

`openpyxl`, `pandas`, `pyarrow`, `numpy` (required). `Pillow` (optional, PNG rendering).

## Full Reference

See [lib/README.md](lib/README.md) for complete symbol tables, dependency matrix, and testing instructions.
