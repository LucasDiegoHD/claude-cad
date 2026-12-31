"""Many changes for the price of one, and the ledger of calls by tool."""

import json

import pytest

from onshape_mcp import server
from onshape_mcp.api.variables import VariableManager
from tests.onshape_sim import OnshapeSim

AT = {"documentId": "d", "workspaceId": "w"}


def _extrude(name, depth):
    return {"btType": "BTMFeature-134", "featureId": name, "name": name, "featureType": "extrude",
            "parameters": [{"btType": "BTMParameterQuantity-147", "parameterId": "depth", "expression": depth, "value": 1.0}]}


@pytest.fixture
def sim(monkeypatch):
    s = OnshapeSim({"ps": {}}, trees={"ps": {n: _extrude(n, "5 mm") for n in ("A", "B", "C")}},
                   variables={"vs": [{"name": "x", "expression": "1 mm", "type": "LENGTH"}, {"name": "y", "expression": "2 mm", "type": "LENGTH"}]})
    monkeypatch.setattr(server, "client", c := s.client())
    monkeypatch.setattr(server, "variable_manager", VariableManager(c))
    return s


def _depths(sim):
    return [f["parameters"][0]["expression"] for f in sim.trees["ps"].values()]


def _change(**new):
    return [{"featureId": k, "updates": [{"parameterId": "depth", "expression": v}]} for k, v in new.items()]


@pytest.mark.asyncio
async def test_three_variables_cost_two_calls_and_keep_the_others(sim):
    rows = [{"name": "y", "expression": "9 mm"}, {"name": "z", "expression": "3 mm"}, {"name": "a", "expression": "30 deg", "type": "ANGLE"}]
    await server.dispatch("set_variable", {**AT, "elementId": "vs", "variables": rows})
    assert len(sim.requests) == 2
    assert [(v["name"], v["expression"], v["type"]) for v in sim.variables["vs"]] == [
        ("x", "1 mm", "LENGTH"), ("y", "9 mm", "LENGTH"), ("z", "3 mm", "LENGTH"), ("a", "30 deg", "ANGLE")]


@pytest.mark.asyncio
async def test_two_features_change_in_three_calls(sim):
    out = await server.dispatch("update_feature", {**AT, "elementId": "ps", "features": _change(A="7 mm", C="8 mm")})
    assert json.loads(out[0].text)["ok"] and len(sim.requests) == 3 and _depths(sim) == ["7 mm", "5 mm", "8 mm"]


@pytest.mark.asyncio
async def test_a_feature_that_breaks_puts_all_of_them_back(sim):
    out = json.loads((await server.dispatch("update_feature", {**AT, "elementId": "ps", "features": _change(A="7 mm", B="broken")}))[0].text)
    assert not out["ok"] and out["put_back"] and "B" in out["error_message"] and _depths(sim) == ["5 mm"] * 3


@pytest.mark.asyncio
async def test_a_wrong_parameter_changes_nothing(sim):
    bad = [*_change(A="7 mm"), {"featureId": "B", "updates": [{"parameterId": "nope", "expression": "1 mm"}]}]
    out = json.loads((await server.dispatch("update_feature", {**AT, "elementId": "ps", "features": bad}))[0].text)
    assert not out["ok"] and _depths(sim) == ["5 mm"] * 3 and len(sim.requests) == 1


@pytest.mark.asyncio
async def test_the_ledger_says_which_tool_spent(sim):
    await server.dispatch("update_feature", {**AT, "elementId": "ps", "features": _change(A="7 mm")})
    await server.dispatch("set_variable", {**AT, "elementId": "vs", "name": "x", "expression": "4 mm"})
    out = json.loads((await server.dispatch("get_api_usage", {}))[0].text)
    assert out["calls_by_tool"] == {"update_feature": 3, "set_variable": 2} and out["calls_today"] == 5
