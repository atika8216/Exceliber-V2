"""Sandboxed execution of pandas transform code against a workbook sheet."""

from __future__ import annotations

import logging
import re as re_module
import signal
import traceback

import numpy as np
import openpyxl
import pandas as pd

logger = logging.getLogger(__name__)

EXEC_TIMEOUT = 120  # seconds per sheet
PREVIEW_ROWS = 200

_PREAMBLE = """\
import pandas as pd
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


def patch_transform_code(code: str) -> str:
    """Inject a type-safe preamble and patch common LLM code patterns."""
    patched = _PREAMBLE + code

    patched = patched.replace(".applymap(", ".map(")

    patched = re_module.sub(
        r"\.apply\(lambda\s+(\w+)\s*:\s*\1\.(lstrip|rstrip|strip|replace|lower|upper|startswith|endswith|split)\(",
        lambda m: f".apply(lambda {m.group(1)}: _to_str({m.group(1)}).{m.group(2)}(",
        patched,
    )

    return patched


def execute_in_sandbox(code: str, file_path: str, sheet_name: str) -> dict:
    """Execute transformation code in a restricted sandbox.

    Uses openpyxl, pandas, numpy, and re in the execution namespace.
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
        "re": re_module,
        "openpyxl": openpyxl,
        "safe_str": _safe_str,
    }

    try:
        old_handler = None
        try:

            def _timeout_handler(signum, frame):
                raise TimeoutError(f"Transform timed out after {EXEC_TIMEOUT}s")

            old_handler = signal.signal(signal.SIGALRM, _timeout_handler)
            signal.alarm(EXEC_TIMEOUT)
        except (AttributeError, ValueError):
            pass  # signal.SIGALRM not available on Windows

        patched_code = patch_transform_code(code)
        exec(patched_code, namespace)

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

        result_df = result_df.reset_index(drop=True)
        result_df.columns = [str(c).strip() for c in result_df.columns]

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
