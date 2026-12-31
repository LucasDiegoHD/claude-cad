"""use_template: a tab that is ready, copied with other measures."""

import json

import pytest

from onshape_mcp import server
from onshape_mcp.api import templates
from tests.onshape_sim import OnshapeSim, box


def _variable(name, value, kind="LENGTH"):
    return {"btType": "BTMFeature-134", "featureId": f"F{name}", "name": f"#{name}", "featureType": "assignVariable", "parameters": [
        {"btType": "BTMParameterEnum-145", "parameterId": "mode", "value": "ASSIGNED"},
        {"btType": "BTMParameterEnum-145", "parameterId": "variableType", "value": kind},
        {"btType": "BTMParameterString-149", "parameterId": "name", "value": name},
        *({"btType": "BTMParameterQuantity-147", "parameterId": f"{k.lower()}Value", "expression": value if k == kind else "0"}
          for k in ("LENGTH", "ANGLE", "NUMBER", "ANY")),
        {"btType": "BTMParameterQuantity-147", "parameterId": "value", "expression": value}]}


@pytest.fixture
def sim(monkeypatch):
    tree = {f["featureId"]: f for f in (_variable("largura", "40 mm"), _variable("abertura", "90 deg", "ANGLE"), _variable("furos", "3", "NUMBER"))}
    s = OnshapeSim({"modelo": {"A": box((0, 0, 0), (1, 1, 1))}}, trees={"modelo": tree})
    s.sources["modelo"] = (s.studios["modelo"], tree)
    monkeypatch.setattr(server, "client", s.client())
    monkeypatch.setattr(server, "_SHOWN_TEMPLATES", set())
    return s


async def use(**arguments):
    return json.loads((await server.dispatch("use_template", arguments))[0].text)


async def registered():
    return await use(template="cantoneira", register=True, note="Une dois tubos", documentId="d", workspaceId="w", elementId="modelo")


NEW = {"template": "cantoneira", "documentId": "d", "workspaceId": "w", "measures": {"largura": 55, "abertura": "80 deg"}}


@pytest.mark.asyncio
async def test_list_and_plan_are_free_and_the_copy_costs_what_the_plan_said(sim):
    assert (await registered())["measures"]["abertura"] == {"type": "ANGLE", "value": "90 deg"} and len(sim.requests) == 1
    assert (await use())["templates"]["cantoneira"]["measures"] == {"largura": "40 mm", "abertura": "90 deg", "furos": "3"}
    assert not (await use(**NEW, create=True))["created"]  # no plan yet, so this one is only the plan
    out = await use(**NEW, create=True)
    assert out["ok"] and out["created"] and len(sim.requests) == 1 + out["plan"]["calls"] == 5
    new, old = (templates.variables_of(list(sim.trees[e].values())) for e in (out["elementId"], "modelo"))
    assert [v["parameter"]["expression"] for v in new.values()] == ["55 mm", "80 deg", "3"]
    assert [f["parameters"][-1]["expression"] for f in sim.trees[out["elementId"]].values()] == ["55 mm", "80 deg", "3"]
    assert [v["parameter"]["expression"] for v in old.values()] == ["40 mm", "90 deg", "3"]


@pytest.mark.asyncio
async def test_measures_that_break_the_part_go_back_and_the_copy_is_not_lost(sim):
    await registered()
    bad = {**NEW, "measures": {"largura": "broken"}}
    await use(**bad)
    out = await use(**bad, create=True)
    assert not out["ok"] and out["put_back"] and out["created"]
    await use(**NEW)
    fixed = await use(**NEW, create=True, elementId=out["elementId"])
    assert fixed["ok"] and fixed["elementId"] == out["elementId"] and len([e for e in sim.studios if e.startswith("copy")]) == 1


@pytest.mark.asyncio
async def test_a_refused_copy_says_what_to_do(sim):
    await registered()
    sim.sources.clear()
    await use(**NEW)
    out = await use(**NEW, create=True)
    assert not out["ok"] and not out["created"] and "não gasta" in out["error_message"]


@pytest.mark.asyncio
async def test_wrong_names_cost_nothing_and_a_broken_list_is_not_written_over(sim):
    await registered()
    spent = len(sim.requests)
    assert "largura" in (await use(**{**NEW, "measures": {"altura": 1}}))["error_message"]
    templates.TEMPLATES_FILE.write_text("{broken")
    assert not (await registered())["ok"] and templates.TEMPLATES_FILE.read_text() == "{broken" and len(sim.requests) == spent
