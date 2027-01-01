"""generate_layout: one sketch for each subject of the mechanism, and the set that hangs from them."""

import json
import math

import pytest

from onshape_mcp import server
from onshape_mcp.api.assembly_batch import placement
from onshape_mcp.builders.layout import generate_layout
from onshape_mcp.builders.set_layout import generate_set

from .test_custom_features import onshape  # noqa: F401
from .test_generate_set import BOX, SHAFTS, modeled  # noqa: F401

INTAKE = {
    "items": [
        {"id": "chao", "shape": "line", "kind": "limit", "at": [0, 0], "to": [1200, None]},
        {"id": "chassi", "shape": "box", "kind": "frame", "at": [0, "2.5 in"], "size": ["27 in", "2 in"]},
        {"id": "bumper", "shape": "box", "kind": "frame", "from": "chassi.1", "at": [384, 114], "size": ["3.25 in", "5 in"]},
        {"id": "punho", "sketch": "Intake", "from": "bumper", "at": [466, 203], "d": "1.125 in"},
        {"id": "motor", "sketch": "Intake", "kind": "motor", "from": "punho", "at": [545, 216], "d": 60},
        {"id": "rolo", "sketch": "Intake", "kind": "roller", "from": "motor", "centers": True, "at": [708, 131], "d": "2 in"},
        {"id": "coroaM", "sketch": "Corrente", "kind": "chain", "from": "motor", "d": 24.26},
        {"id": "coroaR", "sketch": "Corrente", "kind": "chain", "from": "rolo", "d": 48.51},
        {"id": "coral", "sketch": "Caminho do coral", "kind": "game", "from": "rolo", "at": [None, 57.15], "d": "4.5 in"},
        {"id": "quadro", "view": "top", "shape": "box", "kind": "frame", "size": ["chassi", "chassi"]},
        {"id": "eixo", "view": "top", "shape": "box", "kind": "roller", "from": "rolo", "at": [0, None], "size": ["14 in", "2 in"]},
        {"id": "roda", "view": "top", "kind": "roller", "from": "motor", "at": [98.4, 630], "d": "4 in"}],
    "loops": [{"around": ["coroaM", "coroaR"], "kind": "chain"}],
    "states": [{"name": "Intake recolhido", "pivot": "punho", "angle": 90, "items": ["motor", "rolo"]}],
}


def freedom(entities, constraints, fixed):
    """Degrees of freedom left, and the worst error of a constraint where things were drawn."""
    start, x = {}, []
    for e in entities:
        start[e["id"]] = len(x), e["type"]
        x += [*e["start"], *e["end"]] if e["type"] == "line" else [*e["center"], e["radius"]]

    def point(x, ref):
        if ref.startswith("ext:"):
            return fixed[ref]
        eid, _, end = ref.partition(".")
        i = start[eid][0] + (2 if end == "end" else 0)
        return x[i], x[i + 1]

    def way(x, eid):
        i = start[eid][0]
        return x[i + 2] - x[i], x[i + 3] - x[i + 1]

    def size(x, eid):
        if eid.startswith("ext:"):
            return fixed[eid]
        i, kind = start[eid]
        return math.hypot(*way(x, eid)) if kind == "line" else x[i + 2]

    def errors(x):
        out = []
        for c in constraints:
            a, b = (c.get("entities") or [c.get("entity"), None])
            value = float(c["value"].split()[0]) if "value" in c else 0
            kind = c["type"]
            if kind == "COINCIDENT" and b in start and start[b][1] == "line":
                (px, py), (qx, qy), (ux, uy) = point(x, a), point(x, f"{b}.start"), way(x, b)
                out.append(((px - qx) * uy - (py - qy) * ux) / math.hypot(ux, uy))
            elif kind == "COINCIDENT" and "." not in b and not b.startswith("ext:"):
                out.append(math.dist(point(x, a), point(x, f"{b}.center")) - size(x, b))
            elif kind == "COINCIDENT":
                out += [p - q for p, q in zip(point(x, a), point(x, b))]
            elif kind in ("HORIZONTAL", "VERTICAL"):
                out.append(way(x, a)[kind == "HORIZONTAL"])
            elif kind in ("HORIZONTAL_DISTANCE", "VERTICAL_DISTANCE"):
                axis = kind[0] == "V"
                out.append(point(x, b)[axis] - point(x, a)[axis] - value)
            elif kind == "DISTANCE":
                out.append(math.dist(point(x, a), point(x, b)) - value)
            elif kind == "DIAMETER":
                out.append(2 * size(x, a) - value)
            elif kind == "EQUAL":
                out.append(size(x, a) - size(x, b))
            elif kind == "PARALLEL":
                (ax, ay), (bx, by) = way(x, a), way(x, b)
                out.append(100 * math.atan2(ax * by - ay * bx, ax * bx + ay * by))
            elif kind == "TANGENT":
                # the end that is on the circle: there the line is square to the radius
                (ux, uy), c = way(x, a), point(x, f"{b}.center")
                p = min((point(x, f"{a}.{end}") for end in ("start", "end")), key=lambda p: abs(math.dist(p, c) - size(x, b)))
                out.append(((p[0] - c[0]) * ux + (p[1] - c[1]) * uy) / math.hypot(ux, uy))
            else:
                raise AssertionError(kind)
        return out

    here = errors(x)
    columns = []
    for i in range(len(x)):
        up, down = ([*x[:i], x[i] + d, *x[i + 1:]] for d in (1e-4, -1e-4))
        columns.append([(p - q) / 2e-4 for p, q in zip(errors(up), errors(down))])
    rank = 0
    for column in range(len(here)):
        best = max(range(rank, len(columns)), key=lambda r: abs(columns[r][column]), default=None)
        if best is None or abs(columns[best][column]) < 1e-5:
            continue
        columns[rank], columns[best] = columns[best], columns[rank]
        for r in range(rank + 1, len(columns)):
            k = columns[r][column] / columns[rank][column]
            columns[r] = [v - k * w for v, w in zip(columns[r], columns[rank])]
        rank += 1
    return len(x) - rank, max(map(abs, here))


def places(plan):
    """What the refs outside each sketch point at, in its own axes."""
    out = {}
    for seen in plan["steps"]:
        out[seen["key"]] = fixed = {"ext:origin": (0.0, 0.0)}
        for step in plan["steps"]:
            for e in step["sketch"][0]:
                ref = f"ext:{step['key']}/{e['id']}"
                fixed[ref] = e["radius"] if e["type"] == "circle" else math.dist(e["start"], e["end"])
                for end in ("start", "end", "center"):
                    if end in e:  # forward is up in the top view
                        fixed[f"{ref}.{end}"] = tuple(e[end]) if step["plane"] == seen["plane"] else (0.0, e[end][0])
    return out


def test_every_sketch_is_fully_defined():
    plan = generate_layout(INTAKE)
    assert [(s["name"], s["plane"]) for s in plan["steps"]] == [
        ("MS Lateral", "Right"), ("MS Intake", "Right"), ("MS Corrente", "Right"), ("MS Caminho do coral", "Right"),
        ("MS Intake recolhido", "Right"), ("MS Superior", "Top")]
    assert plan["report"]["calls"] == 6
    for step in plan["steps"]:
        left, error = freedom(*step["sketch"], places(plan)[step["key"]])
        assert left == 0 and error < 1e-3, step["key"]


def test_the_check_sees_a_loose_sketch():
    plan = generate_layout(INTAKE)
    chain = plan["steps"][2]
    entities, constraints = chain["sketch"]
    assert freedom(entities, [c for c in constraints if c["type"] != "TANGENT"], places(plan)[chain["key"]])[0] == 4


def test_top_view_follows_the_side_view():
    _, intake, _, _, stowed, top = generate_layout(INTAKE)["steps"]
    refs = [r for c in top["sketch"][1] for r in c.get("entities", ())]
    assert {f"ext:{intake['key']}/rolo.center", f"ext:{intake['key']}/motor.center", "ext:ms1/chassi_0"} <= set(refs)
    copy = next(e for e in stowed["sketch"][0] if e["id"] == "rolo")
    assert copy["center"] == pytest.approx([466 - (131 - 203), 203 + (708 - 466)]) and copy["construction"]


@pytest.mark.parametrize("extra, error", [
    ({"items": [{"id": "a_b", "d": 5}]}, "must be new"), ({"items": [{"id": "a", "d": 5, "from": "z"}]}, "not above"),
    ({"items": [{"id": "a", "d": 0}]}, "positive"), ({"items": [{"id": "a", "shape": "line", "at": [0, 0], "to": [0, 0]}]}, "no length"),
    ({"loops": [{"around": ["rolo", "roda"]}]}, "same key"), ({"items": [{"id": "a", "d": 9}, {"id": "b", "d": 9, "at": [5, 0]}], "loops": [{"around": ["a", "b"]}]}, "touch"),
    ({"items": [{"id": "a", "d": 5}, {"id": "b", "d": 5, "view": "top", "sketch": "Lateral"}]}, "both views"),
    ({"items": [{"id": "a", "d": 5}, {"id": "b", "d": 5, "sketch": "B"}, {"id": "c", "d": 5, "from": "b"}]}, "made after"),
    ({"states": [{"name": "Alto", "pivot": "punho", "angle": 0, "items": ["rolo"]}]}, "angle"),
    ({"states": [{"name": "Intake", "pivot": "punho", "angle": 90, "items": ["rolo"]}]}, "with this name"),
    ({"states": [{"name": "Alto", "pivot": "punho", "angle": 90, "items": ["punho"]}]}, "on the pivot"),
    ({"states": [{"name": "Alto", "pivot": "punho", "angle": 90, "items": ["motor", "coroaM"]}]}, "in line")])
def test_bad_layouts(extra, error):
    with pytest.raises(ValueError, match=error):
        generate_layout({**INTAKE, **extra})


WHERE = {"documentId": "d", "workspaceId": "w", "elementId": "e"}


@pytest.mark.asyncio
async def test_layout_costs_nothing_to_plan_and_1_call_for_each_sketch(onshape):  # noqa: F811
    out = await server.call_tool("generate_layout", INTAKE)
    assert json.loads(out[0].text)["ok"] and len(out) == 2 and onshape.requests == []
    out = await server.call_tool("generate_layout", {**INTAKE, **WHERE})
    payload = json.loads(out[0].text)
    assert payload["ok"] and payload["calls_spent"] == len(onshape.requests) == 6 == len(payload["features"])
    assert "ext:" not in json.dumps(onshape.requests) and 'makeId(\\"F\\")' in json.dumps(onshape.requests[1][2])


UPRIGHT = {**SHAFTS, "swerve": False, "plane": "Right", "layout": {"feature": "FLAYOUT", "holes": {"R2": "rolo"}}}


def test_a_set_on_the_right_plane():
    plan = generate_set({**BOX, "plane": "Right"})
    assert {s["plane"] for s in plan["steps"] if "plane" in s} == {"Right"}
    assert next(s for s in plan["steps"] if "lighten" in s)["options"]["down"] == "-1, 0, 0"
    turned, flat = (placement(generate_set(s)["components"][4]) for s in (UPRIGHT, SHAFTS))
    for v in ([0, 0, 0, 1], [0, 0.3048, 0, 1]):  # the ends of the shaft
        x, y, z = (sum(flat[4 * r + c] * v[c] for c in range(4)) for r in range(3))
        assert [sum(turned[4 * r + c] * v[c] for c in range(4)) for r in range(3)] == pytest.approx([z, x, y])


def test_holes_hang_from_the_layout():
    entities, constraints = generate_set(UPRIGHT)["steps"][0]["sketch"]
    refs = [c["entities"] for c in constraints if "entities" in c]
    assert ["R2.center", "ext:layout/rolo.center"] in refs and not any("ext:origin" in r for r in refs)
    fixed = {"ext:layout/rolo.center": (203.2, 50.8)}
    assert freedom(entities, constraints, fixed) == (0, pytest.approx(0, abs=1e-6))
    with pytest.raises(ValueError, match="holes of the set"):
        generate_set({**SHAFTS, "layout": {"holes": {"Z1": "rolo"}}})


@pytest.mark.asyncio
async def test_a_set_on_a_layout_is_created(modeled):  # noqa: F811
    modeled.parts = modeled.parts[:2]
    without = {**UPRIGHT, "layout": {"holes": {"R2": "rolo"}}}
    refused = (await server.call_tool("generate_set", {**without, **WHERE}))[0].text
    assert "Nothing was sent" in refused and modeled.requests == []
    payload = json.loads((await server.call_tool("generate_set", {**UPRIGHT, **WHERE}))[0].text)
    assert payload["ok"], payload
    assert payload["calls_spent"] == payload["plan"]["calls"]
    first = json.dumps(modeled.requests[0][2])
    assert 'makeId(\\"FLAYOUT\\")' in first and "JEC" in first
