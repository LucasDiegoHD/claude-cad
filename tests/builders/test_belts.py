import math

import pytest

from onshape_mcp.builders.belts import _ring, generate_belts
from onshape_mcp.builders.transmission import _loop


def _belt(a, b, teeth=(24, 24), **more):
    return {"type": "belt", "wheels": [{"at": a, "teeth": teeth[0]}, {"at": b, "teeth": teeth[1]}], **more}


@pytest.mark.parametrize("ra, rb", [(10, 30), (30, 10), (20, 20)])
def test_the_path_is_closed_tangent_and_as_long_as_the_formula(ra, rb):
    a, up, b, down = _ring((5, 7), (80, -40), ra, rb)
    far = math.dist((5, 7), (80, -40))
    assert ra * a[4] + rb * b[4] + 2 * math.dist(*up[1:]) == pytest.approx(_loop(far, ra, rb))
    for line, start, end in ((up, a, b), (down, b, a)):
        assert math.dist(line[1], start[1]) == pytest.approx(start[2]) and math.dist(line[2], end[1]) == pytest.approx(end[2])
        way = [q - p for p, q in zip(line[1], line[2])]
        assert sum(w * (p - c) for w, p, c in zip(way, line[1], start[1])) == pytest.approx(0, abs=1e-9)


def test_loops_at_the_same_height_share_a_sketch_and_copies_share_it_too():
    chain = {"type": "chain", "wheels": [{"at": [0, 0], "teeth": 16}, {"at": [155.38, 0], "teeth": 48}], "z": [0, 400]}
    out = generate_belts({"name": "T", "plane": "Right", "loops": [_belt([0, 100], [102.5, 100]), _belt([0, 200], [77.5, 200]), chain]})
    assert [s["key"] for s in out["steps"]] == ["g1_sketch", "g1_loop_1", "g2_sketch", "g2_loop_1", "g2_loop_2"]
    assert out["bodies"] == 4 and [r["loop"] for r in out["report"]["loops"]] == [65, 55, 82]
    assert not out["report"]["warnings"]


def test_a_distance_no_belt_fits_is_a_warning_and_crossed_loops_an_error():
    assert "distância certa" in generate_belts({"name": "T", "loops": [_belt([0, 0], [101.2, 0])]})["report"]["warnings"][0]
    with pytest.raises(ValueError, match="same place"):
        generate_belts({"name": "T", "loops": [_belt([0, 0], [102.5, 0]), _belt([50, -50], [50, 52.5], name="B")]})
    with pytest.raises(ValueError, match="do not touch"):
        generate_belts({"name": "T", "loops": [_belt([0, 0], [20, 0])]})
