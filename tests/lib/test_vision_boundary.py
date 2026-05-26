"""Unit tests for map_values_to_coordinates and decode_vision_boundaries."""

import json

from lib.excel.renderer import map_values_to_coordinates
from server.services.sheet_renderer import decode_vision_boundaries

Grid = list[list[tuple[object, dict]]]


def _cell(v: object) -> tuple[object, dict]:
    return (v, {})


def test_map_values_basic():
    grid: Grid = [
        [_cell("a"), _cell("b"), _cell("c")],
        [_cell("d"), _cell("x"), _cell("f")],
        [_cell("g"), _cell("h"), _cell("i")],
    ]
    coords = map_values_to_coordinates(grid, ["x"])
    assert coords == [(1, 1)]


def test_map_values_not_found():
    grid: Grid = [[_cell("only")]]
    assert map_values_to_coordinates(grid, ["missing"]) == [(-1, -1)]


def test_map_values_case_insensitive():
    grid: Grid = [[_cell("Revenue"), _cell("Other")]]
    coords = map_values_to_coordinates(grid, ["revenue"])
    assert coords == [(0, 0)]


def test_decode_vision_boundaries_valid_json():
    grid: Grid = [
        [_cell("TL"), _cell("TR")],
        [_cell("mid"), _cell("mid")],
        [_cell("BL"), _cell("BR")],
    ]
    payload = [
        {
            "top_left": "TL",
            "top_right": "TR",
            "bottom_left": "BL",
            "bottom_right": "BR",
            "table_name": "T1",
            "confidence": 0.9,
            "classification": "table",
        }
    ]
    text = json.dumps(payload)
    out = decode_vision_boundaries(text, grid)
    assert len(out) == 1
    assert out[0]["location"] == "A1:B3"
    assert out[0]["suggested_name"] == "T1"
    assert out[0]["confidence"] == 0.9


def test_decode_vision_boundaries_bad_json():
    grid: Grid = [[_cell("a")]]
    assert decode_vision_boundaries("not json at all {{{", grid) == []


def test_decode_vision_boundaries_missing_corners():
    grid: Grid = [
        [_cell("A"), _cell("B")],
        [_cell("C"), _cell("D")],
    ]
    payload = [
        {
            "top_left": "no",
            "top_right": "such",
            "bottom_left": "zz",
            "bottom_right": "yy",
        }
    ]
    out = decode_vision_boundaries(json.dumps(payload), grid)
    assert out == []
