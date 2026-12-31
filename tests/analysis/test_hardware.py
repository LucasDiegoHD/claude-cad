"""Screws chosen from the shapes of the parts."""

import math

import pytest

from onshape_mcp.analysis import hardware
from onshape_mcp.analysis.collision import MeshStore, apply
from onshape_mcp.analysis.hardware import find_holes, plan_hardware
from onshape_mcp.analysis.plan_check import _circle, prism
from onshape_mcp.api.assembly_batch import placement
from onshape_mcp.builders import components

MOVE = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
IN = 25.4


def plate(z0, z1, holes, size=(0, 0, 60, 60), pieces=1):
    """Faces of a plate with round holes (x, y, diameter), each wall in `pieces` faces."""
    x0, y0, x1, y1 = size
    loops = [_circle((x, y), d) for x, y, d in holes]
    mesh = prism(z0, z1, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], loops)
    facets = [{"vertices": [dict(zip("xyz", p)) for p in t[:3]], "normal": dict(zip("xyz", t[3]))} for t in mesh.tris]
    walls = [f for f in facets if abs(f["normal"]["z"]) < 0.5]
    flats = [f for f in facets if abs(f["normal"]["z"]) >= 0.5]
    faces, start = [{"facets": flats}, {"facets": walls[:8]}], 8
    for loop in loops:
        n = 2 * len(loop)
        faces += [{"facets": walls[start + n * i // pieces:start + n * (i + 1) // pieces]} for i in range(pieces)]
        start += n
    return faces


async def plan(bodies, spec=None, at=None):
    store = MeshStore(None, "d", "w")
    parts = [{"id": k, "name": k, "type": "Part", "documentId": "d", "elementId": "e", "partId": k} for k in bodies]
    store._bodies[store._source(parts[0])] = {k: {"id": k, "faces": f} for k, f in bodies.items()}
    definition = {"rootAssembly": {"instances": parts, "occurrences": [
        {"path": [k], "transform": (at or {}).get(k, MOVE)} for k in bodies]}}
    return await plan_hardware(store, definition, spec or {})


def test_holes_are_found_whole_or_split_and_corners_are_not():
    for pieces in (1, 2):
        holes = find_holes(plate(0, 6, [(20, 20, 4.98), (40, 40, 6.53), (45, 15, 28.6)], pieces=pieces))
        assert sorted(round(h["r"] * 2e3, 2) for h in holes) == [4.98, 6.53]
        assert all(h["high"] - h["low"] == pytest.approx(0.006) for h in holes)
    half = plate(0, 6, [(20, 20, 4.98)], pieces=2)
    assert find_holes(half[:-1]) == []  # half a wall is the end of a slot


@pytest.mark.asyncio
async def test_the_posts_of_the_tower_get_the_screws_worked_out_by_hand():
    h = [(20, 20, 4.978), (40, 20, 4.978)]
    out = await plan({"Placa": plate(0, 6.35, h), "Poste": plate(6.35, 31.75, h)})
    assert [(r["screw"], r["nut"], r["quantity"], r["grip_mm"]) for r in out["table"]] == [
        ("parafuso 10-32 x 1-1/2 abaulado", "autotravante", 2, 31.75)]
    assert "rente" in out["table"][0]["flush"]
    assert not out["warnings"] and out["read_first"]["parts"] == {
        "parafuso 10-32 x 1-1/2 abaulado": 2, "porca 10-32 autotravante": 2} and "assemble" not in out


@pytest.mark.asyncio
async def test_little_room_changes_the_side_the_nut_or_gives_up():
    h = [(30, 30, 4.978)]
    pair = {"A": plate(0, 6.35, h), "B": plate(6.35, 12.3, h)}
    above = {**pair, "Teto": plate(17.3, 20, [])}  # 5 mm over B: a head fits there, a lock nut only below
    out = await plan(above)
    assert out["table"][0]["nut"] == "autotravante"
    both = {**above, "Chao": plate(-3.5, -3.4, [])}  # 3.5 mm under A: only the head goes there, so the nut has 5 mm
    out = await plan(both)
    assert (out["table"][0]["nut"], out["table"][0]["screw"]) == ("baixa", "parafuso 10-32 x 5/8 abaulado")
    assert "cabeça em Chao" in out["table"][0]["tight"]
    out = await plan({**both, "Teto": plate(14, 20, [])})
    assert out["screws"] == 0 and "nenhum parafuso" in out["warnings"][0]


@pytest.mark.asyncio
async def test_a_tapped_part_takes_a_short_screw_without_a_nut():
    bodies = {"Placa": plate(0, 6.35, [(30, 30, 4.978)]), "Motor": plate(6.35, 16.35, [(30, 30, 4.04)])}
    out = await plan(bodies)
    assert [(r["screw"], r["nut"]) for r in out["table"]] == [("parafuso 10-32 x 1/2 abaulado", None)]


@pytest.mark.asyncio
async def test_what_does_not_line_up_or_has_no_pair_is_said():
    out = await plan({"A": plate(0, 6, [(20, 20, 4.978), (40, 40, 4.978)]), "B": plate(6, 12, [(20.8, 20, 4.978)])})
    assert out["screws"] == 0 and out["misaligned"] == [{"a": "A", "b": "B", "off_mm": pytest.approx(0.8)}]
    assert sum(out["holes_without_a_pair"].values()) == 3
    out = await plan({"A": plate(0, 6, [(20, 20, 4.978)]), "Travessa": plate(6, 412, [(20, 20, 4.978)])})
    assert "barra roscada" in out["warnings"][0]


@pytest.mark.asyncio
async def test_known_library_parts_come_ready_to_insert_in_any_direction():
    common = {"documentId": "lib", "versionId": "v", "partStudioElementId": "e", "partId": "P", "axis": "z", "seat": "bottom"}
    components.save("parts", "parafuso 10-32 x 3/4 abaulado", {**common, "low": -19.05, "high": 2.565})
    components.save("parts", "porca 10-32 autotravante", {**common, "low": 1.0, "high": 7.0})
    h = [(30, 30, 4.978)]
    right = placement({"plane": "Right"})  # the plates stand up, with their normal along X
    out = await plan({"A": plate(0, 6.35, h), "B": plate(6.35, 12.3, h)}, {"groupWith": "B"}, {"A": right, "B": right})
    screw, nut = out["assemble"]["insert"]
    assert out["assemble"]["groups"][0]["members"] == ["B", screw["key"], nut["key"]]
    tip, head = (apply(placement(screw), (0, 0, z / 1e3)) for z in (-19.05, 2.565))
    assert [p * 1e3 for p in tip] == pytest.approx([19.05, 30, 30]) and [p * 1e3 for p in head] == pytest.approx([-2.565, 30, 30])
    assert [p * 1e3 for p in apply(placement(nut), (0, 0, 0.001))] == pytest.approx([12.3, 30, 30])


@pytest.mark.asyncio
async def test_a_screw_read_with_another_length_is_not_used():
    components.save("parts", "parafuso 10-32 x 3/4 abaulado", {"documentId": "l", "versionId": "v", "partStudioElementId": "e", "partId": "P",
                                                               "axis": "z", "seat": "bottom", "low": -3.175, "high": 2.565})
    h = [(30, 30, 4.978)]
    out = await plan({"A": plate(0, 6.35, h), "B": plate(6.35, 12.3, h)})
    assert "parafuso 10-32 x 3/4 abaulado" in out["read_first"]["parts"] and "assemble" not in out


def test_any_direction_turns_z_the_right_way():
    for d in ((1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, -1), (0.6, 0, -0.8), (2 / 3, -1 / 3, 2 / 3)):
        assert math.dist(apply(placement(hardware._angles(d)), (0, 0, 1)), d) < 1e-6
