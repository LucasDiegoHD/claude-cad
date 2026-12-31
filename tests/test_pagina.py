"""Runs the tests of pagina/copiar-peca.html, which are in JavaScript."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_copiar_peca():
    run = subprocess.run(
        ["node", "--test", "tests/pagina/copiar_peca.test.mjs"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert run.returncode == 0, run.stdout
