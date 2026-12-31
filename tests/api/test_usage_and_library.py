import json

import httpx
import pytest

from onshape_mcp.api import feature_apply, usage
from onshape_mcp.api.client import OnshapeClient, OnshapeCredentials
from onshape_mcp.api.library import find_library_parts


def _client(answer):
    c = OnshapeClient(OnshapeCredentials(access_key="k", secret_key="s", base_url="https://x"))
    c._client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    return c


@pytest.mark.asyncio
async def test_only_answers_that_onshape_bills_are_counted():
    c = _client(lambda r: httpx.Response(402 if "bad" in str(r.url) else 200, json={}))
    await c.get("/api/v9/a")
    await c.post("/api/v9/b", data={})
    with pytest.raises(httpx.HTTPStatusError, match="annual limit"):
        await c.get("/api/v9/bad")
    assert usage.usage_summary()["calls_today"] == 2


def test_a_broken_usage_file_does_not_break_calls(usage_file):
    usage.USAGE_FILE.write_text("{broken")
    usage.record_call()
    assert usage.usage_summary()["calls_last_365_days"] == 1


@pytest.mark.asyncio
async def test_second_feature_reuses_the_snapshot_of_the_first():
    paths = []

    def answer(r):
        paths.append(f"{r.method} {r.url.path.rsplit('/', 1)[-1]}")
        body = json.loads(r.content or b"{}")
        return httpx.Response(200, json={"feature": {**body.get("feature", {}), "featureId": "f"},
                                         "featureState": {"featureStatus": "OK"}, "bodies": []})

    c = _client(answer)
    extrude = {"feature": {"btType": "BTMFeature-134", "featureType": "extrude"}}
    sketch = {"feature": {"btType": "BTMSketch-151"}}

    async def apply(payload, track):
        paths.clear()
        await feature_apply.apply_feature_and_check(c, "d", "w", "e", payload, track_changes=track)
        return len(paths)

    assert await apply(extrude, True) == 5
    assert await apply(sketch, False) == 1  # a sketch does not touch the bodies
    assert await apply(extrude, True) == 3
    await c.post("/api/v9/variables", data={})  # a variable can
    assert await apply(extrude, True) == 5


@pytest.mark.asyncio
async def test_library_uses_the_newest_version_and_filters():
    class C:
        async def get(self, path, params=None):
            if path.endswith("/versions"):
                return [{"id": "new", "createdAt": "2026-02"}, {"id": "old", "createdAt": "2025-01"}]
            assert "/v/new/" in path
            if path.endswith("/configuration"):
                return {"configurationParameters": [{"parameterId": "Size", "parameterName": "Tube size", "defaultValue": "a",
                                                     "options": [{"option": "a", "optionName": "2x1"}]}]}
            return {"items": [
                {"elementId": "t1", "elementName": "Bearing Blocks", "partName": "WCP Block", "deterministicId": "J"},
                {"elementId": "t2", "elementName": "Bearing Block Assembly"}, {"elementId": "t3", "elementName": "Gear"}]}

    out = await find_library_parts(C(), "L", "bearing block", element_id="t1")
    assert out["versionId"] == "new"
    assert out["items"] == [
        {"name": "WCP Block", "tab": "Bearing Blocks", "partStudioElementId": "t1", "partId": "J"},
        {"name": "Bearing Block Assembly", "tab": "Bearing Block Assembly", "partStudioElementId": "t2",
         "note": "whole tab: leave partId out, and take isAssembly from find_cots"}]
    assert out["configuration"][0]["options"] == [{"value": "a", "name": "2x1"}]


@pytest.mark.asyncio
async def test_the_balance_and_the_ceiling_of_the_plan_stop_calls_before_they_go_out():
    seen = []
    c = _client(lambda r: seen.append(r) or httpx.Response(200, json={}))
    usage.record_call()  # older calls are already in the number the person read
    usage.set_balance(used=2393, plan="Polias", plan_calls=3)
    await c.get("/a")
    now = usage.balance()
    assert now["left"] == 106 and now["plan"] == {"name": "Polias", "calls": 3, "spent": 1, "left": 2}
    with pytest.raises(RuntimeError, match="precisa de 3 chamadas e só cabem 2"):
        c.require(3, "O mate")
    c.held = 1
    await c.get("/b")
    with pytest.raises(RuntimeError, match="Teto do plano"):
        await c.get("/c")
    c.held = 0
    await c.get("/c")
    with pytest.raises(RuntimeError, match="Teto do plano"):
        await c.get("/d")
    assert len(seen) == 3
    usage.set_balance(end_plan=True)
    await c.get("/d")
    usage.set_balance(used=2500)
    with pytest.raises(RuntimeError, match="cota anual"):
        await c.get("/e")
    usage.set_balance(used=2500, renews_on="2020-01-01")
    assert "left" not in usage.balance()
    await c.get("/e")


def test_wrong_numbers_are_refused():
    for bad in ({"used": 2600}, {"limit": 2500}, {"plan": "x"}, {"plan": "x", "plan_calls": 0}, {"renews_on": "2027-01-01"}):
        with pytest.raises(ValueError):
            usage.set_balance(**bad)


@pytest.mark.asyncio
async def test_the_last_calls_are_parallel_and_still_stop_at_the_ceiling():
    import asyncio

    seen = []
    c = _client(lambda r: seen.append(r) or httpx.Response(200, json={}))
    usage.set_balance(plan="p", plan_calls=2)
    out = await asyncio.gather(*(c.get(f"/{i}") for i in range(5)), return_exceptions=True)
    assert len(seen) == 2 and sum(isinstance(o, RuntimeError) for o in out) == 3


@pytest.mark.asyncio
async def test_each_tool_says_what_it_cost_and_free_tools_say_nothing(monkeypatch):
    from onshape_mcp import server

    c = _client(lambda r: httpx.Response(200, json={"mateValues": []}))
    monkeypatch.setattr(server, "client", c)
    out = await server.dispatch("set_api_balance", {"used": 2393, "plan": "Teste", "planCalls": 5})
    assert len(out) == 1 and json.loads(out[0].text)["balance"]["left"] == 107
    out = await server.dispatch("get_mate_values", {"documentId": "d", "workspaceId": "w", "elementId": "e"})
    assert out[-1].text == 'API do Onshape: 1 chamada nesta ação; saldo do ano: 106 de 2500; plano "Teste": 1 de 5'
