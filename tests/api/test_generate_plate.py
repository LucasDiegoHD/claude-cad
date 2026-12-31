"""generate_plate: the drawing is free, and the sketches are fully dimensioned."""

import json

import pytest

from onshape_mcp import server
from onshape_mcp.builders.plate_layout import generate_plate

from .test_custom_features import onshape  # noqa: F401  (fixture: the server wired to a fake Onshape)

PLATE = {"name": "Placa", "thickness": 5, "holes": [
    {"id": "A", "diameter": 5, "at": [[0, 0], [120, 0], [120, 80], [0, 80]]},
    {"id": "B", "diameter": "28.575 mm", "at": [[60, 40]]}],
    "ribs": [["A1", "B1", "A3"], ["A2", "B1", "A4"]]}
WHERE = {"documentId": "d", "workspaceId": "w", "elementId": "e"}
EQUATIONS = {"COINCIDENT": 2, "CONCENTRIC": 2}
UNKNOWNS = {"line": 4, "circle": 3, "arc": 5}


def _equations(constraints):
    return sum(1 if c["type"] == "COINCIDENT" and c["entities"][1].endswith("_diametro") else EQUATIONS.get(c["type"], 1) for c in constraints)


async def call(**extra):
    out = await server.call_tool("generate_plate", {**PLATE, **extra})
    return json.loads(out[0].text), out[1:]


def test_pockets_match_the_area_computed_apart():
    """20027.4 mm3 comes from shapely, with the same rules and polygons of 800 sides."""
    report = generate_plate(PLATE)["report"]
    assert report["pockets"] == 4 and report["size_mm"] == [137.7, 97.7, 5]
    assert report["volume_mm3"] == pytest.approx(20027.4, rel=1e-4)


@pytest.mark.parametrize("extra", [{}, {"outline": [[-20, -20], [140, -20], [140, 100, 5], [130, 110], [-20, 110]]}])
def test_each_sketch_has_as_many_dimensions_as_freedoms(extra):
    """Too few leaves it blue in Onshape, too many turns it red."""
    plate = generate_plate({**PLATE, **extra})
    for entities, constraints in (plate["base"], plate["pockets"]):
        assert sum(UNKNOWNS[e["type"]] for e in entities) == _equations(constraints)


def test_rib_that_ends_inside_a_pocket():
    """Its round tip touches the rib sides at one point, which rounding used to lose."""
    plate = generate_plate({**PLATE, "ribs": [["A1", "B1", "A3"], ["B1", [30, 60]]]})
    entities, constraints = plate["pockets"]
    assert plate["report"]["pockets"] == 2
    assert sum(UNKNOWNS[e["type"]] for e in entities) == _equations(constraints)


def test_variables_and_bad_input():
    plate = generate_plate({**PLATE, "variables": {"thickness": "espessura", "ribWidth": "#nervura"}})
    assert plate["depth"] == "#espessura"
    assert any(c.get("value") == "#nervura/2" for c in plate["pockets"][1])
    for bad in ({"ribs": [["A1", "Z9"]]}, {"thickness": 0}, {"variables": {"x": "y"}},
                {"holes": [{"id": "A", "diameter": 5, "at": [[0, 0], [3, 0]]}]}):
        with pytest.raises(ValueError):
            generate_plate({**PLATE, **bad})


@pytest.mark.asyncio
async def test_plan_sends_nothing_even_with_the_api_off(onshape, monkeypatch):  # noqa: F811
    monkeypatch.delenv("ONSHAPE_API")
    payload, images = await call()
    assert payload["ok"] and payload["calls_spent"] == 0 and len(images) == 1 and onshape.requests == []


@pytest.mark.asyncio
async def test_creates_four_native_features_in_six_calls(onshape):  # noqa: F811
    payload, images = await call(**WHERE)
    assert payload["ok"], payload
    assert list(payload["features"]) == ["base_sketch", "plate", "pocket_sketch", "pockets"] and len(images) == 1
    assert payload["calls_spent"] == len(onshape.requests) == 6
    sent = json.dumps(onshape.requests[2][2])
    assert 'makeId(\\"F\\")' in sent and "ext:" not in sent and "makeId(\\\"base" not in sent


@pytest.mark.asyncio
async def test_stops_at_the_first_red_feature(onshape):  # noqa: F811
    onshape.status = "ERROR"
    payload, _ = await call(**WHERE)
    assert not payload["ok"] and payload["failed"] == "base_sketch" and "pockets" not in payload["features"]
