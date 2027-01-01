"""Design the bottom plate of a square swerve chassis with SDS MK4i modules. Runs offline.

The robot center is on the origin of the Top plane. The outline hangs from a construction square,
the frame, that has one dimension. Every row of holes is one hole and a pattern, so the sketches
stay light and the number of holes is a field of the pattern. Lengths are in mm.

Corner sizes were measured on the 2813 plate and checked against the MK4i drawing (am-4756):
the module ends 7.48 in from the frame edge and its tube holes are 0.5 in from it.
"""

from __future__ import annotations

import io
import math
import re
from typing import Any, Dict, List, Tuple

from PIL import Image, ImageDraw, ImageFont

from ..lang import say
from ..analysis.swerve import TUBE_START, chassis_tubes, cut_list, _SWING, _WHEEL
from .plate import _loop_corners, _pair, _sized, position
from .plate_layout import (
    IN, MATERIALS, Vec, _distance, _entity, _hole_places, _inside, _joined, _mm, _place, _polyline, _text, area,
)

GAP = 0.02 * IN  # frame edge to plate edge
CUT = 8 * IN  # frame edge to the start of the corner cut
CHAMFER = 11 * IN  # the 45 degree side crosses x + y = this, from the frame corner
RADIUS = 0.25 * IN
LINE = 0.5 * IN  # frame edge to the middle of a 1 in tube
PITCH, HOLE = 0.5 * IN, 0.196 * IN
EDGE_END, TUBE_END = 8.5 * IN, 2.5 * IN  # least from the frame edge to the first hole of a row
TUBE = 1 * IN  # width of the frame tubes
ROWS = {1: (0.0,), 2: (-0.5, 0.5)}  # rows of a cross tube by its width, inches from its middle
WALL = 0.25 * IN


def _outline(half: float) -> List[tuple]:
    """Arc and line in turns, counterclockwise from the bottom of the right side."""
    h, n, q = half - GAP, half - CUT, 2 * half - CHAMFER - (half - CUT)
    corner = [(h, -n), (h, n), (q, n), (n, q)]  # right side, then the cut of the top right corner
    points = [p for turn in range(4) for p in [_turn(v, turn) for v in corner]]
    edge, ends = [], []
    for i, p in enumerate(points):
        a, b = points[i - 1], points[(i + 1) % len(points)]
        u, v = [((c[0] - p[0]) / math.dist(c, p), (c[1] - p[1]) / math.dist(c, p)) for c in (a, b)]
        turn = math.pi - math.acos(max(-1.0, min(1.0, u[0] * v[0] + u[1] * v[1])))
        turn = math.copysign(turn, u[1] * v[0] - u[0] * v[1])
        back = RADIUS * math.tan(abs(turn) / 2)
        start, end = [(p[0] + back * w[0], p[1] + back * w[1]) for w in (u, v)]
        side = math.copysign(1, turn)
        center = (start[0] + side * u[1] * RADIUS, start[1] - side * u[0] * RADIUS)
        ends.append((start, end, ("c", center, RADIUS, math.atan2(start[1] - center[1], start[0] - center[0]), turn)))
    for (_, a, arc), (b, _, _) in zip(ends, ends[1:] + ends[:1]):
        edge += [arc, ("l", a, b)]
    return edge


def _turn(p: Vec, quarters: int) -> Vec:
    for _ in range(quarters):
        p = (-p[1], p[0])
    return p


def _frame_square(half: float):
    """Construction square centered on the origin: both halves of its diagonal are equal and parallel."""
    corners = [(-half, -half), (half, -half), (half, half), (-half, half)]
    sides = [f"quadro{i}" for i in range(4)]
    lines = [*zip(sides, corners, corners[1:] + corners[:1]), ("diagonal0", corners[0], (0.0, 0.0)), ("diagonal1", (0.0, 0.0), corners[2])]
    entities = [{"id": i, "type": "line", "start": list(a), "end": list(b), "construction": True} for i, a, b in lines]
    constraints = _loop_corners(sides) + [{"type": t, "entity": s} for s, t in zip(sides, ("HORIZONTAL", "VERTICAL") * 2)]
    constraints += [_pair("COINCIDENT", "diagonal0.start", "quadro0.start"), _pair("COINCIDENT", "diagonal0.end", "ext:origin"),
                    _pair("COINCIDENT", "diagonal1.start", "ext:origin"), _pair("COINCIDENT", "diagonal1.end", "quadro2.start"),
                    _pair("EQUAL", "diagonal0", "diagonal1"), _pair("PARALLEL", "diagonal0", "diagonal1"),
                    _pair("EQUAL", "quadro0", "quadro1"),
                    _pair("HORIZONTAL_DISTANCE", "quadro0.start", "quadro0.end", value=_text(2 * half), signed=True)]
    return entities, constraints


def _inwards(point: str, side: str, distance: float) -> Dict[str, Any]:
    """The frame runs counterclockwise: its inside is on the left of each side."""
    return _pair("DISTANCE", point, side, value=_text(distance), side="LEFT")


def _base_sketch(half: float, edge: List[tuple], holes: Dict[str, Dict[str, Any]]):
    entities, constraints = _frame_square(half)
    names = [f"canto{i // 2}" if c[0] == "c" else f"borda{i // 2}" for i, c in enumerate(edge)]
    entities += [_entity(n, c) for n, c in zip(names, edge)]
    constraints += _joined(names, edge)
    constraints += [_pair("TANGENT", a, b) for a, b in zip(names, names[1:] + names[:1])]
    constraints += _sized("RADIUS", [(n, _text(RADIUS)) for n in names[::2]])
    # each quarter turn has 4 sides: outer side, cut, 45 degrees, cut
    for turn in range(4):
        outer, first, slope, second = (f"borda{4 * turn + i}" for i in range(4))
        flat, upright = ("VERTICAL", "HORIZONTAL") if turn % 2 == 0 else ("HORIZONTAL", "VERTICAL")
        constraints += [{"type": flat, "entity": outer}, {"type": upright, "entity": first}, {"type": flat, "entity": second},
                        _pair("PERPENDICULAR" if turn % 2 == 0 else "PARALLEL", "diagonal0", slope),
                        _inwards(f"{outer}.start", f"quadro{(turn + 1) % 4}", GAP),
                        _inwards(f"{first}.start", f"quadro{(turn + 2) % 4}", CUT),
                        # in line with the cut of the corner before it
                        _pair("COINCIDENT", f"{second}.start", f"borda{(4 * turn - 3) % 16}"),
                        _pair("DISTANCE", f"quadro{(turn + 2) % 4}.start", slope, value=_text(CHAMFER / math.sqrt(2)), side="RIGHT")]
    entities += [{"id": i, "type": "circle", "center": list(h["at"]), "radius": h["d"] / 2} for i, h in holes.items()]
    constraints += _sized("DIAMETER", [(i, _text(h["d"])) for i, h in holes.items()])
    for place in _hole_places(holes):
        e, c = _place(*place)
        entities += e
        constraints += c
    return entities, constraints


def _row_sketch(seeds: List[Tuple[Vec, bool]], half: float, along: str, diameter: float):
    """First hole of each row. A row (position, whether it is on a frame tube) runs along x or y."""
    entities, constraints = [], _sized("DIAMETER", [(f"furo{i}", _text(diameter)) for i in range(len(seeds))])
    axis = 0 if along == "x" else 1
    first, near, far = ("quadro3", "quadro0", "quadro2") if along == "x" else ("quadro0", "quadro3", "quadro1")
    for i, (p, on_frame) in enumerate(seeds):
        center, across = f"furo{i}.center", p[1 - axis]
        entities.append({"id": f"furo{i}", "type": "circle", "center": list(p), "radius": diameter / 2})
        constraints.append(_inwards(center, f"ext:base_sketch/{first}", half + p[axis]))
        if on_frame:
            constraints.append(_inwards(center, f"ext:base_sketch/{near if across < 0 else far}", LINE))
        elif abs(across) < 1e-3:
            entities.append({"id": f"guia{i}", "type": "line", "start": [0.0, 0.0], "end": list(p), "construction": True})
            constraints += [_pair("COINCIDENT", f"guia{i}.start", "ext:origin"), _pair("COINCIDENT", f"guia{i}.end", center),
                            {"type": "HORIZONTAL" if along == "x" else "VERTICAL", "entity": f"guia{i}"}]
        else:
            constraints.append(position(center, "xy"[1 - axis], ["ext:origin", _text(across)]))
    return entities, constraints


def generate_chassis_plate(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Return `steps` (features to create, in order), `report` and `png`."""
    name, frame, thickness = spec["name"], _mm(spec["frame"]), _mm(spec["thickness"])
    half = frame / 2
    if frame < 20 * IN or thickness <= 0:
        raise ValueError("the frame must have 20 in or more, and the thickness must be positive")
    edge = _outline(half)
    poly = _polyline(edge)
    warnings: List[str] = []

    def reach(end: float) -> int:
        """Holes on each side of the middle one."""
        return math.floor((half - end) / PITCH + 1e-6)

    rows: Dict[str, Dict[str, Any]] = {  # key: title, direction, holes on each side, seeds
        f"edge_{along}": {"title": title, "along": along, "each": reach(EDGE_END), "across": [LINE - half, half - LINE], "frame": True}
        for along, title in (("x", say("front and back edges", "bordas de cima e de baixo")), ("y", say("side edges", "bordas dos lados")))}
    end = half - TUBE_START  # the wheel turns in the corner: no tube there
    bands = [(say("frame tube", "tubo do quadro"), (-end, y, end, y + TUBE)) for y in (-half, half - TUBE)]
    bands += [(say("frame tube", "tubo do quadro"), (x, -end, x + TUBE, end)) for x in (-half, half - TUBE)]
    for n, tube in enumerate(spec.get("tubes") or [], 1):
        along, at, width = tube.get("along", "x"), _mm(tube["at"]), _mm(tube["width"])
        if along not in ("x", "y"):
            raise ValueError(f"tube {n}: `along` is x or y")
        default = ROWS.get(round(width / IN, 3))
        if not tube.get("rows") and default is None:
            raise ValueError(f"tube {n}: pass `rows`, there is a default only for tubes 1 and 2 in wide")
        across = [_mm(r) for r in tube["rows"]] if tube.get("rows") else [r * IN for r in default]
        if max(map(abs, across)) + HOLE / 2 >= width / 2:
            raise ValueError(f"tube {n}: a row is outside the tube")
        if abs(at) + width / 2 > half - CUT + 0.01:
            raise ValueError(f"tube {n} goes past the corner cut: it must stay within {(half - CUT) / IN:.2f} in of the middle")
        row = rows.setdefault(f"tube_{along}", {"title": say(f"tubes along {along.upper()}", f"tubos ao longo de {along.upper()}"), "along": along,
                                                "each": reach(TUBE_END), "across": [], "frame": False})
        row["across"] += [at + r for r in across]
        inner = half - TUBE
        box = (-inner, at - width / 2, inner, at + width / 2)
        box = box if along == "x" else (box[1], box[0], box[3], box[2])
        if any(b[1] == box or max(b[1][0], box[0]) < min(b[1][2], box[2]) - 0.01 and max(b[1][1], box[1]) < min(b[1][3], box[3]) - 0.01
               for b in bands):
            raise ValueError(f"tube {n} is in the place of another one")
        bands.append((say(f"cross tube {n}", f"tubo atravessado {n}"), box))

    holes: List[Tuple[str, Vec, float]] = []  # what it is, center, radius
    for row in rows.values():
        points = [(i * PITCH, a) for a in row["across"] for i in range(-row["each"], row["each"] + 1)]
        holes += [(row["title"], p if row["along"] == "x" else p[::-1], HOLE / 2) for p in points]
    center: Dict[str, Dict[str, Any]] = {}
    for g in spec.get("holes") or []:
        gid, d = str(g["id"]), _mm(g["diameter"])
        if not re.fullmatch(r"[A-Z]+", gid) or f"{gid}1" in center or d <= 0:
            raise ValueError(f"hole group {gid!r}: the id must be different capital letters, and the diameter positive")
        for i, (x, y) in enumerate(g["at"], 1):
            center[f"{gid}{i}"] = {"at": (_mm(x), _mm(y)), "d": d, "first": f"{gid}1"}
    for key, h in center.items():
        p, r = h["at"], h["d"] / 2
        gap = min(_distance(c, p) for c in edge) - r
        if not _inside(poly, p) or gap <= 0:
            raise ValueError(f"hole {key} is outside the plate or crosses its edge")
        for what, q, other in holes:
            if math.dist(p, q) <= r + other:
                raise ValueError(f"hole {key} touches a hole of: {what}, at ({q[0]:.2f}, {q[1]:.2f}) mm")
        holes.append((key, p, r))
        if gap < WALL - 0.01:
            warnings.append(say(f"Hole {key}: {gap:.2f} mm to the edge, less than {WALL:.2f} mm.", f"Furo {key}: {gap:.2f} mm até a borda, menos que {WALL:.2f} mm."))
        for what, (x0, y0, x1, y1) in bands:
            if x0 - r < p[0] < x1 + r and y0 - r < p[1] < y1 + r:
                warnings.append(say(f"Hole {key} falls on: {what}.", f"Furo {key} cai em cima de: {what}."))
                break
    if len(rows) > 2:
        warnings.append(say("The cross tubes need holes in the same rows as the plate.", "Os tubos atravessados precisam ter furos nas mesmas fileiras da chapa."))

    frame_set = chassis_tubes(spec["frame"], spec.get("tubes") or [], spec.get("wall", "0.125 in"), say(f"{name}: tubes", f"{name}: tubos"))
    volume = (area(edge) - sum(math.pi * r * r for _, _, r in holes)) * thickness
    steps: List[Dict[str, Any]] = [
        {"key": "base_sketch", "name": say(f"{name}: outline and middle holes", f"{name}: contorno e furos do meio"), "plane": "Top", "sketch": _base_sketch(half, edge, center)},
        {"key": "plate", "name": name, "extrude": "base_sketch", "depth": _text(thickness)}]
    for key, row in rows.items():
        start = -row["each"] * PITCH
        seeds = [((start, a) if row["along"] == "x" else (a, start), row["frame"]) for a in row["across"]]
        steps += [{"key": f"{key}_sketch", "name": say(f"{name}: first hole, {row['title']}", f"{name}: primeiro furo, {row['title']}"), "plane": "Top",
                   "sketch": _row_sketch(seeds, half, row["along"], HOLE)},
                  {"key": f"{key}_cut", "name": say(f"{name}: cut, {row['title']}", f"{name}: corte, {row['title']}"), "extrude": f"{key}_sketch", "cut": ["plate"]},
                  {"key": f"{key}_pattern", "name": say(f"{name}: pattern, {row['title']}", f"{name}: repetição, {row['title']}"), "pattern": f"{key}_cut",
                   "direction": f"ext:base_sketch/quadro{0 if row['along'] == 'x' else 1}", "distance": _text(PITCH),
                   "count": 2 * row["each"] + 1}]
    steps[-1]["volume"] = volume
    return {
        "steps": steps, "png": _draw(half, poly, holes, bands),
        "report": {
            "volume_mm3": round(volume, 1), "mass_g": round(volume * MATERIALS["6061"][1] / 1000, 1), "material": MATERIALS["6061"][0],
            "size_mm": [round(frame - 2 * GAP, 2)] * 2 + [round(thickness, 3)],
            "holes": {"center": len(center), **{r["title"]: len(r["across"]) * (2 * r["each"] + 1) for r in rows.values()}},
            "wheel_to_wheel_mm": round(frame - 2 * 2.625 * IN, 2), "calls": len(steps) + 2, "warnings": warnings,
            "cut_list": cut_list(frame_set), "tubes_set": frame_set,
            "not_checked": "strength, tubes and their cut, bumper, what each hole of the middle holds",
        },
    }


def _draw(half: float, poly: List[Vec], holes: List[Tuple[str, Vec, float]], bands: List[tuple]) -> bytes:
    """Plate seen from above, with the tubes in outline."""
    pad, scale = 40, 1320 / (2 * half)
    image = Image.new("RGB", (1400, 1400), "white")
    pen, font = ImageDraw.Draw(image), ImageFont.load_default(18)

    def px(p: Vec) -> Vec:
        return pad + (p[0] + half) * scale, pad + (half - p[1]) * scale

    pen.polygon([px(p) for p in poly], fill="#c9d3e0", outline="#1f2937", width=2)
    for _, (x0, y0, x1, y1) in bands:
        pen.rectangle([*px((x0, y1)), *px((x1, y0))], outline="#d97706", width=2)
    for sx, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
        (x, y), r = px((sx * (half - _WHEEL * IN), sy * (half - _WHEEL * IN))), _SWING * IN * scale
        pen.ellipse([x - r, y - r, x + r, y + r], outline="#b91c1c", width=3)
    for what, p, r in holes:
        x, y = px(p)
        pen.ellipse([x - r * scale, y - r * scale, x + r * scale, y + r * scale], fill="white", outline="#1f2937", width=2)
        if re.fullmatch(r"[A-Z]+\d+", what):
            pen.text((x + r * scale + 3, y), what, fill="#b91c1c", font=font, anchor="lm")
    pen.text((pad, 10), say(f"frame {2 * half:.1f} mm; orange: tubes; red: swing of the wheels", f"quadro {2 * half:.1f} mm; em laranja, os tubos; em vermelho, o giro das rodas"), fill="#b91c1c", font=font)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()
