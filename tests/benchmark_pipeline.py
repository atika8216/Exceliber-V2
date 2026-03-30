"""Benchmark: compare old vs new Excel pipeline components.

Measures parse time, token count, and table detection for each .xlsx in testing_file/.
Run: PYTHONPATH=. python tests/benchmark_pipeline.py
"""

import glob
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import openpyxl

from server.services.workbook_cache import WorkbookCache
from server.services.excel_parser import parse_workbook
from server.services.cell_features import extract_cell_features
from server.services.sheet_encoder import encode_sheet, encode_sheet_sampled
from server.services.table_detector import detect_tables

try:
    from server.services.sheet_encoder import encode_sheet_compressed
    HAS_COMPRESSED = True
except ImportError:
    HAS_COMPRESSED = False


def find_test_files() -> list[str]:
    base = os.path.join(os.path.dirname(__file__), "..", "testing_file")
    files = glob.glob(os.path.join(base, "*.xlsx"))
    root_file = os.path.join(os.path.dirname(__file__), "..", "test_upload.xlsx")
    if os.path.exists(root_file):
        files.append(root_file)
    return files


def benchmark_file(file_path: str) -> dict:
    fname = os.path.basename(file_path)
    print(f"\n{'='*60}")
    print(f"Benchmarking: {fname}")
    print(f"{'='*60}")

    results: dict = {"file": fname, "sheets": []}

    # --- Old approach: no cache ---
    t0 = time.perf_counter()
    sheets_old = parse_workbook(file_path)
    t_parse_old = (time.perf_counter() - t0) * 1000
    results["parse_no_cache_ms"] = round(t_parse_old, 1)

    # --- New approach: with WorkbookCache ---
    cache = WorkbookCache(file_path)
    cache.open()
    t0 = time.perf_counter()
    sheets_new = parse_workbook(file_path, wb_cache=cache)
    t_parse_new = (time.perf_counter() - t0) * 1000
    results["parse_with_cache_ms"] = round(t_parse_new, 1)
    results["parse_speedup"] = f"{t_parse_old / max(t_parse_new, 0.01):.1f}x"

    print(f"  parse_workbook: {t_parse_old:.1f}ms (old) -> {t_parse_new:.1f}ms (cached) = {results['parse_speedup']}")

    for sheet in sheets_new:
        sheet_result: dict = {"name": sheet.name, "rows": sheet.row_count, "cols": sheet.col_count}

        # Table detection
        t0 = time.perf_counter()
        tables = detect_tables(file_path, sheet.name, wb_cache=cache)
        t_detect = (time.perf_counter() - t0) * 1000
        sheet_result["detect_ms"] = round(t_detect, 1)
        sheet_result["tables_found"] = len(tables)
        methods = [t.detection_method for t in tables]
        sheet_result["detection_methods"] = methods
        print(f"  [{sheet.name}] detect: {t_detect:.1f}ms, {len(tables)} table(s) via {set(methods)}")

        # Feature extraction
        t0 = time.perf_counter()
        features = extract_cell_features(file_path, sheet.name, wb_cache=cache)
        t_features = (time.perf_counter() - t0) * 1000
        sheet_result["features_ms"] = round(t_features, 1)
        sheet_result["feature_count"] = len(features)

        # Old encoding: encode_sheet
        t0 = time.perf_counter()
        encoded_old = encode_sheet(file_path, sheet.name, cell_features=features, wb_cache=cache)
        t_encode_old = (time.perf_counter() - t0) * 1000
        tokens_old = len(encoded_old.split()) if encoded_old else 0
        sheet_result["encode_old_ms"] = round(t_encode_old, 1)
        sheet_result["tokens_old"] = tokens_old

        # New encoding: encode_sheet_compressed
        if HAS_COMPRESSED:
            t0 = time.perf_counter()
            encoded_new = encode_sheet_compressed(file_path, sheet.name, cell_features=features)
            t_encode_new = (time.perf_counter() - t0) * 1000
            tokens_new = len(encoded_new.split()) if encoded_new else 0
            sheet_result["encode_compressed_ms"] = round(t_encode_new, 1)
            sheet_result["tokens_compressed"] = tokens_new
            if tokens_old > 0:
                sheet_result["token_reduction"] = f"{(1 - tokens_new / tokens_old) * 100:.0f}%"
            print(f"  [{sheet.name}] encode: {tokens_old} tokens (old) -> {tokens_new} tokens (compressed) = {sheet_result.get('token_reduction', 'N/A')}")
        else:
            print(f"  [{sheet.name}] encode: {tokens_old} tokens (old), compressed not available")

        # Sampled encoding for comparison
        t0 = time.perf_counter()
        encoded_sampled = encode_sheet_sampled(file_path, sheet.name, cell_features=features)
        t_sampled = (time.perf_counter() - t0) * 1000
        tokens_sampled = len(encoded_sampled.split()) if encoded_sampled else 0
        sheet_result["tokens_sampled"] = tokens_sampled

        results["sheets"].append(sheet_result)

    cache.close()
    return results


def write_report(all_results: list[dict], output_path: str) -> None:
    lines = ["# Pipeline Benchmark Results\n"]
    lines.append(f"**Date:** {time.strftime('%Y-%m-%d %H:%M')}\n")
    lines.append("## Summary\n")

    for r in all_results:
        lines.append(f"### {r['file']}\n")
        lines.append(f"- Parse: {r['parse_no_cache_ms']}ms (old) -> {r['parse_with_cache_ms']}ms (cached) = **{r['parse_speedup']}**")

        for s in r["sheets"]:
            lines.append(f"\n**Sheet: {s['name']}** ({s['rows']}r x {s['cols']}c)\n")
            lines.append(f"- Detection: {s['detect_ms']}ms, {s['tables_found']} table(s) via {s['detection_methods']}")
            lines.append(f"- Features: {s['features_ms']}ms, {s['feature_count']} cells")
            lines.append(f"- Encoding (old): {s['encode_old_ms']}ms, {s['tokens_old']} tokens")
            if "tokens_compressed" in s:
                lines.append(f"- Encoding (compressed): {s['encode_compressed_ms']}ms, {s['tokens_compressed']} tokens = **{s.get('token_reduction', 'N/A')} reduction**")
            lines.append(f"- Encoding (sampled): {s['tokens_sampled']} tokens")
        lines.append("")

    with open(output_path, "w") as f:
        f.write("\n".join(lines))
    print(f"\nReport written to {output_path}")


def main():
    files = find_test_files()
    if not files:
        print("No .xlsx files found in testing_file/ or project root. Nothing to benchmark.")
        return

    print(f"Found {len(files)} test file(s)")
    all_results = []
    for f in files:
        try:
            result = benchmark_file(f)
            all_results.append(result)
        except Exception as e:
            print(f"  ERROR: {e}")

    report_path = os.path.join(os.path.dirname(__file__), "..", "docs", "BENCHMARK_RESULTS.md")
    write_report(all_results, report_path)


if __name__ == "__main__":
    main()
