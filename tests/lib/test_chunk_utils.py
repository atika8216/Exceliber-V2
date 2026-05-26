"""Unit tests for lib.data.chunk_utils (Phase A enhanced detection chunking)."""

from lib.data.chunk_utils import (
    chunk_by_cols,
    chunk_by_region,
    chunk_by_rows,
    chunk_sheet,
)
from lib.data.chunk_utils import _serialize_grid_region as serialize_grid_region

# Grid: list[list[tuple[object, dict]]]
Grid = list[list[tuple[object, dict]]]


def _cell(v: object) -> tuple[object, dict]:
    return (v, {})


def test_chunk_by_rows_basic():
    """20×3 grid with values; window=5, overlap=1 → five row_block chunks with correct bounds."""
    grid: Grid = []
    for r in range(20):
        row = [_cell(f"r{r}c{c}") for c in range(3)]
        grid.append(row)

    chunks = chunk_by_rows(grid, "S1", window=5, overlap=1)
    assert len(chunks) == 5
    expected_bounds = [
        (0, 5),
        (4, 9),
        (8, 13),
        (12, 17),
        (16, 20),
    ]
    for i, ch in enumerate(chunks):
        assert ch.chunk_type == "row_block"
        assert ch.sheet == "S1"
        assert ch.row_start == expected_bounds[i][0]
        assert ch.row_end == expected_bounds[i][1]
        assert ch.col_start == 0
        assert ch.col_end == 3
        assert "r%d" % expected_bounds[i][0] in ch.text


def test_chunk_by_rows_skips_empty():
    """Leading empty rows are skipped entirely; chunks only cover rows with data."""
    grid: Grid = [[_cell(None)] * 3 for _ in range(10)]
    for r in range(10, 15):
        grid.append([_cell(f"v{r}"), _cell(r), _cell(r)])

    chunks = chunk_by_rows(grid, "EmptyThenData", window=5, overlap=1)
    assert len(chunks) >= 1
    assert chunks[0].row_start == 8
    assert all(ch.row_start >= 8 for ch in chunks)
    assert any("v10" in ch.text for ch in chunks)


def test_chunk_by_cols_basic():
    """15 columns → col_block chunks with correct col_start/col_end (default window=5, overlap=1)."""
    grid: Grid = []
    for r in range(4):
        row = [_cell(f"c{c}") for c in range(15)]
        grid.append(row)

    chunks = chunk_by_cols(grid, "Wide", window=5, overlap=1)
    assert len(chunks) == 4
    expected = [(0, 5), (4, 9), (8, 13), (12, 15)]
    for ch, (cs, ce) in zip(chunks, expected, strict=True):
        assert ch.chunk_type == "col_block"
        assert ch.sheet == "Wide"
        assert ch.col_start == cs
        assert ch.col_end == ce
        assert ch.row_start == 0
        assert ch.row_end == 4


def test_chunk_by_region():
    """Region chunk includes two rows of context above (and below) the declared region."""
    nrows = 12
    ncols = 3
    grid: Grid = [[_cell(None) for _ in range(ncols)] for _ in range(nrows)]
    grid[2][0] = _cell("ctx_above_2")
    grid[3][0] = _cell("ctx_above_1")
    for r in range(4, 6):
        for c in range(ncols):
            grid[r][c] = _cell(f"in{r}c{c}")

    regions = [{"row_start": 4, "row_end": 6, "col_start": 0, "col_end": 3}]
    chunks = chunk_by_region(grid, "R1", regions)
    assert len(chunks) == 1
    ch = chunks[0]
    assert ch.chunk_type == "region"
    assert ch.row_start == 2
    assert ch.row_end == min(nrows, 6 + 2)
    assert ch.text.startswith("ctx_above_2 | ")
    assert "in4c0" in ch.text


def test_chunk_sheet_deduplication():
    """Duplicate region bounds (same extended rectangle) appear only once."""
    grid: Grid = [[_cell(f"{r},{c}") for c in range(4)] for r in range(8)]
    dup_regions = [
        {"row_start": 2, "row_end": 5, "col_start": 0, "col_end": 4},
        {"row_start": 2, "row_end": 5, "col_start": 0, "col_end": 4},
    ]
    chunks = chunk_sheet(grid, "Dedup", regions=dup_regions)
    region_chunks = [c for c in chunks if c.chunk_type == "region"]
    assert len(region_chunks) == 1


def test_serialize_grid_region_formatting():
    """None → '', whole floats → int string, strings preserved."""
    grid: Grid = [
        [_cell(None), _cell(42.0), _cell("hello")],
    ]
    out = serialize_grid_region(grid, 0, 1, 0, 3)
    assert out == " | 42 | hello"
