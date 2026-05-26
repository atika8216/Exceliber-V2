"""Structure Analyzer: Scout Agents + Pattern Consolidation.

Phase 1 of the multi-agent normalize pipeline.
Scout agents analyze each sheet in parallel, then consolidation
groups sheets with similar structures.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class SectionInfo:
    name: str
    label_row: int
    data_start_row: int
    data_end_row: int


@dataclass
class SheetStructure:
    sheet_name: str
    pattern_type: str = "unknown"
    description: str = ""
    header_row: int = 0
    header_rows: list[int] = field(default_factory=list)
    data_start_row: int = 0
    data_end_row: int = 0
    key_columns: list[str] = field(default_factory=list)
    data_columns: list[str] = field(default_factory=list)
    data_orientation: str = "row"
    suggested_output_format: str = "keep_wide"
    metric_column: str = ""
    value_columns: dict[str, str] = field(default_factory=dict)
    sections: list[SectionInfo] = field(default_factory=list)
    metadata_rows: list[int] = field(default_factory=list)
    unit_info: dict[str, str] = field(default_factory=dict)
    metrics: list[str] = field(default_factory=list)
    notes: str = ""
    raw_json: dict = field(default_factory=dict)


@dataclass
class PatternGroup:
    id: str
    pattern_type: str
    representative_sheet: str
    sheet_names: list[str] = field(default_factory=list)
    structure: SheetStructure = field(default_factory=SheetStructure)


def _safe_int(val, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _parse_structure(sheet_name: str, raw: dict) -> SheetStructure:
    """Parse raw LLM JSON into a SheetStructure dataclass."""
    sections = []
    for s in raw.get("sections", []):
        if isinstance(s, dict):
            try:
                sections.append(SectionInfo(
                    name=str(s.get("name", "")),
                    label_row=_safe_int(s.get("label_row")),
                    data_start_row=_safe_int(s.get("data_start_row")),
                    data_end_row=_safe_int(s.get("data_end_row")),
                ))
            except Exception:
                logger.warning("Skipping malformed section: %s", s)

    metadata_rows = []
    for r in raw.get("metadata_rows", []):
        v = _safe_int(r, -1)
        if v >= 0:
            metadata_rows.append(v)

    header_rows_raw = raw.get("header_rows") or []
    header_rows = [_safe_int(v, -1) for v in header_rows_raw if _safe_int(v, -1) > 0]

    header_row = _safe_int(raw.get("header_row"))
    if not header_row and header_rows:
        header_row = header_rows[0]
    if header_row and not header_rows:
        header_rows = [header_row]

    key_columns = [str(c) for c in (raw.get("key_columns") or []) if c]
    data_columns = [str(c) for c in (raw.get("data_columns") or []) if c]

    return SheetStructure(
        sheet_name=sheet_name,
        pattern_type=raw.get("pattern_type", "unknown"),
        description=str(raw.get("description", "")),
        header_row=header_row,
        header_rows=header_rows,
        data_start_row=_safe_int(raw.get("data_start_row")),
        data_end_row=_safe_int(raw.get("data_end_row")),
        key_columns=key_columns,
        data_columns=data_columns,
        data_orientation=str(raw.get("data_orientation", "row")),
        suggested_output_format=str(raw.get("suggested_output_format", "keep_wide")),
        metric_column=str(raw.get("metric_column") or ""),
        value_columns=raw.get("value_columns") or {},
        sections=sections,
        metadata_rows=metadata_rows,
        unit_info=raw.get("unit_info") or {},
        metrics=raw.get("metrics") or [],
        notes=str(raw.get("notes", "")),
        raw_json=raw,
    )


async def scout_sheet(
    file_path: str,
    sheet_name: str,
    model: str | None = None,
    job_id: str = "",
) -> SheetStructure:
    """Scout Agent: analyze a single sheet's structure via LLM."""
    from server.llm import analyze_sheet_structure
    from server.services import activity_log
    from server.services.sheet_encoder import encode_sheet_sampled

    if job_id:
        activity_log.emit(job_id, f"Scout [{sheet_name}]: encoding sheet...", "detail")

    encoded = encode_sheet_sampled(file_path, sheet_name)

    if not encoded or "empty" in encoded.lower()[:50]:
        logger.info("Sheet %s appears empty, skipping scout", sheet_name)
        return SheetStructure(sheet_name=sheet_name)

    raw = await analyze_sheet_structure(encoded, model=model, job_id=job_id)
    structure = _parse_structure(sheet_name, raw)

    if job_id:
        activity_log.emit(
            job_id,
            f"Scout [{sheet_name}]: {structure.pattern_type}, "
            f"{len(structure.sections)} sections, "
            f"{len(structure.metrics)} metrics",
            "detail",
        )
    return structure


async def scout_all_sheets(
    file_path: str,
    sheet_names: list[str],
    model: str | None = None,
    job_id: str = "",
) -> list[SheetStructure]:
    """Run Scout Agents in parallel, with sequential retry for failures."""
    from server.services import activity_log

    if job_id:
        activity_log.emit(
            job_id,
            f"Phase 1: Scouting {len(sheet_names)} sheet(s)...",
        )

    tasks = [
        scout_sheet(file_path, name, model=model, job_id=job_id)
        for name in sheet_names
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    structures: list[SheetStructure] = []
    failed_indices: list[int] = []
    for i, result in enumerate(results):
        if isinstance(result, Exception):
            logger.error("Scout failed for sheet %s: %s", sheet_names[i], result)
            failed_indices.append(i)
            structures.append(SheetStructure(sheet_name=sheet_names[i]))
        else:
            structures.append(result)

    # Sequential retry for failed sheets (rate-limit recovery)
    if failed_indices and len(failed_indices) >= len(sheet_names) * 0.5:
        if job_id:
            activity_log.emit(
                job_id,
                f"Phase 1: {len(failed_indices)} scout(s) failed (likely rate-limited), retrying sequentially...",
            )
        for idx in failed_indices:
            name = sheet_names[idx]
            try:
                if job_id:
                    activity_log.emit(job_id, f"Scout [{name}]: retrying...", "detail")
                result = await scout_sheet(file_path, name, model=model, job_id=job_id)
                structures[idx] = result
                if job_id:
                    activity_log.emit(
                        job_id,
                        f"Scout [{name}]: retry succeeded — {result.pattern_type}",
                        "detail",
                    )
            except Exception as e:
                logger.error("Scout retry failed for %s: %s", name, e)
                if job_id:
                    activity_log.emit(job_id, f"Scout [{name}]: retry failed — {e}", "error")
    elif failed_indices:
        for idx in failed_indices:
            if job_id:
                activity_log.emit(
                    job_id,
                    f"Scout [{sheet_names[idx]}]: failed — {results[idx]}",
                    "error",
                )

    valid = sum(1 for s in structures if s.pattern_type != "unknown")
    if job_id:
        activity_log.emit(
            job_id,
            f"Phase 1 complete: {valid}/{len(structures)} sheets analyzed successfully",
        )
    return structures


def _structure_fingerprint(s: SheetStructure) -> str:
    """Generate a fingerprint for grouping similar structures."""
    key_parts = [
        s.pattern_type,
        s.data_orientation,
        s.suggested_output_format,
        json.dumps(sorted(s.key_columns)),
        str(len(s.header_rows)),
        str(len(s.sections) > 0),
    ]
    raw = "|".join(key_parts)
    return hashlib.md5(raw.encode()).hexdigest()[:8]


@dataclass
class ConsolidationResult:
    groups: list[PatternGroup] = field(default_factory=list)
    skipped_sheets: list[str] = field(default_factory=list)


def consolidate_patterns(structures: list[SheetStructure]) -> ConsolidationResult:
    """Group sheets with similar structures into PatternGroups.

    Deterministic grouping (no LLM) based on structural fingerprints.
    Returns groups and a list of sheets that could not be classified.
    """
    groups: dict[str, PatternGroup] = {}
    skipped: list[str] = []

    for s in structures:
        if s.pattern_type == "unknown":
            skipped.append(s.sheet_name)
            continue

        fp = _structure_fingerprint(s)

        if fp not in groups:
            groups[fp] = PatternGroup(
                id=f"pattern_{fp}",
                pattern_type=s.pattern_type,
                representative_sheet=s.sheet_name,
                sheet_names=[s.sheet_name],
                structure=s,
            )
        else:
            groups[fp].sheet_names.append(s.sheet_name)

    result = list(groups.values())
    logger.info(
        "Consolidated %d sheets into %d pattern group(s), %d skipped: %s",
        len(structures),
        len(result),
        len(skipped),
        [(g.id, g.sheet_names) for g in result],
    )
    return ConsolidationResult(groups=result, skipped_sheets=skipped)
