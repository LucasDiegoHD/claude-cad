"""generate_chassis_plate: same outline and grid as the measured 2813 plate, fully dimensioned, free plan."""

import json
import math

import pytest

from onshape_mcp import server
from onshape_mcp.builders.chassis_layout import _outline, generate_chassis_plate
from onshape_mcp.builders.plate_layout import IN, _point, area

from .test_custom_features import onshape  # noqa: F401  (fixture: the server wired to a fake Onshape)

TUBES = [{"at": "4.5 in", "width": "2 in", "rows": ["-0.5 in", 0, "0.5 in"]}]
PLATE = {"name": "Chapa", "frame": "27 in", "thickness": "0.0625 in"}
MIDDLE = [{"id": "A", "diameter": "0.159 in", "at": [["0.569 in", "0.569 in"], ["-0.569 in", "-0.569 in"]]}]
WHERE = {"documentId": "d", "workspaceId": "w", "elementId": "e"}
UNKNOWNS = {"line": 4, "circle": 3, "arc": 5}


def equations(constraints):
    def count(c):
        on_line = "." not in c["entities"][1] and c["entities"][1] != "ext:origin" if c["type"] == "COINCIDENT" else True
        return 1 if on_line else 2
    return sum(map(count, constraints))


def test_outline_of_the_2813_plate():
    points = [_point(c, 0) for c in _outline(13.5 * IN)]
    for real in [(342.392, -133.35), (336.042, 139.7), (264.84, 141.56), (141.56, 264.84), (139.7, 336.042), (-342.392, 133.35)]:
        assert min(math.dist(real, p) for p in points) < 0.01
    # its area with every hole and slot filled
    assert area(_outline(13.5 * IN)) == pytest.approx(336788, abs=2)


@pytest.mark.parametrize("extra", [{}, {"tubes": TUBES, "holes": MIDDLE}, {"tubes": [{"along": "y", "at": 0, "width": "1 in"}]}])
def test_each_sketch_has_as_many_dimensions_as_freedoms(extra):
    for step in generate_chassis_plate({**PLATE, **extra})["steps"]:
        if "sketch" in step:
            entities, constraints = step["sketch"]
            assert sum(UNKNOWNS[e["type"]] for e in entities) == equations(constraints), step["key"]


def test_grid_and_volume():
    plan = generate_chassis_plate({**PLATE, "tubes": TUBES, "holes": MIDDLE})
    counts = [(s["count"], s["direction"][-1]) for s in plan["steps"] if "pattern" in s]
    assert counts == [(21, "0"), (21, "1"), (45, "0")]
    first = next(s for s in plan["steps"] if s["key"] == "edge_x_sketch")["sketch"][0][0]["center"]
    assert first == pytest.approx([-127, -330.2])
    holes = math.pi * 2.4892**2 * (84 + 135) + math.pi * (0.0795 * IN) ** 2 * 2
    assert plan["report"]["volume_mm3"] == pytest.approx((area(_outline(13.5 * IN)) - holes) * 1.5875, abs=1)
    assert plan["report"]["calls"] == 13


@pytest.mark.parametrize("extra", [
    {"frame": "19 in"}, {"thickness": 0}, {"tubes": [{"at": "5 in", "width": "2 in"}]}, {"tubes": [{"at": 0, "width": "1.5 in"}]},
    {"tubes": [{"at": 0, "width": "2 in"}, {"at": "1 in", "width": "2 in"}]}, {"tubes": [{"at": 0, "width": "1 in"}] * 2},
    {"tubes": [{"at": 0, "width": "1 in"}, {"at": 0, "width": "1 in", "along": "y"}]}, {"tubes": [{"at": 0, "width": "1 in", "along": "z"}]},
    {"tubes": [{"at": 0, "width": "1 in", "rows": ["0.5 in"]}]}, {"holes": [{"id": "a", "diameter": 5, "at": [[0, 0]]}]},
    {"holes": [{"id": "A", "diameter": 5, "at": [["10 in", "10 in"]]}]}, {"holes": [{"id": "A", "diameter": 5, "at": [["13 in", "1 in"]]}]},
    {"holes": [{"id": "A", "diameter": 5, "at": [[0, 0], [2, 0]]}]}, {"holes": MIDDLE * 2}])
def test_bad_input(extra):
    with pytest.raises(ValueError):
        generate_chassis_plate({**PLATE, **extra})


def test_warns_about_a_hole_on_a_tube():
    holes = [{"id": "A", "diameter": 5, "at": [["11.9 in", 0], ["12.6 in", 5]]}]
    assert [w[:7] for w in generate_chassis_plate({**PLATE, "holes": holes})["report"]["warnings"]] == ["Furo A2"]


@pytest.mark.asyncio
async def test_plan_is_free_and_the_model_costs_what_it_says(onshape):  # noqa: F811
    spec = {**PLATE, "tubes": TUBES, "holes": MIDDLE}
    out = await server.call_tool("generate_chassis_plate", spec)
    plan = json.loads(out[0].text)["plan"]
    assert onshape.requests == [] and len(out) == 2
    payload = json.loads((await server.call_tool("generate_chassis_plate", {**spec, **WHERE}))[0].text)
    assert len(onshape.requests) == payload["calls_spent"] == plan["calls"] and len(payload["features"]) == 11
    assert not payload["ok"] and payload["failed"] == "tube_x_pattern"  # the fake part has another volume
    pattern = {p["parameterId"]: p for p in onshape.requests[4][2]["feature"]["parameters"]}
    assert pattern["instanceCount"]["expression"] == "21" and '"quadro0"' in pattern["directionOne"]["queries"][0]["queryString"]
