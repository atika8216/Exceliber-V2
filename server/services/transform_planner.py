"""Transform Planner: Architect Agent.

Phase 2 of the multi-agent normalize pipeline.
Generates pandas transformation code for each unique pattern group.
One LLM call per unique pattern (not per sheet).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import openpyxl

from server.services.structure_analyzer import PatternGroup, SheetStructure

logger = logging.getLogger(__name__)


@dataclass
class TransformPlan:
    code: str
    expected_columns: list[str] = field(default_factory=list)
    description: str = ""
    pattern_group_id: str = ""


def _extract_sample_data(
    file_path: str,
    sheet_name: str,
    structure: SheetStructure,
    n_sections: int = 3,
) -> list[dict]:
    """Read raw cell data for first N sections to provide as LLM context."""
    try:
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    except Exception as e:
        logger.error("Failed to open workbook for sampling: %s", e)
        return [{"error": f"Failed to open workbook: {e}"}]

    try:
        ws = wb[sheet_name]
        samples = []
        sections = structure.sections[:n_sections] if structure.sections else []

        # Always include header row if known
        if structure.header_row:
            hr = structure.header_row
            try:
                for row in ws.iter_rows(min_row=hr, max_row=hr, values_only=True):
                    samples.append({
                        "section": "header",
                        "row": hr,
                        "values": [_cell_to_str(v) for v in row],
                    })
            except Exception as e:
                logger.warning("Failed to read header row %d: %s", hr, e)

        if not sections:
            rows_data = []
            for i, row in enumerate(ws.iter_rows(min_row=1, max_row=50, values_only=True)):
                rows_data.append({"row": i + 1, "values": [_cell_to_str(v) for v in row]})
            samples.append({"section": "full_sample", "rows": rows_data})
            return samples

        for sec in sections:
            try:
                start = max(1, sec.label_row - 1)
                end = min(sec.data_end_row + 1, ws.max_row or 2000)
                rows_data = []
                for row in ws.iter_rows(min_row=start, max_row=end, values_only=True):
                    rows_data.append({"row": start, "values": [_cell_to_str(v) for v in row]})
                    start += 1
                samples.append({
                    "section": sec.name,
                    "label_row": sec.label_row,
                    "data_rows": f"{sec.data_start_row}-{sec.data_end_row}",
                    "rows": rows_data,
                })
            except Exception as e:
                logger.warning("Failed to read section %s: %s", sec.name, e)

        return samples
    except Exception as e:
        logger.error("Sample extraction failed for %s: %s", sheet_name, e)
        return [{"error": f"Sample extraction failed: {e}"}]
    finally:
        wb.close()


def _cell_to_str(val: object) -> str | None:
    """Convert cell value to string, preserving None."""
    if val is None:
        return None
    return str(val)


async def generate_transform_code(
    group: PatternGroup,
    file_path: str,
    model: str | None = None,
    job_id: str = "",
) -> TransformPlan:
    """Architect Agent: generate transformation code for a pattern group.

    Uses the representative sheet to extract sample data, sends it with
    the structure analysis to the LLM, and wraps the result in a TransformPlan.
    """
    from server.llm import plan_normalization
    from server.services import activity_log

    structure = group.structure
    sheet_name = group.representative_sheet

    if job_id:
        activity_log.emit(
            job_id,
            f"Architect [{group.id}]: extracting sample data from '{sheet_name}'...",
            "detail",
        )

    sample_data = _extract_sample_data(file_path, sheet_name, structure)

    structure_dict = structure.raw_json if hasattr(structure, "raw_json") else {}
    if not structure_dict:
        structure_dict = {
            "pattern_type": structure.pattern_type,
            "description": structure.description,
            "header_row": structure.header_row,
            "header_rows": structure.header_rows,
            "data_start_row": structure.data_start_row,
            "data_end_row": structure.data_end_row,
            "key_columns": structure.key_columns,
            "data_columns": structure.data_columns,
            "data_orientation": structure.data_orientation,
            "suggested_output_format": structure.suggested_output_format,
            "metric_column": structure.metric_column,
            "value_columns": structure.value_columns,
            "unit_info": structure.unit_info,
            "sections": [
                {
                    "name": s.name,
                    "label_row": s.label_row,
                    "data_start_row": s.data_start_row,
                    "data_end_row": s.data_end_row,
                }
                for s in structure.sections
            ],
            "metrics": structure.metrics,
            "notes": structure.notes,
        }

    code = await plan_normalization(
        structure=structure_dict,
        sample_data=sample_data,
        sheet_name=sheet_name,
        model=model,
        job_id=job_id,
    )

    if job_id:
        activity_log.emit(
            job_id,
            f"Architect [{group.id}]: code ready ({len(code)} chars), applies to {len(group.sheet_names)} sheet(s)",
            "detail",
        )

    return TransformPlan(
        code=code,
        description=f"Transform for {group.pattern_type} pattern ({len(group.sheet_names)} sheets)",
        pattern_group_id=group.id,
    )
