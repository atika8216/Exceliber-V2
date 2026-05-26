"""Tests for the code executor service."""

import pytest

from server.services.code_executor import validate_code


def test_validate_code_empty():
    valid, err = validate_code("")
    assert not valid
    assert "empty" in err.lower()


def test_validate_code_whitespace_only():
    valid, err = validate_code("   \n\t  ")
    assert not valid


def test_validate_code_safe():
    valid, err = validate_code("result = df_0.merge(df_1, on='id')")
    assert valid
    assert err == ""


def test_validate_code_blocks_os_system():
    valid, err = validate_code("os.system('rm -rf /')")
    assert not valid
    assert "os.system" in err.lower() or "not allowed" in err.lower()


def test_validate_code_blocks_subprocess():
    valid, err = validate_code("subprocess.run(['ls'])")
    assert not valid


def test_validate_code_blocks_eval():
    valid, err = validate_code("result = eval('1+1')")
    assert not valid


def test_validate_code_blocks_exec():
    valid, err = validate_code("exec('print(1)')")
    assert not valid


def test_validate_code_blocks_import_os():
    valid, err = validate_code("import os\nresult = df_0")
    assert not valid
    assert "os" in err.lower()


def test_validate_code_blocks_import_subprocess():
    valid, err = validate_code("from subprocess import run")
    assert not valid


def test_validate_code_blocks_open():
    valid, err = validate_code("open('/etc/passwd').read()")
    assert not valid
