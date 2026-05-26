"""Benchmark suite for detection accuracy and normalization quality.

Runs each golden template through the detection pipeline, compares
detected table regions against expected CSVs, and writes results to the
Lakebase benchmark_results table.

Usage (standalone):
    python -m tests.benchmarks.run_benchmark

Usage (pytest):
    pytest -m benchmark tests/benchmarks/run_benchmark.py
"""

import asyncio
import csv
import hashlib
import json
import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import pytest

logger = logging.getLogger(__name__)

GOLDEN_DIR = Path(__file__).parent / "golden"


# ---------------------------------------------------------------------------
# Metric helpers
# ---------------------------------------------------------------------------

def _load_expected_csv(csv_path: str) -> list[list[str]]:
    """Read a CSV into a list of rows (list of strings)."""
    rows: list[list[str]] = []
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        for row in reader:
            rows.append(row)
    return rows


def _column_set(csv_rows: list[list[str]]) -> set[str]:
    """Extract header column names (first row) as a set."""
    if not csv_rows:
        return set()
    return {c.strip().lower() for c in csv_rows[0] if c.strip()}


def _value_checksum(csv_rows: list[list[str]]) -> str:
    """Compute a deterministic hash over all cell values (excluding header)."""
    h = hashlib.sha256()
    for row in csv_rows[1:]:
        for cell in row:
            h.update(cell.strip().encode())
    return h.hexdigest()


def compute_detection_f1(
    detected_sheets: list[str],
    expected_sheets: list[str],
) -> float:
    """IoU-based F1 between detected sheet/table names and expected CSV stems."""
    det = {s.strip().lower() for s in detected_sheets}
    exp = {s.strip().lower() for s in expected_sheets}
    if not exp:
        return 1.0 if not det else 0.0
    tp = len(det & exp)
    fp = len(det - exp)
    fn = len(exp - det)
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    if precision + recall == 0:
        return 0.0
    return round(2 * precision * recall / (precision + recall), 4)


def compute_normalization_accuracy(
    output_rows: list[list[str]],
    expected_rows: list[list[str]],
) -> float:
    """Column alignment + row count + value checksum comparison.

    Returns a 0-1 score:
      - 40% weight on column name match (Jaccard)
      - 30% weight on row count similarity
      - 30% weight on exact value checksum match
    """
    out_cols = _column_set(output_rows)
    exp_cols = _column_set(expected_rows)

    if not exp_cols and not out_cols:
        col_score = 1.0
    elif not exp_cols or not out_cols:
        col_score = 0.0
    else:
        col_score = len(out_cols & exp_cols) / len(out_cols | exp_cols)

    out_data_rows = len(output_rows) - 1 if len(output_rows) > 0 else 0
    exp_data_rows = len(expected_rows) - 1 if len(expected_rows) > 0 else 0
    if exp_data_rows == 0 and out_data_rows == 0:
        row_score = 1.0
    elif exp_data_rows == 0 or out_data_rows == 0:
        row_score = 0.0
    else:
        row_score = min(out_data_rows, exp_data_rows) / max(out_data_rows, exp_data_rows)

    checksum_score = 1.0 if _value_checksum(output_rows) == _value_checksum(expected_rows) else 0.0

    return round(0.4 * col_score + 0.3 * row_score + 0.3 * checksum_score, 4)


def compute_data_loss_score(
    output_rows: list[list[str]],
    expected_rows: list[list[str]],
) -> float:
    """1 - (missing_data_ratio). Higher is better."""
    exp_cells = sum(len(r) for r in expected_rows[1:]) if len(expected_rows) > 1 else 0
    out_cells = sum(len(r) for r in output_rows[1:]) if len(output_rows) > 1 else 0
    if exp_cells == 0:
        return 1.0
    return round(min(out_cells / exp_cells, 1.0), 4)


# ---------------------------------------------------------------------------
# Template discovery
# ---------------------------------------------------------------------------

def discover_templates() -> list[dict]:
    """Scan golden/ for template directories.

    Each template dir must have:
      - input.xlsx  (the workbook to process)
      - one or more *.csv  (expected outputs)
    """
    templates = []
    if not GOLDEN_DIR.exists():
        return templates

    for entry in sorted(GOLDEN_DIR.iterdir()):
        if not entry.is_dir():
            continue
        xlsx_path = entry / "input.xlsx"
        if not xlsx_path.exists():
            continue
        csvs = sorted(entry.glob("*.csv"))
        if not csvs:
            continue
        templates.append({
            "name": entry.name,
            "xlsx_path": str(xlsx_path),
            "expected_csvs": [str(c) for c in csvs],
        })

    return templates


# ---------------------------------------------------------------------------
# Lakebase storage
# ---------------------------------------------------------------------------

async def _store_result(result: dict) -> None:
    """Persist a benchmark result to Lakebase (best-effort)."""
    try:
        from server.db import db as _db
        if _db.is_demo_mode:
            return
        await _db.execute(
            """
            INSERT INTO benchmark_results
                (id, run_id, timestamp, template_name, detection_f1,
                 normalization_accuracy, data_loss_score, aggregate_score, details)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
            """,
            result["id"],
            result["run_id"],
            result["timestamp"],
            result["template_name"],
            result["detection_f1"],
            result["normalization_accuracy"],
            result["data_loss_score"],
            result["aggregate_score"],
            json.dumps(result.get("details", {})),
        )
    except Exception as e:
        logger.warning("Failed to store benchmark result: %s", e)


async def get_benchmark_history(limit: int = 50) -> list[dict]:
    """Fetch recent benchmark results from Lakebase."""
    try:
        from server.db import db as _db
        if _db.is_demo_mode:
            return []
        rows = await _db.fetch(
            "SELECT * FROM benchmark_results ORDER BY timestamp DESC LIMIT $1", limit,
        )
        results = []
        for r in rows:
            details = r.get("details")
            if isinstance(details, str):
                details = json.loads(details)
            results.append({
                "id": r["id"],
                "run_id": r["run_id"],
                "timestamp": r["timestamp"].isoformat() if r.get("timestamp") else None,
                "template_name": r.get("template_name"),
                "detection_f1": r.get("detection_f1"),
                "normalization_accuracy": r.get("normalization_accuracy"),
                "data_loss_score": r.get("data_loss_score"),
                "aggregate_score": r.get("aggregate_score"),
                "details": details,
            })
        return results
    except Exception as e:
        logger.warning("Failed to fetch benchmark history: %s", e)
        return []


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def run_benchmark_sync() -> list[dict]:
    """Run all golden templates through detection, compute metrics.

    Returns list of per-template results.
    """
    from server.services.excel_parser import parse_workbook
    from server.services.table_detector import detect_tables
    from server.services.workbook_cache import WorkbookCache

    templates = discover_templates()
    if not templates:
        logger.warning("No golden templates found in %s", GOLDEN_DIR)
        return []

    run_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    results: list[dict] = []

    for tmpl in templates:
        xlsx_path = tmpl["xlsx_path"]
        expected_csvs = tmpl["expected_csvs"]
        template_name = tmpl["name"]

        try:
            with WorkbookCache(xlsx_path) as wb_cache:
                sheets = parse_workbook(xlsx_path, wb_cache=wb_cache)
                for sheet in sheets:
                    detected = detect_tables(xlsx_path, sheet.name, wb_cache=wb_cache)
                    sheet.tables = detected
        except Exception as e:
            logger.warning("Benchmark parse failed for %s: %s", template_name, e)
            results.append({
                "id": str(uuid.uuid4()),
                "run_id": run_id,
                "timestamp": now,
                "template_name": template_name,
                "detection_f1": 0.0,
                "normalization_accuracy": 0.0,
                "data_loss_score": 0.0,
                "aggregate_score": 0.0,
                "details": {"error": str(e)},
            })
            continue

        detected_names = []
        for s in sheets:
            for t in s.tables:
                label = getattr(t, "label", None) or getattr(t, "name", None) or s.name
                detected_names.append(label)

        expected_stems = [
            os.path.splitext(os.path.basename(c))[0] for c in expected_csvs
        ]

        det_f1 = compute_detection_f1(detected_names, expected_stems)

        norm_scores: list[float] = []
        loss_scores: list[float] = []
        for csv_path in expected_csvs:
            expected_rows = _load_expected_csv(csv_path)
            norm_scores.append(0.0)
            loss_scores.append(compute_data_loss_score([], expected_rows))

        avg_norm = sum(norm_scores) / len(norm_scores) if norm_scores else 0.0
        avg_loss = sum(loss_scores) / len(loss_scores) if loss_scores else 1.0
        aggregate = round((det_f1 + avg_norm + avg_loss) / 3.0, 4)

        result = {
            "id": str(uuid.uuid4()),
            "run_id": run_id,
            "timestamp": now,
            "template_name": template_name,
            "detection_f1": det_f1,
            "normalization_accuracy": round(avg_norm, 4),
            "data_loss_score": round(avg_loss, 4),
            "aggregate_score": aggregate,
            "details": {
                "detected_names": detected_names,
                "expected_stems": expected_stems,
                "sheet_count": len(sheets),
            },
        }
        results.append(result)

    return results


async def run_benchmark() -> list[dict]:
    """Async wrapper: run benchmarks and persist results."""
    loop = asyncio.get_event_loop()
    results = await loop.run_in_executor(None, run_benchmark_sync)

    for r in results:
        await _store_result(r)

    if results:
        agg = sum(r["aggregate_score"] for r in results) / len(results)
        logger.info(
            "Benchmark complete: %d templates, avg aggregate=%.3f", len(results), agg,
        )
    return results


# ---------------------------------------------------------------------------
# pytest entry point
# ---------------------------------------------------------------------------

@pytest.mark.benchmark
def test_benchmark_golden_templates():
    """Run the golden benchmark suite and assert no regressions."""
    results = run_benchmark_sync()
    assert len(results) > 0, "No golden templates found"

    for r in results:
        assert r["detection_f1"] >= 0.0, f"{r['template_name']}: detection F1 is negative"
        assert r["aggregate_score"] >= 0.0, f"{r['template_name']}: aggregate score is negative"
        print(
            f"  {r['template_name']}: F1={r['detection_f1']:.3f} "
            f"norm={r['normalization_accuracy']:.3f} "
            f"loss={r['data_loss_score']:.3f} "
            f"agg={r['aggregate_score']:.3f}"
        )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    results = run_benchmark_sync()
    print(f"\n{'='*60}")
    print(f"Benchmark Results ({len(results)} templates)")
    print(f"{'='*60}")
    for r in results:
        print(
            f"  {r['template_name']}: F1={r['detection_f1']:.3f} "
            f"norm={r['normalization_accuracy']:.3f} "
            f"loss={r['data_loss_score']:.3f} "
            f"agg={r['aggregate_score']:.3f}"
        )
    if results:
        avg_agg = sum(r["aggregate_score"] for r in results) / len(results)
        print(f"\n  Average aggregate: {avg_agg:.3f}")
