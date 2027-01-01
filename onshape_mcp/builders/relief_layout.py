"""Triangular lightening of a plate that already exists in Onshape. Runs offline.

The plate comes from `api.plate_read`: outline, holes and cutouts as they are now, including what
the team drew by hand. One sketch has the tubes and the lines of a grid of triangles, with ribs from each hole in a triangle to its corners and to the other holes, so that no
triangle stays full. The Part Lighten feature makes the pockets from it, so what is computed here is
only the drawing and the weight. Lengths are in mm.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from ..lang import say
from .chassis_layout import TUBE
from .plate import _pair
from .plate_layout import (
    DEFAULTS, IN, MATERIALS, THICK_RIB, THIN, THIN_RIB, Pocket, Vec, _crossings, _distance, _draw,
    _inside, _joined, _mm, _place, _point, _polyline, _shift, area, find_pockets, thin_wall,
)

SIDE = "6 in"
LEAST_AREA = 0.4 * IN**2  # smaller pockets are not worth the cut
NECK = 0.12 * IN  # least that stays between 2 pockets
LEAST_ANGLE = 22  # degrees between 2 ribs; less makes a sliver
CLOSE = 1 * IN  # a grid line this near a parallel tube edge would leave slivers
HEAVY = 250  # constraints: Onshape solved sketches of up to 230, and did not answer with 704
PAST = 0.5 * IN  # a rib goes this much past the outline, to reach the wall at any angle
NAMES = ("triangle lightening", "alívio em triângulos")  # how an earlier relief is found again, in both languages
NAME = say(*NAMES)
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


def _corners(sides: List[Tuple[tuple, float]]) -> Optional[List[Vec]]:
    """Corners of the polygon that lines make after each one moves to its left. A line that gets lost on the way is dropped."""
    sides = list(sides)
    while len(sides) > 2:
        moved = [_shift(c, d) for c, d in sides]
        met = [_crossings(p, q) for p, q in zip(moved[-1:] + moved[:-1], moved)]
        flat = [i for i, m in enumerate(met) if not m]  # in line with the one before
        if not flat:
            points = [m[0] for m in met]
            flat = [i for i, (p, q, (c, _)) in enumerate(zip(points, points[1:] + points[:1], sides))
                    if (q[0] - p[0]) * (c[2][0] - c[1][0]) + (q[1] - p[1]) * (c[2][1] - c[1][1]) <= 0]
            if not flat:
                return points
        sides.pop(min(flat, key=lambda i: math.dist(*sides[i][0][1:])))
    return None


def _core(pocket: Pocket, wall: float) -> Optional[List[Vec]]:
    """Polygon that, grown by the wall that Part Lighten puts around it, fills the pocket."""
    shape = _polyline([c for c, _ in pocket])
    for inset in (wall - 0.1, 0.6 * wall, 0.3 * wall, 0.15 * wall):
        points = _corners([(c, inset) for c, _ in pocket if c[0] == "l"])
        if points and all(_inside(shape, p) for p in points):
            return points
    return None


def _cross(a: Vec, b: Vec, c: Vec, d: Vec) -> bool:
    """Whether 2 segments cross away from their ends."""
    def turn(p: Vec, q: Vec, r: Vec) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return turn(a, b, c) * turn(a, b, d) < -1e-6 and turn(c, d, a) * turn(c, d, b) < -1e-6


def _angle(at: Vec, p: Vec, q: Vec) -> float:
    a = abs(math.atan2(p[1] - at[1], p[0] - at[0]) - math.atan2(q[1] - at[1], q[0] - at[0])) % math.tau
    return math.degrees(min(a, math.tau - a))


def _spokes(cell: Pocket, holes: List[Tuple[float, float, float]], inner: List[List[tuple]], solid: int, rib: float, wall: float, radius: float) -> List[Rib]:
    """Ribs that tie what is in the middle of a cell to its corners and to each other, as published plates do.

    `solid` is the number of ribs of the grid: the ones after it are the walls along the tubes.
    """
    sides = [(c, tag) for c, tag in cell if c[0] == "l"]
    outer = _corners([(c, -rib / 2 if tag and tag[0] == "rib" and tag[1] < solid else -wall) for c, tag in sides])
    clear = _corners([(c, 0.0) for c, _ in sides])
    if not outer or not clear:
        return []
    border = [("l", a, b) for a, b in zip(clear, clear[1:] + clear[:1])]
    corners: List[Vec] = []
    for p in outer:
        if all(math.dist(p, q) > IN / 2 for q in corners):
            corners.append(p)

    # a hole near the border is held by its own ring
    here = [(x, y, r) for x, y, r in holes if _inside(outer, (x, y))]
    ends = {(x, y): (r, None) for x, y, r in here}
    loose = {(x, y) for x, y, r in here if _inside(clear, (x, y)) and min(_distance(c, (x, y)) for c in border) > r + wall + radius}
    for n, loop in enumerate(inner):
        shape = _polyline(loop)
        if all(_inside(clear, p) for p in shape) and min(_distance(c, p) for c in border for p in shape) > wall + radius:
            for c in loop:
                p = _point(c, 0)
                if all(math.dist(p, q) > IN / 2 for q in ends):
                    ends[p] = (0.0, n)
                    loose.add(p)
    # a gap that the cutter only just enters from both sides leaves a sharp neck: close it with a short rib
    neck = 2 * radius + NECK
    short: List[Rib] = [(p, _foot(p, c[1], c[2])) for x, y, r in here for p in [(x, y)] for c in border
                        if _inside(clear, p) and 0 < _distance(c, p) - r - wall < neck]
    short = [(p, (f[0] + (f[0] - p[0]) * k, f[1] + (f[1] - p[1]) * k)) for p, f in short for k in [rib / 2 / math.dist(p, f)]]
    short += [((x, y), (u, v)) for i, (x, y, r) in enumerate(here) for u, v, w in here[:i] if 0 < math.dist((x, y), (u, v)) - r - w - 2 * wall < neck]
    if not loose:
        return short

    def fits(a: Vec, b: Vec) -> bool:
        length = math.dist(a, b)
        middle = [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for t in (0.02, 0.25, 0.5, 0.75, 0.98)]
        return (length > 1 and all(_inside(outer, p) and not any(_inside(_polyline(lp), p) for lp in inner) for p in middle)
                and not any(p not in (a, b) and _distance(("l", a, b), p) < r + wall for p, (r, _) in ends.items()))

    pairs = [(p, q) for p in loose for q in [*ends, *corners]
             if p != q and not (q in loose and q < p) and (ends[p][1] is None or ends.get(q, (0, None))[1] != ends[p][1]) and fits(p, q)]
    pairs.sort(key=lambda e: (round(math.dist(*e), 2), e))
    chosen: List[Rib] = list(short)

    def apart(a: Vec, b: Vec, least: float) -> bool:
        near = [(e, other) for rib_ in chosen for e, other in (rib_, rib_[::-1])]
        near += [(p, q) for i, p in enumerate(corners) for q in (corners[i - 1], corners[(i + 1) % len(corners)])]
        return not any(e == at and _angle(at, to, other) < least for at, to in ((a, b), (b, a)) for e, other in near)

    def crossed(e: Rib) -> bool:
        # of 2 equal diagonals neither is taken, so that a symmetrical plate gets symmetrical ribs
        return any(_cross(*e, *o) for o in chosen) or any(abs(math.dist(*e) - math.dist(*o)) < 0.02 and _cross(*e, *o) for o in pairs)

    for e in pairs:
        if e not in short and e[::-1] not in short and not crossed(e) and apart(*e, LEAST_ANGLE):
            chosen.append(e)
    for p in sorted(loose):  # still open on one side: go straight to the border
        for foot in sorted((_foot(p, a, b) for a, b in zip(outer, outer[1:] + outer[:1])), key=lambda f: math.dist(p, f)):
            turns = sorted(math.atan2(o[1] - p[1], o[0] - p[0]) for e in chosen for at, o in (e, e[::-1]) if at == p)
            gap = max((b - a for a, b in zip(turns, turns[1:] + [t + math.tau for t in turns[:1]])), default=math.tau)
            if math.degrees(gap) > 200 and ends[p][1] is None and fits(p, foot) and apart(p, foot, 50) and not any(_cross(p, foot, *o) for o in chosen):
                chosen.append((p, foot))

    def count(p: Vec, ribs: List[Rib]) -> int:
        return sum(p in e for e in ribs)

    def smallest(ribs: List[Rib]) -> Tuple[float, List[Rib]]:
        """Area of the smallest pocket, and the ribs around it, the longest first."""
        found = find_pockets(border, [((x, y), r + wall) for x, y, r in here], ribs, rib, 0.0, radius, inner)
        low = min(found, key=lambda k: area([c for c, _ in k]), default=[])
        around = {ribs[tag[1]] for _, tag in low if tag and tag[0] == "rib"}
        return area([c for c, _ in low]) if low else math.inf, sorted(around, key=lambda e: (-math.dist(*e), e))

    # drop the ribs that only make pockets too small to cut
    again = True
    while again:
        again = False
        try:
            size, around = smallest(chosen)
        except ValueError:
            break
        for e in around if size < LEAST_AREA else ():
            if e in short:
                continue
            fewer = [o for o in chosen if o != e]
            try:
                if all(count(p, fewer) > 1 for p in e if p in loose) and smallest(fewer)[0] > size:
                    chosen, again = fewer, True
                    break
            except ValueError:
                continue
    return chosen


def _foot(p: Vec, a: Vec, b: Vec) -> Vec:
    t = ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / math.dist(a, b) ** 2
    t = min(1.0, max(0.0, t))
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _inner_point(points: List[Vec]) -> Vec:
    trios = zip(points[-1:] + points[:-1], points, points[1:] + points[:1])
    middles = [tuple(sum(v) / len(c) for v in zip(*c)) for c in (points, *trios)]
    sides = [("l", a, b) for a, b in zip(points, points[1:] + points[:1])]
    return max((m for m in middles if _inside(points, m)), key=lambda m: min(_distance(s, m) for s in sides))


def _sketch(half: Optional[float], box: Tuple[float, ...], tubes: List[Tuple[str, float, float]], ribs: List[Rib], full: List[List[Vec]]):
    """Tubes, ribs and full areas. Returns the sketch, and a point in each tube.

    Every point has its own dimensions from the origin. With 131 constraints that hung the ribs from
    the tubes and the tubes from the frame, Onshape did not answer in 90 s. The chain is the likely cause, not a proven one.
    """
    entities: List[Dict[str, Any]] = []
    constraints: List[Dict[str, Any]] = []
    spots: List[Vec] = []

    def add(eid: str, a: Vec, b: Vec, *ends: str) -> None:
        entities.append({"id": eid, "type": "line", "start": list(a), "end": list(b)})
        for end, p in (("start", a), ("end", b)):
            if end in (ends or ("start", "end")):
                e, c = _place(f"{eid}.{end}", p, "ext:origin", (0.0, 0.0))
                entities.extend(e)
                constraints.extend(c)

    def loop(name: str, points: List[Vec]) -> None:
        sides = list(zip(points, points[1:] + points[:1]))
        for i, (a, b) in enumerate(sides):
            add(f"{name}_{i}", a, b, "start")
        constraints.extend(_joined([f"{name}_{i}" for i in range(len(sides))], [("l", a, b) for a, b in sides]))

    limits = (box[0] - IN, box[1] - IN, box[2] + IN, box[3] + IN)
    if half:
        n, middle = half - TUBE, half - TUBE / 2
        limits = (-n, -n, n, n)
        loop("quadro", [(-half, -half), (half, -half), (half, half), (-half, half)])
        # the side tubes go from end to end, the others between them
        for i, (a, b) in enumerate((((-n, -half), (-n, half)), ((n, -half), (n, half)), ((-n, -n), (n, -n)), ((-n, n), (n, n)))):
            add(f"dentro_{i}", a, b)
        spots += [(-middle, 0.0), (middle, 0.0), (0.0, -middle), (0.0, middle)]
    else:
        x0, y0, x1, y1 = limits
        loop("limite", [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    for n, (along, at, width) in enumerate(tubes):
        k = 0 if along == "x" else 1
        across = [(m - w / 2, m + w / 2) for a, m, w in tubes[:n] if a != along]
        stops = sorted({limits[k], limits[k + 2], *(v for pair in across for v in pair)})
        spans = [(s, t) for s, t in zip(stops, stops[1:]) if not any(u < (s + t) / 2 < v for u, v in across)]
        for j, (s, t) in enumerate(spans):
            spots.append(((s + t) / 2, at) if k == 0 else (at, (s + t) / 2))
            for side, v in enumerate((at - width / 2, at + width / 2)):
                add(f"tubo{n}_{2 * j + side}", *(((s, v), (t, v)) if k == 0 else ((v, s), (v, t))))
    met: Dict[Vec, str] = {}  # ribs that end at the same point share its dimensions: a hole moves with 2 of them
    for n, (a, b) in enumerate(ribs):
        eid = f"nervura{n}"
        add(eid, a, b, *(end for end, p in (("start", a), ("end", b)) if p not in met), "")
        for end, p in (("start", a), ("end", b)):
            if met.setdefault(p, f"{eid}.{end}") != f"{eid}.{end}":
                constraints.append(_pair("COINCIDENT", f"{eid}.{end}", met[p]))
    for n, points in enumerate(full):
        loop(f"cheio{n}", points)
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

    holes = {(round(c[1][0], 3), round(c[1][1], 3), round(c[2], 3)) for loop in cutouts for c in [_circle(loop)] if c}
    holes |= {tuple(round(v, 3) for v in h) for h in plate["below"]["holes"]}
    # clockwise: the material is on their left
    odd = [[_reversed(c) for c, _ in reversed(loop)] for loop in cutouts if not _circle(loop)]
    reserved = [[("l", a, b) for a, b in zip(p, p[1:] + p[:1])] for x0, y0, x1, y1 in keep for p in [[(x0, y0), (x0, y1), (x1, y1), (x1, y0)]]]
    loose = [[c] for c, _ in plate["below"]["edges"]]  # not known whether they close, so their triangle stays full

    def in_tube(shape: List[Vec]) -> bool:
        x, y = (sum(v) / len(shape) for v in zip(*shape))
        return any(abs((y if along == "x" else x) - at) < width / 2 for along, at, width in bands)

    def blocked(cs: List[tuple], shape: List[Vec]) -> bool:
        return any(_touches(cs, shape, loop, wall + 0.1) for loop in loose)

    free = [h for h in sorted(holes) if not any(abs((h[1] if along == "x" else h[0]) - at) + h[2] < width / 2 for along, at, width in bands)]
    grid_ribs = len(ribs)
    for cell in find_pockets(edge, [], ribs + walls, rib, wall, radius):
        cs = [c for c, _ in cell]
        shape = _polyline(cs)
        if not in_tube(shape) and not blocked(cs, shape):
            ribs = ribs + _spokes(cell, free, odd + reserved, grid_ribs, rib, wall, radius)

    pockets: List[Pocket] = []
    full: List[List[Vec]] = [[c[1] for c in loop] for loop in reserved]
    busy = 0
    for pocket in find_pockets(edge, [((x, y), r + wall) for x, y, r in free], ribs + walls, rib, wall, radius, odd + reserved):
        cs = [c for c, _ in pocket]
        shape = _polyline(cs)
        if in_tube(shape):
            continue
        taken = blocked(cs, shape)
        core = _core(pocket, wall) if taken or area(cs) < LEAST_AREA else None
        if taken and not core:
            raise ValueError(f"the area near ({shape[0][0]:.0f}, {shape[0][1]:.0f}) mm cannot be filled: change `side` a little")
        busy += taken
        if core:
            full.append(core)
        else:
            pockets.append(pocket)
    if not pockets:
        raise ValueError("no pocket fits between the holes: use a smaller `side`")

    warnings: List[str] = []
    if odd:
        warnings.append(say("The plate has cuts that are not round holes, and they were kept. If they are an old lightening, delete it first.", "A chapa tem recortes que não são furos redondos, e eles foram respeitados. Se são um alívio antigo, apague-o antes."))
    if plate["below"]["names"]:
        warnings.append(say("Below the lightening in the feature list: ", "Abaixo do alívio na lista de features: ") + ", ".join(plate["below"]["names"])
                        + say(". Drag them above the lightening, so that the holes get a wall.", ". Arraste para cima do alívio, para o furo ganhar parede."))
    if not bands:
        warnings.append(say("No tubes given: no strip was left solid to support a tube.", "Nenhum tubo informado: nenhuma faixa ficou cheia para apoiar tubo."))

    exact = True
    try:
        thin = thin_wall(pockets, NECK)
        where = f"({thin[0]:.0f}, {thin[1]:.0f}) mm" if thin else ""
    except ValueError as e:
        where, exact = str(e).split("near ")[1].split("):")[0] + ") mm", False
    if where:
        warnings.append(say(f"Thin wall between two pockets near {where}. Move a hole, change `side` or draw a line there.", f"Parede fina entre dois bolsos perto de {where}. Mova um furo, mude `side` ou desenhe uma linha ali."))

    old = plate["relief"]
    sketch, spots = _sketch(half, box, tubes, ribs, full)
    spots += map(_inner_point, full)
    if len(sketch[1]) > HEAVY:
        warnings.append(say(f"Heavy sketch ({len(sketch[1])} constraints): Onshape may not answer. Give every tube that rests on the plate, or increase `side`.", f"Sketch pesado ({len(sketch[1])} restrições): o Onshape pode não responder. Informe todos os tubos apoiados na chapa ou aumente `side`."))
    removed = sum(area([c for c, _ in p]) for p in pockets) * thickness
    steps: List[Dict[str, Any]] = [
        {"key": "relief_sketch", "name": say(f"{plate['name']}: sketch, {NAME}", f"{plate['name']}: desenho do {NAME}"), "plane": "Top", "sketch": sketch, "replace": old["sketch"]},
        {"key": "relief", "name": f"{plate['name']}: {NAME}", "lighten": "relief_sketch", "plate": "plate", "replace": old["cut"],
         "options": {"wall": wall, "rib": rib, "radius": radius, "spots": spots,
                     "ribs": [e["id"] for e in sketch[0] if e["id"].startswith("nervura")],
                     "not_ribs": [e["id"] for e in sketch[0] if not e["id"].startswith("nervura") and not e.get("construction")]}}]
    if exact and not plate["below"]["names"]:  # their walls are not computed
        steps[-1]["volume"] = plate["volume"] - removed
    density = MATERIALS["6061"][1] / 1000
    marks = {f"{x} {y} {r}": {"at": (x, y), "d": 2 * r, "reach": r, "label": ""} for x, y, r in holes}
    boxes = [(box[0], at - w / 2, box[2], at + w / 2) if along == "x" else (at - w / 2, box[1], at + w / 2, box[3]) for along, at, w in bands]
    return {
        "steps": steps, "png": _draw(poly, pockets + [[(c, None) for c in loop] for loop in odd], marks, boxes + [tuple(b) for b in keep]), "holes": sorted(holes),
        "report": {
            "mass_g": round((plate["volume"] - removed) * density, 1), "mass_without_pockets_g": round(plate["volume"] * density, 1),
            "material": MATERIALS["6061"][0], "thickness_mm": round(thickness, 3), "holes": len(holes), "pockets": len(pockets),
            "triangles_left_full": busy, "ribs": len(ribs), "ribs_to_holes": len(ribs) - grid_ribs, "sketch_constraints": len(sketch[1]), "replaces_old_relief": bool(old["cut"]),
            "calls_to_create": len(steps) + 3, "warnings": warnings,
            "not_checked": "strength, what each hole holds, protection of what is above the plate",
        },
    }


def _circle(loop: List[Tuple[tuple, bool]]) -> Optional[tuple]:
    """The curve of a loop that is one full circle, even when split in arcs."""
    first = loop[0][0]
    same = all(c[0] == "c" and math.dist(c[1], first[1]) < 0.005 and abs(c[2] - first[2]) < 0.005 for c, _ in loop)
    return first if first[0] == "c" and same else None
