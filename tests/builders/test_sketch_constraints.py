"""Unit tests for sketch_constraints.serialize.

Pure shape-level assertions. Every constraint type we emit to the wire is
checked against: constraintType field, parameter ids present, parameter
btTypes, entity-ref values, dimension expressions, enum values. Live API
contract lives in scripts/probe_*.py — these just prevent regressions in
the serializer output.
"""

from __future__ import annotations

import math

import pytest

from onshape_mcp.builders.sketch_constraints import (
    serialize,
    validate_entity_refs,
)


def _param(result, parameter_id):
    for p in result["parameters"]:
        if p.get("parameterId") == parameter_id:
            return p
    pytest.fail(f"parameter {parameter_id!r} not found; got {result['parameters']!r}")


def _refs(result):
    return [p["value"] for p in result["parameters"]
            if p.get("btType") == "BTMParameterString-149"]


def test_envelope_defaults():
    r = serialize("HORIZONTAL", entity="line1")
    assert r["btType"] == "BTMSketchConstraint-2"
    assert r["namespace"] == ""
    assert r["helpParameters"] == []
    assert r["hasOffsetData1"] is False
    assert r["hasPierceParameter"] is False


# -- Single-ref constraints --

@pytest.mark.parametrize("ctype", ["HORIZONTAL", "VERTICAL"])
def test_single_ref_constraints_on_line(ctype):
    r = serialize(ctype, entity="line1")
    assert r["constraintType"] == ctype
    assert _refs(r) == ["line1"]


def test_single_ref_rejects_pair_input():
    with pytest.raises(ValueError, match="exactly 1 entity"):
        serialize("HORIZONTAL", entities=["a", "b"])


# -- Pair-ref constraints --

@pytest.mark.parametrize("ctype", [
    "COINCIDENT", "TANGENT", "CONCENTRIC", "PARALLEL", "PERPENDICULAR",
    "EQUAL",
])
def test_pair_ref_constraints(ctype):
    r = serialize(ctype, entities=["a", "b"])
    assert r["constraintType"] == ctype
    assert _refs(r) == ["a", "b"]
    assert _param(r, "localFirst")["value"] == "a"
    assert _param(r, "localSecond")["value"] == "b"


def test_midpoint_uses_its_own_parameter_names():
    r = serialize("MIDPOINT", entities=["p", "line1"])
    assert _param(r, "localEntity1")["value"] == "p"
    assert _param(r, "localEntity2")["value"] == "line1"
    assert _refs(r) == ["p", "line1"]


def test_coincident_with_subpoint():
    r = serialize("COINCIDENT", entities=["line1.start", "circle1"])
    assert _param(r, "localFirst")["value"] == "line1.start"
    assert _param(r, "localSecond")["value"] == "circle1"


def test_pair_ref_rejects_single():
    with pytest.raises(ValueError, match="exactly 2 entity"):
        serialize("TANGENT", entity="a")


# -- Dimensioned constraints --

def test_diameter():
    r = serialize("DIAMETER", entity="hub", value="50 mm")
    assert r["constraintType"] == "DIAMETER"
    assert _param(r, "localFirst")["value"] == "hub"
    length = _param(r, "length")
    assert length["btType"] == "BTMParameterQuantity-147"
    assert length["expression"] == "50 mm"
    assert length["value"] == 0.0  # Onshape evaluates the expression


def test_radius():
    r = serialize("RADIUS", entity="fillet", value="5 mm")
    assert r["constraintType"] == "RADIUS"
    assert _param(r, "length")["expression"] == "5 mm"


def test_distance_default_direction_is_minimum():
    r = serialize("DISTANCE", entities=["a.center", "b.center"], value="100 mm")
    assert r["constraintType"] == "DISTANCE"
    assert _param(r, "direction")["value"] == "MINIMUM"
    assert _param(r, "direction")["enumName"] == "DimensionDirection"
    assert _param(r, "alignment")["value"] == "ALIGNED"
    assert _param(r, "length")["expression"] == "100 mm"


def test_distance_horizontal_direction():
    r = serialize("DISTANCE", entities=["a", "b"], value="100 mm",
                  direction="HORIZONTAL")
    assert _param(r, "direction")["value"] == "HORIZONTAL"


def test_distance_rejects_bad_direction():
    with pytest.raises(ValueError, match="MINIMUM|HORIZONTAL|VERTICAL"):
        serialize("DISTANCE", entities=["a", "b"], value="100 mm",
                  direction="DIAGONAL")


def test_horizontal_distance_alias():
    r = serialize("HORIZONTAL_DISTANCE", entities=["a", "b"], value="50 mm")
    assert r["constraintType"] == "DISTANCE"
    assert _param(r, "direction")["value"] == "HORIZONTAL"
    assert _param(r, "length")["expression"] == "50 mm"


def test_vertical_distance_alias():
    r = serialize("VERTICAL_DISTANCE", entities=["a", "b"], value="10 mm")
    assert r["constraintType"] == "DISTANCE"
    assert _param(r, "direction")["value"] == "VERTICAL"


def test_length_alias_maps_to_minimum_distance():
    """LENGTH is a natural-name alias (line length, slot end-to-end).
    Regression from lgvhcnlr's bracket dogfood — Claude guessed LENGTH
    for a slot end-to-end dimension and got 'Unknown constraint type'."""
    r = serialize("LENGTH", entities=["slot_a", "slot_b"], value="30 mm")
    assert r["constraintType"] == "DISTANCE"
    assert _param(r, "direction")["value"] == "MINIMUM"
    assert _param(r, "length")["expression"] == "30 mm"


def test_length_alias_respects_explicit_direction():
    r = serialize("LENGTH", entities=["a", "b"], value="30 mm",
                  direction="HORIZONTAL")
    assert _param(r, "direction")["value"] == "HORIZONTAL"


def test_angle_degrees_default():
    r = serialize("ANGLE", entities=["line1", "line2"], value="90")
    assert r["constraintType"] == "ANGLE"
    angle = _param(r, "angle")
    assert angle["expression"] == "90 deg"


def test_angle_explicit_unit():
    r = serialize("ANGLE", entities=["line1", "line2"], value="1.57 rad")
    assert _param(r, "angle")["expression"] == "1.57 rad"


def test_dimensioned_rejects_no_value():
    with pytest.raises(ValueError, match="requires a dimension value"):
        serialize("DIAMETER", entity="hub")


def test_entity_ref_rejects_value():
    with pytest.raises(ValueError, match="does not take a dimension value"):
        serialize("COINCIDENT", entities=["a", "b"], value="10 mm")


# -- Binary-pair (OFFSET) --

def test_offset():
    r = serialize("OFFSET", entities=["hub_offset", "hub"])
    assert r["constraintType"] == "OFFSET"
    assert _param(r, "localOffset")["value"] == "hub_offset"
    assert _param(r, "localMaster")["value"] == "hub"
    tool = _param(r, "sketchToolType")
    assert tool["btType"] == "BTMParameterEnum-145"
    assert tool["enumName"] == "SketchToolType"
    assert tool["value"] == "OFFSET"


def test_offset_rejects_value():
    with pytest.raises(ValueError, match="does not carry a dimension"):
        serialize("OFFSET", entities=["a", "b"], value="8 mm")


# -- Rejections / aliases --

def test_point_on_rejected_with_helpful_error():
    with pytest.raises(ValueError, match="COINCIDENT with a point sub-ref"):
        serialize("POINT_ON", entities=["line.start", "circle"])


def test_unknown_type_rejected():
    with pytest.raises(ValueError, match="Unknown constraint type"):
        serialize("NONSENSE", entities=["a", "b"])


def test_case_insensitive():
    r_low = serialize("tangent", entities=["a", "b"])
    r_up = serialize("TANGENT", entities=["a", "b"])
    r_mix = serialize("Tangent", entities=["a", "b"])
    assert r_low["constraintType"] == r_up["constraintType"] == r_mix["constraintType"] == "TANGENT"


# -- constraint_id stamping --

def test_constraint_id_stamped_on_entity_id():
    r = serialize("DIAMETER", entity="hub", value="50 mm", constraint_id="d_hub")
    assert r["entityId"] == "d_hub"


def test_no_constraint_id_no_entity_id_field():
    r = serialize("DIAMETER", entity="hub", value="50 mm")
    assert "entityId" not in r


# -- validate_entity_refs --

def test_validate_accepts_known_ids():
    validate_entity_refs(["hub", "tip.center"], known_entity_ids={"hub", "tip"})


def test_validate_rejects_unknown():
    with pytest.raises(ValueError, match="unknown entity IDs"):
        validate_entity_refs(["hub", "ghost"], known_entity_ids={"hub", "tip"})


def test_validate_strips_subpoint_on_lookup():
    # "tip.center" base is "tip", which IS known — no raise.
    validate_entity_refs(["tip.center"], known_entity_ids={"tip"})


@pytest.mark.parametrize(
    "ctype,kwargs",
    [
        ("HORIZONTAL", {"entity": "line1"}),
        ("DIAMETER", {"entity": "c1", "value": "#furo_d"}),
        ("DISTANCE", {"entities": ["p1", "line1"], "value": "6 mm", "direction": "HORIZONTAL"}),
    ],
)
def test_parameters_omit_fields_onshape_v9_rejects(ctype, kwargs):
    """Onshape v9 returned HTTP 400 BTWeirdStringValueException for these fields."""
    r = serialize(ctype, **kwargs)
    for p in r["parameters"]:
        assert "libraryRelationType" not in p, p
        assert "parameterName" not in p, p


# --- R1: point-to-point HORIZONTAL/VERTICAL distances are signed on the wire.
# Live probe (PROGRESS.md, A1/A1b): Onshape solves `second - first = +value`
# along the axis, so refs are ordered from the seeds to keep that positive.

from onshape_mcp.builders.sketch import serialize_entity_spec  # noqa: E402

_WIRE = [
    serialize_entity_spec({"id": "origin", "type": "point", "at": [0, 0]}),
    serialize_entity_spec({"id": "c", "type": "circle", "center": [-30, 0], "radius": 5}),
    serialize_entity_spec({"id": "v", "type": "circle", "center": [0, -20], "radius": 5}),
    serialize_entity_spec({"id": "l", "type": "line", "start": [-40, 5], "end": [-40, 50]}),
]


def test_horizontal_point_distance_swaps_refs_when_seed_is_negative():
    r = serialize("DISTANCE", entities=["origin", "c.center"], value="30 mm",
                  direction="HORIZONTAL", wire_entities=_WIRE)
    assert _refs(r) == ["c.center", "origin"]


def test_vertical_point_distance_swaps_refs_when_seed_is_negative():
    r = serialize("VERTICAL_DISTANCE", entities=["origin", "v.center"], value="20 mm",
                  wire_entities=_WIRE)
    assert _refs(r) == ["v.center", "origin"]


def test_point_distance_keeps_order_when_seed_is_positive():
    r = serialize("DISTANCE", entities=["c.center", "origin"], value="30 mm",
                  direction="HORIZONTAL", wire_entities=_WIRE)
    assert _refs(r) == ["c.center", "origin"]


def test_line_endpoint_seed_is_used():
    r = serialize("DISTANCE", entities=["origin", "l.start"], value="40 mm",
                  direction="HORIZONTAL", wire_entities=_WIRE)
    assert _refs(r) == ["l.start", "origin"]


def test_point_to_line_and_minimum_are_untouched():
    r = serialize("DISTANCE", entities=["origin", "l"], value="40 mm",
                  direction="HORIZONTAL", wire_entities=_WIRE)
    assert _refs(r) == ["origin", "l"]
    r = serialize("DISTANCE", entities=["origin", "c.center"], value="30 mm",
                  wire_entities=_WIRE)
    assert _refs(r) == ["origin", "c.center"]


# Solver results measured on Onshape for (aligned, clockwise), PROGRESS.md R5.
_SOLVED = {
    (True, False): lambda v: v,
    (True, True): lambda v: -v,
    (False, False): lambda v: v - 180,
    (False, True): lambda v: 180 - v,
}


@pytest.mark.parametrize("seed, value, solved", [
    (36, "30 deg", 30),
    (-36, "30 deg", -30),
    (144, "30 deg", 150),
    (-144, "30 deg", -150),
    (118, "120 deg", 120),
    (-62, "120", -60),
    (95, "90 deg", 90),
    (36, "#tilt", None),
    (-36, "#tilt", None),
])
def test_angle_solves_on_the_seeded_side(seed, value, solved):
    rad = math.radians(seed)
    wire = [
        serialize_entity_spec({"id": "a", "type": "line", "start": [0, 0], "end": [40, 0]}),
        serialize_entity_spec({"id": "b", "type": "line", "start": [60, 0],
                               "end": [60 + 30 * math.cos(rad), 30 * math.sin(rad)]}),
    ]
    r = serialize("ANGLE", entities=["a", "b"], value=value, wire_entities=wire)
    sense = (_param(r, "aligned")["value"], _param(r, "clockwise")["value"])
    if solved is None:
        assert sense == (True, seed < 0)
    else:
        assert _SOLVED[sense](float(value.split()[0])) == solved


def test_angle_without_seeds_still_sends_the_required_flags():
    r = serialize("ANGLE", entities=["a", "b"], value="30 deg")
    assert _param(r, "aligned")["value"] is True
    assert _param(r, "clockwise")["value"] is False


def _external(result):
    p = next(p for p in result["parameters"] if p["parameterId"].startswith("external"))
    return p["parameterId"], p["queries"][0]["queryString"]


def test_external_origin():
    r = serialize("COINCIDENT", entities=["l.start", "ext:origin"])
    assert _external(r) == (
        "externalSecond", 'query = qCreatedBy(makeId("Origin"), EntityType.VERTEX);')
    assert _param(r, "localFirst")["value"] == "l.start"


def test_external_sketch_entity_in_first_position():
    r = serialize("DISTANCE", entities=["ext:Fabc_0/torre.end", "l"], value="#nervura")
    pid, query = _external(r)
    assert pid == "externalFirst"
    assert 'sketchEntityQuery(makeId("Fabc_0"), EntityType.VERTEX, "torre.end")' in query
    assert _param(r, "localSecond")["value"] == "l"


def test_external_midpoint_uses_entity_parameters():
    r = serialize("MIDPOINT", entities=["p", "ext:Fabc_0/topo"])
    assert _external(r)[0] == "externalEntity2"


def test_origin_distance_is_ordered_by_the_seed():
    wire = [serialize_entity_spec({"id": "p", "type": "point", "at": [-20, 0]})]
    r = serialize("DISTANCE", entities=["ext:origin", "p"], value="20 mm",
                  direction="HORIZONTAL", wire_entities=wire)
    assert _param(r, "localFirst")["value"] == "p"
    assert _external(r)[0] == "externalSecond"


@pytest.mark.parametrize("ctype, refs, value", [
    ("COINCIDENT", ["ext:origin", "ext:Fabc_0/p"], None),
    ("ANGLE", ["a", "ext:Fabc_0/b"], "30 deg"),
    ("COINCIDENT", ["a", "ext:Fabc_0"], None),
    ("COINCIDENT", ["a", 'ext:Fabc_0/b"); evil('], None),
])
def test_bad_external_refs_are_refused(ctype, refs, value):
    with pytest.raises(ValueError):
        serialize(ctype, entities=refs, value=value)


def test_create_sketch_and_inspect_accept_external_refs():
    from onshape_mcp.api.sketch_inspect import inspect_sketch
    from onshape_mcp.builders.sketch import SketchBuilder

    sketch = SketchBuilder(name="S", plane_id="JEC")
    sketch.add_entity_spec({"id": "l", "type": "line", "start": [0, 0], "end": [0, 9]})
    sketch.add_constraint_spec({"type": "COINCIDENT", "entities": ["l.start", "ext:origin"]})
    feature = {**sketch.build()["feature"], "featureId": "F1"}
    text = inspect_sketch({"features": [feature]})["text"]
    assert "l.start <-> external=" in text and "Origin" in text


def test_distance_side_goes_with_the_line_ref():
    r = serialize("DISTANCE", entities=["p.start", "ext:Fabc_0/l"], value="5 mm", side="LEFT")
    assert _param(r, "halfSpace1")["value"] == "LEFT"
    r = serialize("DISTANCE", entities=["l", "p.center"], value="5 mm", side="right")
    assert _param(r, "halfSpace0")["value"] == "RIGHT"


@pytest.mark.parametrize("ctype, refs, extra", [
    ("DISTANCE", ["a.start", "b.end"], {"side": "LEFT"}),
    ("DISTANCE", ["a", "b.end"], {"side": "UP"}),
    ("DISTANCE", ["a", "b.end"], {"side": "LEFT", "direction": "VERTICAL"}),
    ("RADIUS", ["a"], {"side": "LEFT"}),
])
def test_bad_side_is_refused(ctype, refs, extra):
    with pytest.raises(ValueError):
        serialize(ctype, entities=refs, value="5 mm", **extra)


def test_inspect_uses_the_solved_coordinates():
    from onshape_mcp.api.sketch_inspect import inspect_sketch, solved_geometry_script
    from onshape_mcp.builders.sketch import SketchBuilder

    sketch = SketchBuilder(name="S", plane_id="JEC")
    for spec in ({"id": "l", "type": "line", "start": [0, 0], "end": [0, 9]},
                 {"id": "a", "type": "arc", "center": [0, 0], "radius": 1, "start_angle": 0, "end_angle": 90},
                 {"id": "c", "type": "circle", "center": [0, 0], "radius": 1},
                 {"id": "p", "type": "point", "at": [0, 0]}):
        sketch.add_entity_spec(spec)
    feature = {**sketch.build()["feature"], "featureId": "F1"}
    assert '["c", "circle"]' in solved_geometry_script(feature)
    out = inspect_sketch({"features": [feature]}, solved_text="l;1,2;4,6\na;5,0;0,5;0,0;5\nc;7,8;3\n")
    line, arc, circle, point = out["entities"][-4:]
    assert (line["start_mm"], line["end_mm"]) == (pytest.approx((1, 2)), pytest.approx((4, 6)))
    assert (arc["end_mm"], arc["radius_mm"], arc["sweep_deg"]) == (pytest.approx((0, 5), abs=1e-9), 5, pytest.approx(90))
    assert (circle["center_mm"], circle["radius_mm"]) == (pytest.approx((7, 8)), pytest.approx(3))
    assert point["kind"] == "point"
    assert "solved model (3 of 4" in out["text"]


def test_render_draws_the_arc_between_its_ends_not_the_rest_of_the_circle():
    import io

    from PIL import Image

    from onshape_mcp.api.sketch_render import _ARC, render_sketch_png

    arc = {"id": "a", "kind": "arc", "center_mm": (0, 0), "radius_mm": 10,
           "start_mm": (10, 0), "end_mm": (0, 10)}

    def quadrants(entity):
        img = Image.open(io.BytesIO(render_sketch_png([entity], [], width=400, height=400, show_labels=False)))
        img = img.convert("RGB")
        hits = [(x > 205, y < 195) for x in range(400) for y in range(400)
                if img.getpixel((x, y)) == _ARC and abs(x - 200) > 5 and abs(y - 200) > 5]
        return set(hits)

    assert quadrants(arc) == {(True, True)}
    assert (False, False) in quadrants({**arc, "clockwise": True})


def test_every_constraint_of_a_sketch_has_an_id_of_its_own():
    """Without ids the Onshape page shows only one dimension, and changing it breaks the sketch."""
    from onshape_mcp.builders.sketch import SketchBuilder, SketchPlane

    builder = SketchBuilder(name="S", plane=SketchPlane.TOP, plane_id="JDC")
    builder.add_entity_spec({"id": "a", "type": "circle", "center": [0, 0], "radius": 5})
    for spec in ({"type": "DIAMETER", "entity": "a", "value": 10, "id": "restricao_0"},
                 {"type": "COINCIDENT", "entities": ["a.center", "ext:origin"]}, {"type": "COINCIDENT", "entities": ["a.center", "ext:origin"]}):
        builder.add_constraint_spec(spec)
    ids = [c["entityId"] for c in builder.build()["feature"]["constraints"]]
    assert ids[0] == "restricao_0" and len(set(ids)) == 3 and all(ids)
