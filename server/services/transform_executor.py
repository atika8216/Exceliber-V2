"""Transform Executor: Worker Agents + Validator.

Phase 3 of the multi-agent normalize pipeline.
Executes pandas transformation code per sheet in parallel,
then validates the outputs.
"""

from __future__ import annotations

import asyncio
import logging
import signal
import traceback
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import partial

import numpy as np
import openpyxl
import pandas as pd

logger = logging.getLogger(__name__)

EXEC_TIMEOUT = 120  # seconds per sheet
PREVIEW_ROWS = 200

_process_pool: ProcessPoolExecutor | None = None
_thread_pool: ThreadPoolExecutor | None = None
_use_thread_fallback = False


def _get_pool():
    global _process_pool, _thread_pool, _use_thread_fallback
    if _use_thread_fallback:
        if _thread_pool is None:
            _thread_pool = ThreadPoolExecutor(max_workers=4)
        return _thread_pool
    if _process_pool is None:
        try:
            _process_pool = ProcessPoolExecutor(max_workers=4)
        except Exception:
            logger.warning("ProcessPoolExecutor failed, falling back to ThreadPoolExecutor")
            _use_thread_fallback = True
            _thread_pool = ThreadPoolExecutor(max_workers=4)
            return _thread_pool
    return _process_pool


@dataclass
class ValidationReport:
    valid: bool = True
    sheet_results: dict[str, dict] = field(default_factory=dict)
    issues: list[str] = field(default_factory=list)


_PREAMBLE = """\
# -- auto-injected type safety --
def _to_str(v):
    if v is None:
        return ""
    if isinstance(v, float) and __import__('math').isnan(v):
        return ""
    return str(v)

def _safe_col_str(series):
    return series.apply(lambda v: _to_str(v))
# -- end preamble --
"""


def _patch_transform_code(code: str) -> str:
    """Inject a type-safe preamble and patch common LLM code patterns."""
    import re as _re

    patched = _PREAMBLE + code

    patched = patched.replace(".applymap(", ".map(")

    patched = _re.sub(
        r'\.apply\(lambda\s+(\w+)\s*:\s*\1\.(lstrip|rstrip|strip|replace|lower|upper|startswith|endswith|split)\(',
        lambda m: f'.apply(lambda {m.group(1)}: _to_str({m.group(1)}).{m.group(2)}(',
        patched,
    )

    return patched


def _execute_in_sandbox(code: str, file_path: str, sheet_name: str) -> dict:
    """Execute transformation code in a restricted sandbox.

    Runs in a subprocess via ProcessPoolExecutor for CPU parallelism.
    Returns a dict with 'success', 'data' (records), 'columns', 'row_count', 'error'.
    """
    try:
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    except Exception as e:
        return {"success": False, "error": f"Failed to open workbook: {e}", "data": [], "columns": [], "row_count": 0}

    if not hasattr(pd.DataFrame, "applymap"):
        pd.DataFrame.applymap = pd.DataFrame.map

    def _safe_str(val):
        """Convert value to string safely, returning '' for None/NaN."""
        if val is None:
            return ""
        if isinstance(val, float) and np.isnan(val):
            return ""
        return str(val)

    namespace = {
        "wb": wb,
        "SHEET_NAME": sheet_name,
        "pd": pd,
        "np": np,
        "re": __import__("re"),
        "openpyxl": openpyxl,
        "safe_str": _safe_str,
    }

    try:
        # Set timeout alarm (Unix only)
        old_handler = None
        try:

            def _timeout_handler(signum, frame):
                raise TimeoutError(f"Transform timed out after {EXEC_TIMEOUT}s")

            old_handler = signal.signal(signal.SIGALRM, _timeout_handler)
            signal.alarm(EXEC_TIMEOUT)
        except (AttributeError, ValueError):
            pass  # signal.SIGALRM not available on Windows

        patched_code = _patch_transform_code(code)
        exec(patched_code, namespace)

        # Cancel alarm
        try:
            signal.alarm(0)
            if old_handler is not None:
                signal.signal(signal.SIGALRM, old_handler)
        except (AttributeError, ValueError):
            pass

        result_df = namespace.get("result")
        if result_df is None:
            return {
                "success": False,
                "error": "Code did not produce a 'result' variable",
                "data": [],
                "columns": [],
                "row_count": 0,
            }

        if not isinstance(result_df, pd.DataFrame):
            return {
                "success": False,
                "error": f"'result' is {type(result_df).__name__}, expected DataFrame",
                "data": [],
                "columns": [],
                "row_count": 0,
            }

        # Clean up the DataFrame
        result_df = result_df.reset_index(drop=True)
        result_df.columns = [str(c).strip() for c in result_df.columns]

        # Convert to serializable records
        preview = result_df.head(PREVIEW_ROWS).fillna("").to_dict("records")
        for row in preview:
            for k, v in row.items():
                if isinstance(v, (np.integer, np.int64)):
                    row[k] = int(v)
                elif isinstance(v, (np.floating, np.float64)):
                    row[k] = float(v) if not np.isnan(v) else None

        return {
            "success": True,
            "data": preview,
            "columns": list(result_df.columns),
            "row_count": len(result_df),
            "error": None,
        }

    except TimeoutError as e:
        return {"success": False, "error": str(e), "data": [], "columns": [], "row_count": 0}
    except Exception as e:
        tb = traceback.format_exc()
        logger.error("Transform failed for %s: %s\n%s", sheet_name, e, tb)
        return {"success": False, "error": f"{type(e).__name__}: {e}", "data": [], "columns": [], "row_count": 0}
    finally:
        try:
            wb.close()
        except Exception:
            pass


def execute_transform(code: str, file_path: str, sheet_name: str) -> dict:
    """Synchronous wrapper for single-sheet transform execution."""
    return _execute_in_sandbox(code, file_path, sheet_name)


async def execute_all_sheets(
    code: str,
    file_path: str,
    sheet_names: list[str],
    job_id: str = "",
) -> dict[str, dict]:
    """Execute transform code on multiple sheets in parallel using ProcessPoolExecutor."""
    from server.services import activity_log

    if job_id:
        activity_log.emit(
            job_id,
            f"Workers: executing on {len(sheet_names)} sheet(s) in parallel...",
            "detail",
        )

    global _use_thread_fallback
    loop = asyncio.get_event_loop()
    pool = _get_pool()

    try:
        tasks = {
            name: loop.run_in_executor(pool, partial(_execute_in_sandbox, code, file_path, name))
            for name in sheet_names
        }
    except Exception as e:
        logger.warning("Pool submission failed (%s), switching to ThreadPool", e)
        _use_thread_fallback = True
        pool = _get_pool()
        tasks = {
            name: loop.run_in_executor(pool, partial(_execute_in_sandbox, code, file_path, name))
            for name in sheet_names
        }

    results: dict[str, dict] = {}
    for name, task in tasks.items():
        try:
            result = await task
            results[name] = result
            if job_id:
                status = "OK" if result["success"] else "FAILED"
                rows = result.get("row_count", 0)
                activity_log.emit(
                    job_id,
                    f"Worker [{name}]: {status} ({rows} rows)",
                    "detail",
                )
        except Exception as e:
            logger.error("Worker failed for %s: %s", name, e)
            results[name] = {
                "success": False,
                "error": str(e),
                "data": [],
                "columns": [],
                "row_count": 0,
            }
            if job_id:
                activity_log.emit(job_id, f"Worker [{name}]: exception - {e}", "error")

    succeeded = sum(1 for r in results.values() if r["success"])
    if job_id:
        activity_log.emit(
            job_id,
            f"Workers complete: {succeeded}/{len(results)} sheets succeeded",
        )
    return results


def validate_outputs(
    results: dict[str, dict],
    plans: dict[str, object],
) -> ValidationReport:
    """Validate transformation outputs across all sheets."""
    report = ValidationReport()

    if not results:
        report.valid = False
        report.issues.append("No results to validate")
        return report

    all_columns: dict[str, list[str]] = {}

    for sheet_name, result in results.items():
        sheet_report: dict = {"success": result["success"]}

        if not result["success"]:
            sheet_report["error"] = result.get("error", "Unknown error")
            report.issues.append(f"{sheet_name}: {sheet_report['error']}")
            report.valid = False
        else:
            cols = result.get("columns", [])
            rows = result.get("row_count", 0)
            sheet_report["columns"] = cols
            sheet_report["row_count"] = rows

            if rows == 0:
                report.issues.append(f"{sheet_name}: produced 0 rows")
                report.valid = False

            # Track column consistency
            col_key = "|".join(sorted(cols))
            all_columns.setdefault(col_key, []).append(sheet_name)

        report.sheet_results[sheet_name] = sheet_report

    # Check column consistency across sheets
    if len(all_columns) > 1:
        report.issues.append(f"Column mismatch: {len(all_columns)} different column sets found across sheets")

    return report
