"""test_variable: compares shapes and always restores the original value."""

import anyio
import pytest

from onshape_mcp.api.variable_test import test_variable as run_variable

ROW = {"name": "x", "type": "LENGTH", "expression": "13 in", "description": "why"}
OTHER = {"name": "other", "type": "ANGLE", "expression": "3 deg"}


class FakeOnshape:
    """The solid moves with x; at 9 in it also loses volume, like flipped pockets."""

    def __init__(self, fail_post_of=()):
        self.rows, self.fail = [dict(ROW), dict(OTHER)], fail_post_of

    @property
    def x(self):
        return float(self.rows[0]["expression"].split()[0])

    async def get(self, path, params=None):
        if path.endswith("/variables"):
            return [{"variables": self.rows}]
        y, vol = self.x * 25.4 / 1e3, 900 if self.x == 9 else 1000
        if path.endswith("/massproperties"):
            assert params == {"massAsGroup": False}
            return {"bodies": {"J": {"volume": [vol / 1e9, 0, 0]}}}
        if path.endswith("/bodydetails"):
            corners = [{"x": 0, "y": y, "z": 0}, {"x": 0.003, "y": y + 0.05, "z": 0.01}]
            return {"bodies": [{"id": "J", "faces": [{}] * 6, "vertices": [{"point": p} for p in corners]}]}
        return {"features": [{"featureId": "f", "name": "Cut"}],
                "featureStates": {"f": {"featureStatus": "ERROR" if self.x == 20 else "OK"}}}

    async def post(self, path, data=None, params=None):
        assert path.endswith("/variables"), "no FeatureScript here"
        if data[0]["expression"] in self.fail:
            raise RuntimeError("post failed")
        self.rows = data
        return {}


@pytest.mark.asyncio
async def test_reports_shape_and_restores():
    c = FakeOnshape()
    out = await run_variable(c, "d", "w", "vs", "ps", "x", ["15 in", "9 in", "20 in"])
    good, flipped, broken = out["results"]
    assert good["bodies"][0]["same_shape"] is True
    assert good["bodies"][0]["min_corner_moved_mm"] == [0, 50.8, 0]
    assert flipped["bodies"][0]["same_shape"] is False
    assert broken["features_not_ok"] == ["Cut (ERROR)"]
    assert out["restored_model_matches"] is True
    assert c.rows == [ROW, OTHER]


@pytest.mark.asyncio
async def test_failed_value_is_reported_and_restored():
    c = FakeOnshape(fail_post_of=["bad"])
    out = await run_variable(c, "d", "w", "vs", "ps", "x", ["bad", "15 in"])
    assert out["results"][0]["error"] == "post failed"
    assert out["results"][1]["bodies"][0]["same_shape"] is True
    assert c.rows[0] == ROW


@pytest.mark.asyncio
async def test_failed_restore_says_the_original_value(monkeypatch):
    async def no_wait(_):
        pass

    monkeypatch.setattr("onshape_mcp.api.variable_test.asyncio.sleep", no_wait)
    c = FakeOnshape(fail_post_of=["13 in"])
    with pytest.raises(RuntimeError, match="NOT restored.*13 in"):
        await run_variable(c, "d", "w", "vs", "ps", "x", ["15 in"])


@pytest.mark.asyncio
async def test_cancelled_call_still_restores():
    c = FakeOnshape()
    with anyio.CancelScope() as scope:
        post = c.post

        async def cancel_at_15(path, data=None, params=None):
            await anyio.sleep(0)
            out = await post(path, data, params)
            if c.x == 15:
                scope.cancel()
            return out

        c.post = cancel_at_15
        await run_variable(c, "d", "w", "vs", "ps", "x", ["15 in", "16 in"])
    assert scope.cancelled_caught
    assert c.rows[0] == ROW
