"""plan_transmission: distances against hand calculation."""

import math

import pytest

from onshape_mcp.builders.transmission import plan_transmission


def test_gears_in_two_stages():
    out = plan_transmission({"rpm": 6000, "start": ["1 in", 0], "stages": [
        {"type": "gear", "driver": 12, "driven": 60}, {"type": "gear", "driver": 20, "driven": 40, "angle": 90}]})
    assert [s["center_in"] for s in out["stages"]] == [1.8, 1.5]  # (12 + 60) / 2 / 20
    assert out["shafts_mm"] == [[25.4, 0], [71.12, 0], [71.12, 38.1]]
    assert (out["ratio"], out["output_rpm"]) == (10, 600)


def test_equal_wheels_leave_half_of_the_straight_part():
    belt, chain = plan_transmission({"stages": [
        {"type": "belt", "driver": 24, "driven": 24, "loop": 100}, {"type": "chain", "driver": 16, "driven": 16, "center": "10.02 in"}]})["stages"]
    assert belt["center_mm"] == pytest.approx((100 - 24) * 5 / 2)
    assert chain["loop"] == 96 and chain["center_in"] == pytest.approx(10)  # 2 x 10 in / 0.25 in + 16


def test_unequal_belt_agrees_with_the_usual_formula():
    c = plan_transmission({"stages": [{"type": "belt", "driver": 18, "driven": 36, "loop": 120}]})["stages"][0]["center_mm"]
    assert 2 * c + 5 * (18 + 36) / 2 + (5 * 18 / math.tau) ** 2 / c == pytest.approx(600, abs=0.05)


def test_ratio_picks_teeth_that_the_vendor_has():
    stage = plan_transmission({"stages": [{"type": "gear", "ratio": 3, "teeth": [14, 18, 20, 54, 60]}]})["stages"][0]
    assert (stage["driver"], stage["driven"]) == (18, 54) and [20, 60] in stage["other_teeth"]


def test_warnings():
    out = plan_transmission({"stages": [{"type": "gear", "driver": 12, "driven": 72}, {"type": "gear", "driver": 12, "driven": 12, "angle": 180}]})
    text = " ".join(out["warnings"])
    assert "Eixos 2 e 3" in text and "bate no eixo 3" in text
    assert "dentes em contato" in plan_transmission(
        {"stages": [{"type": "belt", "driver": 10, "driven": 60, "center": 70}]})["warnings"][0]


@pytest.mark.parametrize("stage, error", [
    ({"type": "belt", "driver": 24, "driven": 24, "loop": 30}, "too short"), ({"type": "belt", "driver": 24, "driven": 24, "center": 20}, "touch"),
    ({"type": "chain", "driver": 16, "driven": 16, "loop": 95}, "even"), ({"type": "belt", "driver": 24, "driven": 24}, "pass `loop`"),
    ({"type": "gear", "ratio": 2, "driver": 12}, "not both"), ({"type": "gear", "driver": 2, "driven": 20}, "at least 6"), ({"type": "corda"}, "type is")])
def test_bad_stages(stage, error):
    with pytest.raises(ValueError, match=error):
        plan_transmission({"stages": [stage]})
