"""generate_set: parts tied to one master sketch, checked against each other before anything is sent."""

import copy
import json

import pytest

from onshape_mcp import server
from onshape_mcp.api.assemblies import AssemblyManager
from onshape_mcp.api.assembly_batch import placement
from onshape_mcp.builders.set_layout import generate_set

from .test_custom_features import onshape  # noqa: F401  (fixture: the server wired to a fake Onshape)

BOX = {
    "name": "Caixa", "swerve": False,
    "holes": [{"id": "A", "diameter": "0.196 in", "at": [["0.5 in", "0.5 in"], ["5.5 in", "0.5 in"], ["0.5 in", "3.5 in"], ["5.5 in", "3.5 in"]]},
              {"id": "B", "diameter": "0.196 in", "at": [["1 in", "2 in"], ["2 in", "2 in"], ["4 in", "2 in"], ["5 in", "2 in"]]}],
    "plates": [{"name": "Placa", "thickness": "0.25 in", "holes": ["A", "B"], "z": ["0 in", "1.25 in"], "wall": "0.15 in",
                "ribs": [["A1", "B1", "A3"], ["B1", "B2", "B3", "B4"], ["A2", "B4", "A4"]]}],
    "tubes": [{"name": "Tubo", "at": ["0 in", "1.5 in"], "length": "8 in", "width": "1 in", "height": "1 in",
               "wall": "0.125 in", "holes": ["B"], "z": "0.25 in"}],
    "spacers": [{"holes": ["A"], "length": "1 in", "z": "0.25 in", "material": "6061"}],
}


def changed(kind, **extra):
    spec = copy.deepcopy(BOX)
    spec[kind][0].update(extra)
    return spec


def test_the_set():
    plan = generate_set(BOX)
    report = plan["report"]
    assert [(p["name"], p["quantity"]) for p in report["parts"]] == [("Placa", 2), ("Tubo", 1), ("Espaçador 1", 4)]
    assert plan["bodies"] == 7 and report["warnings"] == ["Posição no robô não conferida contra o swerve: `swerve` é false."] and report["calls"] == 20
    assert report["volume_mm3"] == pytest.approx(sum(p["quantity"] * p["volume_mm3_each"] for p in report["parts"]), abs=1)
    assert [(b["holes"], b["quantity"], b["grip_mm"]) for b in report["screws"]] == [("A", 4, 38.1), ("B", 4, 38.1)]


def test_every_part_is_tied_to_the_master_sketch():
    sketches = {s["key"]: s["sketch"][1] for s in generate_set(BOX)["steps"] if "sketch" in s}
    refs = {key: [c["entities"][1] for c in cs if c["type"] == "COINCIDENT" and c["entities"][1].startswith("ext:")] for key, cs in sketches.items()}
    # the tube has no hole of group A: it is tied to its own corners and to B
    assert {f"ext:master_sketch/{i}.center" for i in ("A1", "A4", "B1", "B4")} <= set(refs["p1_base_sketch"])
    assert "ext:master_sketch/B1.center" in refs["t1_sketch"] and "ext:master_sketch/t1_tubo_0.start" in refs["t1_sketch"]
    assert refs["e1_sketch"] == [f"ext:master_sketch/A{i}.center" for i in range(1, 5)]
    assert not any("ext:origin" in r for key, r in refs.items() if key != "master_sketch")


@pytest.mark.parametrize("spec, warned", [
    (changed("spacers", length="0.9 in"), "vão de 2.54 mm"),
    (changed("tubes", holes=[]), "tapado por Tubo"),
    (changed("plates", z=["0 in", "1.5 in"]), "Sem contato"),
    (changed("spacers", od=7), "parede"),
    ({**BOX, "spacers": []}, "vão de 25.40 mm"),
    ({**BOX, "holes": [*BOX["holes"], {"id": "C", "diameter": 5, "at": [[200, 200]]}]}, "não é usado"),
])
def test_warnings(spec, warned):
    warnings = generate_set(spec)["report"]["warnings"]
    assert any(warned in w for w in warnings)


@pytest.mark.parametrize("spec, error", [
    (changed("tubes", z="0.2 in"), "same place"), (changed("spacers", od="4 in"), "same place"),
    (changed("tubes", along="z"), "along z"), (changed("plates", holes=["A", "X"]), "group ids"), (changed("plates", holes=[]), "needs `holes`"),
    (changed("tubes", wall="0.5 in"), "2 walls"), (changed("tubes", length="4 in"), "outside the tube"),
    (changed("spacers", material="papel"), "material"), (changed("spacers", name="Tubo"), "different names"),
    ({"name": "x", "holes": BOX["holes"]}, "2 or more parts")])
def test_bad_sets(spec, error):
    with pytest.raises(ValueError, match=error):
        generate_set(spec)


@pytest.mark.asyncio
async def test_the_plan_sends_nothing(onshape):  # noqa: F811
    out = await server.call_tool("generate_set", BOX)
    assert json.loads(out[0].text)["ok"] and len(out) == 2 and onshape.requests == []


WHERE = {"documentId": "d", "workspaceId": "w", "elementId": "e"}


@pytest.fixture
def modeled(onshape, monkeypatch):  # noqa: F811
    """The fake Onshape with 7 parts and an assembly that answers the ids of what goes in."""
    manager = AssemblyManager(onshape.client)
    onshape.parts = [{"partId": f"P{i}"} for i in range(7)]
    send = onshape.client.post

    async def get_parts(*_):
        await onshape.client.get("/api/v9/parts/d/d/w/w/e/e")
        return onshape.parts

    async def post(path, data=None, **kw):
        out = await send(path, data=data, **kw)
        if path.endswith("transformedinstances"):
            return {"insertInstanceResponses": [{"occurrences": [{"path": [f"I{i}"]}]} for i in range(len(data["transformGroups"]))]}
        return out

    monkeypatch.setattr(server, "assembly_manager", manager)
    monkeypatch.setattr(server.partstudio_manager, "get_parts", get_parts)
    monkeypatch.setattr(onshape.client, "post", post)
    return onshape


async def model(**extra):
    return json.loads((await server.call_tool("generate_set", {**BOX, **WHERE, **extra}))[0].text)


def extrudes(requests):
    features = [b["feature"] for _, _, b in requests if b.get("feature", {}).get("featureType") == "extrude"]
    return {f["name"]: {p["parameterId"]: p for p in f["parameters"]} for f in features}


@pytest.mark.asyncio
async def test_model_costs_what_the_plan_says(modeled):
    payload = await model()
    assert payload["ok"], payload
    assert payload["calls_spent"] == len(modeled.requests) == payload["plan"]["calls"] == 20
    assert payload["features"]["instances"] == [f"I{i}" for i in range(7)] and payload["features"]["group"]
    inserted = next(b["transformGroups"] for _, end, b in modeled.requests if end == "transformedinstances")
    assert [g["instances"][0].get("isFixed", False) for g in inserted] == [True] + [False] * 6
    e = extrudes(modeled.requests)
    assert "startOffset" not in e["Placa"] and e["Placa (2)"]["startOffsetDistance"]["value"] == pytest.approx(0.03175)
    inside = e["Tubo: corte do vão"]  # between the walls of a 1 in tube that starts at 0.25 in
    assert inside["operationType"]["value"] == "REMOVE" and "endBound" not in inside
    assert [inside[k]["value"] for k in ("startOffsetDistance", "depth")] == pytest.approx([0.009525, 0.01905])
    cut = next(b["feature"] for _, _, b in modeled.requests if b.get("feature", {}).get("featureType") == "lighteningGen")
    cut = {p["parameterId"]: p for p in cut["parameters"]}
    assert cut["multiple"]["value"] and cut["entities"]["queries"][0]["queryString"].count("qCreatedBy") == 2
    assert cut["thickness"]["expression"] == "3.81 mm" and not cut["exclude"]["value"]
    assert payload["check"][0].startswith("Placa: alívio de peso")  # the fake measures another volume, and the assembly is made anyway


@pytest.mark.asyncio
async def test_goes_on_after_the_limit_of_calls(modeled, monkeypatch):
    monkeypatch.setenv("ONSHAPE_API_LIMITE", "8")
    first = await model()
    assert not first["ok"] and first["failed"] == "t1_tube" and len(first["features"]) == 7
    monkeypatch.setenv("ONSHAPE_API_LIMITE", "40")
    second = await model(resume=first["features"])
    assert second["ok"], second
    names = [b["feature"]["name"] for _, _, b in modeled.requests if "feature" in b]
    assert len(names) == len(set(names)) == 13 and len(modeled.requests) == 20  # nothing twice


@pytest.mark.asyncio
async def test_a_different_number_of_parts_is_not_inserted(modeled):
    modeled.parts = modeled.parts[:6]
    payload = await model()
    assert not payload["ok"] and payload["failed"] == "assembly" and "6 parts" in payload["error_message"]
    assert "p1_plate" in payload["features"] and not any(end == "transformedinstances" for _, end, _ in modeled.requests)


@pytest.mark.asyncio
async def test_a_second_set_takes_only_its_own_parts(modeled):
    modeled.parts = [{"partId": f"old{i}"} for i in range(9)] + modeled.parts
    payload = await model(existingParts=9)
    assert payload["ok"], payload
    inserted = next(b["transformGroups"] for _, end, b in modeled.requests if end == "transformedinstances")
    assert [g["instances"][0]["partId"] for g in inserted] == [f"P{i}" for i in range(7)]


def test_parts_that_only_touch_are_not_in_the_same_place():
    tube = {"width": "2 in", "height": "1 in", "wall": "0.125 in"}
    foot = {**tube, "name": "Longarina", "at": ["0 in", "0 in"], "length": "25 in"}
    generate_set({"name": "L", "holes": [{"id": "A", "diameter": 5, "at": [[20, 20]]}],
                  "tubes": [foot, {**tube, "name": "Torre", "along": "y", "at": ["24 in", "2 in"], "length": "8 in"}]})


HOLES = [{"id": "R", "diameter": "1.125 in", "at": [["2 in", "2 in"], ["8 in", "2 in"]]}]
SHAFTS = {"name": "Eixos", "holes": HOLES, "plates": [{"name": "Lateral", "thickness": "0.25 in", "holes": ["R"], "z": ["0 in", "10 in"]}],
          "components": [{"part": "bearing 1/2 rounded hex", "holes": ["R"], "z": "0 in"},
                         {"part": "bearing 1/2 rounded hex", "holes": ["R"], "z": "10 in", "flip": True},
                         {"part": "shaft 1/2 rounded hex", "holes": ["R"], "z": "-1 in", "length": "12 in"}]}


def test_components_stand_in_their_holes():
    plan = generate_set(SHAFTS)
    assert plan["bodies"] == 2 and len(plan["components"]) == 6 and [c["quantity"] for c in plan["report"]["components"]] == [2, 2, 2]
    assert not [w for w in plan["report"]["warnings"] if "contato" in w or "bater" in w or "encaixa" in w]
    ends = []  # where the 2 ends of the axis of each part go
    for spec, item in zip(plan["components"][::2], [("z", 0, 7.94), ("z", 0, 7.94), ("y", 0, 304.8)]):
        m, k = placement(spec), "xyz".index(item[0])
        ends.append([[m[4 * row + k] * v + 1000 * m[4 * row + 3] for row in range(3)] for v in item[1:]])
    assert ends[0] == [pytest.approx([50.8, 50.8, 0], abs=1e-6), pytest.approx([50.8, 50.8, 7.94], abs=1e-6)]
    assert ends[1] == [pytest.approx([50.8, 50.8, 261.94], abs=1e-6), pytest.approx([50.8, 50.8, 254], abs=1e-6)]
    assert ends[2] == [pytest.approx([50.8, 50.8, -25.4], abs=1e-6), pytest.approx([50.8, 50.8, 279.4], abs=1e-6)]
    assert plan["components"][4]["configuration"].endswith("Length=12.0000 in")


@pytest.mark.parametrize("item, said", [
    ({"part": "bearing 1/2 rounded hex", "holes": ["A"]}, "encaixa em furo de 28.57 mm"),
    ({"part": "sprocket #25 16t", "holes": ["A"], "z": "0 in"}, "podem bater"),
    ({"part": "sprocket #25 16t", "holes": ["A"], "z": "9 in"}, "Sem contato")])
def test_components_that_do_not_fit_are_said(item, said):
    assert any(said in w for w in generate_set({**BOX, "components": [item]})["report"]["warnings"])


@pytest.mark.parametrize("item, error", [
    ({"part": "motor", "holes": ["R"]}, "never read"), ({"part": "sprocket #25 16t", "holes": []}, "needs `holes`"),
    ({"part": "shaft 1/2 rounded hex", "holes": ["R"]}, "length"), ({"part": "sprocket #25 16t", "holes": ["R"], "length": 5}, "fixed")])
def test_bad_components(item, error):
    with pytest.raises(ValueError, match=error):
        generate_set({**SHAFTS, "components": [item]})


@pytest.mark.asyncio
async def test_components_go_in_with_the_parts_and_cost_no_call(modeled):
    item = {"part": "sprocket #25 16t", "holes": ["A"], "z": "2 in"}
    payload = await model(components=[item])
    assert payload["ok"], payload
    assert payload["calls_spent"] == len(modeled.requests) == payload["plan"]["calls"] == 20
    inserted = next(b["transformGroups"] for _, end, b in modeled.requests if end == "transformedinstances")
    assert len(inserted) == 7 + 4 and inserted[7]["instances"][0]["versionId"] and len(payload["features"]["instances"]) == 11
