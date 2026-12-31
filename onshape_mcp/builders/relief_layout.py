"""Triangular lightening of a plate that already exists in Onshape. Runs offline.

The plate comes from `api.plate_read`: outline, holes and cutouts as they are now, including what
the team drew by hand. One sketch has the tubes, the lines of a grid of triangles and the triangles
that stay full, which are the ones too close to a hole, a cutout or a reserved area. The Part
Lighten feature makes the pockets from it, so what is computed here is only the drawing, the weight
and which triangles are full. Lengths are in mm.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from .chassis_layout import TUBE, _frame_square, _inwards
from .plate import _pair, position
from .plate_layout import (
    DEFAULTS, IN, MATERIALS, THICK_RIB, THIN, THIN_RIB, Pocket, Vec, _crossings, _distance, _draw,
    _inside, _joined, _mm, _place, _point, _polyline, _shift, _text, area, find_pockets,
)

SIDE = "6 in"
LEAST_AREA = 0.6 * IN**2  # smaller pockets are not worth the cut
CLOSE = 1 * IN  # a grid line this near a parallel tube edge would leave slivers
PAST = 0.5 * IN  # a rib goes this much past the outline, to reach the wall at any angle
NAME = "alívio em triângulos"  # how an earlier relief is found again
Rib = Tuple[Vec, Vec]


def _loops(edges: List[Tuple[tuple, bool]]) -> List[List[Tuple[tuple, bool]]]:
    """Chain loose edges (curve, whether it is a line) into closed loops, counterclockwise, the largest first."""
    left, loops = list(edges), []
    while left:
        loop = [left.pop()]
        while math.dist(_point(loop[-1][0], 1), _point(loop[0][0], 0)) > 0.01:
            end = _point(loop[-1][0], 1)
            gap, i, turned = min(((math.dist(_point(c, t), end), i, t) for i, (c, _) in enumerate(left) for t in (0, 1)),
                                 default=(1, 0, 0))
            if gap > 0.01:
                raise ValueError(f"the edges of the plate do not close near ({end[0]:.1f}, {end[1]:.1f})")
            curve, line = left.pop(i)
            loop.append((_reversed(curve) if turned else curve, line))
        if area([c for c, _ in loop]) < 0:
            loop = [(_reversed(c), line) for c, line in reversed(loop)]
        loops.append(loop)
    return sorted(loops, key=lambda lp: -area([c for c, _ in lp]))


def _reversed(c: tuple) -> tuple:
    return ("l", c[2], c[1]) if c[0] == "l" else (*c[:3], c[3] + c[4], -c[4])


def _across(p: Vec, d: Vec, box: Tuple[float, float, float, float]) -> Optional[Rib]:
    """Part inside the box of the line through `p` in the direction `d`."""
    low, high = -math.inf, math.inf
    for k in (0, 1):
        if abs(d[k]) < 1e-9:
            if not box[k] <= p[k] <= box[k + 2]:
                return None
        else:
            a, b = sorted(((box[k] - p[k]) / d[k], (box[k + 2] - p[k]) / d[k]))
            low, high = max(low, a), min(high, b)
    return ((p[0] + d[0] * low, p[1] + d[1] * low), (p[0] + d[0] * high, p[1] + d[1] * high)) if high - low > IN else None


def _grid(side: float, start: Vec, along: str, box: Tuple[float, float, float, float]) -> List[Rib]:
    ribs, step = [], side * math.sqrt(3) / 2
    count = math.ceil(2 * math.hypot(box[2] - box[0], box[3] - box[1]) / step)
    for turn in (0, 60, 120):
        a = math.radians(turn + (90 if along == "y" else 0))
        d = (math.cos(a), math.sin(a))
        ribs += [_across((start[0] - d[1] * step * k, start[1] + d[0] * step * k), d, box) for k in range(-count, count + 1)]
    return [r for r in ribs if r]


def _touches(pocket: List[tuple], shape: List[Vec], loop: List[tuple], wall: float) -> bool:
    """Whether a closed loop is closer than `wall` to the pocket, or one is inside the other."""
    inner = _polyline(loop)
    points = [_point(c, i / n) for c in loop for n in [1 + int(math.dist(_point(c, 0), _point(c, 1)) / 3)] for i in range(n)] + inner
    return (any(_inside(shape, p) or min(_distance(c, p) for c in pocket) < wall for p in points)
            or any(_inside(inner, p) or min(_distance(c, p) for c in loop) < wall for p in shape))


def _pieces(rib: Rib, poly: List[Vec], bands: List[Tuple[str, float, float]]) -> List[Rib]:
    """Parts of a grid line on the plate and between tubes. An end at a tube stays on its edge; the others go past the outline."""
    a, b = rib
    length = math.dist(a, b)
    d = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
    cuts = {0.0: False, length: False}  # distance along the line, whether it is on a tube edge
    for p, q in zip(poly, poly[1:] + poly[:1]):
        for x in _crossings(("l", a, b), ("l", p, q)) if math.dist(p, q) > 1e-6 else ():
            if _distance(("l", p, q), x) < 1e-6:
                cuts[math.dist(a, x)] = False
    for along, at, width in bands:
        k = 1 if along == "x" else 0
        if abs(d[k]) > 1e-6:
            cuts.update({t: True for s in (-1, 1) for t in [(at + s * width / 2 - a[k]) / d[k]] if 0 < t < length})
    out: List[List[float]] = []
    stops = sorted(cuts)
    for s, t in zip(stops, stops[1:]):
        x, y = (a[i] + d[i] * (s + t) / 2 for i in (0, 1))
        if t - s > 1e-6 and _inside(poly, (x, y)) and not any(abs((y if along == "x" else x) - at) < w / 2 for along, at, w in bands):
            if out and out[-1][1] == s:
                out[-1][1] = t
            else:
                out.append([s, t])
    ends = [(s if cuts[s] else s - PAST, t if cuts[t] else t + PAST) for s, t in out if t - s > IN]
    return [tuple((a[0] + d[0] * v, a[1] + d[1] * v) for v in e) for e in ends]


def _core(pocket: Pocket, wall: float) -> List[Vec]:
    """Polygon that, grown by the wall that Part Lighten puts around it, fills the pocket."""
    shape = _polyline([c for c, _ in pocket])
    for inset in (wall - 0.1, 0.6 * wall, 0.3 * wall, 0.15 * wall):
        sides = [c for c, _ in pocket if c[0] == "l"]
        while len(sides) > 2:
            moved = [_shift(c, inset) for c in sides]
            met = [_crossings(p, q) for p, q in zip(moved[-1:] + moved[:-1], moved)]
            if not all(met):
                break
            points = [m[0] for m in met]
            back = [i for i, (p, q, c) in enumerate(zip(points, points[1:] + points[:1], sides))
                    if (q[0] - p[0]) * (c[2][0] - c[1][0]) + (q[1] - p[1]) * (c[2][1] - c[1][1]) <= 0]
            if not back:
                if all(_inside(shape, p) for p in points):
                    return points
                break
            sides.pop(min(back, key=lambda i: math.dist(*sides[i][1:])))
    raise ValueError(f"a small area near ({shape[0][0]:.0f}, {shape[0][1]:.0f}) mm cannot be filled: change `side` a little")


def _inner_point(points: List[Vec]) -> Vec:
    trios = zip(points[-1:] + points[:-1], points, points[1:] + points[:1])
    middles = [tuple(sum(v) / len(c) for v in zip(*c)) for c in (points, *trios)]
    sides = [("l", a, b) for a, b in zip(points, points[1:] + points[:1])]
    return max((m for m in middles if _inside(points, m)), key=lambda m: min(_distance(s, m) for s in sides))


def _sketch(half: Optional[float], box: Tuple[float, ...], tubes: List[Tuple[str, float, float]], ribs: List[Rib], full: List[List[Vec]]):
    """Tubes, ribs and full areas. Returns the sketch, and a point in each tube."""
    entities: List[Dict[str, Any]] = []
    constraints: List[Dict[str, Any]] = []
    spots: List[Vec] = []
    lines: List[Tuple[str, Rib]] = []  # tube edges where other lines can end

    def add(eid: str, a: Vec, b: Vec, *extra: Dict[str, Any]) -> None:
        entities.append({"id": eid, "type": "line", "start": list(a), "end": list(b)})
        constraints.extend(extra)

    def place(point: str, p: Vec, axes: str = "xy") -> None:
        """On a tube edge when it ends at one, and by dimensions from the origin on the other axes."""
        host = next((name for name, line in lines if _distance(("l", *line), p) < 1e-3), None)
        if host:
            constraints.append(_pair("COINCIDENT", point, host))
            (x0, _), (x1, _) = dict(lines)[host]
            axes = axes.replace("x" if abs(x1 - x0) < 1e-6 else "y", "")
        if axes == "xy":
            e, c = _place(point, p, "ext:origin", (0.0, 0.0))
            entities.extend(e)
            constraints.extend(c)
        elif axes:
            v = p["xy".index(axes)]
            if abs(v) > 1e-3:
                constraints.append(position(point, axes, ["ext:origin", _text(v)]))
            else:
                guide = "guia_" + point.replace(".", "_")
                entities.append({"id": guide, "type": "line", "start": [0.0, 0.0], "end": list(p), "construction": True})
                constraints.extend([_pair("COINCIDENT", f"{guide}.start", "ext:origin"), _pair("COINCIDENT", f"{guide}.end", point),
                                    {"type": "VERTICAL" if axes == "x" else "HORIZONTAL", "entity": guide}])

    if half:
        frame, tied = _frame_square(half)
        entities += [{**e, "construction": e["id"].startswith("diagonal")} for e in frame]
        constraints += tied
        n = half - TUBE
        # the side tubes go from end to end, the others between them
        for i, a, b, ends in ((1, (n, -half), (n, half), ("quadro0", "quadro2")), (3, (-n, half), (-n, -half), ("quadro2", "quadro0")),
                              (0, (-n, -n), (n, -n), ("dentro3", "dentro1")), (2, (n, n), (-n, n), ("dentro1", "dentro3"))):
            add(f"dentro{i}", a, b, {"type": "VERTICAL" if i % 2 else "HORIZONTAL", "entity": f"dentro{i}"},
                _inwards(f"dentro{i}.start", f"quadro{i}", TUBE), *(_pair("COINCIDENT", f"dentro{i}.{e}", r) for e, r in zip(("start", "end"), ends)))
            lines.append((f"dentro{i}", (a, b)))
            spots.append(((a[0] + b[0]) / 2 + (0, 1, 0, -1)[i] * TUBE / 2, (a[1] + b[1]) / 2 + (-1, 0, 1, 0)[i] * TUBE / 2))
        limits = (-n, -n, n, n)
    else:
        limits = (box[0] - IN, box[1] - IN, box[2] + IN, box[3] + IN)
        x0, y0, x1, y1 = limits
        corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        for i, (a, b) in enumerate(zip(corners, corners[1:] + corners[:1])):
            add(f"limite{i}", a, b, {"type": "VERTICAL" if i % 2 else "HORIZONTAL", "entity": f"limite{i}"},
                _pair("COINCIDENT", f"limite{i}.end", f"limite{(i + 1) % 4}.start"))
        place("limite0.start", corners[0])
        place("limite2.start", corners[2])
        lines += [(f"limite{i}", (a, b)) for i, (a, b) in enumerate(zip(corners, corners[1:] + corners[:1]))]
    for n, (along, at, width) in enumerate(tubes):
        k = 0 if along == "x" else 1
        stops = sorted({limits[k], limits[k + 2], *(v for a, m, w in tubes[:n] if a != along for v in (m - w / 2, m + w / 2))})
        spans = [(s, t) for s, t in zip(stops, stops[1:]) if not any(a != along and abs((s + t) / 2 - m) < w / 2 for a, m, w in tubes[:n])]
        made = []
        for j, (s, t) in enumerate(spans):
            spots.append(((s + t) / 2, at) if k == 0 else (at, (s + t) / 2))
            for side in (0, 1):
                v = at + (side - 0.5) * width
                a, b = ((s, v), (t, v)) if k == 0 else ((v, s), (v, t))
                eid = f"tubo{n}_{2 * j + side}"
                add(eid, a, b, {"type": "HORIZONTAL" if k == 0 else "VERTICAL", "entity": eid}, position(f"{eid}.start", "yx"[k], ["ext:origin", _text(v)])
                    if abs(v) > 1e-3 else _pair("COINCIDENT", "ext:origin", eid))
                for end, p in (("start", a), ("end", b)):
                    place(f"{eid}.{end}", p, "xy"[k])
                made.append((eid, (a, b)))
        lines += made
    for n, (a, b) in enumerate(ribs):
        add(f"nervura{n}", a, b)
        place(f"nervura{n}.start", a)
        place(f"nervura{n}.end", b)
    lines.clear()  # a full area hangs from the origin only
    for n, points in enumerate(full):
        sides = [f"cheio{n}_{i}" for i in range(len(points))]
        for eid, a, b in zip(sides, points, points[1:] + points[:1]):
            add(eid, a, b)
            place(f"{eid}.start", a)
        constraints += _joined(sides, [("l", a, b) for a, b in zip(points, points[1:] + points[:1])])
    return (entities, constraints), spots


def generate_relief(plate: Dict[str, Any], spec: Dict[str, Any]) -> Dict[str, Any]:
    """Return `steps`, `report` and `png`. `plate` is what `read_plate` returned."""
    thickness = plate["thickness"]
    rib = _mm(spec.get("ribWidth") or (THIN_RIB if thickness < THIN else THICK_RIB))
    side, wall, radius = _mm(spec.get("side") or SIDE), _mm(THICK_RIB), _mm(DEFAULTS["cornerRadius"])
    if side < 2.5 * IN or not 0.1 * IN <= rib <= min(side / 4, wall):
        raise ValueError("`side` must have 2.5 in or more, and `ribWidth` from 0.1 in to 0.25 in")
    outline, *cutouts = _loops(plate["edges"])
    edge = [c for c, _ in outline]
    poly = _polyline(edge)
    xs, ys = zip(*poly)
    box = (min(xs), min(ys), max(xs), max(ys))

    half = _mm(spec["frame"]) / 2 if spec.get("frame") else None
    if half and max(map(abs, box)) > half + 0.01:
        raise ValueError("the plate is larger than the frame")
    bands: List[Tuple[str, float, float]] = []  # direction, middle, width
    if half:
        bands += [(along, at, TUBE) for along in ("x", "y") for at in (TUBE / 2 - half, half - TUBE / 2)]
    tubes = [(t.get("along", "x"), _mm(t["at"]), _mm(t["width"])) for t in spec.get("tubes") or []]
    if any(along not in ("x", "y") or width <= 0 for along, _, width in tubes):
        raise ValueError("tubes: `along` is x or y, and the width must be positive")
    for along, at, width in tubes:
        if any(a == along and abs(at - m) < (width + w) / 2 - 0.01 for a, m, w in bands):
            raise ValueError("2 tubes are in the same place")
        bands.append((along, at, width))
    keep = [[_mm(v) for v in b] for b in spec.get("keep") or []]
    if any(len(b) != 4 or b[0] >= b[2] or b[1] >= b[3] for b in keep):
        raise ValueError("keep: each area is [x min, y min, x max, y max]")

    first = tubes[0] if tubes else ("x", 0.0, 0.0)
    low = first[1] - first[2] / 2
    grid = [r for r in _grid(side, (0.0, low) if first[0] == "x" else (low, 0.0), first[0], box)
            if not any(abs(r[0][k] - r[1][k]) < 1e-6 and abs(r[0][k] - at) < width / 2 + CLOSE
                       for along, at, width in bands for k in [1 if along == "x" else 0])]
    ribs = [piece for r in grid for piece in _pieces(r, poly, bands)]
    walls = [r for along, at, width in bands for s in (-1, 1) for v in [at + s * (width / 2 + wall - rib / 2)]
             for r in [_across((0, v) if along == "x" else (v, 0), (1, 0) if along == "x" else (0, 1), box)] if r]

    obstacles = [[c for c, _ in loop] for loop in cutouts if not _circle(loop)] + [[c] for c, _ in plate["below"]["edges"]]
    reserved = [[("l", a, b) for a, b in zip(p, p[1:] + p[:1])] for x0, y0, x1, y1 in keep for p in [[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]]]
    holes = {(round(c[1][0], 3), round(c[1][1], 3), round(c[2], 3)) for loop in cutouts for c in [_circle(loop)] if c}
    holes |= {tuple(round(v, 3) for v in h) for h in plate["below"]["holes"]}

    pockets: List[Pocket] = []
    full: List[List[Vec]] = []
    busy = 0
    for pocket in find_pockets(edge, [], ribs + walls, rib, wall, radius):
        cs = [c for c, _ in pocket]
        shape = _polyline(cs)
        x, y = (sum(v) / len(shape) for v in zip(*shape))
        if any(abs((y if along == "x" else x) - at) < width / 2 for along, at, width in bands):
            continue
        taken = (any(_inside(shape, (hx, hy)) or min(_distance(c, (hx, hy)) for c in cs) < r + wall + 0.1 for hx, hy, r in holes)
                 or any(_touches(cs, shape, loop, gap) for loops, gap in ((obstacles, wall + 0.1), (reserved, 0.0)) for loop in loops))
        busy += taken
        if taken or area(cs) < LEAST_AREA:
            full.append(_core(pocket, wall))
        else:
            pockets.append(pocket)
    if not pockets:
        raise ValueError("no triangle fits between the holes: use a smaller `side`")

    warnings: List[str] = []
    if len(obstacles) > len(plate["below"]["edges"]):
        warnings.append("A chapa tem recortes que não são furos redondos, e eles foram respeitados. Se são um alívio antigo, apague-o antes.")
    if plate["below"]["names"]:
        warnings.append("Abaixo do alívio na lista de features: " + ", ".join(plate["below"]["names"])
                        + ". Arraste para cima do alívio, para o furo ganhar parede.")
    if not bands:
        warnings.append("Nenhum tubo informado: só os triângulos com furo ficaram cheios.")

    old = plate["relief"]
    sketch, spots = _sketch(half, box, tubes, ribs, full)
    spots += map(_inner_point, full)
    removed = sum(area([c for c, _ in p]) for p in pockets) * thickness
    steps: List[Dict[str, Any]] = [
        {"key": "relief_sketch", "name": f"{plate['name']}: desenho do {NAME}", "plane": "Top", "sketch": sketch, "replace": old["sketch"]},
        {"key": "relief", "name": f"{plate['name']}: {NAME}", "lighten": "relief_sketch", "plate": "plate", "replace": old["cut"],
         "options": {"wall": wall, "rib": rib, "radius": radius, "spots": spots,
                     "ribs": [e["id"] for e in sketch[0] if e["id"].startswith("nervura")],
                     "not_ribs": [e["id"] for e in sketch[0] if not e["id"].startswith("nervura") and not e.get("construction")]}}]
    if not plate["below"]["names"] and not obstacles:  # their walls are not computed
        steps[-1]["volume"] = plate["volume"] - removed
    density = MATERIALS["6061"][1] / 1000
    marks = {f"{x} {y} {r}": {"at": (x, y), "d": 2 * r, "reach": r, "label": ""} for x, y, r in holes}
    boxes = [(box[0], at - w / 2, box[2], at + w / 2) if along == "x" else (at - w / 2, box[1], at + w / 2, box[3]) for along, at, w in bands]
    return {
        "steps": steps, "png": _draw(poly, pockets, marks, boxes + [tuple(b) for b in keep]), "holes": sorted(holes),
        "report": {
            "mass_g": round((plate["volume"] - removed) * density, 1), "mass_without_pockets_g": round(plate["volume"] * density, 1),
            "material": MATERIALS["6061"][0], "thickness_mm": round(thickness, 3), "holes": len(holes), "pockets": len(pockets),
            "triangles_left_full": busy, "ribs": len(ribs), "sketch_constraints": len(sketch[1]), "replaces_old_relief": bool(old["cut"]),
            "calls_to_create": len(steps) + 3, "warnings": warnings,
            "not_checked": "strength, what each hole holds, protection of what is above the plate",
        },
    }


def _circle(loop: List[Tuple[tuple, bool]]) -> Optional[tuple]:
    """The curve of a loop that is one full circle, even when split in arcs."""
    first = loop[0][0]
    same = all(c[0] == "c" and math.dist(c[1], first[1]) < 0.005 and abs(c[2] - first[2]) < 0.005 for c, _ in loop)
    return first if first[0] == "c" and same else None
