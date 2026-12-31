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
