"""Unit tests for lib.vision.object_inventory."""

import os
import tempfile

import pytest
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.worksheet.datavalidation import DataValidation

from lib.vision.errors import InventoryParseError
from lib.vision.object_inventory import inventory_workbook


@pytest.fixture
def form_xlsx_path():
    """Build a workbook with comments, hyperlinks, merged cells, data
    validation and cell text. (Form controls/checkboxes require raw XML
    surgery; we cover those via xlsx fixtures or smoke tests.)"""
    wb = Workbook()
    ws = wb.active
    ws.title = "Form"
    ws["A1"] = "Customer Name"
    ws["B1"] = "Acme Corp"
    ws["A2"] = "Order Date"
    ws["B2"] = "2026-05-01"

    # Comment
    ws["B1"].comment = Comment("Verified 2026", "qa@example.com")

    # Hyperlink
    ws["A3"] = "Vendor Site"
    ws["A3"].hyperlink = "https://example.com"

    # Merged title
    ws.merge_cells("A5:C5")
    ws["A5"] = "Order Form"

    # Data validation (dropdown)
    dv = DataValidation(type="list", formula1='"Pending,Approved,Rejected"')
    ws.add_data_validation(dv)
    dv.add("D1")

    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        wb.save(f.name)
        yield f.name
    os.unlink(f.name)


class TestInventoryWorkbook:
    def test_basic_walk(self, form_xlsx_path):
        inv = inventory_workbook(form_xlsx_path)
        assert inv.source_file == form_xlsx_path
        assert len(inv.sheets) == 1

        sheet = inv.sheets[0]
        assert sheet.sheet_name == "Form"
        assert sheet.cell_text["A1"] == "Customer Name"
        assert sheet.cell_text["B1"] == "Acme Corp"

    def test_captures_comments(self, form_xlsx_path):
        inv = inventory_workbook(form_xlsx_path)
        sheet = inv.sheets[0]
        assert len(sheet.comments) == 1
        assert sheet.comments[0].anchor == "B1"
        assert "Verified 2026" in sheet.comments[0].text

    def test_captures_hyperlinks(self, form_xlsx_path):
        inv = inventory_workbook(form_xlsx_path)
        sheet = inv.sheets[0]
        targets = [h.target for h in sheet.hyperlinks]
        assert "https://example.com" in targets

    def test_captures_merged_cells(self, form_xlsx_path):
        inv = inventory_workbook(form_xlsx_path)
        sheet = inv.sheets[0]
        assert "A5:C5" in sheet.merged_cells

    def test_captures_dropdown(self, form_xlsx_path):
        inv = inventory_workbook(form_xlsx_path)
        sheet = inv.sheets[0]
        kinds = [d.type for d in sheet.data_validations]
        assert "dropdown" in kinds

    def test_corrupt_file_raises(self):
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
            f.write(b"not a real xlsx")
            path = f.name
        try:
            with pytest.raises(InventoryParseError):
                inventory_workbook(path)
        finally:
            os.unlink(path)

    def test_is_empty_predicate(self):
        wb = Workbook()
        # Default sheet exists but is empty
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
            wb.save(f.name)
            path = f.name
        try:
            inv = inventory_workbook(path)
            assert inv.sheets[0].is_empty()
        finally:
            os.unlink(path)
