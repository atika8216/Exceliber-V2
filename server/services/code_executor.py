"""
Sandboxed Python code execution for vibe-code transformations.

Runs user-generated pandas code in a subprocess with restricted imports
and timeout protection.
"""

import asyncio
import json
import logging
import os
import re
import tempfile
import uuid
from typing import Optional

from server.config import EXPORT_DIR, UPLOAD_DIR
from server.routes.upload import get_job_store

logger = logging.getLogger(__name__)

EXECUTION_TIMEOUT = 30
ALLOWED_IMPORTS = {"pandas", "numpy", "datetime", "json", "re", "math"}

BLOCKED_MODULES = [
    "os", "subprocess", "sys", "shutil", "socket", "http", "urllib",
    "ftplib", "smtplib",
]

DANGEROUS_PATTERNS = [
    (r"\bos\.system\s*\(", "os.system() is not allowed"),
    (r"\bsubprocess\.", "subprocess module is not allowed"),
    (r"\beval\s*\(", "eval() is not allowed"),
    (r"\bexec\s*\(", "exec() is not allowed"),
    (r"__import__\s*\(", "__import__() is not allowed"),
    (r"open\s*\(", "open() for file I/O is not allowed in transform code"),
]


def _extract_error_line(stderr: str, preamble: str, code: str) -> Optional[int]:
    """Extract the 1-based line number in user code from a Python traceback."""
    preamble_lines = len(preamble.strip().split("\n")) if preamble else 0
    for m in re.finditer(r"line (\d+)", stderr):
        line_in_full = int(m.group(1))
        if line_in_full > preamble_lines:
            user_line = line_in_full - preamble_lines
            code_lines = len(code.strip().split("\n"))
            if 1 <= user_line <= code_lines:
                return user_line
    return None


def validate_code(code: str) -> tuple[bool, str]:
    """
    Check code for blocked patterns and dangerous imports.
    Returns (is_valid, error_message).
    """
    if not code or not code.strip():
        return False, "Code is empty"

    for pattern, msg in DANGEROUS_PATTERNS:
        if re.search(pattern, code):
            return False, msg

    # Block imports of dangerous modules
    import_re = re.compile(r"^\s*(?:from\s+(\w+)|import\s+(\w+))", re.MULTILINE)
    for m in import_re.finditer(code):
        mod = (m.group(1) or m.group(2) or "").split(".")[0]
        if mod and mod.lower() in [m.lower() for m in BLOCKED_MODULES]:
            return False, f"Import of '{mod}' is not allowed"

    return True, ""


async def execute_python_code(code: str, job_ids: list[str]) -> dict:
    """Execute user-provided Python code in a sandboxed subprocess."""
    valid, err = validate_code(code)
    if not valid:
        return {"success": False, "error": err, "output": None, "error_line": None}

    preamble = _build_preamble(job_ids)
    postamble = _build_postamble()

    full_code = f"{preamble}\n{code}\n{postamble}"

    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
        f.write(full_code)
        script_path = f.name

    try:
        process = await asyncio.create_subprocess_exec(
            "python", script_path,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        try:
            stdout, stderr = await asyncio.wait_for(
                process.communicate(),
                timeout=EXECUTION_TIMEOUT,
            )
        except asyncio.TimeoutError:
            process.kill()
            return {"success": False, "error": "Execution timed out (30s limit)", "output": None, "error_line": None}

        if process.returncode != 0:
            err_text = stderr.decode("utf-8", errors="replace")
            error_line = _extract_error_line(err_text, preamble, code)
            return {
                "success": False,
                "error": err_text,
                "output": None,
                "error_line": error_line,
            }

        output = stdout.decode("utf-8", errors="replace")
        try:
            result_data = json.loads(output)
        except json.JSONDecodeError:
            result_data = {"raw_output": output}

        return {"success": True, "error": None, "output": result_data}

    finally:
        os.unlink(script_path)


async def execute_excel_export(
    transform_code: str,
    export_code: str,
    job_ids: list[str],
) -> dict:
    """
    Execute transform + export code to produce an Excel file.
    Returns {success, download_url, error}.
    """
    valid, err = validate_code(transform_code)
    if not valid:
        return {"success": False, "error": err, "download_url": None}

    export_filename = f"transform_{uuid.uuid4().hex[:12]}.xlsx"
    export_path = os.path.join(EXPORT_DIR, export_filename)
    os.makedirs(EXPORT_DIR, exist_ok=True)

    preamble = _build_preamble(job_ids)
    preamble += f'\nRESULT_EXCEL_PATH = {repr(export_path)}\n'

    postamble = """
import os as _os
if 'result' in dir() and isinstance(result, pd.DataFrame):
    if not _os.path.exists(RESULT_EXCEL_PATH):
        result.to_excel(RESULT_EXCEL_PATH, index=False, engine='openpyxl')
    print(json.dumps({"type": "file", "path": RESULT_EXCEL_PATH}))
else:
    print(json.dumps({"type": "error", "value": "No DataFrame result"}))
"""

    full_code = f"{preamble}\n{export_code}\n{postamble}"

    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
        f.write(full_code)
        script_path = f.name

    try:
        process = await asyncio.create_subprocess_exec(
            "python", script_path,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        try:
            stdout, stderr = await asyncio.wait_for(
                process.communicate(),
                timeout=EXECUTION_TIMEOUT,
            )
        except asyncio.TimeoutError:
            process.kill()
            return {"success": False, "error": "Execution timed out (30s limit)", "download_url": None}

        if process.returncode != 0:
            return {
                "success": False,
                "error": stderr.decode("utf-8", errors="replace"),
                "download_url": None,
            }

        output = stdout.decode("utf-8", errors="replace")
        try:
            result_data = json.loads(output)
        except json.JSONDecodeError:
            return {"success": False, "error": "Invalid output", "download_url": None}

        if result_data.get("type") == "file" and os.path.exists(result_data.get("path", "")):
            return {
                "success": True,
                "error": None,
                "download_url": f"/api/transform/download/{export_filename}",
            }
        return {
            "success": False,
            "error": result_data.get("value", "Export failed"),
            "download_url": None,
        }

    finally:
        os.unlink(script_path)


def _build_preamble(job_ids: list[str]) -> str:
    """Build code that pre-loads DataFrames from uploaded files."""
    lines = [
        "import pandas as pd",
        "import numpy as np",
        "import json",
        "import sys",
        "",
    ]

    jobs = get_job_store()
    for i, job_id in enumerate(job_ids):
        if job_id in jobs:
            file_path = jobs[job_id].metadata.get("file_path", "")
            if file_path and os.path.exists(file_path):
                lines.append(f"df_{i} = pd.read_excel('{file_path}', engine='openpyxl')")
            else:
                lines.append(f"df_{i} = pd.DataFrame()")
        else:
            lines.append(f"df_{i} = pd.DataFrame()")

    lines.append("")
    return "\n".join(lines)


def _build_postamble() -> str:
    """Build code that serializes the result variable and captures metadata."""
    return """
# Memory tracking (best-effort)
_mem_mb = None
try:
    import resource
    _mem_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 2)
except Exception:
    pass

# Serialize result
if 'result' in dir():
    if isinstance(result, pd.DataFrame):
        _dtypes = {str(c): str(t) for c, t in result.dtypes.items()}
        output = {
            "type": "dataframe",
            "columns": list(result.columns),
            "rows": json.loads(result.head(100).to_json(orient="records", date_format="iso")),
            "shape": list(result.shape),
            "dtypes": _dtypes,
            "memory_mb": _mem_mb,
        }
    else:
        output = {
            "type": "other",
            "value": str(result),
            "memory_mb": _mem_mb,
        }
else:
    output = {"type": "error", "value": "No 'result' variable defined", "memory_mb": _mem_mb}

print(json.dumps(output))
"""
