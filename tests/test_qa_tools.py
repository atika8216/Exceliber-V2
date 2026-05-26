"""Unit tests for server.services.qa_tools — the 6 QA agent tools."""

import json
import pytest

from server.models.job import Job, SheetInfo, DetectedTable
from server.services.qa_tools import (
    _a1_to_rc,
    _rc_to_a1,
    _parse_range,
    get_cell_range,
    filter_rows,
    aggregate,
    lookup,
    arithmetic,
    search_blocks,
    dispatch_tool,
    TOOL_SCHEMAS,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _sample_job() -> Job:
    """Build a minimal Job with one sheet / one table for testing."""
    table = DetectedTable(
        region_id="t1",
        sheet_name="Sales",
        location="A1:C5",
        suggested_name="sales_data",
        row_count=4,
        col_count=3,
        suggested_columns=[
            {"name": "Product"},
            {"name": "Region"},
            {"name": "Revenue"},
        ],
        preview_rows=[
            {"Product": "Widget A", "Region": "North", "Revenue": "100"},
            {"Product": "Widget B", "Region": "South", "Revenue": "250"},
            {"Product": "Widget A", "Region": "East", "Revenue": "175"},
            {"Product": "Widget C", "Region": "North", "Revenue": "300"},
        ],
    )
    sheet = SheetInfo(name="Sales", index=0, row_count=5, col_count=3, tables=[table])
    return Job(id="test-1", filename="test.xlsx", mode="smart_parse", sheets=[sheet])


# ---------------------------------------------------------------------------
# A1-range helper tests
# ---------------------------------------------------------------------------

class TestA1Helpers:
    def test_a1_to_rc(self):
        assert _a1_to_rc("A1") == (0, 0)
        assert _a1_to_rc("B3") == (2, 1)
        assert _a1_to_rc("Z1") == (0, 25)
        assert _a1_to_rc("AA1") == (0, 26)

    def test_rc_to_a1(self):
        assert _rc_to_a1(0, 0) == "A1"
        assert _rc_to_a1(2, 1) == "B3"
        assert _rc_to_a1(0, 25) == "Z1"
        assert _rc_to_a1(0, 26) == "AA1"

    def test_parse_range(self):
        r1, c1, r2, c2 = _parse_range("A1:C5")
        assert (r1, c1, r2, c2) == (0, 0, 4, 2)

    def test_roundtrip(self):
        for row in range(5):
            for col in range(5):
                ref = _rc_to_a1(row, col)
                assert _a1_to_rc(ref) == (row, col)


# ---------------------------------------------------------------------------
# get_cell_range
# ---------------------------------------------------------------------------

class TestGetCellRange:
    def test_valid_range(self):
        job = _sample_job()
        result = get_cell_range(job, "Sales", "A2:C3")
        assert "error" not in result or result.get("error") is None
        assert len(result["evidence_cells"]) > 0

    def test_unknown_sheet(self):
        job = _sample_job()
        result = get_cell_range(job, "NonExistent", "A1:B2")
        assert result.get("error") is not None

    def test_invalid_range(self):
        job = _sample_job()
        result = get_cell_range(job, "Sales", "bad-range")
        assert result.get("error") is not None


# ---------------------------------------------------------------------------
# filter_rows
# ---------------------------------------------------------------------------

class TestFilterRows:
    def test_equality_filter(self):
        job = _sample_job()
        result = filter_rows(job, "Sales", "sales_data", "Region", "==", "North")
        assert "error" not in result or result.get("error") is None
        rows = result["result"]
        assert isinstance(rows, list)
        assert len(rows) == 2
        assert all(r["Region"] == "North" for r in rows)

    def test_contains_filter(self):
        job = _sample_job()
        result = filter_rows(job, "Sales", "sales_data", "Product", "contains", "Widget")
        assert isinstance(result["result"], list)
        assert len(result["result"]) == 4

    def test_missing_column(self):
        job = _sample_job()
        result = filter_rows(job, "Sales", "sales_data", "NonExistent", "==", "x")
        assert result.get("error") is not None

    def test_unknown_table(self):
        job = _sample_job()
        result = filter_rows(job, "Sales", "bad_table", "Region", "==", "North")
        assert result.get("error") is not None


# ---------------------------------------------------------------------------
# aggregate
# ---------------------------------------------------------------------------

class TestAggregate:
    def test_sum(self):
        job = _sample_job()
        result = aggregate(job, "Sales", "sales_data", "Revenue", "sum")
        assert result["result"] == 825.0

    def test_avg(self):
        job = _sample_job()
        result = aggregate(job, "Sales", "sales_data", "Revenue", "avg")
        assert abs(result["result"] - 206.25) < 0.01

    def test_count(self):
        job = _sample_job()
        result = aggregate(job, "Sales", "sales_data", "Revenue", "count")
        assert result["result"] == 4

    def test_min_max(self):
        job = _sample_job()
        assert aggregate(job, "Sales", "sales_data", "Revenue", "min")["result"] == 100.0
        assert aggregate(job, "Sales", "sales_data", "Revenue", "max")["result"] == 300.0

    def test_evidence_cells_populated(self):
        job = _sample_job()
        result = aggregate(job, "Sales", "sales_data", "Revenue", "sum")
        assert len(result["evidence_cells"]) == 4

    def test_bad_operation(self):
        job = _sample_job()
        result = aggregate(job, "Sales", "sales_data", "Revenue", "median")
        assert result.get("error") is not None


# ---------------------------------------------------------------------------
# lookup
# ---------------------------------------------------------------------------

class TestLookup:
    def test_basic_lookup(self):
        job = _sample_job()
        result = lookup(job, "Sales", "sales_data", "Product", "Widget B", "Revenue")
        assert result["result"] == "250"
        assert len(result["evidence_cells"]) == 1

    def test_case_insensitive(self):
        job = _sample_job()
        result = lookup(job, "Sales", "sales_data", "Product", "widget b", "Revenue")
        assert result["result"] == "250"

    def test_not_found(self):
        job = _sample_job()
        result = lookup(job, "Sales", "sales_data", "Product", "Widget Z", "Revenue")
        assert result.get("error") is not None


# ---------------------------------------------------------------------------
# arithmetic
# ---------------------------------------------------------------------------

class TestArithmetic:
    def test_basic_expression(self):
        result = arithmetic("245.3 / 1000 * 100")
        assert abs(result["result"] - 24.53) < 0.001

    def test_addition(self):
        result = arithmetic("100 + 250 + 175 + 300")
        assert result["result"] == 825.0

    def test_power(self):
        result = arithmetic("2 ** 10")
        assert result["result"] == 1024.0

    def test_invalid_expression(self):
        result = arithmetic("import os")
        assert result.get("error") is not None

    def test_no_evidence(self):
        result = arithmetic("1 + 1")
        assert result["evidence_cells"] == []


# ---------------------------------------------------------------------------
# search_blocks (fallback text scan)
# ---------------------------------------------------------------------------

class TestSearchBlocks:
    def test_finds_matching_data(self):
        job = _sample_job()
        result = search_blocks(job, "Widget")
        assert isinstance(result["result"], list)
        assert len(result["result"]) > 0

    def test_no_match(self):
        job = _sample_job()
        result = search_blocks(job, "zzz_nonexistent_zzz")
        res = result["result"]
        assert res == "No matching blocks found" or len(res) == 0


# ---------------------------------------------------------------------------
# TOOL_SCHEMAS validation
# ---------------------------------------------------------------------------

class TestToolSchemas:
    def test_six_schemas(self):
        assert len(TOOL_SCHEMAS) == 6

    def test_all_have_correct_structure(self):
        for schema in TOOL_SCHEMAS:
            assert schema["type"] == "function"
            fn = schema["function"]
            assert "name" in fn
            assert "description" in fn
            assert "parameters" in fn
            assert fn["parameters"]["type"] == "object"

    def test_expected_tool_names(self):
        names = {s["function"]["name"] for s in TOOL_SCHEMAS}
        assert names == {"get_cell_range", "filter_rows", "aggregate", "lookup", "arithmetic", "search_blocks"}


# ---------------------------------------------------------------------------
# dispatch_tool
# ---------------------------------------------------------------------------

class TestDispatchTool:
    def test_dispatch_aggregate(self):
        job = _sample_job()
        tc = {
            "id": "call_1",
            "function": {
                "name": "aggregate",
                "arguments": json.dumps({"sheet": "Sales", "table_name": "sales_data", "column": "Revenue", "operation": "sum"}),
            },
        }
        result = dispatch_tool(tc, job)
        assert result["result"] == 825.0

    def test_dispatch_arithmetic(self):
        job = _sample_job()
        tc = {
            "id": "call_2",
            "function": {
                "name": "arithmetic",
                "arguments": json.dumps({"expression": "100 + 200"}),
            },
        }
        result = dispatch_tool(tc, job)
        assert result["result"] == 300.0

    def test_dispatch_unknown_tool(self):
        job = _sample_job()
        tc = {
            "id": "call_3",
            "function": {"name": "unknown_tool", "arguments": "{}"},
        }
        result = dispatch_tool(tc, job)
        assert result.get("error") is not None

    def test_dispatch_bad_json(self):
        job = _sample_job()
        tc = {
            "id": "call_4",
            "function": {"name": "aggregate", "arguments": "not-json"},
        }
        result = dispatch_tool(tc, job)
        assert result.get("error") is not None
