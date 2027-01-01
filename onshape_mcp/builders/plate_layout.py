"""Design a plate from holes, outline and ribs, as native sketches with live dimensions.

Runs offline. The pockets are what is left of the plate after the border, the ribs and
the material around each hole, with rounded corners. They are exact lines and arcs: the
free region is shrunk by the corner radius, its boundary is traced over the shifted lines
and circles, and each corner found becomes a fillet.

Every pocket curve remembers what made it (a hole, a rib or an edge), so the sketch ties
it to that thing: move a hole or change a dimension in Onshape and the pocket follows.
Lengths are in mm.
"""

from __future__ import annotations

import io
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFont

from ..lang import say
from ._units import parse_length
from .plate import _loop, _pair, _sized, position

Vec = Tuple[float, float]
Pocket = List[Tuple[tuple, Optional[tuple]]]  # curves with the thing that made each; None is a corner
IN = 25.4
ORIGIN = ("ext:origin", (0.0, 0.0))
MATERIALS = {  # name in the Onshape library, g/cm3
    "6061": ("Aluminum - 6061", 2.7),
    "7075": ("Aluminum - 7075", 2.81),
    "policarbonato": ("Polycarbonate", 1.2),
}


DEFAULTS = {"thickness": None, "wall": "0.25 in", "ribWidth": None, "border": None, "cornerRadius": "0.15 in"}
# Medians of 49 published plates (teams 1351, 2046, 48 and 6036).
THIN, THIN_RIB, THICK_RIB = 0.15 * IN, "0.1875 in", "0.25 in"
SCREW, SCREW_WALL = 0.27 * IN, 0.15 * IN  # largest screw hole, and what stays between it and a pocket


def _mm(value: Any) -> float:
    return parse_length(value).meters * 1000


# ---------- curves: ("l", a, b) or ("c", center, radius, start angle, signed sweep) ----------


def _point(c: tuple, t: float) -> Vec:
    if c[0] == "l":
        return (c[1][0] + (c[2][0] - c[1][0]) * t, c[1][1] + (c[2][1] - c[1][1]) * t)
    a = c[3] + c[4] * t
    return (c[1][0] + c[2] * math.cos(a), c[1][1] + c[2] * math.sin(a))


def _tangent(c: tuple, t: float) -> Vec:
    if c[0] == "l":
        d = math.dist(c[1], c[2])
        return ((c[2][0] - c[1][0]) / d, (c[2][1] - c[1][1]) / d)
    a, s = c[3] + c[4] * t, math.copysign(1, c[4])
    return (-math.sin(a) * s, math.cos(a) * s)


def _part(c: tuple, t0: float, t1: float) -> tuple:
    if c[0] == "l":
        return ("l", _point(c, t0), _point(c, t1))
    return ("c", c[1], c[2], c[3] + c[4] * t0, c[4] * (t1 - t0))


def _params(c: tuple, p: Vec) -> List[float]:
    """Parameter of a point known to be on the line or circle of `c`, if inside its range."""
    if c[0] == "l":
        dx, dy = c[2][0] - c[1][0], c[2][1] - c[1][1]
        t = ((p[0] - c[1][0]) * dx + (p[1] - c[1][1]) * dy) / (dx * dx + dy * dy)
    else:
        a = math.atan2(p[1] - c[1][1], p[0] - c[1][0]) - c[3]
        t = (a % math.tau) / c[4] if c[4] > 0 else (-a % math.tau) / -c[4]
    return [t] if -1e-9 <= t <= 1 + 1e-9 else []


def _crossings(a: tuple, b: tuple) -> List[Vec]:
    if a[0] == "l" and b[0] == "l":
        d, e = _tangent(a, 0), _tangent(b, 0)
        det = d[0] * e[1] - d[1] * e[0]
        if abs(det) < 1e-9:
            return []
        w = (b[1][0] - a[1][0], b[1][1] - a[1][1])
        s = (w[0] * e[1] - w[1] * e[0]) / det
        return [(a[1][0] + d[0] * s, a[1][1] + d[1] * s)]
    if a[0] == "l":
        a, b = b, a
    (cx, cy), r = a[1], a[2]
    if b[0] == "l":
        d = _tangent(b, 0)
        s = (cx - b[1][0]) * d[0] + (cy - b[1][1]) * d[1]
        base, axis = (b[1][0] + d[0] * s, b[1][1] + d[1] * s), d
        h2 = r * r - (base[0] - cx) ** 2 - (base[1] - cy) ** 2
    else:
        gap = math.dist(a[1], b[1])
        if gap < 1e-9:
            return []
        u = ((b[1][0] - cx) / gap, (b[1][1] - cy) / gap)
        s = (gap * gap + r * r - b[2] ** 2) / (2 * gap)
        base, axis = (cx + u[0] * s, cy + u[1] * s), (-u[1], u[0])
        h2 = r * r - s * s
    if h2 < -1e-9:  # a tangent point can land just below zero
        return []
    h = math.sqrt(max(h2, 0.0))
    return [(base[0] + axis[0] * k, base[1] + axis[1] * k) for k in (h, -h)]


def curves(contour: List[List[float]]) -> List[tuple]:
    """Lines and arcs of a contour."""
    out = []
    for (x, y, f), q in zip(contour, contour[1:] + contour[:1]):
        a, b = (x, y), (q[0], q[1])
        if not f:
            out.append(("l", a, b))
            continue
        chord = math.dist(a, b)
        r, side = (chord * chord / 4 + f * f) / (2 * abs(f)), math.copysign(1, f)
        n = ((b[1] - a[1]) / chord, (a[0] - b[0]) / chord)
        k = f - side * r
        c = ((a[0] + b[0]) / 2 + n[0] * k, (a[1] + b[1]) / 2 + n[1] * k)
        out.append(("c", c, r, math.atan2(a[1] - c[1], a[0] - c[0]), side * 4 * math.atan(2 * abs(f) / chord)))
    return out


def area(cs: List[tuple]) -> float:
    """Signed: positive when counterclockwise."""
    total = 0.0
    for c in cs:
        a, b = _point(c, 0), _point(c, 1)
        total += (a[0] * b[1] - a[1] * b[0]) / 2
        if c[0] == "c":
            total += c[2] ** 2 * (c[4] - math.sin(c[4])) / 2
    return total


def _polyline(cs: List[tuple]) -> List[Vec]:
    return [_point(c, i / n) for c in cs for n in [1 if c[0] == "l" else 2 + int(abs(c[4]) * 12)] for i in range(n)]


def _distance(c: tuple, p: Vec) -> float:
    if c[0] == "l":
        dx, dy = c[2][0] - c[1][0], c[2][1] - c[1][1]
        t = ((p[0] - c[1][0]) * dx + (p[1] - c[1][1]) * dy) / (dx * dx + dy * dy)
        return math.dist(p, _point(c, min(1, max(0, t))))
    if _params(c, p):
        return abs(math.dist(p, c[1]) - c[2])
    return min(math.dist(p, _point(c, 0)), math.dist(p, _point(c, 1)))


def _inside(poly: List[Vec], p: Vec) -> bool:
    hit = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > p[1]) != (y2 > p[1]) and p[0] < (x2 - x1) * (p[1] - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def _shift(c: tuple, d: float) -> Optional[tuple]:
    """Move a curve to the left of its travel."""
    if c[0] == "l":
        tx, ty = _tangent(c, 0)
        return ("l", (c[1][0] - ty * d, c[1][1] + tx * d), (c[2][0] - ty * d, c[2][1] + tx * d))
    r = c[2] - d * math.copysign(1, c[4])
    return ("c", c[1], r, c[3], c[4]) if r > 1e-9 else None


# ---------- pockets ----------


def find_pockets(
    edge: List[tuple], bosses: List[Tuple[Vec, float]], ribs: List[Tuple[Vec, Vec]],
    rib_width: float, border: float, radius: float, inner: Sequence[List[tuple]] = (),
) -> List[Pocket]:
    """Curves of each pocket, counterclockwise. `edge` is the outline, counterclockwise too, and `inner` has clockwise cutouts."""
    poly, cutouts = _polyline(edge), [_polyline(c) for c in inner]
    before = [c for loop in (edge, *inner) for c in loop[-1:] + loop[:-1]]
    edge = [c for loop in (edge, *inner) for c in loop]
    keep = [(c, border + radius) for c in edge]
    keep += [(("l", a, b), rib_width / 2 + radius) for a, b in ribs]

    def clearance(p: Vec) -> float:
        return min([_distance(c, p) - d for c, d in keep] + [math.dist(p, c) - r - radius for c, r in bosses])

    # Every curve travels with the free side on its left.
    found: Pocket = [(_shift(c, border + radius), ("edge", i)) for i, c in enumerate(edge)]
    circles = [(c, r + radius, ("hole", i)) for i, (c, r) in enumerate(bosses)]
    for i, (a, b) in enumerate(ribs):
        found += [(_shift(("l", a, b), rib_width / 2 + radius), ("rib", i, "LEFT")),
                  (_shift(("l", b, a), rib_width / 2 + radius), ("rib", i, "RIGHT"))]
        circles += [(a, rib_width / 2 + radius, ("tip", i, "start")), (b, rib_width / 2 + radius, ("tip", i, "end"))]
    for i, after in enumerate(edge):
        a, b = _tangent(before[i], 1), _tangent(after, 0)
        if a[0] * b[1] - a[1] * b[0] < -1e-6:  # inner corner of the outline
            circles.append((_point(after, 0), border + radius, ("corner", i)))
    found += [(("c", c, r, 0.0, -math.tau), tag) for c, r, tag in circles]
    unique: Dict[tuple, Tuple[tuple, tuple]] = {}
    for c, tag in found:
        if c:
            flat = [v for part in c[1:] for v in (part if isinstance(part, tuple) else (part,))]
            unique.setdefault(tuple(round(v, 6) for v in flat), (c, tag))
    cs = list(unique.values())

    pieces: Pocket = []
    for i, (c, tag) in enumerate(cs):
        cuts = {0.0, 1.0}
        for j, (other, _) in enumerate(cs):
            if i != j:
                cuts |= {min(1.0, max(0.0, t)) for p in _crossings(c, other) if _params(other, p) for t in _params(c, p)}
                cuts |= {min(1.0, max(0.0, t)) for p in (_point(other, 0), _point(other, 1))
                         if _distance(c, p) < 1e-9 for t in _params(c, p)}
        ts = sorted(cuts)
        for t0, t1 in zip(ts, ts[1:]):
            part, middle = _part(c, t0, t1), _point(c, (t0 + t1) / 2)
            if math.dist(_point(part, 0), _point(part, 0.5)) > 1e-6 and clearance(middle) > -1e-6 and _inside(poly, middle) and not any(_inside(c, middle) for c in cutouts):
                # a rib side can lie on the border line: keep one of them
                if not any(all(math.dist(_point(part, t), _point(o, t)) < 1e-4 for t in (0, 0.5, 1)) for o, _ in pieces):
                    pieces.append((part, tag))

    # A measured outline is rounded, so nearly tangent neighbours leave loose tips past their crossing.
    count = -1
    while count != len(pieces):
        count = len(pieces)
        for here, there in ((1, 0), (0, 1)):
            marks = [_point(c, there) for c, _ in pieces]
            pieces = [p for p in pieces if any(math.dist(_point(p[0], here), m) <= 1e-4 for m in marks)]

    pockets = []
    while pieces:
        loop = [pieces.pop()]
        while math.dist(_point(loop[-1][0], 1), _point(loop[0][0], 0)) > 1e-4:
            end = _point(loop[-1][0], 1)
            i = min(range(len(pieces)), key=lambda k: math.dist(_point(pieces[k][0], 0), end), default=None)
            if i is None or math.dist(_point(pieces[i][0], 0), end) > 1e-4:
                raise ValueError(f"could not close a pocket near ({end[0]:.1f}, {end[1]:.1f}): move a rib a little")
            loop.append(pieces.pop(i))
        if area([c for c, _ in loop]) < 0:
            x, y = _point(loop[0][0], 0)
            raise ValueError(f"something near ({x:.1f}, {y:.1f}) would float inside a pocket: tie it with a rib")
        pockets.append(_rounded(_merged(loop), radius))
    return sorted(pockets, key=lambda p: tuple(round(v, 3) for v in _point(p[0][0], 0)))


def _turn(a: Vec, b: Vec) -> float:
    return math.atan2(a[0] * b[1] - a[1] * b[0], a[0] * b[0] + a[1] * b[1])


def _merged(loop: Pocket) -> Pocket:
    """Join neighbours cut from the same curve, such as an arc split where its circle starts."""
    out: Pocket = []
    for c, tag in loop:
        if out and out[-1][1] == tag:
            before = out.pop()[0]
            c = ("l", before[1], c[2]) if c[0] == "l" else (*before[:4], before[4] + c[4])
        out.append((c, tag))
    return _merged(out[-1:] + out[:-1]) if len(out) > 1 and out[0][1] == out[-1][1] else out


def _rounded(loop: Pocket, radius: float) -> Pocket:
    out: Pocket = []
    for (before, _), (c, tag) in zip(loop[-1:] + loop[:-1], loop):
        a = _tangent(before, 1)
        turn = _turn(a, _tangent(c, 0))
        if turn > 2e-3:  # less than that is a tangent of a rounded outline, not a corner
            out.append((("c", _point(c, 0), radius, math.atan2(-a[0], a[1]), turn), None))
        if side := _shift(c, -radius):  # an arc of that radius shrinks to a point
            out.append((side, tag))
    return out


def thin_wall(pockets: List[Pocket], least: float) -> Optional[Vec]:
    """Where 2 pockets come closer than `least`. Raises if pockets cross: rounding them ate the wall."""
    def box(c: tuple) -> Tuple[float, ...]:
        if c[0] == "c":
            return c[1][0] - c[2], c[1][1] - c[2], c[1][0] + c[2], c[1][1] + c[2]
        return (*map(min, c[1], c[2]), *map(max, c[1], c[2]))

    boxes = [[box(c) for c, _ in p] for p in pockets]
    thin = None
    for a, one in enumerate(pockets):
        for b, two in enumerate(pockets[: a + 1]):
            for i, (c, _) in enumerate(one):
                x0, y0, x1, y1 = boxes[a][i]
                for j, (o, _) in enumerate(two):
                    u0, v0, u1, v1 = boxes[b][j]
                    if u0 - x1 > least or x0 - u1 > least or v0 - y1 > least or y0 - v1 > least:
                        continue
                    if a == b and (j >= i or min(i - j, len(one) - i + j) < 2):
                        continue  # neighbours touch
                    for p in _crossings(c, o):
                        near = [min(math.dist(p, _point(x, t)) for t in (0, 1)) for x in (c, o)]
                        if a == b and max(near) < 0.01:
                            continue  # a tiny curve between them
                        if _params(c, p) and _params(o, p):
                            raise ValueError(f"pockets meet near ({p[0]:.1f}, {p[1]:.1f}): add a rib across that gap")
                    if a != b and not thin:
                        thin = next((p for x, y in ((c, o), (o, c)) for p in _polyline([x]) if _distance(y, p) < least), None)
    return thin


def hull(circles: List[Tuple[Vec, float]]) -> List[Tuple[int, tuple, tuple]]:
    """Outline around circles: (circle index, its arc, the tangent line to the next circle)."""
    def touch(i: int, j: int) -> Optional[Tuple[Vec, Vec, Vec]]:
        (a, r), (b, s) = circles[i], circles[j]
        d = math.dist(a, b)
        if d <= abs(r - s) + 1e-9:
            return None
        u, k = ((b[0] - a[0]) / d, (b[1] - a[1]) / d), (r - s) / d
        h = math.sqrt(1 - k * k)
        n = (u[0] * k + u[1] * h, u[1] * k - u[0] * h)
        if any((c[0] - a[0]) * n[0] + (c[1] - a[1]) * n[1] + q > r + 1e-7 for c, q in circles):
            return None
        return (a[0] + n[0] * r, a[1] + n[1] * r), (b[0] + n[0] * s, b[1] + n[1] * s), n

    edges = {}
    for i in range(len(circles)):
        options = [(math.dist(circles[i][0], circles[j][0]), j, t) for j in range(len(circles)) if j != i
                   for t in [touch(i, j)] if t]
        if options:
            edges[i] = max(options)[1:]  # the farthest one skips circles in the middle of a side
    if len(edges) < 2:
        raise ValueError("the outline needs holes in 2 or more places, or an explicit `outline`")
    start = i = min(edges, key=lambda k: circles[k][0][1] - circles[k][1])
    before, out = next(t[2] for j, t in edges.values() if j == start), []
    while True:
        j, (p, q, n) = edges[i]
        out.append((i, ("c", circles[i][0], circles[i][1], math.atan2(before[1], before[0]), _turn(before, n) % math.tau),
                    ("l", p, q)))
        i, before = j, n
        if i == start:
            return out
        if i not in edges or len(out) > len(circles):
            raise ValueError("could not wrap the holes: pass an explicit `outline`")


def _lopsided(circles: List[Tuple[Vec, float]], corners: List[Vec], ribs: List[Tuple[Vec, Vec]]) -> bool:
    """Whether the holes and outline mirror about a middle line of the plate, and the ribs do not."""
    def key(p: Vec) -> Tuple[int, int]:
        return round(p[0] * 20), round(p[1] * 20)  # 0.05 mm

    for axis in (0, 1):
        v = [p[axis] for p, _ in circles]
        middle = min(v) + max(v)

        def flip(p: Vec) -> Vec:
            return (middle - p[0], p[1]) if axis == 0 else (p[0], middle - p[1])

        def same(items: list) -> bool:
            return all(any(math.dist(flip(p), q) < 0.05 and d == e for q, e in items) for p, d in items)

        lines = {frozenset(map(key, r)) for r in ribs}
        if same(circles) and same([(p, 0) for p in corners]) and any(
                frozenset(map(key, map(flip, r))) not in lines for r in ribs):
            return True
    return False


# ---------- plate ----------


def generate_plate(spec: Dict[str, Any], in_set: bool = False) -> Dict[str, Any]:
    """Return `base` and `pockets` (sketch entities and constraints), `depth`, `report`, `png` and `shape`.

    `in_set` ties the holes to the ones of the step `master_sketch`, and the rest to the first of them. There
    `pockets` has only the lines of the ribs, for Part Lighten, which leaves the same `wall` at holes and edge.
    """
    lengths = {key: _mm(spec.get(key, default)) for key, default in DEFAULTS.items() if default or key in spec}
    lengths.setdefault("ribWidth", _mm(THIN_RIB if lengths.get("thickness", 0) < THIN else THICK_RIB))
    if in_set and "border" in spec and "wall" in lengths and _mm(spec["border"]) != lengths["wall"]:
        raise ValueError("in a set the border of a plate is its `wall`: leave `border` out")
    lengths.setdefault("border", lengths["wall"] if in_set else lengths["ribWidth"])
    if "thickness" not in lengths or min(lengths.values()) <= 0:
        raise ValueError("thickness is required, and every length must be positive")
    names = spec.get("variables") or {}
    if set(names) - set(DEFAULTS):
        raise ValueError(f"variables takes only {list(DEFAULTS)}")
    size = {key: f"#{names[key].lstrip('#')}" if key in names else _text(v) for key, v in lengths.items()}
    if "border" not in spec and "border" not in names:
        size["border"] = size["ribWidth"]  # follows the rib variable too
    material = MATERIALS.get(str(spec.get("material", "6061")).lower())
    if material is None:
        raise ValueError(f"material must be one of {sorted(MATERIALS)}")

    warnings: List[str] = []
    holes: Dict[str, Dict[str, Any]] = {}
    groups: List[str] = []
    for g in spec["holes"]:
        gid = str(g["id"])
        if not re.fullmatch(r"[A-Za-z]+", gid) or gid in groups:
            raise ValueError(f"hole group id {gid!r} must be different letters, such as A or B")
        groups.append(gid)
        d, mouth = _mm(g["diameter"]), 0.0
        wall, wall_text = (_mm(g["wall"]), _text(_mm(g["wall"]))) if g.get("wall") else (lengths["wall"], size["wall"])
        if g.get("countersink"):
            mouth = _mm(g["countersink"]["diameter"])
            depth = (mouth - d) / 2 / math.tan(math.radians(float(g["countersink"].get("angle", 82)) / 2))
            if not 0 < depth < lengths["thickness"]:
                raise ValueError(f"countersink of {gid} is {depth:.2f} mm deep; the plate has {lengths['thickness']:.2f} mm")
            warnings.append(say(f"Countersink {gid} ({mouth:.2f} mm, {depth:.2f} mm deep): only reserved in the drawing, it still has to be cut.", f"Escareado {gid} ({mouth:.2f} mm, {depth:.2f} mm de fundo): só reservado no desenho, falta cortar."))
        inner = (wall, wall_text)  # towards the pockets; `wall` is towards the outline
        if not in_set and d <= SCREW and not g.get("wall") and "wall" not in spec and "wall" not in names:
            inner = (SCREW_WALL, _text(SCREW_WALL))
        (boss, boss_text), (skin, skin_text) = (
            (mouth / 2 + 1, _text(mouth / 2 + 1)) if mouth / 2 + 1 > d / 2 + w else (d / 2 + w, f"({_text(d)})/2+{text}")
            for w, text in (inner, (wall, wall_text)))
        for i, (x, y) in enumerate(g["at"]):
            holes[f"{gid}{i + 1}"] = {"at": (_mm(x), _mm(y)), "d": d, "reach": max(d, mouth) / 2, "wall": wall,
                                      "boss": boss, "boss_text": boss_text, "skin": skin, "skin_text": skin_text,
                                      "first": f"{gid}1"}
    ids = list(holes)
    bosses = [(h["at"], h["boss"]) for h in holes.values()]

    wrapped = None
    if spec.get("outline"):
        edge = curves([[_mm(v[0]), _mm(v[1]), _mm(v[2]) if len(v) > 2 else 0.0] for v in spec["outline"]])
        if area(edge) < 0:
            raise ValueError("`outline` must be counterclockwise")
    else:
        wrapped = hull([(h["at"], h["skin"]) for h in holes.values()])
        edge = [c for _, arc, line in wrapped for c in (arc, line)]
    poly = _polyline(edge)
    for i, name in enumerate(ids):
        h = holes[name]
        gap = min(_distance(c, h["at"]) for c in edge) - h["reach"]
        if not _inside(poly, h["at"]) or gap <= 0:
            raise ValueError(f"hole {name} is outside the outline or crosses it")
        if gap < h["wall"] - 0.01:
            warnings.append(say(f"Hole {name}: {gap:.2f} mm to the edge, less than {h['wall']:.2f} mm.", f"Furo {name}: {gap:.2f} mm até a borda, menos que {h['wall']:.2f} mm."))
        for other in ids[:i]:
            if math.dist(h["at"], holes[other]["at"]) <= h["reach"] + holes[other]["reach"]:
                raise ValueError(f"holes {name} and {other} touch each other")

    ribs: List[Tuple[Any, Any]] = []  # pairs of hole ids or points
    for path in spec.get("ribs") or []:
        stops = [ref if isinstance(ref, str) else (_mm(ref[0]), _mm(ref[1])) for ref in path]
        if any(isinstance(ref, str) and ref not in holes for ref in stops):
            raise ValueError(f"rib {path} names a hole that does not exist; holes are {ids}")
        ribs += list(zip(stops, stops[1:]))

    def at(ref: Any) -> Vec:
        return holes[ref]["at"] if isinstance(ref, str) else ref

    if any(math.dist(at(a), at(b)) < 1e-3 for a, b in ribs):
        raise ValueError("a rib needs 2 different points")
    radius = lengths["cornerRadius"]
    pockets = find_pockets(edge, bosses, [(at(a), at(b)) for a, b in ribs], lengths["ribWidth"], lengths["border"],
                           radius) if ribs else []
    corners = [_point(c, 0) for c in edge] if spec.get("outline") else []
    if ribs and _lopsided([(h["at"], h["d"]) for h in holes.values()], corners, [(at(a), at(b)) for a, b in ribs]):
        warnings.append(say("The holes are symmetric and the ribs are not: mirror the ribs or give the reason in the plan.", "Os furos são simétricos e as nervuras não: espelhe as nervuras ou diga o motivo no plano."))
    big = [p for p in pockets if area([c for c, _ in p]) >= 2 * math.pi * radius**2]
    if in_set and len(big) < len(pockets):  # Part Lighten cuts them all
        warnings.append(say(f"{len(pockets) - len(big)} very small pocket(s): remove a rib near them.", f"{len(pockets) - len(big)} bolso(s) muito pequeno(s): tire uma nervura perto deles."))
        big = pockets
    if len(big) < len(pockets):
        warnings.append(say(f"{len(pockets) - len(big)} pocket(s) too small were left solid.", f"{len(pockets) - len(big)} bolso(s) pequeno(s) demais ficaram cheios."))
    pockets = big
    thin = thin_wall(pockets, min(lengths["ribWidth"], 0.15 * IN) - 0.01)
    if thin:
        warnings.append(say(f'Thin wall between pockets near ({thin[0]:.1f}, {thin[1]:.1f}): put a rib there.', f'Parede fina entre bolsos perto de ({thin[0]:.1f}, {thin[1]:.1f}): ponha uma nervura ali.'))
    if not pockets:
        warnings.append(say("No lightening: the rule of the team asks for it in every aluminum plate.", "Sem alívio de peso: a regra da equipe pede alívio em toda chapa de alumínio."))
    else:
        if lengths["ribWidth"] < 0.15 * IN - 0.01:
            warnings.append(say('Rib below 0.15", the minimum of the standard.', 'Nervura abaixo de 0,15", o mínimo do padrão.'))
        if radius < 3 / 32 * IN - 0.01:
            warnings.append(say('Corner radius below 3/32", the minimum of the standard.', 'Raio de canto abaixo de 3/32", o mínimo do padrão.'))

    anchor = (f"ext:master_sketch/{ids[0]}.center", holes[ids[0]]["at"]) if in_set else ORIGIN
    full = area(edge) - sum(math.pi * h["d"] ** 2 / 4 for h in holes.values())
    volume = (full - sum(area([c for c, _ in p]) for p in pockets)) * lengths["thickness"]
    xs, ys = zip(*poly)
    radii = {i: holes[ids[wrapped[i // 2][0]]]["skin_text"] if wrapped else _text(c[2])
             for i, c in enumerate(edge) if c[0] == "c"}
    return {
        "base": _base_sketch(holes, edge, wrapped, anchor),
        "shape": (poly, [_polyline([c for c, _ in p]) for p in pockets]),
        "pockets": (_rib_lines(holes, ribs, anchor) if in_set else _pocket_sketch(pockets, holes, ribs, edge, radii, size, anchor)) if pockets else None,
        "lighten": {"wall": lengths["wall"], "rib": lengths["ribWidth"], "radius": radius, "spots": [], "not_ribs": []} if in_set else None,
        "depth": size["thickness"],
        "png": _draw(poly, pockets, holes),
        "report": {
            "volume_mm3": round(volume, 1), "mass_g": round(volume * material[1] / 1000, 1),
            "mass_without_pockets_g": round(full * lengths["thickness"] * material[1] / 1000, 1),
            "material": material[0], "pockets": len(pockets), "holes": len(holes),
            "size_mm": [round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2), round(lengths["thickness"], 3)],
            "warnings": warnings, "not_checked": "strength, loads, what touches the plate, and its place in the robot: pass it to check_plan, in `solids`, with `swerve`",
        },
    }


# ---------- sketches ----------


def _text(mm: float) -> str:
    return f"{mm:.4f}".rstrip("0").rstrip(".") + " mm"


def _entity(eid: str, c: tuple, **extra: Any) -> Dict[str, Any]:
    if c[0] == "l":
        return {"id": eid, "type": "line", "start": list(c[1]), "end": list(c[2]), **extra}
    angles = sorted((c[3], c[3] + c[4]))
    return {"id": eid, "type": "arc", "center": list(c[1]), "radius": c[2], "short_arc": False,
            "start_angle": math.degrees(angles[0]), "end_angle": math.degrees(angles[1]), **extra}


def _ends(eid: str, c: tuple) -> Tuple[str, str]:
    """Refs where the travel starts and ends. A sketch arc is always counterclockwise."""
    ends = (f"{eid}.start", f"{eid}.end")
    return ends if c[0] == "l" or c[4] > 0 else ends[::-1]


def _joined(ids: List[str], cs: List[tuple]) -> List[Dict[str, Any]]:
    ends = [_ends(i, c) for i, c in zip(ids, cs)]
    return [_pair("COINCIDENT", a[1], b[0]) for a, b in zip(ends, ends[1:] + ends[:1])]


def _place(point: str, p: Vec, ref: str, base: Vec):
    """Tie a point to `ref` with two dimensions. A zero offset becomes a vertical or horizontal guide."""
    d = (p[0] - base[0], p[1] - base[1])
    zero = [abs(v) < 1e-3 for v in d]
    if all(zero):
        return [], [_pair("COINCIDENT", point, ref)]
    entities, constraints = [], []
    if any(zero):
        guide = "guia_" + point.replace(".", "_")
        entities.append({"id": guide, "type": "line", "start": list(base), "end": list(p), "construction": True})
        constraints += [_pair("COINCIDENT", f"{guide}.start", ref), _pair("COINCIDENT", f"{guide}.end", point),
                        {"type": "VERTICAL" if zero[0] else "HORIZONTAL", "entity": guide}]
    constraints += [position(point, axis, [ref, _text(v)]) for axis, v, z in zip("xy", d, zero) if not z]
    return entities, constraints


def plate_steps(name: str, plate: Dict[str, Any], key: str = "", starts: Tuple[float, ...] = (0.0,)) -> List[Dict[str, Any]]:
    """Features of a plate, with one copy at each height of `starts`. `key` keeps plates of a set apart."""
    copies = [f"{key}plate" + (f"_{i}" if i > 1 else "") for i in range(1, len(starts) + 1)]
    steps: List[Dict[str, Any]] = [{"key": f"{key}base_sketch", "name": say(f"{name}: outline and holes", f"{name}: contorno e furos"), "plane": "Top", "sketch": plate["base"]}]
    steps += [{"key": copy, "name": name + (f" ({i})" if i > 1 else ""), "extrude": f"{key}base_sketch", "depth": plate["depth"], "start": start}
              for i, (copy, start) in enumerate(zip(copies, starts), 1)]
    if plate["pockets"]:
        entities, constraints = plate["pockets"]
        constraints = [{**c, "entities": [e.replace("ext:base_sketch/", f"ext:{key}base_sketch/") for e in c["entities"]]}
                       if "entities" in c else c for c in constraints]
        steps.append({"key": f"{key}pocket_sketch", "name": say(f"{name}: lightening sketch", f"{name}: desenho do alívio"), "plane": "Top", "sketch": (entities, constraints)})
        cut = {"key": f"{key}pockets", "name": say(f"{name}: lightening", f"{name}: alívio de peso")}
        if plate["lighten"]:  # from the lowest copy up
            low, *above = [copy for _, copy in sorted(zip(starts, copies))]
            steps.append({**cut, "lighten": f"{key}pocket_sketch", "plate": low, "copies": above, "options": plate["lighten"],
                          "volume": plate["report"]["volume_mm3"]})
        else:
            steps.append({**cut, "extrude": f"{key}pocket_sketch", "cut": copies})
    return steps


def _hole_places(holes: Dict[str, Dict[str, Any]], anchor: Tuple[str, Vec] = ORIGIN) -> List[tuple]:
    """The first hole of each group from the anchor, the others from that one. A hole with `on` lies on that point."""
    return [(f"{i}.center", h["at"], *((h["on"], h["at"]) if h.get("on") else anchor if h["first"] == i
                                       else (f"{h['first']}.center", holes[h["first"]]["at"])))
            for i, h in holes.items()]


def _base_sketch(holes: Dict[str, Dict[str, Any]], edge: List[tuple], wrapped: Optional[list], anchor: Tuple[str, Vec]):
    """Holes and outline."""
    entities = [{"id": i, "type": "circle", "center": list(h["at"]), "radius": h["d"] / 2} for i, h in holes.items()]
    constraints = _sized("DIAMETER", [(i, _text(h["d"])) for i, h in holes.items()])
    ids = list(holes)
    places = _hole_places(holes) if anchor == ORIGIN else [
        (f"{i}.center", h["at"], f"ext:master_sketch/{i}.center", h["at"]) for i, h in holes.items()]
    names = [f"borda{i}" for i in range(len(edge))]
    entities += [_entity(n, c) for n, c in zip(names, edge)]
    if wrapped:
        arcs, lines = names[::2], names[1::2]
        around = [ids[i] for i, _, _ in wrapped]
        constraints += [_pair("CONCENTRIC", a, h) for a, h in zip(arcs, around)]
        constraints += _sized("RADIUS", [(a, holes[h]["skin_text"]) for a, h in zip(arcs, around)]) + _loop(lines, arcs)
    else:
        constraints += _joined(names, edge)
        constraints += [{"type": "RADIUS", "entity": n, "value": _text(c[2])} for n, c in zip(names, edge) if c[0] == "c"]
        places += [(_ends(n, c)[0], _point(c, 0), *anchor) for n, c in zip(names, edge)]
    for place in places:
        e, c = _place(*place)
        entities += e
        constraints += c
    return entities, constraints


def _rib_lines(holes: Dict[str, Dict[str, Any]], ribs: list, anchor: Tuple[str, Vec], **extra: Any):
    entities, constraints = [], []
    for i, rib in enumerate(ribs):
        ends = [holes[r]["at"] if isinstance(r, str) else r for r in rib]
        entities.append({"id": f"nervura{i}", "type": "line", "start": list(ends[0]), "end": list(ends[1]), **extra})
        for end, ref, p in zip(("start", "end"), rib, ends):
            if isinstance(ref, str):
                constraints.append(_pair("COINCIDENT", f"nervura{i}.{end}", f"ext:base_sketch/{ref}.center"))
            else:
                e, c = _place(f"nervura{i}.{end}", p, *anchor)
                entities += e
                constraints += c
    return entities, constraints


def _pocket_sketch(pockets: List[Pocket], holes: Dict[str, Dict[str, Any]], ribs: list, edge: List[tuple],
                   radii: Dict[int, str], size: Dict[str, str], anchor: Tuple[str, Vec]):
    """`ext:base_sketch/` in a ref stands for the first sketch, whose id is known only after it is created."""
    entities, constraints = _rib_lines(holes, ribs, anchor, construction=True)
    corners = []
    ids = list(holes)
    for n, pocket in enumerate(pockets):
        cs, tags = [c for c, _ in pocket], [t for _, t in pocket]
        names = [f"bolso{n}_{i}" for i in range(len(cs))]
        entities += [_entity(name, c) for name, c in zip(names, cs)]
        constraints += _joined(names, cs)
        smooth = [0] * len(cs)  # joints without a corner: the tangency replaces a dimension of one arc
        for i, tag in enumerate(tags):
            if tag is None:
                corners.append(names[i])
            if tag is None or tags[i - 1] is None:
                constraints.append(_pair("TANGENT", names[i - 1], names[i]))
            elif cs[i][0] == "c" or cs[i - 1][0] == "c":
                constraints.append(_pair("TANGENT", names[i - 1], names[i]))
                smooth[i if cs[i][0] == "c" else i - 1] += 1
            else:
                raise ValueError("two ribs in the same line must meet at a hole: use one longer rib")
        for name, c, tag, joints in zip(names, cs, tags, smooth):
            if tag is None:
                continue
            kind, i = tag[0], tag[1]
            if c[0] == "l":
                ref, gap, side = (f"nervura{i}", f"{size['ribWidth']}/2", tag[2]) if kind == "rib" else (
                    f"ext:base_sketch/borda{i}", size["border"], "LEFT")
                constraints += [_pair("PARALLEL", name, ref),
                                _pair("DISTANCE", f"{name}.start", ref, value=gap, side=side)]
                continue
            center, value = {
                "hole": lambda: (f"ext:base_sketch/{ids[i]}.center", holes[ids[i]]["boss_text"]),
                "tip": lambda: (f"nervura{i}.{tag[2]}", f"{size['ribWidth']}/2"),
                "corner": lambda: (f"ext:base_sketch/{_ends(f'borda{i}', edge[i])[0]}", size["border"]),
                "edge": lambda: (f"ext:base_sketch/borda{i}.center", f"{radii[i]}{'-' if c[4] > 0 else '+'}{size['border']}"),
            }[kind]()
            if joints == 2 and abs(abs(c[4]) - math.pi) < 1e-3:
                # Between parallel lines the radius is already known, but the arc can slide: hold it by its diameter.
                a, b = _point(c, 0), _point(c, 1)
                chord = f"{name}_diametro"
                entities.append({"id": chord, "type": "line", "start": list(a), "end": list(b), "construction": True})
                constraints += [_pair("COINCIDENT", f"{chord}.{end}", ref) for end, ref in zip(("start", "end"), _ends(name, c))]
                constraints.append(_pair("COINCIDENT", center, chord))
                continue
            if joints < 2:
                constraints.append(_pair("COINCIDENT", f"{name}.center", center))
            if joints != 1:
                constraints.append({"type": "RADIUS", "entity": name, "value": value})
    return entities, constraints + _sized("RADIUS", [(c, size["cornerRadius"]) for c in corners])


def _draw(poly: List[Vec], pockets: List[Pocket], holes: Dict[str, Dict[str, Any]], boxes: List[tuple] = ()) -> bytes:
    xs, ys = zip(*poly)
    pad, scale = 40, 1320 / max(max(xs) - min(xs), max(ys) - min(ys))
    size = [int((max(v) - min(v)) * scale) + 2 * pad for v in (xs, ys)]
    image = Image.new("RGB", size, "white")
    pen, font = ImageDraw.Draw(image), ImageFont.load_default(18)

    def px(p: Vec) -> Vec:
        return pad + (p[0] - min(xs)) * scale, size[1] - pad - (p[1] - min(ys)) * scale

    pen.polygon([px(p) for p in poly], fill="#c9d3e0", outline="#1f2937", width=2)
    for pocket in pockets:
        pen.polygon([px(p) for p in _polyline([c for c, _ in pocket])], fill="white", outline="#1f2937", width=2)
    for x0, y0, x1, y1 in boxes:
        pen.rectangle([*px((x0, y1)), *px((x1, y0))], outline="#d97706", width=2)
    for name, h in holes.items():
        x, y = px(h["at"])
        for r, color, fill in ((h["reach"], "#d97706", None), (h["d"] / 2, "#1f2937", "white")):
            r *= scale
            pen.ellipse([x - r, y - r, x + r, y + r], outline=color, fill=fill, width=2)
        pen.text((x, y), h.get("label", name), fill="#b91c1c", font=font, anchor="mm")
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()
