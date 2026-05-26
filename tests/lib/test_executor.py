from lib.transform.executor import patch_transform_code


def test_patch_replaces_applymap():
    code = "df.applymap(str)"
    result = patch_transform_code(code)
    assert "applymap" not in result
    assert ".map(" in result


def test_patch_adds_preamble():
    code = "result = df.head()"
    result = patch_transform_code(code)
    assert "import pandas" in result or "import openpyxl" in result
