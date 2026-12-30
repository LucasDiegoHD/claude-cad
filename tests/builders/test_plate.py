"""The gusset v3, drawn by hand and checked on Onshape, is the reference."""

import pytest

from onshape_mcp.builders.plate import expand_plate
from onshape_mcp.builders.sketch import SketchBuilder

T, R = "ext:F1/tower", "ext:F2/rail"


def _hole(hid, x, y, xs="#p", ys="#p"):
    return {"id": hid, "at": [x, y], "x": [f"{T}.start", xs], "y": [f"{R}.start", ys]}


HOLES = [_hole("A", -12.7, 31.75), _hole("B", 114.3, 31.75), _hole("C", 114.3, 57.15, ys="-#p"),
         _hole("D", 12.7, 162.75), _hole("E", -12.7, 162.75)]
PLATE = {"diameter": "4.9784 mm", "margin": "0.25 in", "holes": HOLES, "outline": list("ABCDE")}
POCKET = {"id": "p", "corners": [[29.4, 69.85], [107.7, 69.85], [69.7, 109.3]], "radius": "#r",
          "edges": [{"ref": R}, {"ref": "ext:F3/e", "offset": "#n", "side": "LEFT"},
                    {"ref": "axis", "offset": "#n/2", "side": "RIGHT"}]}


def _by_id(entities):
    return {e["id"]: e for e in entities}


def test_outline_matches_the_gusset_drawn_by_hand():
    entities, constraints = expand_plate(PLATE)
    e = _by_id(entities)
    assert e["edge_C_D"]["start"] == pytest.approx([120.6697, 63.2785], abs=1e-3)
    assert e["edge_C_D"]["end"] == pytest.approx([19.0697, 168.8785], abs=1e-3)
    assert e["arc_C"]["radius"] == pytest.approx(8.8392)
    assert (e["arc_C"]["start_angle"], e["arc_C"]["end_angle"]) == pytest.approx((0, 43.894), abs=1e-2)
    assert len(entities) == 15
    kinds = [c["type"] for c in constraints]
    assert (kinds.count("DIAMETER"), kinds.count("RADIUS"), kinds.count("TANGENT")) == (1, 1, 10)


def test_negative_position_swaps_the_refs():
    _, constraints = expand_plate({"diameter": "5 mm", "holes": [HOLES[2]]})
    assert constraints[1] == {"type": "VERTICAL_DISTANCE", "entities": ["C.center", f"{R}.start"],
                              "value": "#p", "signed": True}


def test_pocket_edges_follow_their_refs():
    entities, constraints = expand_plate({"pockets": [POCKET]})
    e = _by_id(entities)
    # Each line starts where the arc before it ends.
    assert e["p_edge0"]["start"][1] == pytest.approx(69.85)
    assert e["p_arc0"]["center"][1] == pytest.approx(69.85 + 4.7625)
    assert e["p_arc0"]["end_angle"] == pytest.approx(270 - 360) or e["p_arc0"]["end_angle"] == pytest.approx(270)
    assert {"type": "DISTANCE", "entities": ["p_edge1.start", "ext:F3/e"], "value": "#n", "side": "LEFT"} in constraints


def test_specs_are_accepted_by_the_sketch_builder():
    sketch = SketchBuilder(name="S", plane_id="JEC")
    entities, constraints = expand_plate({**PLATE, "pockets": [POCKET]})
    sketch.add_entity_spec({"id": "axis", "type": "line", "start": [25, 70], "end": [70, 114]})
    for e in entities:
        sketch.add_entity_spec(e)
    for c in constraints:
        sketch.add_constraint_spec(c)
    assert len(sketch.build()["feature"]["entities"]) == 22


@pytest.mark.parametrize("plate", [
    {**PLATE, "outline": ["A", "D", "C", "B"]},
    {**PLATE, "outline": ["A", "Z", "B"]},
    {**PLATE, "margin": None},
    {"diameter": "5 mm", "holes": [_hole("A", 0, 0, xs="-#a+#b")]},
    {"pockets": [{**POCKET, "radius": "40 mm"}]},
    {"pockets": [{**POCKET, "edges": [{"ref": R}, {"ref": R, "offset": "1 mm"}, {"ref": R}]}]},
    {},
    # B is a corner by angle, but the edge C-A cuts through it.
    {"margin": "6 mm", "outline": list("ABC"), "holes": [
        {**_hole("A", 0, 0), "diameter": 5}, {**_hole("B", 30, 0), "diameter": 28.575},
        {**_hole("C", 60, 0), "diameter": 5}]},
    {"pockets": [{"id": "star", "radius": 3, "edges": [{"ref": R}] * 5,
                  "corners": [[0, 50], [-29, -40], [48, 15], [-48, 15], [29, -40]]}]},
])
def test_bad_plates_are_refused(plate):
    with pytest.raises(ValueError):
        expand_plate(plate)


def test_bearing_hole_with_an_arc_over_180_degrees():
    holes = [{**_hole("B", 0, 0), "diameter": 28.575}, {**_hole("C", 60, -8), "diameter": 5},
             {**_hole("D", 60, 8), "diameter": 5}]
    entities, constraints = expand_plate({"margin": 6, "outline": list("BCD"), "holes": holes})
    arc = _by_id(entities)["arc_B"]
    assert arc["end_angle"] - arc["start_angle"] == pytest.approx(187.3, abs=0.1)
    # Bare numbers are millimeters, also inside an expression.
    assert [c["value"] for c in constraints if c["type"] == "RADIUS"] == ["(28.575 mm)/2+6 mm", "(5 mm)/2+6 mm"]


def test_position_sign_wins_over_the_seed():
    _, constraints = expand_plate({"diameter": 5, "holes": [
        {"id": "A", "at": [10, 5], "x": ["ext:origin", "-(#a+(#b-#c))"], "y": ["ext:origin", "#d"]}]})

    def wire(spec):
        sketch = SketchBuilder(name="S", plane_id="JEC")
        sketch.add_entity_spec({"id": "A", "type": "circle", "center": [10, 5], "radius": 2})
        sketch.add_constraint_spec(spec)
        return sketch.constraints[0]

    plain = {k: v for k, v in constraints[0].items() if k != "signed"}
    assert constraints[0]["entities"] == ["A.center", "ext:origin"]
    assert wire(constraints[0]) != wire(plain)  # the seed at +10 would swap the refs


def test_variable_radius_fits_a_small_pocket():
    entities, _ = expand_plate({"pockets": [{"id": "p", "radius": "#r", "edges": [{"ref": R}] * 4,
                                             "corners": [[0, 0], [9, 0], [9, 9], [0, 9]]}]})
    assert _by_id(entities)["p_arc0"]["radius"] == pytest.approx(3.6)
