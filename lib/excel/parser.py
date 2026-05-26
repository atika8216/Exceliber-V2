"""Workbook parsing: sheet reading, merged cells, formula evaluation, serialization."""

import re
from datetime import datetime
from typing import Optional

import openpyxl
from openpyxl.utils import get_column_letter, range_boundaries

from lib.data.column_utils import deduplicate_headers
from lib.excel.models import SheetInfo


def parse_workbook(file_path: str, wb_cache=None) -> list[SheetInfo]:
    """Parse an Excel workbook and return sheet metadata."""
    if wb_cache:
        wb = wb_cache.get_workbook()
        sheetnames = wb.sheetnames
    else:
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        sheetnames = wb.sheetnames

    sheets = []
    for idx, sheet_name in enumerate(sheetnames):
        ws = wb[sheet_name]
        row_count = ws.max_row or 0
        col_count = ws.max_column or 0

        if row_count == 0 or col_count == 0:
            actual_rows = list(ws.iter_rows(values_only=True))
            row_count = len(actual_rows)
            col_count = max((len(r) for r in actual_rows), default=0)

        sheets.append(SheetInfo(
            name=sheet_name,
            index=idx,
            row_count=row_count,
            col_count=col_count,
        ))

    if not wb_cache:
        wb.close()
    return sheets


def read_sheet_data(
    file_path: str,
    sheet_name: str,
    start_row: int = 1,
    end_row: Optional[int] = None,
    start_col: int = 1,
    end_col: Optional[int] = None,
    wb_cache=None,
) -> list[list]:
    """Read raw cell values from a specific sheet and range.

    When formula cells have stale/zero cached values, attempts to evaluate
    simple formulas (arithmetic on same-row cell references) in a second pass.
    """
    if wb_cache:
        ws = wb_cache.get_sheet(sheet_name)
        if end_row is None:
            end_row = ws.max_row or 1
        if end_col is None:
            end_col = ws.max_column or 1
        rows = wb_cache.get_values_grid(sheet_name, start_row, end_row, start_col, end_col)
    else:
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        ws = wb[sheet_name]
        if end_row is None:
            end_row = ws.max_row or 1
        if end_col is None:
            end_col = ws.max_column or 1
        rows = []
        for row in ws.iter_rows(
            min_row=start_row, max_row=end_row,
            min_col=start_col, max_col=end_col,
            values_only=True,
        ):
            rows.append(list(row))
        wb.close()

    if _has_stale_formulas(file_path, sheet_name, rows, start_row, end_row, start_col, end_col):
        rows = _evaluate_formulas(file_path, sheet_name, rows, start_row, end_row, start_col, end_col)

    return rows


def get_cell_range_data(
    file_path: str,
    sheet_name: str,
    cell_range: str,
    wb_cache=None,
) -> list[list]:
    """Read data from a specific cell range like 'A1:D10'."""
    min_col, min_row, max_col, max_row = range_boundaries(cell_range)
    return read_sheet_data(
        file_path, sheet_name, min_row, max_row, min_col, max_col, wb_cache=wb_cache
    )


def get_merged_cells(
    file_path: str,
    sheet_name: str,
    wb_cache=None,
) -> list[tuple[str, str]]:
    """Return merged cell ranges as list of (top_left_cell, range) tuples."""
    if wb_cache:
        ws = wb_cache.get_sheet(sheet_name)
    else:
        wb = openpyxl.load_workbook(file_path, read_only=False, data_only=True)
        ws = wb[sheet_name]
    merged = []
    for merged_range in ws.merged_cells.ranges:
        merged.append((str(merged_range.start_cell), str(merged_range)))
    if not wb_cache:
        wb.close()
    return merged


def read_sheet_with_merged_cells(
    file_path: str,
    sheet_name: str,
    start_row: int = 1,
    end_row: Optional[int] = None,
    start_col: int = 1,
    end_col: Optional[int] = None,
    wb_cache=None,
) -> list[list]:
    """Read sheet data with merged cell values filled down/right."""
    if wb_cache:
        ws = wb_cache.get_sheet(sheet_name)
    else:
        wb = openpyxl.load_workbook(file_path, read_only=False, data_only=True)
        ws = wb[sheet_name]

    if end_row is None:
        end_row = ws.max_row or 1
    if end_col is None:
        end_col = ws.max_column or 1

    value_map: dict[tuple[int, int], object] = {}
    for merged_range in ws.merged_cells.ranges:
        min_c, min_r, max_c, max_r = range_boundaries(str(merged_range))
        top_left_value = ws.cell(row=min_r, column=min_c).value
        for r in range(min_r, max_r + 1):
            for c in range(min_c, max_c + 1):
                value_map[(r, c)] = top_left_value

    rows = []
    for r in range(start_row, end_row + 1):
        row_data = []
        for c in range(start_col, end_col + 1):
            if (r, c) in value_map:
                row_data.append(value_map[(r, c)])
            else:
                cell = ws.cell(row=r, column=c)
                row_data.append(cell.value)
        rows.append(row_data)

    if not wb_cache:
        wb.close()
    return rows


def serialize_value(value) -> Optional[str | int | float | bool]:
    """Convert cell values to JSON-safe types."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (int, float, bool)):
        return value
    return str(value)


def eval_simple_formula(
    formula: str, current_row: int, cached_rows: list[list],
    start_row: int, start_col: int, col_to_idx: dict, ref_pattern,
) -> float | None:
    """Evaluate a simple formula with same-row cell references and basic arithmetic."""
    expr = formula[1:]
    refs = ref_pattern.findall(expr)
    if not refs:
        return None
    for col_letter, row_str in refs:
        row_num = int(row_str)
        if row_num != current_row:
            return None
        if col_letter not in col_to_idx:
            return None

    def ref_replacer(m):
        col_letter = m.group(1)
        c_idx = col_to_idx.get(col_letter)
        r_idx = current_row - start_row
        if c_idx is None or r_idx < 0 or r_idx >= len(cached_rows):
            return "None"
        val = cached_rows[r_idx][c_idx] if c_idx < len(cached_rows[r_idx]) else None
        if val is None:
            return "0"
        try:
            return str(float(val))
        except (ValueError, TypeError):
            return "0"

    safe_expr = ref_pattern.sub(ref_replacer, expr)
    if "None" in safe_expr:
        return None
    allowed = set("0123456789.+-*/() ")
    if not all(ch in allowed for ch in safe_expr):
        return None
    try:
        result = eval(safe_expr)  # noqa: S307 - safe: only numeric chars allowed
        return round(result, 6) if isinstance(result, float) else result
    except Exception:
        return None


def _has_stale_formulas(
    file_path: str, sheet_name: str, cached_rows: list[list],
    start_row: int, end_row: int, start_col: int, end_col: int,
) -> bool:
    """Quick check: does this range have formula cells where the cached value is 0/None?"""
    try:
        wb = openpyxl.load_workbook(file_path, data_only=False)
        ws = wb[sheet_name]
        effective_end = min(end_row, start_row + len(cached_rows) - 1)
        total = effective_end - start_row + 1
        sample_rows: set[int] = set()
        step = max(1, total // 8)
        for offset in range(0, total, step):
            sample_rows.add(start_row + offset)
        sample_rows.add(effective_end)

        found_stale = False
        for r_abs in sorted(sample_rows):
            r_idx = r_abs - start_row
            if r_idx < 0 or r_idx >= len(cached_rows):
                continue
            for c_abs in range(start_col, end_col + 1):
                cell = ws.cell(row=r_abs, column=c_abs)
                val = cell.value
                if isinstance(val, str) and val.startswith("="):
                    c_idx = c_abs - start_col
                    cached = cached_rows[r_idx][c_idx] if c_idx < len(cached_rows[r_idx]) else None
                    if cached is None or cached == 0 or cached == 0.0:
                        found_stale = True
                        break
            if found_stale:
                break
        wb.close()
        return found_stale
    except Exception:
        return False


def _evaluate_formulas(
    file_path: str, sheet_name: str, cached_rows: list[list],
    start_row: int, end_row: int, start_col: int, end_col: int,
) -> list[list]:
    """Evaluate simple Excel formulas for stale cached values."""
    wb = openpyxl.load_workbook(file_path, data_only=False)
    ws = wb[sheet_name]

    col_to_idx = {}
    for c in range(start_col, end_col + 1):
        col_to_idx[get_column_letter(c)] = c - start_col

    cell_ref_pattern = re.compile(r"([A-Z]+)(\d+)")

    for r_abs in range(start_row, end_row + 1):
        r_idx = r_abs - start_row
        if r_idx >= len(cached_rows):
            break
        for c_abs in range(start_col, end_col + 1):
            c_idx = c_abs - start_col
            if c_idx >= len(cached_rows[r_idx]):
                continue
            cell = ws.cell(row=r_abs, column=c_abs)
            val = cell.value
            if not isinstance(val, str) or not val.startswith("="):
                continue
            cached = cached_rows[r_idx][c_idx]
            if cached is not None and cached != 0 and cached != 0.0:
                continue
            result = eval_simple_formula(val, r_abs, cached_rows, start_row, start_col, col_to_idx, cell_ref_pattern)
            if result is not None:
                cached_rows[r_idx][c_idx] = result

    wb.close()
    return cached_rows
