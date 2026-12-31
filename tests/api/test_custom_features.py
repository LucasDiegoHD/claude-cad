"""Cost and behaviour of write_featurescript_feature, against a fake Onshape."""

import json
import re

import httpx
import pytest

from onshape_mcp import server
from onshape_mcp.api import client as client_module
from onshape_mcp.api.client import OnshapeCredentials, OnshapeClient
from onshape_mcp.api.custom_features import _CHECK_FS, CustomFeatureManager
from onshape_mcp.api.measurements import MeasurementManager
from onshape_mcp.api.partstudio import PartStudioManager
from onshape_mcp.api.rendering import ShadedViewManager

SOURCE = "// Peça\nFeatureScript 2931;\nexport const placa = defineFeature(function(context, id, definition) {});"
ARGS = {"documentId": "d", "workspaceId": "w", "elementId": "e", "featureType": "placa",
        "featureScript": SOURCE, "featureName": "Placa"}


def number(v):
    return {"btType": "BTFSValueNumber", "value": v}


@pytest.fixture
def onshape(monkeypatch):
    """The server tool wired to a fake Onshape. `.requests` holds (method, path end, body)."""
    class Fake:
        requests = []
        status = "OK"
        limited = False
        stored = {"btType": "BTMFeature-134", "featureId": "F", "name": "Nome do usuario", "featureType": "placa",
                  "namespace": "eFS::mold", "parameters": [
                      {"btType": "BTMParameterQuantity-147", "parameterId": "espessura", "expression": "5 mm"},
                      {"btType": "BTMParameterQuantity-147", "parameterId": "furo", "expression": "4 mm"}]}

    fake = Fake()
    fake.requests = []

    def answer(r):
        end = r.url.path.rsplit("/", 1)[-1]
        body = json.loads(r.content or b"{}")
        fake.requests.append((r.method, end, body))
        if end == "featurespecs":
            out = {"featureSpecs": [{"featureType": "placa", "sourceMicroversionId": "new"}]}
        elif end == "featurescript" and fake.limited:
            return httpx.Response(429, headers={"Retry-After": "13301"}, json={})
        elif end == "massproperties":
            out = {"bodies": {"-all-": {"volume": [1, 1, 1]}}}
        elif end == "featurescript":
            out = {"result": {"btType": "BTFSValueArray", "value": [{"btType": "BTFSValueMap", "value": [
                {"key": {"btType": "BTFSValueString", "value": "volume_mm3"}, "value": number(20897)}]}]}}
        elif end == "shadedviews":
            out = {"images": ["iVBORw0KGgo="]}
        elif end == "bodydetails":
            out = {"bodies": []}
        elif "/parts/" in r.url.path:
            out = []
        elif r.method == "GET":
            out = {"features": [fake.stored]}
        elif "feature" in body:
            out = {"feature": {"featureId": "F", **body["feature"]}, "featureState": {
                "featureStatus": "INFO" if body["feature"].get("featureType") == "lighteningGen" else fake.status}}
        else:
            out = {"id": "FS"}
        return httpx.Response(200, json=out)

    c = OnshapeClient(OnshapeCredentials(access_key="k", secret_key="s", base_url="https://x"))
    c._client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    monkeypatch.setattr(server, "client", c)
    monkeypatch.setattr(server, "measurement_manager", MeasurementManager(c))
    monkeypatch.setattr(server, "partstudio_manager", PartStudioManager(c))
    monkeypatch.setattr(server, "custom_feature_manager", CustomFeatureManager(c))
    monkeypatch.setattr(server, "shaded_view_manager", ShadedViewManager(c))
    fake.client = c
    return fake


async def call(**extra):
    out = await server.call_tool("write_featurescript_feature", {**ARGS, **extra})
    return json.loads(out[0].text), out[1:]


@pytest.mark.asyncio
async def test_create_costs_six_calls_with_check_and_image(onshape):
    payload, images = await call()
    assert payload["ok"] and payload["fs_element_id"] == "FS" and payload["feature_id"] == "F"
    assert payload["measures"] == [{"volume_mm3": 20897}]
    assert len(images) == 1
    assert payload["calls_spent"] == len(onshape.requests) == 6


@pytest.mark.asyncio
async def test_update_reuses_studio_and_feature_and_keeps_user_values(onshape):
    payload, _ = await call(fsElementId="FS", featureId="F",
                            parameters=[{"id": "furo", "type": "quantity", "value": "5.105 mm"}])
    assert payload["calls_spent"] == len(onshape.requests) == 6
    method, end, body = onshape.requests[3]
    assert (method, end) == ("POST", "F")
    sent = body["feature"]
    assert sent["namespace"] == "eFS::mnew" and sent["name"] == "Nome do usuario"
    assert {p["parameterId"]: p["expression"] for p in sent["parameters"]} == {"espessura": "5 mm", "furo": "5.105 mm"}


@pytest.mark.asyncio
async def test_failed_feature_keeps_its_ids_and_skips_the_check(onshape):
    onshape.status = "ERROR"
    payload, images = await call()
    assert not payload["ok"] and payload["feature_id"] == "F" and payload["fs_element_id"] == "FS"
    assert images == [] and "shadedviews" not in [end for _, end, _ in onshape.requests]


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    {"featureScript": SOURCE + '\nconst x = "Peça";'},
    {"featureScript": SOURCE.replace("FeatureScript 2931;", "")},
    {"featureType": "outra"},
    {"featureId": "F"},
])
async def test_known_mistakes_cost_nothing(onshape, change):
    payload, _ = await call(**change)
    assert "Nothing was sent" in json.dumps(payload)
    assert onshape.requests == []


@pytest.mark.asyncio
async def test_limit_stops_the_run(onshape, monkeypatch):
    monkeypatch.setenv("ONSHAPE_API_LIMITE", "5")
    payload, _ = await call()
    assert len(onshape.requests) == 5
    assert payload["feature_id"] == "F" and "Limite de 5" in payload["image_error"]
    with pytest.raises(RuntimeError, match="Limite de 5"):
        await onshape.client.get("/api/v9/documents")
    assert len(onshape.requests) == 5


def test_limit_is_20_unless_a_person_changes_it(monkeypatch):
    monkeypatch.delenv("ONSHAPE_API_LIMITE", raising=False)
    assert client_module.api_budget() == 20


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", [
    {"depth": 5, "startOffset": 20, "regionPoints": [[1, 1, 0]]},
    {"endType": "THROUGH_ALL", "operationType": "REMOVE", "targetFeatureIds": ["EX"]},
])
async def test_extrude_from_the_master_sketch_costs_one_call(onshape, extra):
    where = {k: ARGS[k] for k in ("documentId", "workspaceId", "elementId")}
    out = await server.call_tool("create_extrude", {**where, "sketchFeatureId": "SK", **extra})
    assert json.loads(out[0].text)["ok"], out[0].text
    assert len(onshape.requests) == 1


@pytest.mark.asyncio
async def test_extrude_without_depth_costs_nothing(onshape):
    where = {k: ARGS[k] for k in ("documentId", "workspaceId", "elementId")}
    out = await server.call_tool("create_extrude", {**where, "sketchFeatureId": "SK"})
    assert "depth is required" in out[0].text and onshape.requests == []


@pytest.mark.asyncio
async def test_final_check_costs_five_calls(onshape):
    where = {k: ARGS[k] for k in ("documentId", "workspaceId", "elementId")}
    out = await server.call_tool("check_part_studio", where)
    assert json.loads(out[0].text)["measures"] == [{"volume_mm3": 20897}]
    assert len(out) == 2 and len(onshape.requests) == 5


@pytest.mark.asyncio
async def test_featurescript_limit_still_gives_volume_and_image(onshape):
    """Seen live on 2026-12-30: the part was made and only the FeatureScript check got a 429."""
    onshape.limited = True
    payload, images = await call()
    assert payload["ok"] and "429" in payload["check_error"]
    assert payload["mass_properties"]["bodies"]["-all-"]["volume"] == [1, 1, 1]
    assert len(images) == 1


def test_check_script_has_no_reserved_name():
    # Onshape answered `mismatched input 'box' expecting ID`: `box` is a keyword of FeatureScript
    assert not re.search(r"\b(const|var) (box|function|operator|new|is|as|in)\b", _CHECK_FS)
