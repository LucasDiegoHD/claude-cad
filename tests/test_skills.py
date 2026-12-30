"""Every plugin skill has frontmatter Claude Code can discover."""

from pathlib import Path

import pytest

SKILLS = sorted((Path(__file__).resolve().parents[1] / "skills").glob("*/SKILL.md"))


def _frontmatter(path):
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n") or text.startswith("---\r\n"), path
    block = text.split("---", 2)[1]
    fields = {}
    for line in block.strip().splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields


def test_skills_found():
    assert {p.parent.name for p in SKILLS} >= {"onshape", "recriar-peca", "modelar-peca", "padrao-frc"}


@pytest.mark.parametrize("path", SKILLS, ids=lambda p: p.parent.name)
def test_frontmatter_has_name_and_description(path):
    fields = _frontmatter(path)
    assert fields.get("name") == path.parent.name
    assert fields.get("description")


@pytest.mark.parametrize("name", ["modelar-peca", "recriar-peca"])
def test_modeling_skills_follow_frc_standard(name):
    text = next(p for p in SKILLS if p.parent.name == name).read_text(encoding="utf-8")
    assert "`padrao-frc`" in text
    assert "Peça repetida é modelada uma vez" in text


def test_modelar_peca_stops_for_approval():
    text = " ".join((Path(__file__).resolve().parents[1] / "skills/modelar-peca/SKILL.md").read_text(encoding="utf-8").split())
    assert "aprovação explícita" in text
    assert "mesmo em execução sem acompanhamento" in text
