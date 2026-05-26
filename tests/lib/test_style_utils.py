from lib.excel.style_utils import (
    merge_col_span,
    is_merge_top_left,
    compute_iou,
    border_style_score,
    has_border,
    color_to_hex,
    hex_to_rgb,
    parse_location,
    has_formatting,
    BORDER_STYLE_SCORES,
)


def test_merge_col_span_single():
    assert merge_col_span("A1:A10") == 1


def test_merge_col_span_multi():
    assert merge_col_span("A1:D1") == 4


def test_merge_col_span_wide():
    assert merge_col_span("B3:F3") == 5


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


def test_compute_iou_partial():
    box1 = {"min_row": 1, "min_col": 1, "max_row": 4, "max_col": 4}
    box2 = {"min_row": 3, "min_col": 3, "max_row": 6, "max_col": 6}
    iou = compute_iou(box1, box2)
    assert 0.0 < iou < 1.0


def test_hex_to_rgb_valid():
    assert hex_to_rgb("#FF0000") == (255, 0, 0)
    assert hex_to_rgb("#00ff00") == (0, 255, 0)


def test_hex_to_rgb_none():
    assert hex_to_rgb(None) is None
    assert hex_to_rgb("") is None


def test_parse_location():
    result = parse_location("A1:D10")
    assert result == (1, 1, 10, 4)


def test_parse_location_single_cell():
    result = parse_location("B3:B3")
    assert result == (3, 2, 3, 2)


def test_border_style_scores_constant():
    assert "thin" in BORDER_STYLE_SCORES
    assert BORDER_STYLE_SCORES["thin"] == 1
    assert BORDER_STYLE_SCORES["thick"] == 3


def test_border_style_score_with_bordered_cell(bordered_xlsx_path):
    from openpyxl import load_workbook
    wb = load_workbook(bordered_xlsx_path)
    ws = wb.active
    cell = ws.cell(row=1, column=1)
    score = border_style_score(cell)
    assert score >= 1
    wb.close()


def test_has_border_with_bordered_cell(bordered_xlsx_path):
    from openpyxl import load_workbook
    wb = load_workbook(bordered_xlsx_path)
    ws = wb.active
    assert has_border(ws.cell(row=1, column=1)) is True
    wb.close()


def test_has_formatting_with_bold(bordered_xlsx_path):
    from openpyxl import load_workbook
    wb = load_workbook(bordered_xlsx_path)
    ws = wb.active
    assert has_formatting(ws.cell(row=1, column=1)) is True
    wb.close()
