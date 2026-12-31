"""generate_set: parts tied to one master sketch, checked against each other before anything is sent."""

import copy
import json

import pytest

from onshape_mcp import server
from onshape_mcp.builders.set_layout import generate_set

from .test_custom_features import onshape  # noqa: F401  (fixture: the server wired to a fake Onshape)

BOX = {
    "name": "Caixa",
    "holes": [{"id": "A", "diameter": "0.196 in", "at": [["0.5 in", "0.5 in"], ["5.5 in", "0.5 in"], ["0.5 in", "3.5 in"], ["5.5 in", "3.5 in"]]},
              {"id": "B", "diameter": "0.196 in", "at": [["1 in", "2 in"], ["2 in", "2 in"], ["4 in", "2 in"], ["5 in", "2 in"]]}],
    "plates": [{"name": "Placa", "thickness": "0.25 in", "holes": ["A", "B"], "z": ["0 in", "1.25 in"],
                "ribs": [["A1", "B1", "A3"], ["B1", "B2", "B3", "B4"], ["A2", "B4", "A4"]]}],
    "tubes": [{"name": "Tubo", "at": ["0 in", "1.5 in"], "length": "8 in", "width": "1 in", "height": "1 in",
               "wall": "0.125 in", "holes": ["B"], "z": "0.25 in"}],
    "spacers": [{"holes": ["A"], "length": "1 in", "z": "0.25 in", "material": "6061"}],
}


def changed(kind, **extra):
    spec = copy.deepcopy(BOX)
    spec[kind][0].update(extra)
    return spec


def test_the_set():
    plan = generate_set(BOX)
    report = plan["report"]
    assert [(p["name"], p["quantity"]) for p in report["parts"]] == [("Placa", 2), ("Tubo", 1), ("Espaçador 1", 4)]
    assert plan["bodies"] == 7 and report["warnings"] == [] and report["calls"] == 19
    assert report["volume_mm3"] == pytest.approx(sum(p["quantity"] * p["volume_mm3_each"] for p in report["parts"]), abs=1)
    assert [(b["holes"], b["quantity"], b["grip_mm"]) for b in report["screws"]] == [("A", 4, 38.1), ("B", 4, 38.1)]


def test_every_part_is_tied_to_the_master_sketch():
    sketches = {s["key"]: s["sketch"][1] for s in generate_set(BOX)["steps"] if "sketch" in s}
    refs = {key: [c["entities"][1] for c in cs if c["type"] == "COINCIDENT" and c["entities"][1].startswith("ext:")] for key, cs in sketches.items()}
    # the tube has no hole of group A: it is tied to its own corners and to B
    assert {f"ext:master_sketch/{i}.center" for i in ("A1", "A4", "B1", "B4")} <= set(refs["p1_base_sketch"])
    assert "ext:master_sketch/B1.center" in refs["t1_sketch"] and "ext:master_sketch/t1_tubo_0.start" in refs["t1_sketch"]
    assert refs["e1_sketch"] == [f"ext:master_sketch/A{i}.center" for i in range(1, 5)]
    assert not any("ext:origin" in r for key, r in refs.items() if key != "master_sketch")


@pytest.mark.parametrize("spec, warned", [
    (changed("spacers", length="0.9 in"), "vão de 2.54 mm"),
    (changed("tubes", holes=[]), "tapado por Tubo"),
    (changed("plates", z=["0 in", "1.5 in"]), "Sem contato"),
    (changed("spacers", od=7), "parede"),
    ({**BOX, "spacers": []}, "vão de 25.40 mm"),
    ({**BOX, "holes": [*BOX["holes"], {"id": "C", "diameter": 5, "at": [[200, 200]]}]}, "não é usado"),
])
def test_warnings(spec, warned):
    warnings = generate_set(spec)["report"]["warnings"]
    assert any(warned in w for w in warnings)


@pytest.mark.parametrize("spec, error", [
    (changed("tubes", z="0.2 in"), "same place"), (changed("spacers", od="4 in"), "same place"),
    (changed("tubes", along="z"), "along z"), (changed("plates", holes=["A", "X"]), "group ids"), (changed("plates", holes=[]), "needs `holes`"),
    (changed("tubes", wall="0.5 in"), "2 walls"), (changed("tubes", length="4 in"), "outside the tube"),
    (changed("spacers", material="papel"), "material"), (changed("spacers", name="Tubo"), "different names"),
    ({"name": "x", "holes": BOX["holes"]}, "2 or more parts")])
def test_bad_sets(spec, error):
    with pytest.raises(ValueError, match=error):
        generate_set(spec)


@pytest.mark.asyncio
async def test_the_plan_sends_nothing(onshape):  # noqa: F811
    out = await server.call_tool("generate_set", BOX)
    assert json.loads(out[0].text)["ok"] and len(out) == 2 and onshape.requests == []
