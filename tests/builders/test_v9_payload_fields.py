"""R4: no builder sends the fields Onshape v9 rejected on the extrude.

`queryStatement: null`, empty `deterministicIds` and empty `queryString`
came back as HTTP 400 BTWeirdStringValueException on the extrude
(BUGS.md item 3). The same shape lived on in thicken, pattern and revolve.
"""

from onshape_mcp.builders.pattern import CircularPatternBuilder, LinearPatternBuilder
from onshape_mcp.builders.revolve import RevolveBuilder
from onshape_mcp.builders.thicken import ThickenBuilder


def _queries(payload):
    stack = [payload]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if "queries" in node:
                yield from node["queries"]
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)


def _assert_clean(payload):
    queries = list(_queries(payload))
    assert queries
    for q in queries:
        assert "queryStatement" not in q, q
        assert q.get("deterministicIds", ["x"]) != [], q
        assert q.get("queryString", "x") != "", q


def test_thicken_payload_is_clean():
    _assert_clean(ThickenBuilder(name="T", sketch_feature_id="sk1").set_thickness(2).build())


def test_linear_pattern_payload_is_clean():
    b = LinearPatternBuilder(name="P").add_feature("f1").set_direction_edge("JHl")
    _assert_clean(b.build())


def test_circular_pattern_payload_is_clean():
    _assert_clean(CircularPatternBuilder(name="C").add_feature("f1").set_axis("Z").build())


def test_revolve_payload_is_clean():
    _assert_clean(RevolveBuilder(name="R", sketch_feature_id="sk1").build())
