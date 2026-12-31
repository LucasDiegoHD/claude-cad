"""lighten_plate: reads the plate as it is, leaves room for the team's holes, and redraws the same sketches."""

import json
import math

import httpx
import pytest

from onshape_mcp import server
from onshape_mcp.api.client import OnshapeClient, OnshapeCredentials
from onshape_mcp.api.custom_features import CustomFeatureManager
from onshape_mcp.api.partstudio import PartStudioManager
from onshape_mcp.api.plate_read import _READ_FS, _curves
from onshape_mcp.api.rendering import ShadedViewManager
from onshape_mcp.builders.plate_layout import IN, _inside
from onshape_mcp.builders.relief_layout import generate_relief

WHERE = {"documentId": "d", "workspaceId": "w", "elementId": "e"}
TUBE = [{"at": 0, "width": "2 in"}]
UNKNOWNS = {"line": 4, "circle": 3, "arc": 5}
WIDE, TALL, THICK = 500.0, 400.0, 4.0


def line(a, b):
    return [0, *(v for i in range(9) for v in (a[0] + (b[0] - a[0]) * i / 8, a[1] + (b[1] - a[1]) * i / 8))]


def circle(x, y, r):
    return [1, *(v for i in range(9) for v in (x + r * math.cos(i * math.tau / 8), y + r * math.sin(i * math.tau / 8))), x, y, r]


def rectangle(x0, y0, x1, y1):
    p = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    # out of order and with one edge backwards, as Onshape gives them
    return [line(p[2], p[3]), line(p[0], p[1]), line(p[2], p[1]), line(p[3], p[0])]


OUTLINE = rectangle(-WIDE / 2, -TALL / 2, WIDE / 2, TALL / 2)


def plate(rows=(), **extra):
    return {"name": "Chapa", "owner": "P", "relief": {"sketch": None, "cut": None}, "thickness": THICK, "volume": WIDE * TALL * THICK,
            "below": {"holes": [], "edges": [], "names": []}, "edges": [c for r in [*OUTLINE, *rows] for c in _curves(r)], **extra}


def lines(part, prefix):
    """Lines of the sketch whose id starts with `prefix`."""
    return [("l", tuple(e["start"]), tuple(e["end"])) for e in part["steps"][0]["sketch"][0] if e["id"].startswith(prefix)]


def is_full(part, x, y):
    """Whether a region left out of the pockets has the point."""
    shapes = {}
    for e in part["steps"][0]["sketch"][0]:
        if e["id"].startswith("cheio"):
            shapes.setdefault(e["id"].split("_")[0], []).append(tuple(e["start"]))
    return any(_inside(p, (x, y)) for p in shapes.values())


def ribs_at(part, x, y):
    return [c for c in lines(part, "nervura") if min(math.dist(p, (x, y)) for p in c[1:]) < 0.01]


def test_a_hole_in_a_triangle_is_tied_to_its_corners_and_nothing_stays_full():
    free, busy = generate_relief(plate(), {"tubes": TUBE}), generate_relief(plate([circle(0, -100, 5)]), {"tubes": TUBE})
    assert len(ribs_at(busy, 0, -100)) == 3 == busy["report"]["ribs_to_holes"]
    assert not is_full(busy, 0, -100) and busy["report"]["triangles_left_full"] == 0
    assert busy["report"]["pockets"] == free["report"]["pockets"] + 2
    # three ribs and a ring, where a full triangle would weigh 3 times more
    assert 0 < busy["steps"][-1]["volume"] - free["steps"][-1]["volume"] < 8000


def test_a_heavy_sketch_is_said():
    row = [circle(x, y, 2) for x in range(-200, 201, 40) for y in (-150, -100, 100, 150)]
    assert any("pesado" in w for w in generate_relief(plate(row), {"tubes": TUBE})["report"]["warnings"])


def test_symmetrical_holes_get_symmetrical_ribs_and_one_on_a_rib_gets_none():
    part = generate_relief(plate([circle(x, y, 2) for x in (-15, 15) for y in (-85, -115)]), {"tubes": TUBE})
    ends = {tuple(sorted((round(x, 2), round(y, 2)) for x, y in c[1:])) for c in lines(part, "nervura")}
    assert ends == {tuple(sorted((-x + 0.0, y) for x, y in e)) for e in ends} and part["report"]["ribs_to_holes"] >= 6
    _, a, b = lines(generate_relief(plate(), {"tubes": TUBE}), "nervura")[0]
    middle = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    assert generate_relief(plate([circle(*middle, 2)]), {"tubes": TUBE})["report"]["ribs_to_holes"] == 0


def test_ribs_stop_at_the_tubes_and_reserved_areas_stay_full():
    part = generate_relief(plate(rectangle(-120, 80, -80, 110)), {"tubes": TUBE, "keep": [[60, -150, 160, -90]]})
    assert min(abs(y) for _, a, b in lines(part, "nervura") for _, y in (a, b)) == pytest.approx(IN)
    assert {round(abs(a[1]), 3) for _, a, b in lines(part, "tubo")} == {25.4}
    assert is_full(part, 110, -120) and not is_full(part, 110, -80)
    assert any("recortes" in w for w in part["report"]["warnings"])


@pytest.mark.parametrize("spec", [{"tubes": TUBE}, {"tubes": [{"at": 0, "width": "1 in", "along": "y"}]}, {},
                                  {"tubes": [*TUBE, {"at": "3 in", "width": "1 in", "along": "y"}]}])
@pytest.mark.parametrize("frame", [None, 510])
def test_the_sketch_has_as_many_dimensions_as_freedoms(spec, frame):
    def count(c):
        point = "." in c["entities"][0] and ("." in c["entities"][1] or c["entities"][1] == "ext:origin") if c["type"] == "COINCIDENT" else False
        return 2 if point else 1
    square = [*rectangle(-250, -250, 250, 250), circle(0, 60, 2)]
    shape = {**plate(), "edges": [c for row in square for c in _curves(row)], "volume": 1e6}
    entities, constraints = generate_relief(shape, {**spec, "frame": frame})["steps"][0]["sketch"]
    assert 4 * len(entities) == sum(map(count, constraints)) and len(constraints) < 250


@pytest.mark.parametrize("spec", [
    {"side": "2 in"}, {"ribWidth": "0.05 in"}, {"tubes": [{"at": 0, "width": 0}]}, {"tubes": [{"at": 0, "width": 5, "along": "z"}]},
    {"keep": [[0, 0, -1, 5]]}, {"frame": 400}, {"tubes": TUBE * 2}, {"keep": [[-249, -199, 249, 199]]}])
def test_bad_input(spec):
    with pytest.raises(ValueError):
        generate_relief(plate(), spec)


def wrap(v):
    if isinstance(v, dict):
        return {"btType": "BTFSValueMap", "value": [{"key": wrap(k), "value": wrap(x)} for k, x in v.items()]}
    if isinstance(v, (list, tuple)):
        return {"btType": "BTFSValueArray", "value": [wrap(x) for x in v]}
    return {"btType": "BTFSValueString" if isinstance(v, str) else "BTFSValueNumber", "value": v}


@pytest.fixture
def onshape(monkeypatch):
    """A Part Studio with one plate. `holes` are above the relief, and `circles` in a sketch below it."""
    class Fake:
        features = [{"btType": "BTMSketch-151", "featureId": "S", "name": "Esboco"},
                    {"btType": "BTMFeature-134", "featureId": "P", "name": "Chapa"}]
        holes, circles, requests, refuse, slow = [], [], [], False, False

        def result(self, script, rollback):
            if '"volume_mm3"' in script:
                return [{"volume_mm3": self.volume}]
            back = 0 <= rollback < len(self.features)
            relief = any("triângulos" in f["name"] for f in self.features) and not back
            return {"bodies": 1, "owner": "P", "old_edges": 9 if relief and '"C1"' in script else 0, "thickness": THICK,
                    "volume": WIDE * TALL * THICK, "edges": OUTLINE + [circle(*h) for h in self.holes],
                    "circles": self.circles if '"N"' in script.split("@")[0].split("sketches = ")[1][:9] else []}

    fake = Fake()
    fake.features, fake.requests, fake.volume = list(Fake.features), [], 0

    def answer(r):
        end, body = r.url.path.rsplit("/", 1)[-1], json.loads(r.content or b"{}")
        fake.requests.append((r.method, r.url.path, body))
        if end == "featurescript":
            out = {"result": wrap(fake.result(body["script"], int(r.url.params["rollbackBarIndex"])))}
        elif end == "shadedviews":
            out = {"images": ["iVBORw0KGgo="]}
        elif r.method == "GET":
            out = {"features": fake.features}
        else:
            sent = body["feature"]
            if "featureid" not in r.url.path:
                sent = {**sent, "featureId": "K1" if sent["btType"] == "BTMSketch-151" else "C1"}
                fake.features.append(sent)
            if fake.slow:
                raise httpx.ReadTimeout("")
            bad = fake.refuse and "old" not in sent
            out = {"feature": sent, "featureState": {"featureStatus": "ERROR" if bad else "INFO" if sent.get("featureType") == "lighteningGen" else "OK"}}
        return httpx.Response(200, json=out)

    c = OnshapeClient(OnshapeCredentials(access_key="k", secret_key="s", base_url="https://x"))
    c._client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    for name, value in (("client", c), ("partstudio_manager", PartStudioManager(c)), ("custom_feature_manager", CustomFeatureManager(c)),
                        ("shaded_view_manager", ShadedViewManager(c)), ("_READ_PLATES", {})):
        monkeypatch.setattr(server, name, value)
    return fake


async def call(onshape, **extra):
    before = len(onshape.requests)
    payload = json.loads((await server.call_tool("lighten_plate", {**WHERE, "tubes": TUBE, **extra}))[0].text)
    assert payload.get("calls_spent", len(onshape.requests) - before) == len(onshape.requests) - before
    return payload, onshape.requests[before:]


async def lighten(onshape):
    plan, _ = await call(onshape)
    onshape.volume = plan["plan"]["mass_g"] / 0.0027
    return plan, *await call(onshape, create=True)


@pytest.mark.asyncio
async def test_plan_then_create_then_the_team_changes_the_plate(onshape):
    plan, made, sent = await lighten(onshape)
    assert plan["calls_spent"] == 2 and not plan["created"] and plan["changed_since_last_relief"].startswith("no earlier")
    assert made["ok"] and made["created"] and len(sent) == plan["plan"]["calls_to_create"]
    assert [f["featureId"] for f in onshape.features] == ["S", "P", "K1", "C1"]
    params = {p["parameterId"]: p for p in onshape.features[-1]["parameters"]}
    assert len(params) == 16 and 'makeId("P")' in params["face"]["queries"][0]["queryString"]
    assert '"tubo0_0"' in params["locations"]["queries"][0]["queryString"] and "nervura" not in str(params["locations"])

    onshape.holes = [(0, -100, 5)]  # one hole in the sketch of the plate, one in a new sketch at the end
    onshape.features.append({"btType": "BTMSketch-151", "featureId": "N", "name": "Furo novo"})
    onshape.circles = [(100, 120, 2)]
    plan, made, sent = await lighten(onshape)
    assert plan["calls_spent"] == 3 and plan["plan"]["replaces_old_relief"] and "Furo novo" in plan["plan"]["warnings"][0]
    assert sorted(plan["changed_since_last_relief"]["new_x_y_radius_mm"]) == [[0, -100, 5], [100, 120, 2]]
    assert made["ok"] and len(sent) == 5 and len(onshape.features) == 5  # nothing new in the tree
    assert [p.rsplit("/", 1)[-1] for _, p, _ in sent[:2]] == ["K1", "C1"]


@pytest.mark.asyncio
async def test_create_needs_the_plan_that_was_shown(onshape):
    payload, sent = await call(onshape, create=True)
    assert not payload["created"] and "note" in payload and len(sent) == 2
    payload, sent = await call(onshape, side="5 in", create=True)
    assert not payload["created"]
    payload, sent = await call(onshape, side="7 in", reuse=True)
    assert payload["calls_spent"] == 0 and sent == []


@pytest.mark.asyncio
async def test_a_refused_drawing_puts_the_old_one_back(onshape):
    await lighten(onshape)
    onshape.features[2] = {**onshape.features[2], "old": True}
    onshape.refuse = True
    _, made, sent = await lighten(onshape)
    assert not made["ok"] and made["failed"] == "relief_sketch"
    assert sent[-1][2]["feature"]["old"] is True


@pytest.mark.asyncio
async def test_no_answer_in_time_is_said_and_a_sketch_left_behind_is_used(onshape):
    onshape.slow = True
    _, made, sent = await lighten(onshape)
    assert not made["ok"] and "too long" in made["error_message"] and len(sent) == 1
    onshape.slow = False  # the fake made the sketch anyway, as Onshape can
    _, made, _ = await lighten(onshape)
    assert made["ok"] and sum(f["featureId"] == "K1" for f in onshape.features) == 1


@pytest.mark.asyncio
async def test_the_old_relief_in_many_sketches_is_refused(onshape):
    onshape.features += [{"btType": "BTMSketch-151", "featureId": f"K{n}", "name": f"Chapa: desenho do alívio em triângulos {n}"} for n in (1, 2)]
    payload, sent = await call(onshape)
    assert "deletes them all" in json.dumps(payload) and len(sent) == 1


def test_script_is_ascii_and_shadows_no_function():
    assert _READ_FS.isascii() and "const size" not in _READ_FS and " box " not in _READ_FS


def test_an_error_without_text_says_its_type():
    assert "ReadTimeout" in server._exception_json(httpx.ReadTimeout(""), tool_name="lighten_plate")
