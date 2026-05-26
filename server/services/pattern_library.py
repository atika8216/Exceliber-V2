"""Pattern Library: Lakebase-backed pattern CRUD with fingerprinting and fuzzy matching.

Preserves the legacy PATTERN_TEMPLATES dict for backward compatibility.
Phase C adds: compute_fingerprint, find_matching_pattern, save_pattern,
update_pattern_stats, list_patterns -- all backed by the Lakebase
`patterns` table.
"""

import hashlib
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from rapidfuzz import fuzz

from server.db import db
from server.models.batch import PatternMatch, PatternRecord

logger = logging.getLogger(__name__)

FUZZY_MATCH_THRESHOLD = 70.0

# In-memory fallback for demo mode (no Lakebase)
_mem_patterns: dict[str, PatternRecord] = {}

# ---------------------------------------------------------------------------
# Legacy static templates (backward compat)
# ---------------------------------------------------------------------------
PATTERN_TEMPLATES: dict[str, dict] = {
    "repeating_sections_year_melt": {
        "name": "Repeating Sections (Year Melt)",
        "description": (
            "Sheets with repeating vertical blocks (e.g. regions like "
            "'Global', 'NAM', 'Asia'), year columns across the top, and "
            "metric rows.  Melts to Region / Metric / Year / Value."
        ),
        "scout_system_prompt": (
            "You are an Excel structure analyst. Given a sampled sheet encoding, identify the structural pattern.\n\n"
            "Look for:\n"
            "- Repeating vertical blocks separated by empty rows. Each block starts with a section header "
            "(e.g. a region name like 'Global', 'NAM', 'Asia') in a single cell, followed by data rows.\n"
            "- Side-by-side horizontal data blocks with different units\n"
            "- Header rows containing year/date columns (e.g. 2015, 2016, ... 2035)\n"
            "- A column containing metric/category labels (e.g. 'Nameplate', 'Supply', 'Demand')\n"
            "- Section header rows (single text value identifying a group — these become a dimension)\n\n"
            "EXAMPLE: A sheet with repeating sections where row 3 has years, row 3 col B has 'Global', "
            "then rows 4-20 have metrics like Nameplate, Hypo, Supply. Then row 22 has 'NAM' as another section, "
            "etc. This is 'repeating_sections' pattern.\n\n"
            "Return a JSON object with:\n"
            "- pattern_type: 'repeating_sections' | 'single_table' | 'multi_table'\n"
            "- metadata_rows: list of row numbers that are title/unit metadata (not data)\n"
            "- header_row: row number containing column headers (e.g. years). IMPORTANT: look for the row "
            "that has numeric year values like 2015, 2016, 2017 across multiple columns\n"
            "- metric_column: column letter containing row labels/metric names (e.g. 'B')\n"
            "- value_columns: dict mapping block_name to column range (e.g. {'main': 'C:W', 'cma': 'Z:AT'})\n"
            "- sections: list of {name, label_row, data_start_row, data_end_row} for EVERY section in the sheet. "
            "The name is the section header text (e.g. region name). label_row is where the section header appears. "
            "data_start_row is the first data row after the header, data_end_row is the last.\n"
            "- unit_info: dict mapping block_name to unit string (e.g. {'main': 'KTA'})\n"
            "- metrics: list of metric names found in the metric column\n\n"
            "Return ONLY valid JSON. No markdown fences."
        ),
        "architect_system_prompt": (
            "You are a Python pandas transformation expert. Generate clean, executable Python code "
            "to normalize an Excel sheet based on its detected structure.\n\n"
            "The code will be executed in an environment with these pre-defined variables:\n"
            "- `wb`: an openpyxl Workbook (already loaded, read_only=True, data_only=True)\n"
            "- `SHEET_NAME`: string with the sheet name to process\n"
            "- `pd`, `numpy as np`, `re`, `openpyxl` are available\n\n"
            "Your code MUST:\n"
            "1. Access the sheet via `ws = wb[SHEET_NAME]`\n"
            "2. Read data using ws.iter_rows() or cell access\n"
            "3. Store the final normalized DataFrame in a variable called `result`\n"
            "4. The result should be a LONG-FORMAT DataFrame with columns like: Region, Metric, Year, Value\n"
            "5. Handle None/empty values gracefully\n"
            "6. NOT close the workbook\n"
            "7. NOT include import statements\n\n"
            "CRITICAL OUTPUT FORMAT:\n"
            "For repeating_sections patterns, the output must be a long-format table.\n"
            "Use pd.melt() or manual row iteration to unpivot year columns into rows.\n"
            "Each row should represent one (Region, Metric, Year, Value) combination.\n"
            "- Region = the section header text (e.g. 'Global', 'NAM', 'Asia')\n"
            "- Metric = the label from the metric column (e.g. 'Nameplate', 'Supply')\n"
            "- Year = the year from the header row (e.g. '2015', '2016')\n"
            "- Value = the numeric value at that intersection\n\n"
            "Return ONLY the Python code. No markdown fences or explanation."
        ),
        "architect_user_template": (
            "Sheet structure analysis:\n{structure}\n\n"
            "Sample data from first sections:\n{sample_data}\n\n"
            "Sheet name: {sheet_name}\n\n"
            "Generate Python code that:\n"
            "1. Reads the header row to get year column headers\n"
            "2. Identifies ALL section headers (region names) — each section starts with a row "
            "where the metric column has a name but value columns are mostly empty or have the section name\n"
            "3. For each section, tracks the current Region name\n"
            "4. For each metric row within a section, extracts the metric name and values for each year\n"
            "5. Builds rows with: Region, Metric, Year, Value\n"
            "6. Use pd.melt() or manual iteration to produce the wide-to-long transformation\n"
            "7. Handles both data blocks if multiple value_columns groups exist side-by-side\n"
            "8. Skips metadata rows (row 1, row 2 type headers, unit rows) and empty rows\n"
            "9. Converts numeric strings to numbers where possible\n"
            "10. Drops rows where Value is None/NaN/empty"
        ),
    },
}


def get_template(name: str) -> dict | None:
    """Retrieve a pattern template by name."""
    return PATTERN_TEMPLATES.get(name)


def list_templates() -> list[dict]:
    """Return summary list of available templates."""
    return [
        {"id": k, "name": v["name"], "description": v["description"]}
        for k, v in PATTERN_TEMPLATES.items()
    ]


# ---------------------------------------------------------------------------
# Fingerprinting
# ---------------------------------------------------------------------------

def _band(n: int, thresholds: list[int] = [10, 50, 200, 1000]) -> str:
    """Bucket a count into a rough band string for stable fingerprinting."""
    for t in thresholds:
        if n <= t:
            return f"le{t}"
    return f"gt{thresholds[-1]}"


def compute_fingerprint(workbook_info: dict) -> str:
    """SHA-256 fingerprint from structural signals of a workbook.

    workbook_info expected keys:
        sheet_names: list[str]
        headers: list[str]       -- first-row header values
        col_count: int
        row_count: int
        merge_count: int         -- (optional) total merged cell count
    """
    parts: list[str] = []

    sheets = sorted(s.strip().lower() for s in workbook_info.get("sheet_names", []))
    parts.append("sheets:" + "|".join(sheets))

    headers = [h.strip().lower() for h in workbook_info.get("headers", []) if h]
    parts.append("headers:" + "|".join(sorted(headers)))

    parts.append("cols:" + _band(workbook_info.get("col_count", 0)))
    parts.append("rows:" + _band(workbook_info.get("row_count", 0)))
    parts.append("merges:" + _band(workbook_info.get("merge_count", 0)))

    raw = "\n".join(parts)
    return hashlib.sha256(raw.encode()).hexdigest()


# ---------------------------------------------------------------------------
# Lakebase-backed CRUD
# ---------------------------------------------------------------------------

def _row_to_pattern(row) -> PatternRecord:
    """Convert an asyncpg Row to a PatternRecord."""
    cols = row.get("expected_columns")
    if isinstance(cols, str):
        cols = json.loads(cols)
    return PatternRecord(
        id=row["id"],
        fingerprint=row["fingerprint"],
        name=row.get("name"),
        description=row.get("description"),
        version=row.get("version", 1),
        transform_code=row.get("transform_code"),
        expected_columns=cols,
        confidence=row.get("confidence", 0.8),
        use_count=row.get("use_count", 0),
        success_count=row.get("success_count", 0),
        created_at=row.get("created_at", datetime.now(timezone.utc)),
        updated_at=row.get("updated_at", datetime.now(timezone.utc)),
    )


async def find_matching_pattern(
    fingerprint: str,
    headers: list[str],
) -> Optional[PatternMatch]:
    """Look up a matching pattern -- exact fingerprint first, then fuzzy header match."""
    if db.is_demo_mode:
        for p in _mem_patterns.values():
            if p.fingerprint == fingerprint:
                return PatternMatch(
                    pattern_id=p.id, fingerprint=fingerprint,
                    similarity=1.0, confidence=p.confidence,
                )
        query_str = " ".join(h.strip().lower() for h in headers if h) if headers else ""
        if query_str:
            best_score, best_p = 0.0, None
            for p in _mem_patterns.values():
                if not p.expected_columns:
                    continue
                cand = " ".join(c.strip().lower() for c in p.expected_columns if c)
                score = fuzz.token_sort_ratio(query_str, cand)
                if score > best_score:
                    best_score, best_p = score, p
            if best_p and best_score >= FUZZY_MATCH_THRESHOLD:
                return PatternMatch(
                    pattern_id=best_p.id, fingerprint=best_p.fingerprint,
                    similarity=round(best_score / 100.0, 3), confidence=best_p.confidence,
                )
        return None

    try:
        rows = await db.fetch(
            "SELECT * FROM patterns WHERE fingerprint = $1 ORDER BY confidence DESC, use_count DESC LIMIT 1",
            fingerprint,
        )
        if rows:
            r = rows[0]
            return PatternMatch(
                pattern_id=r["id"],
                fingerprint=fingerprint,
                similarity=1.0,
                confidence=r.get("confidence", 0.8),
            )
    except Exception as e:
        logger.warning("Pattern exact-match query failed: %s", e)
        return None

    if not headers:
        return None

    try:
        all_patterns = await db.fetch(
            "SELECT * FROM patterns ORDER BY use_count DESC LIMIT 200"
        )
    except Exception as e:
        logger.warning("Pattern fuzzy-match query failed: %s", e)
        return None

    query_str = " ".join(h.strip().lower() for h in headers if h)
    best_score = 0.0
    best_row = None

    for row in all_patterns:
        cols = row.get("expected_columns")
        if isinstance(cols, str):
            cols = json.loads(cols)
        if not cols:
            continue
        candidate_str = " ".join(c.strip().lower() for c in cols if c)
        score = fuzz.token_sort_ratio(query_str, candidate_str)
        if score > best_score:
            best_score = score
            best_row = row

    if best_row and best_score >= FUZZY_MATCH_THRESHOLD:
        return PatternMatch(
            pattern_id=best_row["id"],
            fingerprint=best_row["fingerprint"],
            similarity=round(best_score / 100.0, 3),
            confidence=best_row.get("confidence", 0.5),
        )

    return None


async def save_pattern(
    fingerprint: str,
    name: str,
    transform_code: Optional[str] = None,
    expected_columns: Optional[list[str]] = None,
    description: Optional[str] = None,
    source_file_hash: Optional[str] = None,
    confidence: float = 0.8,
) -> PatternRecord:
    """Insert a new pattern into Lakebase (or in-memory store in demo mode)."""
    pattern_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)

    record = PatternRecord(
        id=pattern_id,
        fingerprint=fingerprint,
        name=name,
        description=description,
        version=1,
        transform_code=transform_code,
        expected_columns=expected_columns,
        confidence=confidence,
        use_count=0,
        success_count=0,
        created_at=now,
        updated_at=now,
    )

    _mem_patterns[pattern_id] = record

    if not db.is_demo_mode:
        cols_json = json.dumps(expected_columns) if expected_columns else None
        await db.execute(
            """
            INSERT INTO patterns (id, fingerprint, name, description, version, transform_code,
                                  expected_columns, source_file_hash, confidence, use_count,
                                  success_count, created_at, updated_at)
            VALUES ($1, $2, $3, $4, 1, $5, $6, $7, $8, 0, 0, $9, $9)
            """,
            pattern_id, fingerprint, name, description, transform_code,
            cols_json, source_file_hash, confidence, now,
        )

    return record


async def update_pattern_stats(pattern_id: str, success: bool) -> None:
    """Increment use_count; also bump success_count if successful."""
    now = datetime.now(timezone.utc)

    if pattern_id in _mem_patterns:
        p = _mem_patterns[pattern_id]
        data = p.model_dump()
        data["use_count"] = p.use_count + 1
        if success:
            data["success_count"] = p.success_count + 1
        data["updated_at"] = now
        _mem_patterns[pattern_id] = PatternRecord(**data)

    if not db.is_demo_mode:
        if success:
            await db.execute(
                "UPDATE patterns SET use_count = use_count + 1, success_count = success_count + 1, updated_at = $2 WHERE id = $1",
                pattern_id, now,
            )
        else:
            await db.execute(
                "UPDATE patterns SET use_count = use_count + 1, updated_at = $2 WHERE id = $1",
                pattern_id, now,
            )


async def get_pattern(pattern_id: str) -> Optional[PatternRecord]:
    """Fetch a single pattern by id."""
    if pattern_id in _mem_patterns:
        return _mem_patterns[pattern_id]
    if db.is_demo_mode:
        return None
    row = await db.fetchrow("SELECT * FROM patterns WHERE id = $1", pattern_id)
    if row is None:
        return None
    return _row_to_pattern(row)


async def list_patterns() -> list[PatternRecord]:
    """Return all patterns ordered by use_count desc."""
    if db.is_demo_mode:
        return sorted(
            _mem_patterns.values(),
            key=lambda p: (p.use_count, p.created_at),
            reverse=True,
        )
    rows = await db.fetch("SELECT * FROM patterns ORDER BY use_count DESC, created_at DESC")
    return [_row_to_pattern(r) for r in rows]
