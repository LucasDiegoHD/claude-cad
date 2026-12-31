"""Triangular lightening pockets for a plate that already exists in Onshape. Runs offline.

The plate comes from `api.plate_read`: outline, holes and cutouts as they are now, including what
the team drew by hand. A grid of equilateral triangles covers it; a triangle that comes too close
to a hole, a cutout or a reserved area stays full. Lines of the outline and of the tubes become
ribs too, so every pocket hangs from construction lines of its own sketch. Lengths are in mm.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from .chassis_layout import TUBE
from .plate_layout import (
    DEFAULTS, IN, MATERIALS, ORIGIN, SCREW, SCREW_WALL, THICK_RIB, THIN, THIN_RIB, Pocket, Vec, _crossings, _distance, _draw,
    _inside, _mm, _pocket_sketch, _point, _polyline, _tangent, _text, area, find_pockets, thin_wall,
)

SIDE = "6 in"
LEAST_AREA = 0.6 * IN**2  # smaller pockets are not worth the cut
CLOSE = 1 * IN  # a grid line this near a parallel tube edge would leave slivers
MOST_CURVES = 48  # a sketch of 176 took Onshape more than 30 s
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


def _outline_ribs(loop: List[Tuple[tuple, bool]], inset: float) -> List[Rib]:
    """Each line of the outline moved inwards, up to where it meets the next one."""
    lines = []
    for c, line in loop:
        if line:
            (tx, ty), (a, b) = _tangent(c, 0), c[1:]
            lines.append(("l", (a[0] - ty * inset, a[1] + tx * inset), (b[0] - ty * inset, b[1] + tx * inset)))
    meets = []
    for one, two in zip(lines, lines[1:] + lines[:1]):
        cross = _crossings(one, two)
        meets.append(cross[0] if cross and math.dist(cross[0], one[2]) < 2 * IN and math.dist(cross[0], two[1]) < 2 * IN else None)
    return [(before or c[1], after or c[2]) for c, before, after in zip(lines, meets[-1:] + meets[:-1], meets)]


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


def _apart(one: Rib, two: Rib) -> float:
    """Distance between 2 parallel ribs; infinite when they are not parallel."""
    d, e = _tangent(("l", *one), 0), _tangent(("l", *two), 0)
    if abs(d[0] * e[1] - d[1] * e[0]) > 1e-4:
        return math.inf
    return abs((two[0][0] - one[0][0]) * d[1] - (two[0][1] - one[0][1]) * d[0])


def _joined_ribs(ribs: List[Rib]) -> List[Rib]:
    """One rib for the ones on the same line that touch: a pocket side cannot pass from one to the other."""
    out: List[Rib] = []
    for rib in ribs:
        same = next((i for i, r in enumerate(out) if _apart(r, rib) < 0.05 and
                     min(_distance(("l", *one), p) for one, two in ((r, rib), (rib, r)) for p in two) < CLOSE), None)
        if same is None:
            out.append(rib)
        else:
            points = [*out[same], *rib]
            out[same] = max(((a, b) for a in points for b in points), key=lambda r: math.dist(*r))
    return out


def _touches(pocket: List[tuple], shape: List[Vec], loop: List[tuple], wall: float) -> bool:
    """Whether a closed loop is closer than `wall` to the pocket, or one is inside the other."""
    inner = _polyline(loop)
    points = [_point(c, i / n) for c in loop for n in [1 + int(math.dist(_point(c, 0), _point(c, 1)) / 3)] for i in range(n)] + inner
    return (any(_inside(shape, p) or min(_distance(c, p) for c in pocket) < wall for p in points)
            or any(_inside(inner, p) or min(_distance(c, p) for c in loop) < wall for p in shape))


def generate_relief(plate: Dict[str, Any], spec: Dict[str, Any]) -> Dict[str, Any]:
    """Return `steps`, `report` and `png`. `plate` is what `read_plate` returned."""
    thickness = plate["thickness"]
    rib = _mm(spec.get("ribWidth") or (THIN_RIB if thickness < THIN else THICK_RIB))
    side, border, radius = _mm(spec.get("side") or SIDE), _mm(THICK_RIB), _mm(DEFAULTS["cornerRadius"])
    if side < 2.5 * IN or not 0.1 * IN <= rib <= side / 4:
        raise ValueError("`side` must have 2.5 in or more, and `ribWidth` from 0.1 in to a quarter of it")
    outline, *cutouts = _loops(plate["edges"])
    edge = [c for c, _ in outline]
    poly = _polyline(edge)
    xs, ys = zip(*poly)
    box = (min(xs), min(ys), max(xs), max(ys))

    bands: List[Tuple[str, float, float]] = []  # direction, middle, width
    if spec.get("frame"):
        middle = _mm(spec["frame"]) / 2 - TUBE / 2
        bands += [(along, at, TUBE) for along in ("x", "y") for at in (-middle, middle)]
    tubes = [(t.get("along", "x"), _mm(t["at"]), _mm(t["width"])) for t in spec.get("tubes") or []]
    if any(along not in ("x", "y") or width <= 0 for along, _, width in tubes):
        raise ValueError("tubes: `along` is x or y, and the width must be positive")
    bands += tubes
    keep = [[_mm(v) for v in b] for b in spec.get("keep") or []]
    if any(len(b) != 4 or b[0] >= b[2] or b[1] >= b[3] for b in keep):
        raise ValueError("keep: each area is [x min, y min, x max, y max]")

    guides = [r for along, at, width in bands for s in (-1, 1) for v in [at + s * (width + rib) / 2]
              for r in [_across((0, v) if along == "x" else (v, 0), (1, 0) if along == "x" else (0, 1), box)] if r]
    first = tubes[0] if tubes else ("x", 0.0, 0.0)
    low = first[1] - first[2] / 2
    grid = _grid(side, (0.0, low) if first[0] == "x" else (low, 0.0), first[0], box)
    ribs = _joined_ribs(guides + _outline_ribs(outline, border - rib / 2) + [r for r in grid if all(_apart(g, r) >= CLOSE for g in guides)])

    obstacles = [([c for c, _ in loop], SCREW_WALL) for loop in cutouts if not _circle(loop)]
    obstacles += [([("l", a, b) for a, b in zip(p, p[1:] + p[:1])], 0.0)
                  for x0, y0, x1, y1 in keep for p in [[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]]]
    holes = {(round(c[1][0], 3), round(c[1][1], 3), round(c[2], 3)) for loop in cutouts for c in [_circle(loop)] if c}
    holes |= {tuple(round(v, 3) for v in h) for h in plate["below"]["holes"]}
    loose = [c for c, _ in plate["below"]["edges"]]
    curved = [c for c, line in outline if not line]

    pockets: List[Pocket] = []
    full = 0
    for pocket in find_pockets(edge, [], ribs, rib, 0.0, radius):
        cs = [c for c, _ in pocket]
        shape = _polyline(cs)
        x, y = (sum(v) / len(shape) for v in zip(*shape))
        if (area(cs) < LEAST_AREA or any(t and t[0] not in ("rib", "tip") for _, t in pocket)
                or any(abs((y if along == "x" else x) - at) < width / 2 for along, at, width in bands)
                or any(not _inside(poly, p) for p in shape)
                or any(min(_distance(c, p) for c in curved) < border - 0.1 for p in shape if curved)):
            continue
        if (any(_inside(shape, (hx, hy)) or min(_distance(c, (hx, hy)) for c in cs) < r + (SCREW_WALL if 2 * r <= SCREW else 0.25 * IN)
                for hx, hy, r in holes)
                or any(_touches(cs, shape, loop, wall) for loop, wall in obstacles)
                or any(_inside(shape, p) or min(_distance(c, p) for c in cs) < SCREW_WALL
                       for e in loose for p in (_point(e, t / 8) for t in range(9)))):
            full += 1
            continue
        pockets.append(pocket)
    if not pockets:
        raise ValueError("no triangle fits between the holes: use a smaller `side`")

    warnings: List[str] = []
    if thin_wall(pockets, min(rib, SCREW_WALL) - 0.01):
        warnings.append("Há parede fina entre bolsos: olhe o desenho e mude o lado do triângulo.")
    if obstacles[: len(obstacles) - len(keep)]:
        warnings.append(f"{len(obstacles) - len(keep)} recorte(s) da chapa que não são furos redondos foram respeitados. "
                        "Se são um alívio antigo, apague-o antes.")
    if plate["below"]["names"]:
        warnings.append("Abaixo do alívio na lista de features: " + ", ".join(plate["below"]["names"])
                        + ". Arraste para cima do alívio: cópias de uma repetição ali podem não ter sido vistas.")
    if not bands:
        warnings.append("Nenhum tubo informado: só os triângulos com furo ficaram cheios.")

    old, cut = plate["relief"]["sketches"], plate["relief"]["cut"]
    total = sum(map(len, pockets))
    # an existing cut stays above any new sketch, so it can only use the ones it has
    count = len(old) if cut else max(len(old), min(len(pockets), math.ceil(total / MOST_CURVES)))
    if count > len(pockets) or total > 2 * count * MOST_CURVES:
        raise ValueError(f"the new relief does not fit in the {len(old)} sketch(es) of the old one: "
                         f"the user deletes the cut and the sketches named {NAME!r} and asks again")

    def middle(p: Pocket) -> Vec:
        x, y = (sum(v) / len(p) for v in zip(*(_point(c, 0) for c, _ in p)))
        return round(y / (2 * IN)), x

    pockets.sort(key=middle)  # neighbours share ribs, so they go together
    groups = [pockets[i * len(pockets) // count:(i + 1) * len(pockets) // count] for i in range(count)]
    size = {"ribWidth": _text(rib), "border": _text(border), "cornerRadius": _text(radius)}
    steps: List[Dict[str, Any]] = []
    curves = []
    for n, group in enumerate(groups, 1):
        used: List[int] = []
        for _, tag in (c for p in group for c in p):
            if tag and tag[1] not in used:
                used.append(tag[1])
        group = [[(c, tag and (tag[0], used.index(tag[1]), *tag[2:])) for c, tag in p] for p in group]
        curves.append(sum(map(len, group)))
        steps.append({"key": f"relief_sketch_{n}", "name": f"{plate['name']}: desenho do {NAME} {n}", "plane": "Top",
                      "sketch": _pocket_sketch(group, {}, [ribs[i] for i in used], [], {}, size, ORIGIN), "replace": old[n - 1] if n <= len(old) else None})
    if not cut:
        steps.append({"key": "relief", "name": f"{plate['name']}: {NAME}", "extrude": [s["key"] for s in steps], "cut": ["plate"]})
    removed = sum(area([c for c, _ in p]) for p in pockets) * thickness
    if not plate["below"]["names"]:  # what they removed from the pockets is not known
        steps[-1]["volume"] = plate["volume"] - removed
    density = MATERIALS["6061"][1] / 1000
    marks = {f"{x} {y} {r}": {"at": (x, y), "d": 2 * r, "reach": r, "label": ""} for x, y, r in holes}
    boxes = [(box[0], at - w / 2, box[2], at + w / 2) if along == "x" else (at - w / 2, box[1], at + w / 2, box[3]) for along, at, w in bands]
    return {
        "steps": steps, "png": _draw(poly, pockets, marks, boxes + [tuple(b) for b in keep]), "holes": sorted(holes),
        "report": {
            "mass_g": round((plate["volume"] - removed) * density, 1), "mass_without_pockets_g": round(plate["volume"] * density, 1),
            "material": MATERIALS["6061"][0], "thickness_mm": round(thickness, 3), "holes": len(holes), "pockets": len(pockets),
            "left_full": full, "curves_per_sketch": curves, "replaces_old_relief": bool(old), "calls_to_create": len(steps) + 2,
            "warnings": warnings, "not_checked": "strength, what each hole holds, protection of what is above the plate",
        },
    }


def _circle(loop: List[Tuple[tuple, bool]]) -> Optional[tuple]:
    """The curve of a loop that is one full circle, even when split in arcs."""
    first = loop[0][0]
    same = all(c[0] == "c" and math.dist(c[1], first[1]) < 0.005 and abs(c[2] - first[2]) < 0.005 for c, _ in loop)
    return first if first[0] == "c" and same else None
