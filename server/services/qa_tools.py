"""Six specialized tools for the Spreadsheet Q&A Agent (Phase B).

Each tool returns ``{result, evidence_cells, error?}`` so the agent can
build cell-level provenance for every answer.
"""

import ast
import json
import logging
import operator
import re
from typing import Any, Optional

import pandas as pd

from server.models.job import Job, SheetInfo, DetectedTable

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# A1-range helpers
# ---------------------------------------------------------------------------

_COL_RE = re.compile(r"^([A-Z]+)(\d+)$", re.IGNORECASE)


def _a1_to_rc(ref: str) -> tuple[int, int]:
    """Convert an A1-style reference to 0-based (row, col)."""
    m = _COL_RE.match(ref.strip())
    if not m:
        raise ValueError(f"Invalid cell reference: {ref}")
    letters, row_str = m.group(1).upper(), m.group(2)
    col = 0
    for ch in letters:
        col = col * 26 + (ord(ch) - ord("A") + 1)
    return int(row_str) - 1, col - 1


def _rc_to_a1(row: int, col: int) -> str:
    """Convert 0-based (row, col) to A1-style reference."""
    letters = ""
    c = col + 1
    while c > 0:
        c, rem = divmod(c - 1, 26)
        letters = chr(rem + ord("A")) + letters
    return f"{letters}{row + 1}"


def _parse_range(range_str: str) -> tuple[int, int, int, int]:
    """Parse 'A1:D10' -> (row_start, col_start, row_end, col_end) 0-based inclusive."""
    parts = range_str.split(":")
    if len(parts) != 2:
        raise ValueError(f"Expected range like A1:D10, got: {range_str}")
    r1, c1 = _a1_to_rc(parts[0])
    r2, c2 = _a1_to_rc(parts[1])
    return min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)


# ---------------------------------------------------------------------------
# Workbook data helpers
# ---------------------------------------------------------------------------

def _find_sheet(job: Job, sheet_name: str) -> Optional[SheetInfo]:
    for s in job.sheets:
        if s.name.lower() == sheet_name.lower():
            return s
    return None


def _find_table(sheet: SheetInfo, table_name: str) -> Optional[DetectedTable]:
    for t in sheet.tables:
        name = (t.suggested_name or t.region_id or "").lower()
        if name == table_name.lower() or t.region_id.lower() == table_name.lower():
            return t
    return None


def _table_to_df(table: DetectedTable) -> pd.DataFrame:
    """Build a DataFrame from a table's preview_rows and suggested_columns."""
    if table.preview_rows:
        df = pd.DataFrame(table.preview_rows)
        return df
    return pd.DataFrame()


def _default_sheet(job: Job) -> Optional[SheetInfo]:
    """Return the first sheet that has at least one table."""
    for s in job.sheets:
        if s.tables:
            return s
    return job.sheets[0] if job.sheets else None


def _resolve_sheet_and_table(
    job: Job,
    sheet_name: Optional[str],
    table_name: Optional[str],
) -> tuple[Optional[SheetInfo], Optional[DetectedTable]]:
    sheet = _find_sheet(job, sheet_name) if sheet_name else _default_sheet(job)
    if not sheet:
        return None, None
    if table_name:
        table = _find_table(sheet, table_name)
    else:
        table = sheet.tables[0] if sheet.tables else None
    return sheet, table


# ---------------------------------------------------------------------------
# Tool: get_cell_range
# ---------------------------------------------------------------------------

def get_cell_range(job: Job, sheet: str, range_str: str) -> dict[str, Any]:
    """Read specific cells from the parsed workbook data."""
    sheet_info = _find_sheet(job, sheet)
    if not sheet_info:
        return {"result": None, "evidence_cells": [], "error": f"Sheet '{sheet}' not found"}

    try:
        r1, c1, r2, c2 = _parse_range(range_str)
    except ValueError as e:
        return {"result": None, "evidence_cells": [], "error": str(e)}

    cells: list[dict] = []
    evidence: list[dict] = []

    for table in sheet_info.tables:
        df = _table_to_df(table)
        if df.empty:
            continue
        try:
            loc_r1, loc_c1, loc_r2, loc_c2 = _parse_range(table.location)
        except ValueError:
            loc_r1, loc_c1 = 0, 0
            loc_r2 = loc_r1 + len(df) - 1
            loc_c2 = loc_c1 + len(df.columns) - 1

        for abs_row in range(r1, r2 + 1):
            for abs_col in range(c1, c2 + 1):
                rel_row = abs_row - loc_r1 - 1  # skip header
                rel_col = abs_col - loc_c1
                if 0 <= rel_row < len(df) and 0 <= rel_col < len(df.columns):
                    col_name = df.columns[rel_col]
                    value = df.iloc[rel_row, rel_col]
                    ref = _rc_to_a1(abs_row, abs_col)
                    cells.append({"cell_ref": ref, "value": str(value), "column": col_name})
                    evidence.append({
                        "sheet": sheet_info.name, "row": abs_row,
                        "col": abs_col, "value": str(value), "cell_ref": ref,
                    })

    return {"result": cells if cells else "No data found in range", "evidence_cells": evidence}


# ---------------------------------------------------------------------------
# Tool: filter_rows
# ---------------------------------------------------------------------------

_FILTER_OPS = {
    "==": operator.eq, "!=": operator.ne,
    ">": operator.gt, ">=": operator.ge,
    "<": operator.lt, "<=": operator.le,
    "contains": lambda a, b: a.astype(str).str.contains(str(b), case=False, na=False),
}


def filter_rows(
    job: Job, sheet: str, table_name: str,
    column: str, op: str, value: str,
) -> dict[str, Any]:
    """Filter table rows matching a condition. Returns max 20 rows."""
    sheet_info, table = _resolve_sheet_and_table(job, sheet, table_name)
    if not sheet_info or not table:
        return {"result": None, "evidence_cells": [], "error": f"Table '{table_name}' not found"}

    df = _table_to_df(table)
    if column not in df.columns:
        return {"result": None, "evidence_cells": [], "error": f"Column '{column}' not found. Available: {list(df.columns)}"}

    filter_fn = _FILTER_OPS.get(op)
    if not filter_fn:
        return {"result": None, "evidence_cells": [], "error": f"Unsupported operator '{op}'. Use: {list(_FILTER_OPS.keys())}"}

    try:
        col_series = pd.to_numeric(df[column], errors="coerce")
        if col_series.notna().sum() > len(df) * 0.5:
            numeric_val = float(value)
            mask = filter_fn(col_series, numeric_val)
        else:
            mask = filter_fn(df[column], value)
    except (ValueError, TypeError):
        mask = filter_fn(df[column], value)

    filtered = df[mask].head(20)

    try:
        loc_r1, _, _, _ = _parse_range(table.location)
        data_start = loc_r1 + 1
    except (ValueError, AttributeError):
        data_start = 1

    evidence: list[dict] = []
    col_idx = list(df.columns).index(column)
    for df_row_idx in filtered.index:
        abs_row = data_start + int(df_row_idx)
        evidence.append({
            "sheet": sheet_info.name, "row": abs_row,
            "col": col_idx, "value": str(filtered.loc[df_row_idx, column]),
            "cell_ref": _rc_to_a1(abs_row, col_idx),
        })

    return {
        "result": filtered.to_dict(orient="records"),
        "evidence_cells": evidence,
    }


# ---------------------------------------------------------------------------
# Tool: aggregate
# ---------------------------------------------------------------------------

_AGG_OPS = {"sum", "avg", "mean", "min", "max", "count"}


def aggregate(
    job: Job, sheet: str, table_name: str,
    column: str, operation: str,
) -> dict[str, Any]:
    """Compute a summary statistic on a table column."""
    sheet_info, table = _resolve_sheet_and_table(job, sheet, table_name)
    if not sheet_info or not table:
        return {"result": None, "evidence_cells": [], "error": f"Table '{table_name}' not found"}

    df = _table_to_df(table)
    if column not in df.columns:
        return {"result": None, "evidence_cells": [], "error": f"Column '{column}' not found. Available: {list(df.columns)}"}

    op_name = operation.lower()
    if op_name not in _AGG_OPS:
        return {"result": None, "evidence_cells": [], "error": f"Unsupported operation '{operation}'. Use: {list(_AGG_OPS)}"}

    series = pd.to_numeric(df[column], errors="coerce")
    if op_name == "count":
        result_val = int(series.notna().sum())
    elif op_name == "sum":
        result_val = float(series.sum())
    elif op_name in ("avg", "mean"):
        result_val = float(series.mean())
    elif op_name == "min":
        result_val = float(series.min())
    elif op_name == "max":
        result_val = float(series.max())
    else:
        result_val = None

    try:
        loc_r1, _, _, _ = _parse_range(table.location)
        data_start = loc_r1 + 1
    except (ValueError, AttributeError):
        data_start = 1

    col_idx = list(df.columns).index(column)
    evidence: list[dict] = []
    for i in range(len(df)):
        val = series.iloc[i]
        if pd.notna(val):
            abs_row = data_start + i
            evidence.append({
                "sheet": sheet_info.name, "row": abs_row,
                "col": col_idx, "value": str(df.iloc[i][column]),
                "cell_ref": _rc_to_a1(abs_row, col_idx),
            })

    return {"result": result_val, "evidence_cells": evidence}


# ---------------------------------------------------------------------------
# Tool: lookup
# ---------------------------------------------------------------------------

def lookup(
    job: Job, sheet: str, table_name: str,
    key_column: str, key_value: str, return_column: str,
) -> dict[str, Any]:
    """Find a single value by looking up a key in one column and returning another."""
    sheet_info, table = _resolve_sheet_and_table(job, sheet, table_name)
    if not sheet_info or not table:
        return {"result": None, "evidence_cells": [], "error": f"Table '{table_name}' not found"}

    df = _table_to_df(table)
    for col in (key_column, return_column):
        if col not in df.columns:
            return {"result": None, "evidence_cells": [], "error": f"Column '{col}' not found. Available: {list(df.columns)}"}

    mask = df[key_column].astype(str).str.strip().str.lower() == str(key_value).strip().lower()
    matches = df[mask]
    if matches.empty:
        return {"result": None, "evidence_cells": [], "error": f"No row with {key_column}='{key_value}'"}

    row_idx = matches.index[0]
    value = matches.iloc[0][return_column]

    try:
        loc_r1, _, _, _ = _parse_range(table.location)
        data_start = loc_r1 + 1
    except (ValueError, AttributeError):
        data_start = 1

    abs_row = data_start + int(row_idx)
    ret_col_idx = list(df.columns).index(return_column)
    evidence = [{
        "sheet": sheet_info.name, "row": abs_row,
        "col": ret_col_idx, "value": str(value),
        "cell_ref": _rc_to_a1(abs_row, ret_col_idx),
    }]

    return {"result": str(value), "evidence_cells": evidence}


# ---------------------------------------------------------------------------
# Tool: arithmetic
# ---------------------------------------------------------------------------

_SAFE_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
}


def _safe_eval_node(node: ast.AST) -> float:
    """Recursively evaluate a numeric AST node."""
    if isinstance(node, ast.Expression):
        return _safe_eval_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp):
        op_fn = _SAFE_OPERATORS.get(type(node.op))
        if not op_fn:
            raise ValueError(f"Unsupported operator: {type(node.op).__name__}")
        return op_fn(_safe_eval_node(node.left), _safe_eval_node(node.right))
    if isinstance(node, ast.UnaryOp):
        op_fn = _SAFE_OPERATORS.get(type(node.op))
        if not op_fn:
            raise ValueError(f"Unsupported unary operator: {type(node.op).__name__}")
        return op_fn(_safe_eval_node(node.operand))
    raise ValueError(f"Unsupported expression node: {type(node).__name__}")


def arithmetic(expression: str) -> dict[str, Any]:
    """Safely evaluate a numeric math expression. No workbook access needed."""
    try:
        tree = ast.parse(expression.strip(), mode="eval")
        result_val = _safe_eval_node(tree)
        return {"result": result_val, "evidence_cells": []}
    except Exception as e:
        return {"result": None, "evidence_cells": [], "error": f"Arithmetic error: {e}"}


# ---------------------------------------------------------------------------
# Tool: search_blocks
# ---------------------------------------------------------------------------

def search_blocks(job: Job, query: str) -> dict[str, Any]:
    """Semantic search over sheet chunks. Uses Phase A chunk retriever when available."""
    from server.config import get_setting

    results: list[dict] = []
    evidence: list[dict] = []

    if get_setting("enhanced_detection_v2", False):
        try:
            from lib.data.chunk_utils import chunk_sheet
            from server.services.chunk_retriever import retrieve_chunks

            all_chunks = []
            for sheet in job.sheets:
                grid = _build_text_grid(sheet)
                if grid:
                    all_chunks.extend(chunk_sheet(grid, sheet.name))

            if all_chunks:
                ranked = retrieve_chunks(query, all_chunks, top_k=5)
                for chunk, score in ranked:
                    results.append({
                        "sheet": chunk.sheet,
                        "rows": f"{chunk.row_start + 1}-{chunk.row_end}",
                        "cols": f"{chunk.col_start + 1}-{chunk.col_end}",
                        "text": chunk.text[:500],
                        "score": round(score, 4),
                    })
                return {"result": results, "evidence_cells": evidence}
        except Exception as e:
            logger.warning("Chunk retriever failed, falling back to text scan: %s", e)

    query_lower = query.lower()
    for sheet in job.sheets:
        for table in sheet.tables:
            df = _table_to_df(table)
            if df.empty:
                continue
            text_repr = df.to_string(max_rows=50, max_cols=20)
            if query_lower in text_repr.lower():
                results.append({
                    "sheet": sheet.name,
                    "table": table.suggested_name or table.region_id,
                    "text": text_repr[:500],
                    "score": 1.0,
                })

    return {"result": results if results else "No matching blocks found", "evidence_cells": evidence}


def _build_text_grid(sheet: SheetInfo) -> list[list[tuple[object, dict]]]:
    """Build a minimal grid from a sheet's table data for chunk_sheet()."""
    max_row, max_col = 0, 0
    for table in sheet.tables:
        df = _table_to_df(table)
        if df.empty:
            continue
        try:
            r1, c1, r2, c2 = _parse_range(table.location)
        except ValueError:
            r1, c1 = 0, 0
            r2 = r1 + len(df)
            c2 = c1 + len(df.columns) - 1
        max_row = max(max_row, r2 + 1)
        max_col = max(max_col, c2 + 1)

    if max_row == 0 or max_col == 0:
        return []

    grid: list[list[tuple[object, dict]]] = [
        [(None, {}) for _ in range(max_col)] for _ in range(max_row)
    ]

    for table in sheet.tables:
        df = _table_to_df(table)
        if df.empty:
            continue
        try:
            r1, c1, _, _ = _parse_range(table.location)
        except ValueError:
            r1, c1 = 0, 0

        for ci, col_name in enumerate(df.columns):
            grid[r1][c1 + ci] = (str(col_name), {})

        for ri in range(len(df)):
            for ci in range(len(df.columns)):
                val = df.iloc[ri, ci]
                grid[r1 + 1 + ri][c1 + ci] = (val, {})

    return grid


# ---------------------------------------------------------------------------
# TOOL_SCHEMAS — OpenAI function-calling format
# ---------------------------------------------------------------------------

TOOL_SCHEMAS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "get_cell_range",
            "description": "Read specific cells from a sheet by A1 range (e.g. 'A1:D10'). Returns cell values with coordinates.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sheet": {"type": "string", "description": "Sheet name"},
                    "range": {"type": "string", "description": "A1 range, e.g. 'A1:D10'"},
                },
                "required": ["sheet", "range"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "filter_rows",
            "description": "Find rows in a table matching a condition. Returns up to 20 matching rows with cell references.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sheet": {"type": "string", "description": "Sheet name"},
                    "table_name": {"type": "string", "description": "Table name or region_id"},
                    "column": {"type": "string", "description": "Column to filter on"},
                    "operator": {"type": "string", "enum": ["==", "!=", ">", ">=", "<", "<=", "contains"], "description": "Comparison operator"},
                    "value": {"type": "string", "description": "Value to compare against"},
                },
                "required": ["sheet", "table_name", "column", "operator", "value"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "aggregate",
            "description": "Compute a summary statistic (sum, avg, min, max, count) on a table column.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sheet": {"type": "string", "description": "Sheet name"},
                    "table_name": {"type": "string", "description": "Table name or region_id"},
                    "column": {"type": "string", "description": "Column to aggregate"},
                    "operation": {"type": "string", "enum": ["sum", "avg", "min", "max", "count"], "description": "Aggregation operation"},
                },
                "required": ["sheet", "table_name", "column", "operation"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lookup",
            "description": "Find a value by looking up a key in one column and returning the value from another column.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sheet": {"type": "string", "description": "Sheet name"},
                    "table_name": {"type": "string", "description": "Table name or region_id"},
                    "key_column": {"type": "string", "description": "Column to search in"},
                    "key_value": {"type": "string", "description": "Value to look up"},
                    "return_column": {"type": "string", "description": "Column to return the value from"},
                },
                "required": ["sheet", "table_name", "key_column", "key_value", "return_column"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "arithmetic",
            "description": "Safely evaluate a numeric math expression, e.g. '245.3 / 1000 * 100'. Use for calculations on intermediate results.",
            "parameters": {
                "type": "object",
                "properties": {
                    "expression": {"type": "string", "description": "Math expression to evaluate"},
                },
                "required": ["expression"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_blocks",
            "description": "Semantic search over spreadsheet chunks. Use when you need to find data related to a topic across sheets.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query in natural language"},
                },
                "required": ["query"],
            },
        },
    },
]


# ---------------------------------------------------------------------------
# Tool dispatcher
# ---------------------------------------------------------------------------

def dispatch_tool(tool_call: dict, job: Job) -> dict[str, Any]:
    """Route a tool call to the correct implementation."""
    name = tool_call["function"]["name"]
    try:
        args = json.loads(tool_call["function"]["arguments"])
    except (json.JSONDecodeError, KeyError) as e:
        return {"result": None, "evidence_cells": [], "error": f"Failed to parse tool arguments: {e}"}

    if name == "get_cell_range":
        return get_cell_range(job, args.get("sheet", ""), args.get("range", ""))
    elif name == "filter_rows":
        return filter_rows(
            job, args.get("sheet", ""), args.get("table_name", ""),
            args.get("column", ""), args.get("operator", "=="), args.get("value", ""),
        )
    elif name == "aggregate":
        return aggregate(
            job, args.get("sheet", ""), args.get("table_name", ""),
            args.get("column", ""), args.get("operation", "sum"),
        )
    elif name == "lookup":
        return lookup(
            job, args.get("sheet", ""), args.get("table_name", ""),
            args.get("key_column", ""), args.get("key_value", ""), args.get("return_column", ""),
        )
    elif name == "arithmetic":
        return arithmetic(args.get("expression", ""))
    elif name == "search_blocks":
        return search_blocks(job, args.get("query", ""))
    else:
        return {"result": None, "evidence_cells": [], "error": f"Unknown tool: {name}"}
