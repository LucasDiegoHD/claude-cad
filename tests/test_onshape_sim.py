"""The simulator against the real builders and managers, with the traps seen in Onshape."""

import json

import httpx
import pytest

from onshape_mcp import server
from onshape_mcp.api.assemblies import AssemblyManager
from onshape_mcp.api.usage import set_balance
from tests.onshape_sim import OnshapeSim, box

WHERE = {"documentId": "d", "workspaceId": "w", "elementId": "asm"}


@pytest.fixture
def sim(monkeypatch):
    monkeypatch.setenv("ONSHAPE_API_LIMITE", "100")
    s = OnshapeSim({"ps": {"A": box((0, 0, 0), (10, 10, 10)), "B": box((0, 0, 0), (10, 10, 10))}}, cylinders=["CYL"])
    c = s.client()
    monkeypatch.setattr(server, "client", c)
    monkeypatch.setattr(server, "assembly_manager", AssemblyManager(c))
    return s


async def call(tool, /, **extra):
    return json.loads((await server.call_tool(tool, {**WHERE, **extra}))[0].text)


async def arm(sim):
    a, b = await two_parts(dx=20)
    mate = await call("create_revolute_mate", name="Giro", firstInstanceId=b, secondInstanceId=a, firstFaceId="CYL", secondFaceId="F",
                      minLimit=-118, maxLimit=0)
    assert mate["ok"] and len(sim.features) == 3  # the connector that failed on the cylinder is gone
    return mate["feature_id"]


async def two_parts(dx=0):
    rows = await call("add_assembly_instances", instances=[
        {"partStudioElementId": "ps", "partId": "A", "fixed": True}, {"partStudioElementId": "ps", "partId": "B", "translateX": dx}])
    return [r["instance_id"] for r in rows["instances"]]


@pytest.mark.asyncio
async def test_insert_check_and_delete(sim):
    a, b = await two_parts(dx=5)
    assert not (await call("check_assembly_interference"))["clear"]
    assert (await call("delete_instance", instanceIds=[b]))["ok"] and list(sim.instances) == [a]
    bad = await call("add_assembly_instances", instances=[
        {"partStudioElementId": "ps", "partId": "A"}, {"partStudioElementId": "ps", "partId": "Z"}])
    assert not bad["ok"] and len(sim.instances) == 1


@pytest.mark.asyncio
async def test_a_revolute_mate_with_limits_moves_and_comes_back(sim):
    fid = await arm(sim)
    out = await call("check_motion", positions=[{"Giro": "-118 deg"}, {"Giro": "0 deg"}])
    assert out["ok"] and out["clear"] and out["restored"], out
    limits = sim._parameters(sim.features[fid])
    assert limits["limitsEnabled"]["value"] is True and sim.angles[fid] == 0
    refused = await call("check_motion", positions=[{"Giro": "10 deg"}])
    assert not refused["ok"] and "past the limit" in refused["error_message"]


@pytest.mark.asyncio
async def test_calls_that_run_out_during_a_motion_still_put_the_arm_and_its_limits_back(sim):
    fid = await arm(sim)
    # room for the plan of the motion, and not for the two shapes it also has to read
    set_balance(plan="Giro", plan_calls=2 + 1 + 3 * 3 + 3)
    out = await call("check_motion", positions=[{"Giro": a} for a in ("-118 deg", "-60 deg", "0 deg")])
    assert not out["ok"] and "Teto do plano" in out["results"][-1]["error"]
    assert out["restored"] and sim.angles[fid] == 0
    assert sim._parameters(sim.features[fid])["limitsEnabled"]["value"] is True


@pytest.mark.asyncio
async def test_an_unknown_path_is_an_error_not_an_invented_answer(sim):
    with pytest.raises(httpx.HTTPStatusError, match="does not know"):
        await server.client.get("/api/v9/assemblies/d/d/w/w/e/asm/bom")
