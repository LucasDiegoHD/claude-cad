"""generate_tube, tubes and spacers: the plan is free, and the sketches are fully dimensioned."""

import json
import math

import pytest

from onshape_mcp import server
from onshape_mcp.builders.tube_layout import generate_tube

from .test_custom_features import onshape  # noqa: F401  (fixture: the server wired to a fake Onshape)

TUBE = {"name": "Tubo", "width": "2 in", "height": "1 in", "wall": "0.125 in", "length": "12 in"}
GRIDS = [{"rows": ["0.5 in", "1 in", "1.5 in"], "skip": [["5.5 in", "6.5 in"]]}, {"face": "side", "start": "0.75 in"},
         {"diameter": "1.125 in", "at": [["6 in", "1 in"]]}]
WHERE = {"documentId": "d", "workspaceId": "w", "elementId": "e"}
UNKNOWNS = {"line": 4, "circle": 3}


def freedoms(entities, constraints):
    """`tube_...` lines touch the origin by their side: one equation instead of 2."""
    on_side = [c for c in constraints if c["type"] == "COINCIDENT" and any(e.startswith("tube_") and "." not in e for e in c["entities"])]
    on_side += [c for c in constraints if c["type"] == "COINCIDENT" and c["entities"][1].endswith("_guia")]
    constraints = constraints + [c for c in constraints if c["type"] == "CONCENTRIC"]  # 2 equations each
    return (sum(UNKNOWNS[e["type"]] for e in entities)
            - sum(2 if c["type"] == "COINCIDENT" else 1 for c in constraints) + len(on_side))


async def call(**extra):
    out = await server.call_tool("generate_tube", {**TUBE, "holes": GRIDS, **extra})
    return json.loads(out[0].text), out[1:]


@pytest.mark.parametrize("holes", [[], GRIDS, [{"at": [[20, 10], [40, 30]]}], [{"start": "6 in"}]])
def test_each_sketch_has_as_many_dimensions_as_freedoms(holes):
    sketches = [s["sketch"] for s in generate_tube({**TUBE, "holes": holes})["steps"] if "sketch" in s]
    assert len(sketches) == 1 + len({g.get("face", "top") for g in holes})
    assert [freedoms(*s) for s in sketches] == [0] * len(sketches)


def test_grid_leaves_the_gap_and_one_dimension_drives_the_pitch():
    plan = generate_tube({**TUBE, "holes": GRIDS})
    # 0.5 to 11.5 in: 23 nodes a row, 3 of them in the gap
    assert plan["report"]["holes"] == {"top": 61, "side": 22}
    top = next(s for s in plan["steps"] if s["key"] == "top_sketch")["sketch"][1]
    assert sum(c.get("value") == "12.7 mm" and c["entities"][0].startswith("passo") for c in top if "entities" in c) == 1


def test_volume():
    solid = (50.8 * 25.4 - 44.45 * 19.05) * 304.8
    report = generate_tube({**TUBE, "holes": [{"start": "6 in"}]})["report"]
    assert report["volume_mm3"] == pytest.approx(solid - math.pi * 2.4892**2 * 6.35, abs=0.1)
    assert report["mass_g"] == pytest.approx(report["volume_mm3"] * 0.0027, abs=0.1) and report["warnings"] == []


@pytest.mark.parametrize("extra, warned", [
    ({"holes": [{"start": 5}]}, "ponta"), ({"holes": [{"rows": [5]}]}, "quina"),
    ({"wall": "0.0625 in", "holes": [{}]}, "crush block"), ({"holes": [{}, {"face": "side"}]}, "se batem")])
def test_warnings(extra, warned):
    warnings = generate_tube({**TUBE, **extra})["report"]["warnings"]
    assert len(warnings) == 1 and warned in warnings[0]


@pytest.mark.parametrize("extra", [
    {"wall": "0.5 in"}, {"length": 0}, {"material": "papel"}, {"holes": [{"face": "x"}]}, {"holes": [{"rows": ["2 in"]}]},
    {"holes": [{"start": "13 in"}]}, {"holes": [{"pitch": 4}]}, {"holes": [{}, {"at": [["6 in", "1 in"]]}]}, {"holes": [{"diameter": 0}]}])
def test_bad_input(extra):
    with pytest.raises(ValueError):
        generate_tube({**TUBE, **extra})


SPACERS = [{"length": "1 in", "quantity": 4}, {"length": 20, "od": "0.75 in", "hex": "0.5 in", "clearance": "0.008 in", "quantity": 2}]


def test_spacers():
    plan = generate_tube({"name": "E", "spacers": SPACERS, "material": "6061"})
    assert [freedoms(*s["sketch"]) for s in plan["steps"] if "sketch" in s] == [0, 0]
    flats = 0.508 * 25.4
    each = [math.pi / 4 * (9.525**2 - 4.9784**2) * 25.4, (math.pi / 4 * 19.05**2 - math.sqrt(3) / 2 * flats**2) * 20]
    assert [p["volume_mm3_each"] for p in plan["report"]["spacers"]] == pytest.approx(each, abs=0.1)
    assert plan["report"]["volume_mm3"] == pytest.approx(4 * each[0] + 2 * each[1], abs=0.1)
    assert plan["report"]["warnings"] == [] and "mass_g" not in generate_tube({"name": "E", "spacers": SPACERS})["report"]


@pytest.mark.parametrize("spacer, warned", [({"od": 7}, "parede"), ({"od": 20, "hex": 10, "clearance": 0}, "folga")])
def test_spacer_warnings(spacer, warned):
    warnings = generate_tube({"name": "E", "spacers": [{"length": 10, **spacer}]})["report"]["warnings"]
    assert len(warnings) == 1 and warned in warnings[0]


@pytest.mark.parametrize("spacer", [{"od": 4}, {"quantity": 0}, {"length": 0}, {"hex": 10, "od": 20}, {"od": 11, "hex": 10, "clearance": 0.2}])
def test_bad_spacers(spacer):
    with pytest.raises(ValueError):
        generate_tube({"name": "E", "spacers": [{"length": 10, **spacer}]})


@pytest.mark.parametrize("spec", [{"name": "E"}, {**TUBE, "spacers": SPACERS}])
def test_needs_a_tube_or_spacers(spec):
    with pytest.raises(ValueError):
        generate_tube(spec)


@pytest.mark.asyncio
async def test_two_kinds_of_spacer_cost_six_calls(onshape):  # noqa: F811
    out = await server.call_tool("generate_tube", {"name": "E", "spacers": SPACERS, **WHERE})
    payload = json.loads(out[0].text)
    assert payload["ok"], payload
    assert list(payload["features"]) == ["sketch_1", "spacer_1", "sketch_2", "spacer_2"] and len(onshape.requests) == 6


@pytest.mark.asyncio
async def test_plan_sends_nothing_and_model_costs_eight_calls(onshape):  # noqa: F811
    payload, images = await call()
    assert payload["ok"] and payload["calls_spent"] == 0 and len(images) == 1 and onshape.requests == []
    payload, images = await call(**WHERE)
    assert payload["ok"], payload
    assert list(payload["features"]) == ["section_sketch", "tube", "top_sketch", "top_holes", "side_sketch", "side_holes"]
    assert payload["calls_spent"] == len(onshape.requests) == 8 and len(images) == 1


@pytest.mark.asyncio
async def test_stops_at_the_first_red_feature(onshape):  # noqa: F811
    onshape.status = "ERROR"
    payload, _ = await call(**WHERE)
    assert not payload["ok"] and payload["failed"] == "section_sketch" and "tube" not in payload["features"]


BAR = {"name": "Tubo", "width": "2 in", "height": "1 in", "length": "8 in", "converter": {}}


def test_converter_defaults():
    plan = generate_tube(BAR)
    # 7 holes each side of the center one; 2 rows on the 2 in face, 1 on the other
    assert plan["report"]["holes"] == {"top": 30, "side": 15}
    shell = (50.8 * 25.4 - 44.45 * 19.05) * 203.2
    assert plan["report"]["volume_mm3"] == pytest.approx(shell - 45 * 2 * math.pi * 2.4892**2 * 3.175, abs=0.1)
    section = plan["steps"][0]["sketch"]
    assert len(section[0]) == 4 and freedoms(*section) == 0


@pytest.mark.parametrize("converter, holes", [
    ({"wideFace": "BOB", "narrowFace": "TWOROW"}, {"top": 60, "side": 30}), ({"spacing": "1 in"}, {"top": 14, "side": 7})])
def test_converter_styles(converter, holes):
    assert generate_tube({**BAR, "converter": converter})["report"]["holes"] == holes


@pytest.mark.parametrize("extra", [
    {"holes": [{}]}, {"material": "7075"}, {"length": "2 in"}, {"wall": "0.3 in"}, {"converter": {"x": 1}},
    {"converter": {"wideFace": "VERSA"}}, {"converter": {"spacing": "5 in"}}, {"converter": {"spacing": "4 in"}}, {"width": "1.55 in"}])
def test_converter_bad_input(extra):
    with pytest.raises(ValueError):
        generate_tube({**BAR, **extra})


@pytest.mark.asyncio
async def test_converter_costs_five_calls_and_notices_an_unconverted_bar(onshape, monkeypatch):  # noqa: F811
    out = await server.call_tool("generate_tube", {**BAR, **WHERE})
    payload = json.loads(out[0].text)
    assert list(payload["features"]) == ["section_sketch", "tube", "converter"] and len(onshape.requests) == 5
    assert not payload["ok"] and payload["failed"] == "converter"  # the fake part has another volume
    sent = onshape.requests[2][2]["feature"]
    values = {p["parameterId"]: p for p in sent["parameters"]}
    assert len(values) == 20 and 'makeId("F")' in values["body"]["queries"][0]["queryString"]
    assert values["TwoInStyle"]["namespace"] == sent["namespace"] and values["wall"]["expression"] == "3.175 mm"

    async def measured(*_):
        return [{"volume_mm3": payload["plan"]["volume_mm3"]}]
    monkeypatch.setattr(server.custom_feature_manager, "check", measured)
    out = await server.call_tool("generate_tube", {**BAR, **WHERE})
    assert json.loads(out[0].text)["ok"]
