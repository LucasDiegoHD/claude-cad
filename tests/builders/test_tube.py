import pytest

from onshape_mcp.builders.sketch import SketchBuilder
from onshape_mcp.builders.tube import expand_tube

TUBE = {"at": [63.5, 19.05, 88.9, 69.85], "wall": "#w", "left": "ext:F1/a.start", "right": "ext:F1/b.start",
        "bottom": "ext:F2/c.start", "top": ["ext:F2/c.start", "#h"]}


def test_tube_is_fully_constrained_and_accepted():
    entities, constraints = expand_tube(TUBE)
    # 8 lines have 32 degrees of freedom; each corner COINCIDENT removes 2.
    corners = sum(c["type"] == "COINCIDENT" and "ext:" not in c["entities"][0] for c in constraints)
    assert 2 * corners + (len(constraints) - corners) == 32
    e = {x["id"]: x for x in entities}
    assert e["tube_inner_bottom"]["start"] == pytest.approx([66.675, 22.225])
    assert {"type": "VERTICAL_DISTANCE", "entities": ["ext:F2/c.start", "tube_outer_top.start"],
            "value": "#h", "signed": True} in constraints
    sketch = SketchBuilder(name="S", plane_id="JEC")
    for x in entities:
        sketch.add_entity_spec(x)
    for c in constraints:
        sketch.add_constraint_spec(c)
    assert len(sketch.build()["feature"]["entities"]) == 8


@pytest.mark.parametrize("change", [{"wall": None}, {"top": None}, {"at": [9, 0, 1, 5]}])
def test_bad_tubes_are_refused(change):
    with pytest.raises(ValueError):
        expand_tube({**TUBE, **change})


def test_pattern_direction_from_a_sketch_line():
    from onshape_mcp.builders.pattern import LinearPatternBuilder

    out = LinearPatternBuilder(direction_edge_id="ext:F1abc/rail").add_feature("f").build()
    assert 'sketchEntityQuery(makeId("F1abc"), EntityType.EDGE, "rail")' in str(out)
