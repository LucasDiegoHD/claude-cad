"""assemble_mechanism against the simulator: plan, create, stop midway, resume."""

import json

import pytest

from onshape_mcp import server
from onshape_mcp.api.assemblies import AssemblyManager
from onshape_mcp.api.rendering import ShadedViewManager
from onshape_mcp.api.usage import set_balance
from tests.onshape_sim import OnshapeSim, box

WHERE = {"documentId": "d", "workspaceId": "w", "elementId": "asm"}
PART = {"partStudioElementId": "ps"}
ARM = {
    "insert": [{**PART, "key": "base", "partId": "A", "fixed": True}, {**PART, "key": "poste", "partId": "A", "translateX": 20},
               {**PART, "key": "braco", "partId": "A", "translateX": 40}, {**PART, "key": "rolo", "partId": "A", "translateX": 60}],
    "groups": [{"name": "Parado", "members": ["base", "poste"]}, {"name": "Móvel", "members": ["braco", "rolo"]}],
    "mates": [{"name": "Giro", "type": "REVOLUTE", "first": "braco", "second": "poste", "firstFaceId": "F1", "secondFaceId": "F2",
               "minLimit": -118, "maxLimit": 0}],
    "positions": [{"Giro": "-118 deg"}, {"Giro": "0 deg"}], "view": "iso",
}


@pytest.fixture
def sim(monkeypatch):
    s = OnshapeSim({"ps": {"A": box((0, 0, 0), (10, 10, 10))}})
    c = s.client()
    for name, value in (("client", c), ("assembly_manager", AssemblyManager(c)), ("shaded_view_manager", ShadedViewManager(c)),
                        ("_SHOWN_MECHANISMS", set())):
        monkeypatch.setattr(server, name, value)
    return s


async def call(**extra):
    return json.loads((await server.call_tool("assemble_mechanism", {**WHERE, **extra}))[0].text)


@pytest.mark.asyncio
async def test_an_arm_from_nothing_costs_what_the_plan_said_and_fits_in_one_run(sim):
    plan = await call(**ARM)
    assert not plan["created"] and sim.requests == [] and plan["check"]["not_remembered"]
    out = await call(**ARM, create=True)
    assert out["ok"], out
    assert len(sim.requests) == plan["plan"]["calls"] == 18
    assert len(sim.instances) == 4 and out["motion"]["restored"] and len(out["motion"]["results"]) == 2
    mate = next(f for f in sim.features.values() if f["name"] == "Giro")
    assert sim._parameters(mate)["limitsEnabled"]["value"] is True and sim.angles[mate["featureId"]] == 0
    group = next(f for f in sim.features.values() if f["name"] == "Parado")
    assert all(out["done"]["instances"][k] in json.dumps(group) for k in ("base", "poste"))


@pytest.mark.asyncio
async def test_nothing_is_created_without_the_plan(sim):
    out = await call(**ARM, create=True)
    assert not out["created"] and "note" in out and sim.requests == []
    changed = {**ARM, "view": "top"}
    assert not (await call(**changed, create=True))["created"]


@pytest.mark.asyncio
async def test_it_stops_midway_and_resumes_without_repeating(sim, monkeypatch):
    spec = {k: ARM[k] for k in ("insert", "groups", "mates")}
    await call(**spec)
    sim.fail_at = 3  # the second group
    out = await call(**spec, create=True)
    assert not out["ok"] and out["failed"] == "Móvel" and "may still have done" in out["error_message"]
    assert list(out["done"]["steps"]) == ["insert", "Parado"]
    monkeypatch.setattr(server, "_SHOWN_MECHANISMS", set())  # a new /mcp
    out = await call(**spec, create=True, resume=out["done"])
    assert out["ok"] and len(sim.instances) == 4 and [f["name"] for f in sim.features.values()][:2] == ["Parado", "Móvel"]


@pytest.mark.asyncio
async def test_a_ceiling_that_is_too_low_refuses_before_the_first_call(sim):
    await call(**ARM)
    set_balance(plan="Braço", plan_calls=17)
    out = await call(**ARM, create=True)
    assert not out["ok"] and "precisa de 18 chamadas e só cabem 17" in out["error_message"] and sim.requests == []


@pytest.mark.asyncio
async def test_swap_a_part_with_the_free_check(sim):
    first = {"insert": ARM["insert"][:2], "groups": ARM["groups"][:1]}
    await call(**first)
    made = await call(**first, create=True)
    await server.call_tool("check_assembly_interference", WHERE)
    old = made["done"]["instances"]["poste"]
    swap = {"insert": [{**PART, "key": "novo", "partId": "A", "translateX": 5}], "delete": [old],
            "groups": [{"name": "Troca", "members": [made["done"]["instances"]["base"], "novo"]}]}
    count = len(sim.requests)
    plan = await call(**swap)
    assert [(o["a"], o["b"]) for o in plan["check"]["overlaps"]] == [("novo", "A <1>")] and len(sim.requests) == count
    swap["insert"][0]["translateX"] = 20
    plan = await call(**swap)
    assert plan["check"]["clear"] and plan["plan"]["calls"] == 3
    out = await call(**swap, create=True)
    assert out["ok"] and old not in sim.instances and len(sim.instances) == 2 and len(sim.requests) == count + 3
    bad = await call(groups=[{"name": "x", "members": [old, "ghost"]}])
    assert not bad["ok"] or bad["plan"]["warnings"]


@pytest.mark.asyncio
@pytest.mark.parametrize("change, message", [
    ({"groups": [{"name": "Tudo", "members": ["base", "poste", "braco", "rolo"]}]}, "could not move"),
    ({"mates": [{**ARM["mates"][0], "minLimit": None, "type": "BALL"}]}, "type is one of"),
    ({"insert": ARM["insert"] + ARM["insert"][:1]}, "own key"),
    ({"delete": ["base"]}, "deleted and used"),
    ({"groups": [{"name": "Giro", "members": ["base", "poste"]}]}, "different names"),
])
async def test_plans_that_cannot_work_are_refused(sim, change, message):
    out = await call(**{**ARM, **change})
    assert not out["ok"] and message in out["error_message"] and sim.requests == []


@pytest.mark.asyncio
async def test_loose_parts_and_missing_limits_are_warned(sim):
    mate = {k: v for k, v in ARM["mates"][0].items() if "Limit" not in k}
    out = await call(insert=ARM["insert"], mates=[mate])
    assert any("sem limites" in w for w in out["plan"]["warnings"]) and any("base, rolo" in w for w in out["plan"]["warnings"])


@pytest.mark.asyncio
@pytest.mark.parametrize("refuses, calls", [(False, 1), (True, 4)])  # the refused one is free, and 3 follow it
async def test_delete_and_move_go_together_or_fall_back(sim, refuses, calls):
    first = {"insert": ARM["insert"]}
    await call(**first)
    ids = (await call(**first, create=True))["done"]["instances"]
    await server.dispatch("check_assembly_interference", WHERE)
    spec = {"delete": [ids["rolo"]], "move": [{"instanceId": ids["poste"], "translateX": -15}, {"instanceId": ids["braco"], "rotateZ": 90}]}
    plan = await call(**spec)
    assert plan["check"]["overlaps"] and plan["plan"]["calls"] == 1
    sim.refuse_modify, before = refuses, len(sim.requests)
    out = await call(**spec, create=True)
    assert out["ok"] and len(sim.requests) - before == calls and ids["rolo"] not in sim.instances
    assert sim.instances[ids["poste"]]["transform"][3] == pytest.approx(0.005)
    assert sim.instances[ids["braco"]]["transform"][7] == pytest.approx(0.04)


@pytest.mark.asyncio
async def test_the_screws_go_from_a_free_plan_to_the_assembly(sim):
    from onshape_mcp.builders import components
    from tests.analysis.test_hardware import plate

    common = {"documentId": "d", "partStudioElementId": "lib", "axis": "z", "seat": "bottom"}
    components.save("parts", "parafuso 10-32 x 3/4 abaulado", {**common, "partId": "S", "low": -19.05, "high": 2.565})
    components.save("parts", "porca 10-32 autotravante", {**common, "partId": "N", "low": 0.0, "high": 6.4})
    sim.studios.update(ps={"A": plate(0, 6.35, [(30, 30, 4.978)]), "B": plate(6.35, 12.3, [(30, 30, 4.978)])},
                       lib={"S": box((0, 0, 0), (1, 1, 1)), "N": box((0, 0, 0), (1, 1, 1))})
    first = {"insert": [{**PART, "key": "a", "partId": "A"}, {**PART, "key": "b", "partId": "B"}]}
    await call(**first)
    await call(**first, create=True)

    async def screws(**extra):
        return json.loads((await server.dispatch("plan_hardware", {**WHERE, **extra}))[0].text)

    spent = len(sim.requests)
    assert (await screws())["not_remembered"] and len(sim.requests) == spent
    assert (await screws(readMissing=True))["screws"] == 1 and len(sim.requests) == spent + 2
    ready = await screws()
    assert len(sim.requests) == spent + 2
    await call(**ready["assemble"])
    out = await call(**ready["assemble"], create=True)
    assert out["ok"] and len(sim.requests) == spent + 4 and len(sim.instances) == 4
