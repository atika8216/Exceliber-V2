"""BRTR-style chunking for spreadsheet grids.

Splits large 2D cell grids into overlapping row/column windows and named regions for
retrieval-augmented generation (RAG). Grids are ``list[list[tuple[object, dict]]]``;
only cell values are serialized. Self-contained (stdlib only).
"""

from __future__ import annotations

import dataclasses

# Grid: rows of cells; each cell is (value, metadata dict).
Grid = list[list[tuple[object, dict]]]


@dataclasses.dataclass
class Chunk:
    """A rectangular slice of a sheet with serialized text for RAG."""

    chunk_type: str  # "row_block", "col_block", "region"
    sheet: str
    row_start: int  # 0-based
    row_end: int  # 0-based exclusive
    col_start: int  # 0-based
    col_end: int  # 0-based exclusive
    text: str  # serialized text content of the chunk


def _format_cell_value(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        if value == int(value):
            return str(int(value))
        return str(value)
    s = str(value)
    if len(s) > 80:
        return s[:80]
    return s


def _cell_value(grid: Grid, row: int, col: int) -> object:
    if row < 0 or row >= len(grid):
        return None
    line = grid[row]
    if col < 0 or col >= len(line):
        return None
    return line[col][0]


def _grid_num_cols(grid: Grid) -> int:
    if not grid:
        return 0
    return max(len(r) for r in grid)


def _is_empty_value(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and value.strip() == "":
        return True
    return False


def _region_entirely_empty(grid: Grid, rs: int, re: int, cs: int, ce: int) -> bool:
    for r in range(rs, re):
        for c in range(cs, ce):
            if not _is_empty_value(_cell_value(grid, r, c)):
                return False
    return True


def _serialize_grid_region(grid: Grid, row_start: int, row_end: int, col_start: int, col_end: int) -> str:
    """Serialize a rectangular sub-grid to pipe-separated text (row-major).

    Cell values: None -> "", whole floats as int, strings truncated to 80 chars.
    """
    lines: list[str] = []
    for r in range(row_start, row_end):
        parts: list[str] = []
        for c in range(col_start, col_end):
            parts.append(_format_cell_value(_cell_value(grid, r, c)))
        lines.append(" | ".join(parts))
    return "\n".join(lines)


def chunk_by_rows(grid: Grid, sheet_name: str, window: int = 10, overlap: int = 2) -> list[Chunk]:
    """Split grid into overlapping row windows; pipe-separated rows, newline between rows."""
    if window <= 0:
        return []
    step = max(1, window - overlap)
    nrows = len(grid)
    ncols = _grid_num_cols(grid)
    if nrows == 0 or ncols == 0:
        return []

    out: list[Chunk] = []
    start = 0
    while start < nrows:
        row_end = min(start + window, nrows)
        if _region_entirely_empty(grid, start, row_end, 0, ncols):
            start += step
            continue
        text = _serialize_grid_region(grid, start, row_end, 0, ncols)
        out.append(
            Chunk(
                chunk_type="row_block",
                sheet=sheet_name,
                row_start=start,
                row_end=row_end,
                col_start=0,
                col_end=ncols,
                text=text,
            )
        )
        if row_end >= nrows:
            break
        start += step
    return out


def chunk_by_cols(grid: Grid, sheet_name: str, window: int = 5, overlap: int = 1) -> list[Chunk]:
    """Split grid into overlapping column windows; each column shown as one pipe-separated line (transpose)."""
    if window <= 0:
        return []
    step = max(1, window - overlap)
    nrows = len(grid)
    ncols = _grid_num_cols(grid)
    if nrows == 0 or ncols == 0:
        return []

    out: list[Chunk] = []
    c0 = 0
    while c0 < ncols:
        c1 = min(c0 + window, ncols)
        if _region_entirely_empty(grid, 0, nrows, c0, c1):
            c0 += step
            continue
        col_lines: list[str] = []
        for c in range(c0, c1):
            parts = [_format_cell_value(_cell_value(grid, r, c)) for r in range(nrows)]
            col_lines.append(" | ".join(parts))
        text = "\n".join(col_lines)
        out.append(
            Chunk(
                chunk_type="col_block",
                sheet=sheet_name,
                row_start=0,
                row_end=nrows,
                col_start=c0,
                col_end=c1,
                text=text,
            )
        )
        if c1 >= ncols:
            break
        c0 += step
    return out


def chunk_by_region(grid: Grid, sheet_name: str, regions: list[dict[str, int]]) -> list[Chunk]:
    """Extract each region plus two rows of context above and below; serialize row-major."""
    nrows = len(grid)
    ncols = _grid_num_cols(grid)
    out: list[Chunk] = []
    for reg in regions:
        rs = int(reg["row_start"])
        re = int(reg["row_end"])
        cs = int(reg["col_start"])
        ce = int(reg["col_end"])
        ext_rs = max(0, rs - 2)
        ext_re = min(nrows, re + 2)
        cs = max(0, min(cs, ncols))
        ce = max(cs, min(ce, ncols))
        if ext_rs >= ext_re:
            continue
        text = _serialize_grid_region(grid, ext_rs, ext_re, cs, ce)
        out.append(
            Chunk(
                chunk_type="region",
                sheet=sheet_name,
                row_start=ext_rs,
                row_end=ext_re,
                col_start=cs,
                col_end=ce,
                text=text,
            )
        )
    return out


def _chunk_key(ch: Chunk) -> tuple[int, int, int, int]:
    return (ch.row_start, ch.row_end, ch.col_start, ch.col_end)


def chunk_sheet(grid: Grid, sheet_name: str, regions: list[dict[str, int]] | None = None) -> list[Chunk]:
    """Combine row blocks, optional column blocks (if wide), and optional region chunks; dedupe by bounds."""
    regions = regions or []
    combined: list[Chunk] = []
    seen: set[tuple[int, int, int, int]] = set()

    def add_chunks(chunks: list[Chunk]) -> None:
        for ch in chunks:
            k = _chunk_key(ch)
            if k in seen:
                continue
            seen.add(k)
            combined.append(ch)

    add_chunks(chunk_by_rows(grid, sheet_name))
    ncols = _grid_num_cols(grid)
    if ncols > 10:
        add_chunks(chunk_by_cols(grid, sheet_name))
    if regions:
        add_chunks(chunk_by_region(grid, sheet_name, regions))
    return combined
