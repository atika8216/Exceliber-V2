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
