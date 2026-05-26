"""Regex-based validation guards for transform code before execution."""

import re

BLOCKED_MODULES = [
    "os",
    "subprocess",
    "sys",
    "shutil",
    "socket",
    "http",
    "urllib",
    "ftplib",
    "smtplib",
]

DANGEROUS_PATTERNS = [
    (r"\bos\.system\s*\(", "os.system() is not allowed"),
    (r"\bsubprocess\.", "subprocess module is not allowed"),
    (r"\beval\s*\(", "eval() is not allowed"),
    (r"\bexec\s*\(", "exec() is not allowed"),
    (r"__import__\s*\(", "__import__() is not allowed"),
    (r"open\s*\(", "open() for file I/O is not allowed in transform code"),
]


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
