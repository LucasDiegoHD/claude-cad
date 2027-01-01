"""Planned parts against an assembly that the plugin remembers."""

import json
import math
import random

import pytest

from onshape_mcp import server
from onshape_mcp.analysis.plan_check import _circle, prism, triangulate
from onshape_mcp.api.assemblies import AssemblyManager
from tests.onshape_sim import OnshapeSim, box

ASM = {"documentId": "d", "workspaceId": "w", "elementId": "asm"}
SQUARE = [(0, 0), (100, 0), (100, 60), (0, 60)]


def _area(tris):
    return sum((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) for a, b, c in tris) / 2


@pytest.mark.parametrize("outer, holes", [
    (SQUARE, []),
    (SQUARE[::-1], [_circle((20, 20), 10), _circle((20, 40), 10), _circle((60, 20), 30), _circle((90, 50), 5)]),
    ([(0, 0), (50, 0), (50, 10), (10, 10), (10, 50), (0, 50), (0, 25)], [_circle((5, 40), 4), _circle((40, 5), 4), _circle((5, 5), 4)]),
    (SQUARE, [_circle((x, y), 4) for x in range(10, 100, 10) for y in range(10, 60, 10)]),
])
def test_triangles_cover_the_contour_and_never_a_hole(outer, holes):
    tris = triangulate(outer, holes)
    flat = [((x, y, 0), (u, v, 0), (s, t, 0)) for (x, y), (u, v), (s, t) in tris]
    size = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(outer, outer[1:] + outer[:1]))) / 2
    empty = sum(len(h) / 2 * (math.dist(h[0], h[len(h) // 2]) / 2) ** 2 * math.sin(math.tau / len(h)) for h in holes)
    assert _area(flat) == pytest.approx(size - empty)
    mesh, rnd = prism(0, 5, outer, holes), random.Random(1)
    for h in holes:
        center = [sum(p[k] for p in h) / len(h) for k in (0, 1)]
        assert not mesh.contains((center[0] / 1e3, center[1] / 1e3, 0.0025 + rnd.random() / 1e4))


def test_a_hole_on_the_edge_is_refused():
    with pytest.raises(ValueError, match="touches"):
        triangulate(SQUARE, [_circle((0, 30), 10)])


@pytest.fixture
def sim(monkeypatch):
    s = OnshapeSim({"ps": {"POST": box((0, 0, 0), (25, 25, 200)), "RING": box((30, 0, 0), (60, 25, 10))}})
    monkeypatch.setattr(server, "client", c := s.client())
    monkeypatch.setattr(server, "assembly_manager", AssemblyManager(c))
    return s


async def call(tool, /, **extra):
    return json.loads((await server.call_tool(tool, {**ASM, "swerve": False, **extra}))[0].text)


async def built(sim):
    rows = await call("add_assembly_instances", instances=[{"partStudioElementId": "ps", "partId": p} for p in ("POST", "RING")])
    await call("check_assembly_interference")
    sim.requests.clear()
    return [r["instance_id"] for r in rows["instances"]]


@pytest.mark.asyncio
async def test_a_wider_post_is_caught_for_free(sim):
    post, ring = await built(sim)
    wide = {"name": "Poste novo", "rect": [0, 0, 50.8, 25.4], "z": [0, 200]}
    out = await call("check_plan", solids=[wide], remove=[post])
    assert not out["clear"] and [(o["a"], o["b"]) for o in out["overlaps"]] == [("Poste novo", "RING <1>")]
    assert out["existing_parts"] == 1 and out["assembly_read_on"] and sim.requests == []
    assert (await call("check_plan", solids=[{**wide, "rect": [0, 0, 25.4, 25.4]}], remove=[post]))["clear"]
    out = await call("check_plan", move=[{"instanceId": ring, "translateX": -10}])
    assert [o["a"] for o in out["overlaps"]] == ["RING <1>"]
    assert (await call("check_plan", move=[{"instanceId": ring, "translateX": 10}]))["clear"]


@pytest.mark.asyncio
async def test_screws_need_holes_in_line_and_room_for_the_head(sim):
    plates = [{"name": n, "rect": [0, 0, 60, 40], "z": z, "holes": [{"at": [x, 20], "diameter": "0.196 in"}]}
              for n, z, x in (("A", [0, 6], 20), ("B", [6, 12], 20), ("C", [12, 18], 21))]
    screw = {"name": "P1", "size": "#10-32", "length": 25, "at": [20, 20, 0], "direction": [0, 0, 1]}
    where = {"documentId": None, "workspaceId": None, "elementId": None}
    assert (await call("check_plan", **where, solids=plates[:2], screws=[screw]))["clear"]
    out = await call("check_plan", **where, solids=plates, screws=[screw])
    assert [(o["a"], o["b"]) for o in out["overlaps"]] == [("C", "P1: corpo")]
    assert (await call("check_plan", **where, solids=plates, screws=[{**screw, "into": ["C"]}]))["clear"]
    pulley = {"name": "Polia", "at": [20, 20], "diameter": 30, "z": [-20, -1.85]}
    out = await call("check_plan", **where, solids=[*plates[:2], pulley], screws=[screw])
    assert [(o["a"], o["b"]) for o in out["overlaps"]] == [("Polia", "P1: cabeça")]
    out = await call("check_plan", **where, solids=plates[:2], screws=[{**screw, "nutAt": 11}])
    assert [o["b"] for o in out["overlaps"]] == ["P1: porca"]


@pytest.mark.asyncio
async def test_a_tube_of_generate_set_is_hollow_and_sits_on_the_right_plane(sim):
    post, _ = await built(sim)
    tube = {"name": "Tubo", "along": "y", "at": [0, 0], "length": 200, "width": 25.4, "height": 50.8, "wall": 3.175, "holes": ["A"], "z": 100}
    plan = {"name": "x", "plane": "Right", "holes": [{"id": "A", "diameter": 5, "at": [[12.7, 100]]}], "tubes": [tube],
            "spacers": [{"name": "E", "holes": ["A"], "od": 12.7, "length": 10, "z": 150.8}]}
    inside = {"name": "Barra", "rect": [105, 5, 145, 20], "z": [-50, 250]}  # Right: x of the world is the height of the plan
    out = await call("check_plan", set=plan, solids=[inside])
    assert out["clear"] and sim.requests == []
    out = await call("check_plan", set=plan, solids=[{**inside, "rect": [95, 5, 145, 20]}])
    assert out["overlaps"][0]["a"] == "Tubo"


@pytest.mark.asyncio
async def test_what_is_not_remembered_is_said_and_costs_only_when_asked(sim):
    solid = {"name": "S", "rect": [0, 0, 10, 10], "z": [0, 10]}
    out = await call("check_plan", solids=[solid])
    assert not out["clear"] and "assembly" in out["not_remembered"] and sim.requests == []
    await call("add_assembly_instances", instances=[{"partStudioElementId": "ps", "partId": "POST"}])
    sim.requests.clear()
    out = await call("check_plan", solids=[solid])
    assert not out["clear"] and out["not_remembered"]["calls_to_read"] == 1 and sim.requests == []
    out = await call("check_plan", solids=[solid], readMissing=True)
    assert out["overlaps"][0]["b"] == "POST <1>" and len(sim.requests) == 1
