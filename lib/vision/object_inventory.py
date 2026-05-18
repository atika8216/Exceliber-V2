"""Walk an Excel workbook and produce a structured inventory of objects.

Combines openpyxl (cells, images, comments, merged cells, named ranges,
hyperlinks, data validations) with raw XML parsing of the xlsx zip for
form controls (checkboxes, option buttons) — openpyxl does not surface
the checked state of legacy ActiveX/form controls.

The output is fed alongside a rendered PNG to `ai_describe.describe_image`
so the multimodal model has both the pixels and the ground-truth metadata.
"""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
import zipfile
from typing import Optional

import openpyxl
from openpyxl.utils import get_column_letter

from lib.vision.errors import InventoryParseError
from lib.vision.models import (
    CommentRef,
    FormControlRef,
    HyperlinkRef,
    ImageRef,
    SheetInventory,
    WorkbookInventory,
)

logger = logging.getLogger(__name__)

# OOXML namespaces — kept here so the module is self-contained.
_NS = {
    "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "x14": "http://schemas.microsoft.com/office/spreadsheetml/2009/9/main",
    "xdr": "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
}


def inventory_workbook(file_path: str) -> WorkbookInventory:
    """Build a complete inventory of every form object across the workbook.

    Raises
    ------
    InventoryParseError
        If the workbook cannot be opened or its XML is malformed.
    """
    try:
        wb = openpyxl.load_workbook(file_path, data_only=True, keep_vba=True)
    except Exception as e:
        raise InventoryParseError(f"openpyxl failed to open {file_path}: {e}") from e

    # ctrlProp checked-state lookup, keyed by sheet display name.
    try:
        ctrl_states = _parse_form_controls(file_path)
    except Exception as e:
        logger.warning("Form-control XML parsing failed for %s: %s", file_path, e)
        ctrl_states = {}

    sheets: list[SheetInventory] = []
    try:
        for ws_name in wb.sheetnames:
            ws = wb[ws_name]
            sheet_inv = SheetInventory(sheet_name=ws_name)

            # 1. Images
            for img in getattr(ws, "_images", []) or []:
                anchor = _image_anchor(img)
                sheet_inv.images.append(
                    ImageRef(
                        anchor=anchor,
                        width_px=int(getattr(img, "width", 0) or 0),
                        height_px=int(getattr(img, "height", 0) or 0),
                        content_type=_image_content_type(img),
                    )
                )

            # 2. Form controls (parsed from raw XML)
            for ctrl in ctrl_states.get(ws_name, []):
                sheet_inv.controls.append(ctrl)

            # 3. Data validation dropdowns
            for dv in getattr(ws, "data_validations", None).dataValidation if getattr(ws, "data_validations", None) else []:
                if dv.type == "list":
                    for cell_range in dv.sqref.ranges if hasattr(dv.sqref, "ranges") else [dv.sqref]:
                        anchor = _range_top_left(str(cell_range))
                        sheet_inv.data_validations.append(
                            FormControlRef(
                                type="dropdown",
                                anchor=anchor,
                                label=None,
                                value=str(dv.formula1).strip('"') if dv.formula1 else None,
                            )
                        )

            # 4. Comments (legacy)
            try:
                for row in ws.iter_rows():
                    for cell in row:
                        if cell.comment is not None:
                            sheet_inv.comments.append(
                                CommentRef(
                                    anchor=cell.coordinate,
                                    author=cell.comment.author,
                                    text=str(cell.comment.text or ""),
                                )
                            )
            except Exception as e:
                logger.debug("Comment walk failed on sheet %s: %s", ws_name, e)

            # 5. Hyperlinks
            for row in ws.iter_rows():
                for cell in row:
                    hl = getattr(cell, "hyperlink", None)
                    if hl is not None and hl.target:
                        sheet_inv.hyperlinks.append(
                            HyperlinkRef(
                                anchor=cell.coordinate,
                                target=str(hl.target),
                                display=str(hl.display) if hl.display else None,
                            )
                        )

            # 6. Merged cells
            sheet_inv.merged_cells = [str(mr) for mr in ws.merged_cells.ranges]

            # 7. Non-empty cell text (capped to keep prompt size sane)
            cell_text: dict[str, str] = {}
            max_cells = 1000
            for row in ws.iter_rows():
                if len(cell_text) >= max_cells:
                    break
                for cell in row:
                    if cell.value is None:
                        continue
                    val = str(cell.value).strip()
                    if val:
                        cell_text[cell.coordinate] = val
                        if len(cell_text) >= max_cells:
                            break
            sheet_inv.cell_text = cell_text

            sheets.append(sheet_inv)

        # 8. Named ranges (workbook scope; not per-sheet)
        named = []
        try:
            for name in wb.defined_names:
                named.append(str(name))
        except Exception:
            pass
        if named and sheets:
            sheets[0].named_ranges = named

        return WorkbookInventory(source_file=file_path, sheets=sheets)
    finally:
        try:
            wb.close()
        except Exception:
            pass


# ─────────────────────────────────────────────────────────────────────────────
# Internal helpers
# ─────────────────────────────────────────────────────────────────────────────

def _image_anchor(img) -> str:
    """Best-effort A1 anchor for an openpyxl image."""
    try:
        anchor = img.anchor
        col_idx = (anchor._from.col or 0) + 1
        row_idx = (anchor._from.row or 0) + 1
        return f"{get_column_letter(col_idx)}{row_idx}"
    except Exception:
        return "A1"


def _image_content_type(img) -> str:
    fmt = (getattr(img, "format", None) or "").lower()
    if fmt in ("jpg", "jpeg"):
        return "image/jpeg"
    if fmt == "gif":
        return "image/gif"
    return "image/png"


def _range_top_left(rng: str) -> str:
    """Return the top-left anchor of a possibly multi-cell range like 'C5:D8'."""
    if ":" in rng:
        return rng.split(":", 1)[0]
    return rng


def _parse_form_controls(xlsx_path: str) -> dict[str, list[FormControlRef]]:
    """Open the .xlsx as a zip and parse ctrlProp*.xml + drawing anchors.

    Returns a mapping of sheet display name -> list of FormControlRef.
    """
    result: dict[str, list[FormControlRef]] = {}
    try:
        with zipfile.ZipFile(xlsx_path, "r") as z:
            namelist = z.namelist()
            if not any(n.startswith("xl/ctrlProps/") for n in namelist):
                return result

            # Map sheet xml path -> display name via workbook.xml + workbook.xml.rels
            sheet_map = _build_sheet_name_map(z, namelist)

            # For each worksheet, find legacy drawings -> vmlDrawing -> ctrlProp refs
            for sheet_path, sheet_name in sheet_map.items():
                controls = _controls_for_sheet(z, namelist, sheet_path)
                if controls:
                    result.setdefault(sheet_name, []).extend(controls)
        return result
    except (zipfile.BadZipFile, ET.ParseError) as e:
        raise InventoryParseError(f"Failed to parse xlsx zip: {e}") from e


def _build_sheet_name_map(z: zipfile.ZipFile, namelist: list[str]) -> dict[str, str]:
    """Return {xl/worksheets/sheetN.xml -> 'DisplayName'}."""
    if "xl/workbook.xml" not in namelist or "xl/_rels/workbook.xml.rels" not in namelist:
        return {}

    rid_to_target: dict[str, str] = {}
    rels_root = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    for rel in rels_root:
        rid = rel.get("Id")
        target = rel.get("Target")
        if rid and target:
            normalized = target.lstrip("/")
            if not normalized.startswith("xl/"):
                normalized = f"xl/{normalized}"
            rid_to_target[rid] = normalized

    wb_root = ET.fromstring(z.read("xl/workbook.xml"))
    sheet_map: dict[str, str] = {}
    for sheet_el in wb_root.iter(f"{{{_NS['main']}}}sheet"):
        name = sheet_el.get("name")
        rid = sheet_el.get(f"{{{_NS['r']}}}id")
        target = rid_to_target.get(rid)
        if name and target:
            sheet_map[target] = name
    return sheet_map


def _controls_for_sheet(
    z: zipfile.ZipFile, namelist: list[str], sheet_path: str
) -> list[FormControlRef]:
    """Find form controls anchored on a given worksheet."""
    if sheet_path not in namelist:
        return []

    sheet_dir = sheet_path.rsplit("/", 1)[0]
    rels_path = f"{sheet_dir}/_rels/{sheet_path.rsplit('/', 1)[1]}.rels"
    if rels_path not in namelist:
        return []

    sheet_rels_root = ET.fromstring(z.read(rels_path))
    drawing_targets: list[str] = []
    for rel in sheet_rels_root:
        target = rel.get("Target") or ""
        rel_type = rel.get("Type") or ""
        if "drawing" in rel_type and target.endswith(".xml"):
            drawing_targets.append(_resolve_rel_target(sheet_dir, target))

    controls: list[FormControlRef] = []
    for drawing_path in drawing_targets:
        if drawing_path not in namelist:
            continue
        controls.extend(_controls_from_drawing(z, namelist, drawing_path))
    return controls


def _resolve_rel_target(base_dir: str, target: str) -> str:
    """Resolve a relative ``Target`` like '../drawings/drawing1.xml' against base_dir."""
    if target.startswith("/"):
        return target.lstrip("/")
    parts = (base_dir + "/" + target).split("/")
    stack: list[str] = []
    for p in parts:
        if p == "" or p == ".":
            continue
        if p == "..":
            if stack:
                stack.pop()
        else:
            stack.append(p)
    return "/".join(stack)


def _controls_from_drawing(
    z: zipfile.ZipFile, namelist: list[str], drawing_path: str
) -> list[FormControlRef]:
    """Find ctrlProp references inside a drawing XML and resolve their state."""
    try:
        drawing_root = ET.fromstring(z.read(drawing_path))
    except ET.ParseError:
        return []

    drawing_dir = drawing_path.rsplit("/", 1)[0]
    drawing_rels_path = f"{drawing_dir}/_rels/{drawing_path.rsplit('/', 1)[1]}.rels"
    rid_to_target: dict[str, str] = {}
    if drawing_rels_path in namelist:
        try:
            rels_root = ET.fromstring(z.read(drawing_rels_path))
            for rel in rels_root:
                rid = rel.get("Id") or ""
                target = rel.get("Target") or ""
                if rid and target:
                    rid_to_target[rid] = _resolve_rel_target(drawing_dir, target)
        except ET.ParseError:
            pass

    controls: list[FormControlRef] = []
    # Look for xdr:twoCellAnchor or xdr:oneCellAnchor with ctrlProp inside
    for anchor_el in drawing_root.iter():
        local_name = anchor_el.tag.split("}", 1)[-1]
        if local_name not in ("twoCellAnchor", "oneCellAnchor"):
            continue

        # Find anchor row/col
        from_el = anchor_el.find(f"{{{_NS['xdr']}}}from")
        anchor = "A1"
        if from_el is not None:
            col_el = from_el.find(f"{{{_NS['xdr']}}}col")
            row_el = from_el.find(f"{{{_NS['xdr']}}}row")
            try:
                c = int(col_el.text or "0") + 1
                r = int(row_el.text or "0") + 1
                anchor = f"{get_column_letter(c)}{r}"
            except (AttributeError, ValueError):
                pass

        # Look for the AlternateContent fallback with the ctrlPr/ctrlProp reference
        for el in anchor_el.iter():
            ln = el.tag.split("}", 1)[-1]
            if ln in ("controlPr", "ctrlPr"):
                rid = el.get(f"{{{_NS['r']}}}id") or el.get("id")
                if not rid:
                    continue
                ctrl_target = rid_to_target.get(rid)
                if not ctrl_target or not ctrl_target.startswith("xl/ctrlProps/"):
                    continue
                ctrl_ref = _parse_ctrl_prop(z, namelist, ctrl_target, anchor)
                if ctrl_ref is not None:
                    controls.append(ctrl_ref)
    return controls


def _parse_ctrl_prop(
    z: zipfile.ZipFile, namelist: list[str], ctrl_path: str, anchor: str
) -> Optional[FormControlRef]:
    """Parse a ctrlProp XML to a FormControlRef."""
    if ctrl_path not in namelist:
        return None
    try:
        root = ET.fromstring(z.read(ctrl_path))
    except ET.ParseError:
        return None

    object_type = root.get("objectType") or ""
    checked = root.get("checked") or "Unchecked"

    if object_type == "CheckBox":
        return FormControlRef(
            type="checkbox",
            anchor=anchor,
            label=None,
            value="checked" if checked == "Checked" else "unchecked",
        )
    if object_type == "Radio":
        return FormControlRef(
            type="option_button",
            anchor=anchor,
            label=None,
            value="checked" if checked == "Checked" else "unchecked",
        )
    if object_type == "Drop":
        return FormControlRef(
            type="dropdown",
            anchor=anchor,
            label=None,
            value=None,
        )
    return None


# Backward-compatible alias for tests that import the camel-case form.
_RANGE_RE = re.compile(r"[A-Z]+\d+")
