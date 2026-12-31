"""Solids with a known answer: contact is clear, real overlap is not."""

import math

import pytest

from onshape_mcp.analysis.collision import IDENTITY as I
from onshape_mcp.analysis.collision import Mesh, MeshStore, check_collisions, leaf_parts, overlap

TOL = 1e-4


def at(x, y, z):
    return [1, 0, 0, x / 1e3, 0, 1, 0, y / 1e3, 0, 0, 1, z / 1e3, 0, 0, 0, 1]


def _quad(a, b, c, d, n):
    return [(a, b, c, n), (a, c, d, n)]


def box(x, y, z, sides_only=False, inward=False):
    p = [(i, j, k) for i in (x[0] / 1e3, x[1] / 1e3) for j in (y[0] / 1e3, y[1] / 1e3) for k in (z[0] / 1e3, z[1] / 1e3)]
    s = -1 if inward else 1
    out = (_quad(p[0], p[1], p[3], p[2], (-s, 0, 0)) + _quad(p[4], p[6], p[7], p[5], (s, 0, 0))
           + _quad(p[0], p[4], p[5], p[1], (0, -s, 0)) + _quad(p[2], p[3], p[7], p[6], (0, s, 0)))
    if not sides_only:
        out += _quad(p[0], p[2], p[6], p[4], (0, 0, -s)) + _quad(p[1], p[5], p[7], p[3], (0, 0, s))
    return out


def tube(w, h, wall, length):
    out = box((0, w), (0, h), (0, length), True) + box((wall, w - wall), (wall, h - wall), (0, length), True, True)
    o = [(0, 0), (w, 0), (w, h), (0, h)]
    i = [(wall, wall), (w - wall, wall), (w - wall, h - wall), (wall, h - wall)]
    for z, s in ((0, -1), (length, 1)):
        for k in range(4):
            q = [(x / 1e3, y / 1e3, z / 1e3) for x, y in (o[k], o[(k + 1) % 4], i[(k + 1) % 4], i[k])]
            out += _quad(*q, (0, 0, s))
    return Mesh(out)


def _ring(r, n, k, z, phase=0.0):
    a = 2 * math.pi * (k + phase) / n
    return r * math.cos(a) / 1e3, r * math.sin(a) / 1e3, z / 1e3


def round_part(ro, ri, z0, z1, n=40, phase=0.0):
    out = []
    for r, s in ((ro, 1), (ri, -1)):
        for k in range(n if r else 0):
            m = 2 * math.pi * (k + 0.5 + phase) / n
            out += _quad(_ring(r, n, k, z0, phase), _ring(r, n, k + 1, z0, phase), _ring(r, n, k + 1, z1, phase),
                         _ring(r, n, k, z1, phase), (s * math.cos(m), s * math.sin(m), 0))
    for z, s in ((z0, -1), (z1, 1)):
        for k in range(n):
            q = [_ring(ro, n, k, z, phase), _ring(ro, n, k + 1, z, phase), _ring(ri, n, k + 1, z, phase), _ring(ri, n, k, z, phase)]
            out += _quad(*q, (0, 0, s)) if ri else [(q[0], q[1], q[2], (0, 0, s))]
    return Mesh(out)


CUBE = Mesh(box((0, 10), (0, 10), (0, 10)))
OUTER = tube(50.8, 25.4, 3.175, 600)
PLATE = round_part(20, 6, 0, 5)


@pytest.mark.parametrize("name, a, b, tb, hit", [
    ("face contact", CUBE, CUBE, at(10, 0, 0), False),
    ("less than the tolerance", CUBE, CUBE, at(9.95, 0, 0), False),
    ("deeper than the tolerance", CUBE, CUBE, at(9.5, 3, 3), True),
    ("duplicate", CUBE, CUBE, I, True),
    ("shifted along a shared face", CUBE, CUBE, at(5, 0, 0), True),
    ("part fully inside", CUBE, Mesh(box((4, 6), (4, 6), (4, 6))), I, True),
    ("stage inside a tube", OUTER, Mesh(box((0, 40), (0, 15), (0, 500))), at(5, 5, 20), False),
    ("stage into the wall", OUTER, Mesh(box((0, 40), (0, 15), (0, 500))), at(8, 5, 20), True),
    ("same tube slid on itself", OUTER, OUTER, at(0, 0, 300), True),
    ("shaft with zero clearance", PLATE, round_part(6, 0, -20, 20, phase=0.5), I, False),
    ("shaft too big", PLATE, round_part(6.4, 0, -20, 20, phase=0.5), I, True),
    ("shaft off center", PLATE, round_part(6, 0, -20, 20), at(1, 0, 0), True),
])
def test_known_pairs(name, a, b, tb, hit):
    for args in ((a, I, b, tb), (b, tb, a, I)):
        points, complete = overlap(*args, TOL)
        assert (bool(points), complete) == (hit, True), name


def test_rotated_part():
    turned = [0, -1, 0, 0.05, 1, 0, 0, 0, 0, 0, 1, 0.1, 0, 0, 0, 1]
    bar = Mesh(box((0, 40), (0, 15), (0, 500)))
    assert overlap(OUTER, I, bar, turned, TOL)[0]


def _instance(i, **more):
    return {"id": i, "name": f"{i} <1>", "type": "Part", "documentId": "D", "elementId": "ps", "partId": "J", **more}


SUB = {"documentId": "D", "elementId": "sub", "documentMicroversion": "m", "fullConfiguration": "default"}
DEFINITION = {
    "rootAssembly": {
        "instances": [_instance("a"), {"id": "s", "name": "Stage", "type": "Assembly", **SUB}, _instance("off", suppressed=True)],
        "occurrences": [{"path": ["a"], "transform": I}, {"path": ["s"], "transform": I},
                        {"path": ["s", "b"], "transform": at(5, 0, 0)}, {"path": ["off"], "transform": I}]},
    "subAssemblies": [{**SUB, "instances": [_instance("b", documentId="LIB", documentVersion="V")]}],
}


def test_parts_inside_sub_assemblies_are_found():
    assert [p["label"] for p in leaf_parts(DEFINITION)] == ["a <1>", "Stage / b <1>"]


class FakeClient:
    def __init__(self, missing=()):
        self.calls, self.missing = [], missing

    async def get(self, path, params=None):
        self.calls.append((path, params))
        faces = [{"facets": [{"vertices": [dict(zip("xyz", p)) for p in t[:3]], "normal": dict(zip("xyz", t[3]))}]} for t in CUBE.tris]
        return {"bodies": [] if any(m in path for m in self.missing) else [{"id": "J", "faces": faces}]}


@pytest.mark.asyncio
async def test_check_reads_library_parts_by_version_and_reuses_meshes():
    c = FakeClient()
    store = MeshStore(c, "D", "W")
    out = await check_collisions(store, DEFINITION)
    assert out["clear"] is False
    assert (out["overlaps"][0]["a"], out["overlaps"][0]["b"]) == ("a <1>", "Stage / b <1>")
    assert out["assembly_box_mm"]["size"] == [15.0, 10.0, 10.0]
    paths = {p: q for p, q in c.calls}
    assert paths["/api/v9/partstudios/d/LIB/v/V/e/ps/tessellatedfaces"]["linkDocumentId"] == "D"
    await check_collisions(store, DEFINITION)
    assert len(c.calls) == 2


@pytest.mark.asyncio
async def test_a_part_without_shape_is_not_clear():
    out = await check_collisions(MeshStore(FakeClient(missing=["LIB"]), "D", "W"), DEFINITION)
    assert out["clear"] is False and out["not_checked"] == ["Stage / b <1>"]


@pytest.mark.asyncio
async def test_only_the_chosen_instances_are_read():
    c = FakeClient()
    out = await check_collisions(MeshStore(c, "D", "W"), DEFINITION, only=["a"])
    assert out["clear"] and out["parts"] == 1 and len(c.calls) == 1
    with pytest.raises(ValueError, match="off"):
        await check_collisions(MeshStore(c, "D", "W"), DEFINITION, only=["a", "off"])
