"""Onshape refuses a feature whose annotation names have accents."""

import re
from pathlib import Path

import pytest

RECIPES = sorted((Path(__file__).resolve().parents[1] / "docs/fs-cookbook").rglob("*.fs"))


@pytest.mark.parametrize("path", RECIPES, ids=lambda p: p.stem)
def test_code_has_only_ascii(path):
    code = re.sub(r"//.*", "", path.read_text(encoding="utf-8"))
    assert code.isascii(), [line for line in code.splitlines() if not line.isascii()]
