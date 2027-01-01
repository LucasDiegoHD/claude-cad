"""What enters an MK4i is refused, and the frame tubes stop before it."""

import json

import pytest

from onshape_mcp import server
from onshape_mcp.analysis.collision import IDENTITY, MeshStore, overlap
from onshape_mcp.analysis.plan_check import check_plan, prism
from onshape_mcp.analysis.swerve import swerve_solids
from onshape_mcp.builders.chassis_layout import _outline, generate_chassis_plate
from onshape_mcp.builders.plate_layout import _polyline
from onshape_mcp.builders.set_layout import generate_set
from onshape_mcp.builders.tube_layout import odd_section

FRAME = {"frame": "27 in"}
BEAM = {"name": "Tubo", "width": "1 in", "height": "2 in", "wall": "0.125 in", "z": "1.75 in"}


def _old_frame(**swerve):  # the tubes of the first robot: 25 in, from side to side
    return {"name": "Q", "holes": [{"id": "A", "diameter": 5, "at": [[0, -330.2]]}], **swerve, "tubes": [
        {**BEAM, "at": [-317.5, -342.9], "length": "25 in", "holes": ["A"]}, {**BEAM, "name": "Outro", "at": [-317.5, 317.5], "length": "25 in"}]}


def test_a_tube_that_reaches_the_corner_is_refused():
    assert not generate_set(_old_frame())["report"]["swerve_checked"]
    with pytest.raises(ValueError, match="inside the swerve: Tubo entra no swerve trás .*giro da roda"):
        generate_set(_old_frame(swerve=FRAME))


@pytest.mark.parametrize("at, z, what", [
    ([-341, 200], 96, "placa de cima"), ([-330, 250], 38, "placa de baixo"), ([-250, 250], 120, "caixa"), ([-285, 270], 155, "encoder")])
def test_each_structural_part_of_the_module_is_refused(at, z, what):
    post = {"name": "Poste", "width": 20, "height": 20, "wall": 2, "along": "z", "length": 4, "at": at, "z": z}
    far = {"name": "Base", "width": 20, "height": 20, "wall": 2, "along": "x", "length": 100, "at": [0, 0], "z": 200, "holes": ["A"]}
    with pytest.raises(ValueError, match=f"Poste entra no swerve frente esquerda: {what}"):
        generate_set({"name": "Q", "holes": [{"id": "A", "diameter": 5, "at": [[50, 10]]}], "tubes": [far, post], "swerve": FRAME})


def test_the_motor_is_only_a_warning():
    post = {"name": "Poste", "width": 20, "height": 20, "wall": 2, "along": "z", "length": 20, "at": [-190, 276], "z": 60}
    far = {"name": "Base", "width": 20, "height": 20, "wall": 2, "along": "x", "length": 100, "at": [0, 0], "z": 200, "holes": ["A"]}
    out = generate_set({"name": "Q", "holes": [{"id": "A", "diameter": 5, "at": [[50, 10]]}], "tubes": [far, post], "swerve": FRAME})
    assert any("frente esquerda: motor" in w for w in out["report"]["warnings"])


@pytest.mark.parametrize("frame, length", [("27 in", 18.5), ("30 in", 21.5), ("24 in", 15.5)])
def test_the_chassis_gives_tubes_that_fit_any_frame(frame, length):
    out = generate_chassis_plate({"name": "Chapa", "frame": frame, "thickness": 4, "tubes": [{"at": 0, "width": "2 in"}]})["report"]
    assert [(r["length_in"], r["quantity"]) for r in out["cut_list"]] == [(length, 4), (pytest.approx(length + 6.5), 1)]
    made = generate_set(json.loads(json.dumps(out["tubes_set"])))["report"]
    assert made["swerve_checked"] and made["bodies"] == 5 and not any("swerve" in w for w in made["warnings"])


@pytest.mark.parametrize("half", [254.0, 342.9, 400.0])
def test_our_bottom_plate_clears_the_modules(half):
    plate = prism(40.45, 44.45, _polyline(_outline(half)))
    assert not any(overlap(plate, IDENTITY, m, IDENTITY, 1e-4)[0] for _, m in swerve_solids({"frame": 2 * half}))


@pytest.mark.asyncio
async def test_a_square_floor_plate_hits_the_four_wheels():
    store = MeshStore(None, "d", "w")
    floor = {"name": "Assoalho", "rect": [-330, -330, 330, 330], "z": [40, 44]}
    out = await check_plan(store, None, {"solids": [floor], "swerve": FRAME})
    assert sum("giro da roda" in o["b"] for o in out["overlaps"]) == 4
    small = {**floor, "rect": [-150, -330, 150, 330]}
    assert (await check_plan(store, None, {"solids": [small], "swerve": FRAME}))["clear"]


@pytest.mark.asyncio
async def test_the_tool_answers_with_the_check():
    args = {"solids": [{"name": "Assoalho", "rect": [-330, -330, 330, 330], "z": [40, 44]}], "swerve": FRAME}
    assert "giro da roda" in (await server.dispatch("check_plan", args))[0].text


def test_a_section_that_is_not_common_is_said():
    assert odd_section(50.8, 25.4, 3.175) == [] and odd_section(25.4, 76.2, 1.5875) == []
    assert "não é medida comum" in odd_section(45, 25.4, 3.175)[0] and odd_section(50.8, 25.4, 5)


@pytest.mark.parametrize("box, z", [  # from robots that competed, in inches: 1778 in 2025 and 1678 in 2023
    ([-10.25, 13.5, 10.25, 14.5], [0.75, 2.75]), ([7, 1.25, 7.125, 13.27], [6.12, 8.25]), ([-7.29, 12, -6.29, 13], [4, 10.92])])
def test_parts_of_real_robots_are_not_accused(box, z):
    x0, y0, x1, y1 = (v * 25.4 for v in box)
    part = prism(z[0] * 25.4, z[1] * 25.4, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    half = 14.5 if abs(box[3]) > 13.2 else 13
    assert not any(overlap(part, IDENTITY, m, IDENTITY, 5e-4)[0] for _, m in swerve_solids({"frame": f"{2 * half} in", "tubeHeight": "3 in" if half > 14 else "2 in"}))


@pytest.mark.parametrize("length, gap", [(374.6, 0), (371.6, 3), (300, None)])
def test_each_end_of_a_tube_says_what_it_meets(length, gap):
    side = {**BEAM, "along": "y", "length": 300}
    made = generate_set({"name": "Q", "holes": [{"id": "A", "diameter": 5, "at": [[12.7, 20]]}], "tubes": [
        {**side, "name": "Lado", "at": [0, 0], "holes": ["A"]}, {**side, "name": "Outro", "at": [400, 0]},
        {**BEAM, "name": "Travessa", "at": [25.4, 100], "length": length}]})["report"]
    near, far = made["tube_ends"]["Travessa"]
    assert near == {"end": "-x", "to": "Lado", "gap_mm": 0}
    assert far["to"] == (None if gap is None else "Outro") and far.get("gap_mm") == (gap if not gap else pytest.approx(gap, abs=0.3))
    assert any("Confira o comprimento" in w for w in made["warnings"]) == bool(gap)
