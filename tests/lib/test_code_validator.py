from lib.transform.code_validator import validate_code, BLOCKED_MODULES, DANGEROUS_PATTERNS


def test_safe_code():
    ok, msg = validate_code("df['col'] = df['col'].str.strip()")
    assert ok is True


def test_blocks_os():
    ok, msg = validate_code("import os; os.system('rm -rf /')")
    assert ok is False


def test_blocks_subprocess():
    ok, msg = validate_code("import subprocess")
    assert ok is False


def test_blocks_eval():
    ok, msg = validate_code("eval('1+1')")
    assert ok is False


def test_blocks_exec():
    ok, msg = validate_code("exec('print(1)')")
    assert ok is False


def test_empty_code():
    ok, msg = validate_code("")
    assert ok is False


def test_blocks_open():
    ok, msg = validate_code("open('/etc/passwd')")
    assert ok is False


def test_blocked_modules_is_set():
    assert isinstance(BLOCKED_MODULES, (set, list, tuple))
    assert "os" in BLOCKED_MODULES


def test_dangerous_patterns_is_list():
    assert isinstance(DANGEROUS_PATTERNS, (list, tuple))
    assert len(DANGEROUS_PATTERNS) > 0
