import shutil

import pytest

from redpen.linters import lint


@pytest.mark.skipif(not shutil.which("ruff"), reason="ruff not installed")
async def test_ruff_reports_bugs_not_style(tmp_path):
    (tmp_path / "a.py").write_text("import os\ndef f( x ):\n    return y\n")
    out = await lint(tmp_path, ["a.py"])
    assert any("F821" in line and line.startswith("a.py:3") for line in out)  # undefined name
    assert not any("E2" in line for line in out)  # whitespace style is ignored


@pytest.mark.skipif(not shutil.which("eslint"), reason="eslint not installed")
async def test_eslint_reports_bugs(tmp_path):
    (tmp_path / "a.js").write_text("if (x === NaN) { console.log(1) }\n")
    out = await lint(tmp_path, ["a.js"])
    assert any("use-isnan" in line and line.startswith("a.js:1") for line in out)


async def test_no_matching_files(tmp_path):
    assert await lint(tmp_path, ["README.md"]) == []
