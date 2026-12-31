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
    report = generate_plate({**PLATE, "border": "0.1875 in", "ribWidth": "0.15 in", "wall": "0.25 in"})["report"]
    assert report["pockets"] == 4 and report["size_mm"] == [137.7, 97.7, 5]
    assert report["volume_mm3"] == pytest.approx(20027.4, rel=1e-4)


@pytest.mark.parametrize("extra", [{}, {"outline": [[-12, -12], [132, -12], [132, 84, 5], [122, 94], [-12, 92]]}])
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


def test_border_follows_the_rib_unless_given():
    def drawn(**extra):
        plate = generate_plate({**PLATE, **extra})
        return plate["report"]["volume_mm3"], json.dumps(plate["pockets"][1])

    assert drawn(ribWidth="0.25 in") == drawn(ribWidth="0.25 in", border="0.25 in")
    assert drawn(ribWidth="0.25 in") != drawn(ribWidth="0.25 in", border="0.15 in")
    linked = {"variables": {"ribWidth": "nervura"}}
    assert drawn(**linked)[1] == drawn(variables={"ribWidth": "nervura", "border": "nervura"})[1]
    assert drawn(**linked)[1] != drawn(**linked, border="0.15 in")[1]


@pytest.mark.parametrize("thickness, rib", [("0.0625 in", "0.1875 in"), ("0.125 in", "0.1875 in"), ("0.1875 in", "0.25 in"), ("0.25 in", "0.25 in")])
def test_default_rib_follows_the_thickness(thickness, rib):
    plate = {**PLATE, "thickness": thickness}
    assert generate_plate(plate)["pockets"] == generate_plate({**plate, "ribWidth": rib})["pockets"]


def test_screw_wall_is_thinner_only_towards_the_pockets():
    def radii(sketch, **extra):
        return {c["value"] for c in generate_plate({**PLATE, **extra})[sketch][1] if c["type"] == "RADIUS"}

    assert radii("base") == {"(5 mm)/2+6.35 mm"}
    assert {"(5 mm)/2+3.81 mm", "(28.575 mm)/2+6.35 mm"} <= radii("pockets")
    assert "(5 mm)/2+3.81 mm" not in radii("pockets", wall="0.25 in")
    assert "(5 mm)/2+#parede" in radii("pockets", variables={"wall": "parede"})


@pytest.mark.parametrize("extra, warned", [({"cornerRadius": "0.09375 in"}, ""), ({"cornerRadius": 2}, "Raio"), ({"ribWidth": 3}, "Nervura")])
def test_minimum_rib_and_corner(extra, warned):
    warnings = generate_plate({**PLATE, **extra})["report"]["warnings"]
    assert len(warnings) == bool(warned) and all(w.startswith(warned) for w in warnings)


@pytest.mark.parametrize("rib", ["0.15 in", "0.25 in", "0.5 in"])
@pytest.mark.parametrize("corner", ["0.09375 in", "0.15 in"])
def test_measured_outline_closes_with_every_rib_width(rib, corner):
    """Corner of a real plate: rounded to 0.001 mm, and with 0.5 in ribs one side lies on the border line."""
    plate = generate_plate({
        "thickness": 6.35, "ribWidth": rib, "cornerRadius": corner,
        "outline": [[-50.402, 12.794, -0.023663900609454558], [-51.377, 12.7, 0], [-90.255, 12.7, 1.4878975515723378],
                    [-95.335, 7.62, 0], [-95.335, -76.2, 0], [20, -76.2, 0], [20, 26.555, 0]],
        "holes": [{"id": "L", "diameter": 5.105, "at": [[x, y] for x in (-63.585, -88.985) for y in (6.35, -19.05, -44.45, -69.85)]},
                  {"id": "O", "diameter": 28.575, "at": [[-10, -10]]}],
        "ribs": [["L1", "L2", "L3", "L4"], ["L5", "L6", "L7", "L8"], ["L1", "L5"], ["L2", "L6"], ["L3", "L7"], ["L4", "L8"],
                 ["L2", "O1", "L4"]]})
    assert plate["report"]["pockets"] >= 5
    entities, constraints = plate["pockets"]
    assert sum(UNKNOWNS[e["type"]] for e in entities) == _equations(constraints)


def test_refuses_pockets_that_meet_and_warns_about_a_thin_wall():
    """Rounding the corners can eat the wall left between a hole and the border."""
    def warnings(y):
        return generate_plate({"thickness": 5, "ribWidth": "0.15 in", "outline": [[0, 0], [120, 0], [120, 60], [0, 60]], "ribs": [["A1", [60, 0]]],
                               "holes": [{"id": "A", "diameter": 5, "at": [[60, y]]}]})["report"]["warnings"]

    assert not warnings(50)
    with pytest.raises(ValueError, match="pockets meet"):
        warnings(42.7)
    assert warnings(43.6)[0].startswith("Parede fina")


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


@pytest.mark.parametrize("ribs, warned", [
    ([["A1", "B1", "A3"], ["B1", "B2"], ["A2", "B2", "A4"]], False),
    ([["A1", "B1", "A3"], ["B1", "B2"], ["A2", "B2", "A4"], ["A1", "B2"]], True)])
def test_warns_when_only_the_ribs_are_not_symmetric(ribs, warned):
    holes = [{"id": "A", "diameter": 5, "at": [[0, 0], [120, 0], [0, 80], [120, 80]]}, {"id": "B", "diameter": 5, "at": [[40, 40], [80, 40]]}]
    warnings = generate_plate({"name": "P", "thickness": 6.35, "holes": holes, "ribs": ribs})["report"]["warnings"]
    assert any("simétricos" in w for w in warnings) == warned
