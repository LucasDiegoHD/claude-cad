"""The space an SDS MK4i takes in each corner of a swerve frame, and the parts that enter it. Runs offline.

Sizes in inches from the FRCDesign app, block MK4i (MIT license), and the AndyMark drawing am-4756. A point is given by
its distance from the two outer sides of the frame; heights are from the floor. The robot center is on the origin.
"""

from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

from ..builders.plate_layout import IN, _mm
from .collision import IDENTITY, Mesh, overlap, world_box
from .plan_check import PLANES, _circle, prism, slab_meshes

TUBE_START = 4.25 * IN  # the plate fills the corner up to 4.1875, and the wheel turns inside the band of the tube up to 4.09
TUBE_BOTTOM, TUBE_TOP = 1.75 * IN, 3.75 * IN
SCREWS = [4.5 * IN, 5.5 * IN, 6.5 * IN]  # of the module, through the middle of the tube
_WHEEL, _SWING, _BEARING = 2.625, 2.1875, 1.9258
_LEG, _STEP = 6.6875, 4.1875
# motors and housing: nothing of the module passes x + y = 10.21
_BODY = [(1, 1), (7.48, 1), (7.48, 2.73), (2.73, 7.48), (1, 7.48)]


def _leg(length: float) -> List[Tuple[float, float]]:
    return [(0, 0), (length, 0), (length, 1), (1, 1), (1, length), (0, length)]


def _solids() -> List[Tuple[str, float, float, List[Tuple[float, float]]]]:
    def disc(radius: float) -> List[Tuple[float, float]]:
        return [(x / IN, y / IN) for x, y in _circle((_WHEEL * IN, _WHEEL * IN), 2 * radius * IN)]

    return [("giro da roda", 0, 3.75, disc(_SWING)), ("anel do giro", 3.75, 4.61, disc(_BEARING)),
            ("motores e caixa", 1.4375, 6.81, _BODY), ("placa de baixo", 1.4375, 1.75, _leg(_LEG)),
            ("encaixe da placa no canto", 3.625, 3.75, _leg(_STEP)), ("placa de cima", 3.75, 3.9375, _leg(_LEG))]


def swerve_solids(spec: Dict[str, Any]) -> List[Tuple[str, Mesh]]:
    """The 4 modules of `frame`. `ground`: height of the floor in the model, default 0."""
    half, ground = _mm(spec["frame"]) / 2, _mm(spec.get("ground", 0))
    if half < 10 * IN:
        raise ValueError("the frame must have 20 in or more")
    out = []
    for corner, sx, sy in (("frente direita", 1, 1), ("frente esquerda", -1, 1), ("trás esquerda", -1, -1), ("trás direita", 1, -1)):
        for what, low, high, outline in _solids():
            points = [(sx * (half - u * IN), sy * (half - v * IN)) for u, v in outline]
            out.append((f"swerve {corner}: {what}", prism(ground + low * IN, ground + high * IN, points)))
    return out


def swerve_hits(parts: Sequence[Dict[str, Any]], plane: str, spec: Dict[str, Any], tol: float = 3e-4) -> List[str]:
    """Parts of a generator that enter a module, deeper than `tol` meters."""
    zones = [(name, mesh, world_box(mesh, IDENTITY)) for name, mesh in swerve_solids(spec)]
    found: Dict[Tuple[str, str], None] = {}
    for part in parts:
        for mesh in slab_meshes(part["slabs"]):
            box = world_box(mesh, PLANES[plane])
            for name, zone, limits in zones:
                if (part["name"], name) in found or any(
                        min(box[1][k], limits[1][k]) - max(box[0][k], limits[0][k]) <= tol for k in range(3)):
                    continue
                if overlap(mesh, PLANES[plane], zone, IDENTITY, tol)[0]:
                    found[part["name"], name] = None
    return [f"{a} entra no {b}" for a, b in found]


def chassis_tubes(frame: Any, tubes: Sequence[Dict[str, Any]] = (), wall: Any = "0.125 in", name: str = "Quadro") -> Dict[str, Any]:
    """Input of generate_set for the tubes of a square frame, each one with the length that fits. `tubes`: cross tubes."""
    size = _mm(frame)
    half, length = size / 2, size - 2 * TUBE_START
    line, along = half - 0.5 * IN, [s * (half - v) for s in (-1, 1) for v in SCREWS]
    common = {"width": "1 in", "height": "2 in", "wall": wall, "z": TUBE_BOTTOM}
    holes, out = [], []
    for gid, title, axis, side in (("A", "traseiro", "x", -1), ("B", "dianteiro", "x", 1), ("C", "esquerdo", "y", -1), ("D", "direito", "y", 1)):
        corner = [-length / 2, min(side * half, side * (half - IN))]
        holes.append({"id": gid, "diameter": "0.177 in", "at": [[a, side * line] if axis == "x" else [side * line, a] for a in along]})
        out.append({"name": f"Tubo {title}", "along": axis, "at": corner if axis == "x" else corner[::-1], "length": length, "holes": [gid], **common})
    for n, tube in enumerate(tubes, 1):
        axis, width, at = tube.get("along", "x"), _mm(tube["width"]), _mm(tube["at"])
        corner = [-(half - IN), at - width / 2]
        out.append({"name": f"Travessa {n}", "along": axis, "at": corner if axis == "x" else corner[::-1], "length": size - 2 * IN,
                    "width": width, "height": tube.get("height", "1 in"), "wall": wall, "z": TUBE_BOTTOM})
    return {"name": name, "plane": "Top", "swerve": {"frame": frame}, "holes": holes, "tubes": out}


def cut_list(spec: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Lengths to cut, from `chassis_tubes`."""
    rows: Dict[float, Dict[str, Any]] = {}
    for t in spec["tubes"]:
        kind, size = "tubo do quadro" if "holes" in t else "travessa", round(_mm(t["length"]), 2)
        row = rows.setdefault(size, {"what": kind, "length_mm": size, "length_in": round(size / IN, 3), "quantity": 0})
        row["quantity"] += 1
    return list(rows.values())


