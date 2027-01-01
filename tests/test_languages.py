"""English and Portuguese stay together: pages, skills and messages of the program."""

import ast
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGES = [ROOT / "README.md", ROOT / "INSTALL.md", ROOT / "ROADMAP.md", ROOT / "docs/public-part-step-by-step.md",
         *(p for p in (ROOT / "docs/references").glob("*.md") if ".pt-BR" not in p.name), *(ROOT / "skills").glob("*/SKILL.md")]
ACCENTS = re.compile("[ãõçáéíóúâêôà]", re.I)


def _numbers(path):
    """Every number, without the separators: 2,500 and 2.500, or 0.01 and 0,01, are the same."""
    return Counter(re.sub("[.,]", "", n) for n in re.findall(r"\d+(?:[.,]\d+)*", path.read_text(encoding="utf-8")))


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_each_page_has_both_languages_with_the_same_numbers(page):
    other = page.with_name(page.name.replace(".md", ".pt-BR.md"))
    en, pt = _numbers(page), _numbers(other)
    assert en == pt, f"only in English: {dict(en - pt)}; only in Portuguese: {dict(pt - en)}"
    titles = [len(re.findall(r"^#+ ", p.read_text(encoding="utf-8"), re.M)) for p in (page, other)]
    assert titles[0] == titles[1]


@pytest.mark.parametrize("page", [*PAGES, *(p.with_name(p.name.replace(".md", ".pt-BR.md")) for p in PAGES)],
                         ids=lambda p: p.relative_to(ROOT).as_posix())
def test_links_to_files_exist(page):
    for link in re.findall(r"\]\((?!https?:|#)([^)]+)\)", page.read_text(encoding="utf-8")):
        assert (page.parent / link).exists(), link


def test_each_message_has_both_languages_with_the_same_values():
    found = 0
    for path in (ROOT / "onshape_mcp").rglob("*.py"):
        inside = set()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "say" and len(node.args) == 2:
                inside |= {id(n) for n in ast.walk(node)}
                en, pt = ([ast.unparse(v) for v in ast.walk(a) if isinstance(v, ast.FormattedValue)] for a in node.args)
                # a word chosen inside the text, such as 'hex' or 'sextavado', is translated too
                en, pt = (Counter(re.sub(r"'[^']*'", "", v) for v in vs) for vs in (en, pt))
                assert en == pt, f"{path.name}:{node.lineno}"
                assert not ACCENTS.search(ast.unparse(node.args[0])), f"{path.name}:{node.lineno}"
                found += 1
        loose = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                 and id(n) not in inside and ACCENTS.search(n.value)]
        allowed = {"relief_layout.py": 1, "server.py": 1}  # old names of the relief; an example in a description
        assert len(loose) <= allowed.get(path.name, 0), f"{path.name}: text outside say() at lines {loose}"
    assert found > 100


@pytest.mark.parametrize("chosen, option, expected", [
    ("en", "pt", "False"), ("pt", "en", "True"), ("", "en", "False"), ("", "pt-BR", "True"), ("", "English", "False")])
def test_the_language_can_be_chosen(chosen, option, expected):
    env = {**os.environ, "ONSHAPE_LANGUAGE": chosen, "ONSHAPE_LANGUAGE_OPTION": option, "PYTHONPATH": str(ROOT)}
    shown = subprocess.run([sys.executable, "-c", "from onshape_mcp import lang; print(lang.PORTUGUESE)"],
                           env=env, capture_output=True, text=True, check=True)
    assert shown.stdout.strip() == expected


@pytest.mark.parametrize("system, expected", [("pt_BR.UTF-8", True), ("en_US.UTF-8", False), ("", False)])
def test_without_a_choice_the_computer_decides(system, expected, monkeypatch):
    from onshape_mcp import lang

    for key in ("ONSHAPE_LANGUAGE", "LC_ALL", "LC_MESSAGES"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("ONSHAPE_LANGUAGE_OPTION", "${user_config.LANGUAGE}")  # what comes when it was never filled in
    monkeypatch.setenv("LANG", system)
    monkeypatch.setattr(lang.sys, "platform", "linux")
    assert lang._portuguese() is expected
