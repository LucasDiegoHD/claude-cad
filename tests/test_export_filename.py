"""Audit 4: export filenames from Onshape never leave EXPORT_DIR."""

import os

import pytest

from onshape_mcp import server
from onshape_mcp.api.export import TranslationResult


@pytest.mark.parametrize("name", [r"..\..\evil.step", "../../evil.step", r"sub\dir/evil.step"])
def test_export_name_stays_in_export_dir(tmp_path, monkeypatch, name):
    monkeypatch.setattr(server, "EXPORT_DIR", str(tmp_path))
    result = TranslationResult(ok=True, state="DONE", translation_id="t", format_name="STEP",
                               data=b"x", filename=name)
    out = server._write_export_to_disk(result, "elem")
    assert os.path.dirname(os.path.abspath(out)) == os.path.abspath(str(tmp_path))
    assert out.endswith("evil.step")
