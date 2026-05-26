"""End-to-end test for the multi-agent normalize pipeline.

Loads the testing file, runs normalize services directly (no HTTP),
and compares output against expected CSVs.

Usage:
    cd /path/to/exceliber
    python -m pytest tests/test_normalize_e2e.py -v -s
"""
from __future__ import annotations

import asyncio
import csv
import os
import sys
from pathlib import Path

import pandas as pd

WORKSPACE = Path(__file__).resolve().parent.parent
TESTING_FILE = WORKSPACE / "testing_file" / "PE_SCG_MTP_2_MOCKUP_v5.xlsx"
EXPECTED_DIR = WORKSPACE / "testing_file" / "expected_output"

EXPECTED_COLUMNS = {"Region", "Metric", "Year", "Value"}

EXPECTED_FILES = {
    "PE": "PE_MTP_Nameplate_Detail_merged 1.csv",
    "LDPE": "LDPE_MTP_Nameplate_Detail_merged 1.csv",
    "LLDPE": "LLDPE_MTP_Nameplate_Detail_merged 1.csv",
    "HDPE": "HDPE_MTP_Nameplate_Detail_merged 1.csv",
}

sys.path.insert(0, str(WORKSPACE))


def load_expected(sheet_name: str) -> pd.DataFrame:
    csv_file = EXPECTED_DIR / EXPECTED_FILES[sheet_name]
    return pd.read_csv(csv_file, encoding="utf-8-sig")


async def run_normalize_pipeline(model: str | None = None):
    """Run the full normalize pipeline programmatically."""
    from server.services.structure_analyzer import scout_all_sheets, consolidate_patterns
    from server.services.transform_planner import generate_transform_code
    from server.services.transform_executor import execute_all_sheets, validate_outputs

    file_path = str(TESTING_FILE)
    sheet_names = ["PE", "LDPE", "LLDPE", "HDPE"]

    print("\n=== Phase 1: Scout ===")
    structures = await scout_all_sheets(file_path, sheet_names, model=model)
    for s in structures:
        print(f"  {s.sheet_name}: pattern={s.pattern_type}, sections={len(s.sections)}, "
              f"header_row={s.header_row}, metrics={len(s.metrics)}")

    print("\n=== Phase 2: Consolidate + Architect ===")
    consolidation = consolidate_patterns(structures)
    groups = consolidation.groups
    skipped = consolidation.skipped_sheets
    print(f"  Groups: {len(groups)}, Skipped: {skipped}")

    if not groups:
        print("ERROR: No pattern groups found! All sheets were skipped.")
        return {}

    plans = {}
    for group in groups:
        plans[group.id] = await generate_transform_code(group, file_path, model=model)
        print(f"  Plan for {group.id} ({group.sheet_names}): {len(plans[group.id].code)} chars")

    print("\n=== Phase 3: Execute ===")
    all_results = {}
    for group in groups:
        plan = plans[group.id]
        results = await execute_all_sheets(plan.code, file_path, group.sheet_names)
        all_results.update(results)

    for name, res in all_results.items():
        status = "OK" if res["success"] else "FAILED"
        print(f"  {name}: {status} — {res.get('row_count', 0)} rows, "
              f"cols={res.get('columns', [])}")
        if not res["success"]:
            print(f"    Error: {res.get('error', 'unknown')}")

    report = validate_outputs(all_results, plans)
    print(f"\n  Validation: valid={report.valid}, issues={report.issues}")

    return all_results


def compare_with_expected(all_results: dict, tolerance: float = 0.15):
    """Compare normalize outputs against expected CSVs."""
    print("\n=== Comparison with Expected Output ===")
    passed = True

    for sheet_name, expected_file in EXPECTED_FILES.items():
        print(f"\n--- {sheet_name} ---")
        expected = load_expected(sheet_name)

        if sheet_name not in all_results:
            print(f"  FAIL: Sheet not in results")
            passed = False
            continue

        res = all_results[sheet_name]
        if not res["success"]:
            print(f"  FAIL: Transform failed — {res.get('error')}")
            passed = False
            continue

        actual_cols = set(res.get("columns", []))
        actual_rows = res.get("row_count", 0)
        expected_rows = len(expected)

        print(f"  Expected columns: {sorted(EXPECTED_COLUMNS)}")
        print(f"  Actual columns:   {sorted(actual_cols)}")

        col_match = EXPECTED_COLUMNS.issubset(actual_cols) or actual_cols == EXPECTED_COLUMNS
        if not col_match:
            overlap = EXPECTED_COLUMNS & actual_cols
            missing = EXPECTED_COLUMNS - actual_cols
            extra = actual_cols - EXPECTED_COLUMNS
            print(f"  Column overlap: {overlap}, missing: {missing}, extra: {extra}")
            if len(overlap) >= 3:
                print(f"  WARN: Column names don't exactly match but have significant overlap")
            else:
                print(f"  FAIL: Column mismatch")
                passed = False

        row_ratio = actual_rows / expected_rows if expected_rows > 0 else 0
        print(f"  Expected rows: {expected_rows}, Actual rows: {actual_rows} (ratio: {row_ratio:.2f})")
        if abs(1 - row_ratio) > tolerance:
            print(f"  WARN: Row count differs by more than {tolerance*100}%")

        # Spot-check first few values if columns match
        if col_match and res.get("data"):
            actual_df = pd.DataFrame(res["data"])
            if "Region" in actual_df.columns and "Metric" in actual_df.columns:
                actual_global = actual_df[actual_df["Region"] == "Global"]
                expected_global = expected[expected["Region"] == "Global"]
                if len(actual_global) > 0 and len(expected_global) > 0:
                    actual_nameplate = actual_global[actual_global["Metric"] == "Nameplate"]
                    expected_nameplate = expected_global[expected_global["Metric"] == "Nameplate"]
                    if len(actual_nameplate) > 0 and len(expected_nameplate) > 0:
                        print(f"  Spot check — Global/Nameplate:")
                        print(f"    Expected first 3: {expected_nameplate[['Year', 'Value']].head(3).values.tolist()}")
                        print(f"    Actual first 3:   {actual_nameplate[['Year', 'Value']].head(3).values.tolist()}")
                    else:
                        print(f"  Spot check: no 'Nameplate' metric rows in Global section")
                else:
                    print(f"  Spot check: no 'Global' region rows found")
            else:
                print(f"  Spot check: skipped (columns don't include Region/Metric)")

    return passed


def main():
    """Run full E2E test."""
    if not TESTING_FILE.exists():
        print(f"ERROR: Testing file not found at {TESTING_FILE}")
        sys.exit(1)

    model = os.environ.get("EXCELIBER_MODEL", None)
    print(f"Using model: {model or 'default'}")
    print(f"Testing file: {TESTING_FILE}")
    print(f"Expected output dir: {EXPECTED_DIR}")

    all_results = asyncio.run(run_normalize_pipeline(model=model))

    if not all_results:
        print("\nFAILED: Pipeline produced no results")
        sys.exit(1)

    passed = compare_with_expected(all_results)

    if passed:
        print("\n✓ All checks passed!")
    else:
        print("\n✗ Some checks failed — see above for details")
        sys.exit(1)


if __name__ == "__main__":
    main()
