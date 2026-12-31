"""Runs the JavaScript tests of pagina/copiar-peca.html and of the copiar-peca.fs recipe."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
@pytest.mark.parametrize("name", ["copiar_peca", "copiar_peca_fs"])
def test_copiar_peca(name):
    run = subprocess.run(
        ["node", "--test", f"tests/pagina/{name}.test.mjs"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert run.returncode == 0, run.stdout
