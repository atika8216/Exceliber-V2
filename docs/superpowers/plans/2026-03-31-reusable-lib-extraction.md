# Reusable Library Extraction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extract ~90 reusable Python functions from the Exceliber codebase into a standalone `lib/` folder, organized by capability, with zero dependency on app infrastructure.

**Architecture:** Categorized sub-packages (`excel/`, `data/`, `detection/`, `transform/`, `common/`) with a strict top-down dependency graph. Leaf modules first, then modules that depend on them. De-duplicate 4 sets of repeated functions into canonical implementations in `style_utils.py`.

**Tech Stack:** Python 3.11+, openpyxl, pandas, pyarrow, Pillow (optional), gridgulp (optional), pytest

**Spec:** `docs/superpowers/specs/2026-03-31-reusable-lib-extraction-design.md`

---

### Task 1: Scaffold the lib/ directory structure

**Files:**
- Create: `lib/__init__.py`
- Create: `lib/excel/__init__.py`
- Create: `lib/data/__init__.py`
- Create: `lib/detection/__init__.py`
- Create: `lib/transform/__init__.py`
- Create: `lib/common/__init__.py`
- Create: `tests/lib/__init__.py`
- Create: `tests/lib/conftest.py`

- [ ] **Step 1: Create all directories and __init__.py files**

```python
# lib/__init__.py
"""Exceliber reusable utilities for Excel processing and data engineering."""
```

Each sub-package `__init__.py` starts empty; public API re-exports are added as modules are created.

- [ ] **Step 2: Create tests/lib/conftest.py with shared fixtures**

```python
import os
import tempfile
import pytest
from openpyxl import Workbook
from openpyxl.styles import Border, Side, Font, PatternFill


@pytest.fixture
def simple_xlsx_path():
    """Minimal 2-sheet workbook for basic parsing tests."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Sales"
    ws.append(["Product", "Amount", "Date"])
    ws.append(["Widget", 100, "2024-01-15"])
    ws.append(["Gadget", 250, "2024-02-20"])

    ws2 = wb.create_sheet("Metadata")
    ws2.append(["Key", "Value"])
    ws2.append(["Version", "1.0"])

    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        wb.save(f.name)
        yield f.name
    os.unlink(f.name)


@pytest.fixture
def bordered_xlsx_path():
    """Workbook with bordered cells for style/detection tests."""
    wb = Workbook()
    ws = wb.active
    thin = Side(style="thin")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for row in range(1, 6):
        for col in range(1, 5):
            cell = ws.cell(row=row, column=col, value=f"R{row}C{col}")
            cell.border = border
    ws.cell(row=1, column=1).font = Font(bold=True)
    ws.cell(row=1, column=1).value = "Header1"

    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        wb.save(f.name)
        yield f.name
    os.unlink(f.name)


@pytest.fixture
def merged_xlsx_path():
    """Workbook with merged cells for merge-handling tests."""
    wb = Workbook()
    ws = wb.active
    ws.merge_cells("A1:C1")
    ws["A1"] = "Merged Title"
    ws.append([None, None, None])
    ws.append(["Col1", "Col2", "Col3"])
    ws.append([1, 2, 3])

    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        wb.save(f.name)
        yield f.name
    os.unlink(f.name)
```

- [ ] **Step 3: Commit scaffold**

```bash
git add lib/ tests/lib/
git commit -m "scaffold: create lib/ directory structure for reusable library"
```

---

### Task 2: Extract lib/common/ (leaf modules, zero internal deps)

**Files:**
- Create: `lib/common/string_utils.py`
- Create: `lib/common/cache.py`
- Create: `lib/common/model_router.py`
- Source: `server/services/auto_mapper.py` (lines for `_normalize_pattern`, `_pattern_similarity`)
- Source: `server/services/llm_cache.py` (class `LLMCache`)
- Source: `server/services/model_router.py` (full file)
- Test: `tests/lib/test_string_utils.py`
- Test: `tests/lib/test_cache.py`
- Test: `tests/lib/test_model_router.py`

- [ ] **Step 1: Write test for string_utils**

```python
# tests/lib/test_string_utils.py
from lib.common.string_utils import normalize_pattern, pattern_similarity

def test_normalize_pattern_strips_and_lowers():
    assert normalize_pattern("  Hello World  ") == "hello world"

def test_pattern_similarity_identical():
    assert pattern_similarity("report", "report") == 1.0

def test_pattern_similarity_different():
    score = pattern_similarity("sales_report", "purchase_order")
    assert 0.0 <= score <= 1.0

def test_pattern_similarity_partial():
    score = pattern_similarity("sales_q1", "sales_q2")
    assert score > 0.6  # high char overlap
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. pytest tests/lib/test_string_utils.py -v`
Expected: FAIL with import error

- [ ] **Step 3: Implement string_utils.py**

Extract `_normalize_pattern` and `_pattern_similarity` from `server/services/auto_mapper.py`, rename to public names, add type hints.

```python
# lib/common/string_utils.py
def normalize_pattern(s: str) -> str:
    """Lowercase and strip whitespace for fuzzy matching."""
    return s.strip().lower()

def pattern_similarity(a: str, b: str) -> float:
    """Ratio of matching chars in shorter string to max length (0.0 to 1.0).
    Extracted from server/services/auto_mapper.py._pattern_similarity."""
    a, b = normalize_pattern(a), normalize_pattern(b)
    if not a or not b:
        return 0.0
    common = sum(1 for c in a if c in b)
    return common / max(len(a), len(b))
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. pytest tests/lib/test_string_utils.py -v`
Expected: PASS

- [ ] **Step 5: Write test for cache**

```python
# tests/lib/test_cache.py
import time
from lib.common.cache import LRUTTLCache

class TestLRUTTLCache:
    def test_put_and_get(self):
        cache = LRUTTLCache(max_size=10, ttl_seconds=60)
        cache.put("k1", "v1")
        assert cache.get("k1") == "v1"

    def test_cache_miss(self):
        cache = LRUTTLCache(max_size=10, ttl_seconds=60)
        assert cache.get("missing") is None

    def test_ttl_expiry(self):
        cache = LRUTTLCache(max_size=10, ttl_seconds=0.1)
        cache.put("k1", "v1")
        time.sleep(0.2)
        assert cache.get("k1") is None

    def test_lru_eviction(self):
        cache = LRUTTLCache(max_size=2, ttl_seconds=60)
        cache.put("k1", "v1")
        cache.put("k2", "v2")
        cache.put("k3", "v3")
        assert cache.get("k1") is None
        assert cache.get("k2") == "v2"
        assert cache.get("k3") == "v3"

    def test_stats(self):
        cache = LRUTTLCache(max_size=10, ttl_seconds=60)
        cache.put("k1", "v1")
        cache.get("k1")
        cache.get("miss")
        stats = cache.stats()
        assert stats["size"] == 1
        assert stats["hits"] == 1
        assert stats["misses"] == 1
```

- [ ] **Step 6: Implement cache.py**

**Intentional redesign** from `server/services/llm_cache.py`. The original `LLMCache` has `get(content, model, function_name)` and `put(content, model, value, function_name)` with internal SHA256 hashing. The library version uses a **generic string-key API** (`get(key)`, `put(key, value)`) so callers can use it for any caching scenario. Keep the thread-safe `OrderedDict` + TTL + LRU eviction + hit/miss stats from the original.

- [ ] **Step 7: Run cache tests**

Run: `PYTHONPATH=. pytest tests/lib/test_cache.py -v`
Expected: PASS

- [ ] **Step 8: Write test for model_router**

```python
# tests/lib/test_model_router.py
from lib.common.model_router import select_model

def test_skip_trivial():
    decision, model = select_model(0.05, force_ai=False)
    assert decision == "skip"

def test_cheap_simple():
    decision, model = select_model(0.3)
    assert decision == "cheap"
    assert model is not None

def test_expensive_complex():
    decision, model = select_model(0.8)
    assert decision == "expensive"

def test_user_override():
    decision, model = select_model(0.3, user_model="custom-model")
    assert model == "custom-model"
```

- [ ] **Step 9: Implement model_router.py**

Extract from `server/services/model_router.py`. Remove `logging` calls, keep thresholds configurable via constructor params or module constants.

- [ ] **Step 10: Run model_router tests**

Run: `PYTHONPATH=. pytest tests/lib/test_model_router.py -v`
Expected: PASS

- [ ] **Step 11: Update lib/common/__init__.py with re-exports**

```python
from lib.common.string_utils import normalize_pattern, pattern_similarity
from lib.common.cache import LRUTTLCache
from lib.common.model_router import select_model, get_routing_stats
```

- [ ] **Step 12: Commit**

```bash
git add lib/common/ tests/lib/test_string_utils.py tests/lib/test_cache.py tests/lib/test_model_router.py
git commit -m "feat: extract common utilities (string_utils, cache, model_router)"
```

---

### Task 3: Extract lib/data/column_utils.py (leaf data module)

**Files:**
- Create: `lib/data/column_utils.py`
- Source: `server/services/excel_parser.py` (`deduplicate_headers`)
- Source: `server/services/parquet_exporter.py` (`sanitize_col_name`, `_sanitize_column_names`)
- Test: `tests/lib/test_column_utils.py`

- [ ] **Step 1: Write failing test**

```python
# tests/lib/test_column_utils.py
import pandas as pd
from lib.data.column_utils import deduplicate_headers, sanitize_col_name, sanitize_column_names

def test_deduplicate_no_dupes():
    assert deduplicate_headers(["A", "B", "C"]) == ["A", "B", "C"]

def test_deduplicate_with_dupes():
    result = deduplicate_headers(["Name", "Name", "Name"])
    assert result == ["Name", "Name_1", "Name_2"]

def test_deduplicate_empty_headers():
    result = deduplicate_headers(["", "", "Col"])
    assert result[2] == "Col"

def test_sanitize_col_name_spaces():
    assert sanitize_col_name("my column") == "my_column"

def test_sanitize_col_name_special_chars():
    result = sanitize_col_name("price ($)")
    assert "(" not in result and ")" not in result

def test_sanitize_column_names_dataframe():
    df = pd.DataFrame({"col 1": [1], "col (2)": [2]})
    result = sanitize_column_names(df)
    for col in result.columns:
        assert " " not in col
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. pytest tests/lib/test_column_utils.py -v`

- [ ] **Step 3: Implement column_utils.py**

Extract from `server/services/excel_parser.py:deduplicate_headers` and `server/services/parquet_exporter.py:sanitize_col_name` + `_sanitize_column_names`. The DataFrame sanitizer should call `deduplicate_headers` internally.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. pytest tests/lib/test_column_utils.py -v`

- [ ] **Step 5: Commit**

```bash
git add lib/data/column_utils.py tests/lib/test_column_utils.py
git commit -m "feat: extract column_utils (header dedup, Delta-safe sanitization)"
```

---

### Task 4: Extract lib/excel/style_utils.py (consolidated de-duplication)

**Files:**
- Create: `lib/excel/style_utils.py`
- Source: `server/services/cell_features.py` (border/color functions)
- Source: `server/services/sheet_renderer.py` (`_color_to_hex`, `_hex_to_rgb`, `_parse_location`, `_compute_iou`)
- Source: `server/services/table_detector.py` (`_merge_col_span`, `_is_merge_top_left`, `_compute_table_iou`)
- Source: `server/services/sheet_encoder.py` (`_parse_merge_span`, `_is_merge_top_left`)
- Source: `server/services/complexity_scorer.py` (`_parse_merge_col_span`)
- Test: `tests/lib/test_style_utils.py`

- [ ] **Step 1: Write failing test**

```python
# tests/lib/test_style_utils.py
from lib.excel.style_utils import (
    merge_col_span, is_merge_top_left, compute_iou,
    border_style_score, has_border, color_to_hex, hex_to_rgb,
    parse_location, BORDER_STYLE_SCORES,
)

def test_merge_col_span_single():
    assert merge_col_span("A1:A10") == 1

def test_merge_col_span_multi():
    assert merge_col_span("A1:D1") == 4

def test_is_merge_top_left_true():
    assert is_merge_top_left("B2:D5", 2, 2) is True

def test_is_merge_top_left_false():
    assert is_merge_top_left("B2:D5", 3, 3) is False

def test_compute_iou_identical():
    box = {"min_row": 1, "min_col": 1, "max_row": 5, "max_col": 5}
    assert compute_iou(box, box) == 1.0

def test_compute_iou_no_overlap():
    box1 = {"min_row": 1, "min_col": 1, "max_row": 3, "max_col": 3}
    box2 = {"min_row": 5, "min_col": 5, "max_row": 7, "max_col": 7}
    assert compute_iou(box1, box2) == 0.0

def test_hex_to_rgb():
    assert hex_to_rgb("#FF0000") == (255, 0, 0)
    assert hex_to_rgb(None) is None

def test_parse_location():
    result = parse_location("A1:D10")
    assert result == (1, 1, 10, 4)

def test_border_style_scores_constant():
    assert "thin" in BORDER_STYLE_SCORES
    assert BORDER_STYLE_SCORES["thin"] > 0
```

- [ ] **Step 2: Run test to verify it fails**

- [ ] **Step 3: Implement style_utils.py**

Consolidate from all 5 source files. Use `openpyxl.utils` for column conversions. Each function should have clear type hints and a one-line docstring.

- [ ] **Step 4: Run test to verify it passes**

- [ ] **Step 5: Commit**

```bash
git add lib/excel/style_utils.py tests/lib/test_style_utils.py
git commit -m "feat: extract style_utils with consolidated merge/color/border helpers"
```

---

### Task 5: Extract lib/data/type_inference.py and lib/data/schema_matcher.py

**Files:**
- Create: `lib/data/type_inference.py`
- Create: `lib/data/schema_matcher.py`
- Source: `server/services/parquet_exporter.py` (`_infer_and_coerce_types`, `_apply_schema_overrides`)
- Source: `server/services/schema_matcher.py` (similarity functions)
- Test: `tests/lib/test_type_inference.py`
- Test: `tests/lib/test_schema_matcher.py`

- [ ] **Step 1: Write failing test for type_inference**

```python
# tests/lib/test_type_inference.py
import pandas as pd
from lib.data.type_inference import infer_and_coerce_types, apply_schema_overrides

def test_infer_numeric_strings():
    df = pd.DataFrame({"amount": ["100", "200.5", "300"]})
    result = infer_and_coerce_types(df)
    assert result["amount"].dtype in ("float64", "int64")

def test_infer_date_strings():
    df = pd.DataFrame({"date": ["2024-01-01", "2024-02-15"]})
    result = infer_and_coerce_types(df)
    assert "datetime" in str(result["date"].dtype)

def test_schema_override():
    df = pd.DataFrame({"val": [1, 2, 3]})
    result = apply_schema_overrides(df, {"val": "string"})
    assert result["val"].dtype == "object" or result["val"].dtype.name == "string"
```

- [ ] **Step 2: Implement type_inference.py**

Extract from `parquet_exporter._infer_and_coerce_types` and `_apply_schema_overrides`. Remove `EXPORT_DIR` references.

- [ ] **Step 3: Run test to verify it passes**

- [ ] **Step 4: Write failing test for schema_matcher**

```python
# tests/lib/test_schema_matcher.py
from lib.data.schema_matcher import (
    levenshtein, normalize_name, compute_name_similarity,
    compute_type_compatibility, build_mapping_candidates,
)

def test_levenshtein_identical():
    assert levenshtein("hello", "hello") == 0

def test_levenshtein_different():
    assert levenshtein("kitten", "sitting") == 3

def test_normalize_name():
    assert normalize_name("Customer_ID") == "customerid"

def test_name_similarity_exact():
    assert compute_name_similarity("customer_id", "customer_id") == 1.0

def test_name_similarity_similar():
    score = compute_name_similarity("cust_id", "customer_id")
    assert score > 0.5

def test_type_compatibility_same():
    assert compute_type_compatibility("string", "string") == 1.0

def test_build_candidates():
    source = [{"name": "id", "type": "integer"}]
    target = [{"name": "customer_id", "type": "long"}]
    result = build_mapping_candidates(source, target)
    assert len(result) > 0
    assert result[0]["source"] == "id"
```

- [ ] **Step 5: Implement schema_matcher.py**

Extract from `server/services/schema_matcher.py`. Exclude `get_target_columns` (requires workspace client). Make all private helpers public.

- [ ] **Step 6: Run tests**

Run: `PYTHONPATH=. pytest tests/lib/test_type_inference.py tests/lib/test_schema_matcher.py -v`

- [ ] **Step 7: Commit**

```bash
git add lib/data/type_inference.py lib/data/schema_matcher.py tests/lib/test_type_inference.py tests/lib/test_schema_matcher.py
git commit -m "feat: extract type_inference and schema_matcher"
```

---

### Task 6: Extract lib/data/data_quality.py and lib/data/parquet_utils.py

**Files:**
- Create: `lib/data/data_quality.py`
- Create: `lib/data/parquet_utils.py`
- Source: `server/services/data_cleanser.py` (statistical functions only)
- Source: `server/services/parquet_exporter.py` (metadata + export)
- Test: `tests/lib/test_data_quality.py`
- Test: `tests/lib/test_parquet_utils.py`

- [ ] **Step 1: Write failing test for data_quality**

```python
# tests/lib/test_data_quality.py
import pandas as pd
from lib.data.data_quality import get_column_statistics, analyze_data_quality, detect_mixed_types

def test_column_statistics():
    df = pd.DataFrame({"val": [1, 2, 3, None, 5]})
    stats = get_column_statistics(df)
    assert len(stats) == 1
    assert stats[0]["null_count"] == 1

def test_analyze_quality_finds_nulls():
    df = pd.DataFrame({"name": ["Alice", None, "Charlie"]})
    issues = analyze_data_quality(df)
    null_issues = [i for i in issues if "null" in i.get("issue", "").lower()]
    assert len(null_issues) > 0

def test_detect_mixed_types_clean():
    s = pd.Series([1, 2, 3])
    assert detect_mixed_types(s) is None

def test_detect_mixed_types_mixed():
    s = pd.Series([1, "two", 3])
    result = detect_mixed_types(s)
    assert result is not None
```

- [ ] **Step 2: Implement data_quality.py**

Extract `get_column_statistics`, `_detect_mixed_types`, `_detect_potential_date_strings`, and `analyze_data_quality` from `data_cleanser.py`. Exclude `analyze_with_ai` and `apply_cleansing` (LLM-dependent or fragile).

- [ ] **Step 3: Write failing test for parquet_utils**

```python
# tests/lib/test_parquet_utils.py
import os
import tempfile
import pandas as pd
from lib.data.parquet_utils import export_dataframe_to_parquet, get_parquet_metadata

def test_export_and_metadata():
    df = pd.DataFrame({"id": [1, 2], "name": ["a", "b"]})
    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "test.parquet")
        result_path = export_dataframe_to_parquet(df, path)
        assert os.path.exists(result_path)

        meta = get_parquet_metadata(result_path)
        assert meta["row_count"] == 2
        assert len(meta["columns"]) == 2
```

- [ ] **Step 4: Implement parquet_utils.py**

Extract from `parquet_exporter`. Key change: `export_dataframe_to_parquet` takes an explicit `output_path` instead of constructing one from `EXPORT_DIR` + `job_id`. Uses `type_inference.infer_and_coerce_types` and `column_utils.sanitize_column_names` from sibling modules.

- [ ] **Step 5: Run tests**

Run: `PYTHONPATH=. pytest tests/lib/test_data_quality.py tests/lib/test_parquet_utils.py -v`

- [ ] **Step 6: Update lib/data/__init__.py with re-exports**

- [ ] **Step 7: Commit**

```bash
git add lib/data/ tests/lib/test_data_quality.py tests/lib/test_parquet_utils.py
git commit -m "feat: extract data_quality and parquet_utils"
```

---

### Task 7: Extract lib/excel/cell_features.py and lib/excel/parser.py

**Files:**
- Create: `lib/excel/cell_features.py`
- Create: `lib/excel/parser.py`
- Source: `server/services/cell_features.py`
- Source: `server/services/excel_parser.py`
- Test: `tests/lib/test_cell_features.py`
- Test: `tests/lib/test_parser.py`

- [ ] **Step 1: Write failing test for cell_features**

```python
# tests/lib/test_cell_features.py
from lib.excel.cell_features import (
    sample_rows, infer_data_type, number_format_category,
    is_date_like, is_percentage, is_currency, has_special_chars,
)
from datetime import datetime

def test_sample_rows_small():
    result = sample_rows(10, budget=200)
    assert result == list(range(1, 11))

def test_sample_rows_large():
    result = sample_rows(1000, budget=50)
    assert len(result) <= 50
    assert all(1 <= r <= 1000 for r in result)

def test_infer_data_type_number():
    assert infer_data_type(42, None) == "number"

def test_infer_data_type_date():
    assert infer_data_type(datetime(2024, 1, 1), None) == "date"

def test_infer_data_type_empty():
    assert infer_data_type(None, None) == "empty"

def test_number_format_category_currency():
    assert number_format_category("$#,##0.00") == "Currency"

def test_is_percentage():
    assert is_percentage("0.00%") is True
    assert is_percentage("General") is False

def test_is_currency():
    assert is_currency("$#,##0") is True

def test_has_special_chars():
    assert has_special_chars("hello!@#") is True
    assert has_special_chars("hello world") is False
```

- [ ] **Step 2: Implement cell_features.py**

Extract all type/format detection functions from `server/services/cell_features.py`. Border/color helpers are imported from `lib.excel.style_utils` instead of being re-defined. Remove `WorkbookCache` from app-specific import; accept it as optional param.

- [ ] **Step 3: Write failing test for parser**

```python
# tests/lib/test_parser.py
from lib.excel.parser import parse_workbook, read_sheet_data, get_cell_range_data, serialize_value
from datetime import datetime

def test_parse_workbook(simple_xlsx_path):
    sheets = parse_workbook(simple_xlsx_path)
    assert len(sheets) == 2
    assert sheets[0].name == "Sales"
    assert sheets[0].row_count >= 3

def test_read_sheet_data(simple_xlsx_path):
    data = read_sheet_data(simple_xlsx_path, "Sales", 1, 4, 1, 3)
    assert len(data) == 4
    assert data[0][0] == "Product"

def test_get_cell_range_data(simple_xlsx_path):
    data = get_cell_range_data(simple_xlsx_path, "Sales", "A1:C3")
    assert len(data) == 3

def test_serialize_value_datetime():
    result = serialize_value(datetime(2024, 1, 15))
    assert isinstance(result, str)

def test_serialize_value_none():
    assert serialize_value(None) is None
```

- [ ] **Step 4: Implement parser.py**

Extract from `server/services/excel_parser.py`. Use `lib.data.column_utils.deduplicate_headers` instead of defining it locally. Remove `get_sheet_preview` (app-specific shape). Keep `read_sheet_data`, `get_cell_range_data`, `get_merged_cells`, `read_sheet_with_merged_cells`, `serialize_value`.

- [ ] **Step 5: Run tests**

Run: `PYTHONPATH=. pytest tests/lib/test_cell_features.py tests/lib/test_parser.py -v`

- [ ] **Step 6: Commit**

```bash
git add lib/excel/cell_features.py lib/excel/parser.py tests/lib/test_cell_features.py tests/lib/test_parser.py
git commit -m "feat: extract cell_features and parser modules"
```

---

### Task 8: Extract lib/excel/workbook_cache.py, renderer.py, encoder.py

**Files:**
- Create: `lib/excel/workbook_cache.py`
- Create: `lib/excel/renderer.py`
- Create: `lib/excel/encoder.py`
- Source: `server/services/workbook_cache.py`
- Source: `server/services/sheet_renderer.py`
- Source: `server/services/sheet_encoder.py`

- [ ] **Step 1: Write tests for workbook_cache**

Adapt from `tests/test_workbook_cache.py`. Test lifecycle, context manager, `get_values_grid`, `get_merged_map`.

- [ ] **Step 2: Implement workbook_cache.py**

Direct extract from `server/services/workbook_cache.py` -- this module has no app dependencies. Only uses `openpyxl` and `threading`.

- [ ] **Step 3: Write tests for renderer**

Test `render_sheet_to_html` returns valid HTML, `should_use_vision` returns bool, `merge_detection_results` handles empty/overlapping inputs. Skip image tests if Pillow unavailable.

- [ ] **Step 4: Implement renderer.py**

Extract from `server/services/sheet_renderer.py`. Replace inline color/border helpers with imports from `lib.excel.style_utils`. Remove `should_use_vision_for_sheet` (depends on `server.config`). Remove `merge_heuristic_with_llm` (depends on `DetectedTable` model).

- [ ] **Step 5: Write tests for encoder**

Adapt from `tests/test_sheet_compressor.py`. Test `classify_row`, `encode_sheet_compressed` output format, anchor detection.

- [ ] **Step 6: Implement encoder.py**

Extract from `server/services/sheet_encoder.py`. Import helpers from `lib.excel.style_utils` and `lib.excel.cell_features`. Remove activity_log calls.

- [ ] **Step 7: Run all excel tests (including new modules)**

Run: `PYTHONPATH=. pytest tests/lib/ -k "style_utils or cell_features or parser or workbook_cache or renderer or encoder" -v`

- [ ] **Step 8: Update lib/excel/__init__.py**

- [ ] **Step 9: Commit**

```bash
git add lib/excel/ tests/lib/
git commit -m "feat: extract workbook_cache, renderer, and encoder"
```

---

### Task 9: Extract lib/detection/ (table_detector + complexity)

**Files:**
- Create: `lib/detection/table_detector.py`
- Create: `lib/detection/complexity.py`
- Create: `lib/detection/models.py` (minimal DetectedTable dataclass)
- Source: `server/services/table_detector.py`
- Source: `server/services/complexity_scorer.py`
- Test: `tests/lib/test_table_detector.py`
- Test: `tests/lib/test_complexity.py`

- [ ] **Step 1: Create minimal DetectedTable model**

```python
# lib/detection/models.py
from dataclasses import dataclass, field
from typing import Optional

@dataclass
class DetectedTable:
    region_id: str
    sheet_name: str
    location: str
    classification: str = "data_table"
    confidence: float = 0.0
    row_count: int = 0
    col_count: int = 0
    header_row_index: Optional[int] = None
    detection_method: str = "unknown"
    suggested_name: Optional[str] = None
    preview_rows: list = field(default_factory=list)
    suggested_columns: list = field(default_factory=list)
```

- [ ] **Step 2: Write tests for complexity**

Adapt from `tests/test_complexity_scorer.py`. Test trivial/simple/complex scoring, signal extraction.

- [ ] **Step 3: Implement complexity.py**

Extract from `server/services/complexity_scorer.py`. Use `lib.excel.style_utils.merge_col_span` instead of `_parse_merge_col_span`.

- [ ] **Step 4: Write tests for table_detector**

Adapt from `tests/test_table_detection.py`. Test heuristic detection, formatting-aware bordered region, fallback chain.

- [ ] **Step 5: Implement table_detector.py**

Extract from `server/services/table_detector.py`. Use `lib.excel.style_utils` for merge/border/IoU. Use `lib.excel.cell_features` for feature extraction. Use `lib.detection.models.DetectedTable` instead of `server.models.job.DetectedTable`. Wrap gridgulp in try/except for optional dependency.

- [ ] **Step 6: Run tests**

Run: `PYTHONPATH=. pytest tests/lib/test_complexity.py tests/lib/test_table_detector.py -v`

- [ ] **Step 7: Commit**

```bash
git add lib/detection/ tests/lib/test_table_detector.py tests/lib/test_complexity.py
git commit -m "feat: extract table_detector and complexity scorer"
```

---

### Task 10: Extract lib/transform/ (code_validator + executor)

**Files:**
- Create: `lib/transform/code_validator.py`
- Create: `lib/transform/executor.py`
- Source: `server/services/code_executor.py`
- Source: `server/services/transform_executor.py`
- Test: `tests/lib/test_code_validator.py`
- Test: `tests/lib/test_executor.py`

- [ ] **Step 1: Write tests for code_validator**

Adapt from `tests/test_code_executor.py`:

```python
# tests/lib/test_code_validator.py
from lib.transform.code_validator import validate_code

def test_safe_code():
    ok, msg = validate_code("df['col'] = df['col'].str.strip()")
    assert ok is True

def test_blocks_os():
    ok, msg = validate_code("import os; os.system('rm -rf /')")
    assert ok is False

def test_blocks_subprocess():
    ok, msg = validate_code("import subprocess")
    assert ok is False

def test_blocks_eval():
    ok, msg = validate_code("eval('1+1')")
    assert ok is False

def test_blocks_exec():
    ok, msg = validate_code("exec('print(1)')")
    assert ok is False

def test_empty_code():
    ok, msg = validate_code("")
    assert ok is False
```

- [ ] **Step 2: Implement code_validator.py**

Extract `validate_code`, `BLOCKED_MODULES`, `DANGEROUS_PATTERNS` from `code_executor.py`.

- [ ] **Step 3: Write tests for executor**

```python
# tests/lib/test_executor.py
from lib.transform.executor import patch_transform_code

def test_patch_replaces_applymap():
    code = "df.applymap(str)"
    result = patch_transform_code(code)
    assert "applymap" not in result
    assert ".map(" in result
```

- [ ] **Step 4: Implement executor.py**

Extract `_execute_in_sandbox` and `_patch_transform_code` from `transform_executor.py`. Remove `activity_log`, pool globals, and `execute_all_sheets`. The sandbox function takes explicit paths (no job store).

- [ ] **Step 5: Run tests**

Run: `PYTHONPATH=. pytest tests/lib/test_code_validator.py tests/lib/test_executor.py -v`

- [ ] **Step 6: Commit**

```bash
git add lib/transform/ tests/lib/test_code_validator.py tests/lib/test_executor.py
git commit -m "feat: extract code_validator and sandbox executor"
```

---

### Task 11: Final __init__.py exports and full test suite

**Files:**
- Modify: all `lib/*/__init__.py` files
- Modify: `lib/__init__.py`

- [ ] **Step 1: Update all __init__.py files with public API re-exports**

Each sub-package exports its key functions so users can do:
```python
from lib.excel import parse_workbook, extract_cell_features, render_sheet_to_html
from lib.data import deduplicate_headers, compute_name_similarity, get_column_statistics
from lib.detection import detect_tables, score_sheet_complexity
from lib.transform import validate_code
from lib.common import LRUTTLCache, select_model
```

- [ ] **Step 2: Run the full test suite**

Run: `PYTHONPATH=. pytest tests/lib/ -v --tb=short`
Expected: All tests PASS

- [ ] **Step 3: Verify no imports from server/**

Run: `rg "from server\." lib/ --type py`
Expected: zero matches

Run: `rg "import server" lib/ --type py`
Expected: zero matches

- [ ] **Step 4: Commit**

```bash
git add lib/ tests/lib/
git commit -m "feat: finalize lib/ public API and verify full test suite"
```

---

### Task 12: Write lib/README.md documentation

**Files:**
- Create: `lib/README.md`

- [ ] **Step 1: Write README with module overview, install requirements, and usage examples**

Include:
- Purpose and scope
- Directory structure
- Quick-start usage examples for each sub-package
- External dependency list
- How to run tests

- [ ] **Step 2: Commit**

```bash
git add lib/README.md
git commit -m "docs: add README for reusable library"
```
