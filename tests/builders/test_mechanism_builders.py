import pytest

from onshape_mcp.builders.mate import build_mate_group, build_mate_relation
from onshape_mcp.builders.mirror import build_mirror


def _p(payload):
    return {p["parameterId"]: p for p in payload["feature"]["parameters"]}


def test_rack_and_pinion_follows_the_mate_types():
    p = _p(build_mate_relation("RACK_AND_PINION", [("s", "SLIDER"), ("r", "REVOLUTE")], distance_per_turn="4 in"))
    assert [q["queryData"] for q in p["matesQuery"]["queries"]] == ["Tz", "Rz"]
    assert p["relationLength"]["expression"] == "0.1016 m"


@pytest.mark.parametrize("args, options", [
    (("LINEAR", [("a", "SLIDER"), ("b", "REVOLUTE")]), {}),
    (("GEAR", [("a", "REVOLUTE")]), {}),
    (("SCREW", [("a", "CYLINDRICAL")]), {}),
    (("SCREW", [("a", "REVOLUTE")]), {"distance_per_turn": 5}),
    (("LINEAR", [("a", "SLIDER"), ("b", "SLIDER")]), {"ratio": 0}),
])
def test_bad_relations_are_refused(args, options):
    with pytest.raises(ValueError):
        build_mate_relation(*args, **options)


def test_group():
    assert [q["path"] for q in _p(build_mate_group(["a", "b"]))["occurrencesQuery"]["queries"]] == [["a"], ["b"]]
    with pytest.raises(ValueError):
        build_mate_group(["a"])


def test_mirror_of_bodies_and_features():
    bodies = _p(build_mirror("JCC", body_ids=["J1"], operation="ADD"))
    assert (bodies["patternType"]["value"], bodies["operationType"]["value"]) == ("PART", "ADD")
    features = _p(build_mirror("JCC", feature_ids=["F1"]))
    assert features["instanceFunction"]["featureIds"] == ["F1"]
    with pytest.raises(ValueError):
        build_mirror("JCC")
