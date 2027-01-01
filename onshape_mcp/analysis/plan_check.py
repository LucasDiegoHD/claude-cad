"""Check planned parts against an assembly before anything is created.

The planned parts come from the generators or from a few numbers, and the assembly from the
memory of the plugin. Parts that already exist are not compared with each other.
"""

from __future__ import annotations

import asyncio
import math
from functools import lru_cache
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..lang import say
from ..api.assembly_batch import placement
from ..api.memory import NotRemembered
from ..builders._units import parse_length
from ..builders.plate_layout import _inside
from .collision import IDENTITY, Mesh, MeshStore, Vec, _mm, _bounds, leaf_parts, overlap, world_box

Point = Tuple[float, float]
Slab = Tuple[float, float, Tuple[List[List[Point]], List[List[Point]]]]
# Frames of the planes of Onshape: where x, y and the normal of a sketch go in the world.
PLANES = {
    "Top": IDENTITY,
    "Right": [0, 0, 1, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1],
    "Front": [1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0, 0, 0, 0, 1],
}
# mm: diameter, head diameter, head height (socket cap, ASME B18.3), nut across corners, nylon nut height (approximate)
SCREWS = {
    "#8-32": (4.166, 6.86, 4.17, 10.1, 6.1),
    "#10-32": (4.826, 7.92, 4.83, 11.0, 6.4),
    "1/4-20": (6.35, 9.53, 6.35, 12.9, 8.4),
}


def _size(value: Any) -> float:
    return parse_length(value).meters * 1e3


def _cross(o: Point, a: Point, b: Point) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _area(poly: Sequence[Point]) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, [*poly[1:], poly[0]])) / 2


def _clean(poly: Sequence[Point], left: bool) -> List[Point]:
    """No repeated points, counterclockwise when `left`."""
    out: List[Point] = []
    for p in poly:
        if not out or math.dist(p, out[-1]) > 1e-6:
            out.append((float(p[0]), float(p[1])))
    if len(out) > 1 and math.dist(out[0], out[-1]) <= 1e-6:
        out.pop()
    if len(out) < 3 or abs(_area(out)) < 1e-9:
        raise ValueError("a contour needs 3 points or more that are not in a line")
    return out if (_area(out) > 0) == left else out[::-1]


def _cuts(p: Point, q: Point, a: Point, b: Point) -> bool:
    """Whether segment pq meets segment ab anywhere but at a shared end."""
    if p in (a, b) or q in (a, b):
        return False
    d1, d2, d3, d4 = _cross(p, q, a), _cross(p, q, b), _cross(a, b, p), _cross(a, b, q)
    return d1 * d2 <= 0 and d3 * d4 <= 0 and not (d1 == d2 == 0)


def triangulate(outer: Sequence[Point], holes: Sequence[Sequence[Point]]) -> List[Tuple[Point, Point, Point]]:
    """Triangles of a contour with holes strictly inside it: a bridge to each hole, then ear clipping."""
    ring = _clean(outer, True)
    rest = sorted((_clean(h, False) for h in holes), key=lambda h: -max(p[0] for p in h))
    if any(not _inside(ring, p) for h in rest for p in h):
        raise ValueError("a hole touches the edge of its part")
    while rest:
        hole = rest.pop(0)
        start = max(range(len(hole)), key=lambda i: hole[i][0])
        m = hole[start]
        walls = [e for loop in (ring, hole, *rest) for e in zip(loop, [*loop[1:], loop[0]])]
        for i in sorted(range(len(ring)), key=lambda i: math.dist(ring[i], m)):
            p, before, after = ring[i], ring[i - 1], ring[(i + 1) % len(ring)]
            convex = _cross(before, p, after) > 0
            inside = (_cross(before, p, m) > 0 and _cross(p, after, m) > 0) if convex else (
                _cross(before, p, m) > 0 or _cross(p, after, m) > 0)
            if inside and not any(_cuts(m, p, a, b) for a, b in walls):
                ring = ring[:i + 1] + hole[start:] + hole[:start + 1] + ring[i:]
                break
        else:
            raise ValueError("a hole touches the edge of its part or another hole")
    out, n = [], len(ring)
    before, after = [k - 1 for k in range(n)], [(k + 1) % n for k in range(n)]
    before[0] = n - 1

    def turn(k: int) -> float:
        return _cross(ring[before[k]], ring[k], ring[after[k]])

    bent = {k for k in range(n) if turn(k) <= 0}
    k = tried = 0
    while n > 2:
        a, b, c = ring[before[k]], ring[k], ring[after[k]]
        size = turn(k)
        flat = abs(size) <= 1e-9
        ear = size > 1e-9
        if ear:
            (x0, y0), (x1, y1) = _bounds2((a, b, c))
            ear = not any(
                x0 <= p[0] <= x1 and y0 <= p[1] <= y1 and p not in (a, b, c)
                and _cross(a, b, p) >= 0 and _cross(b, c, p) >= 0 and _cross(c, a, p) >= 0 for p in map(ring.__getitem__, bent))
        # A corner in a line goes only when no ear is left: before that it may hold two parts of the contour together.
        if ear or flat and tried >= n:
            if ear:
                out.append((a, b, c))
            i, j = before[k], after[k]
            after[i], before[j] = j, i
            bent.discard(k)
            for m in (i, j):
                (bent.add if turn(m) <= 0 else bent.discard)(m)
            n, tried, k = n - 1, 0, j
        else:
            tried += 1
            k = after[k]
            if tried > 2 * n:
                raise ValueError("a contour crosses itself")
    return out


def prism(low: float, high: float, outer: Sequence[Point], holes: Sequence[Sequence[Point]] = ()) -> Mesh:
    """Solid between two heights, in mm; the mesh is in meters."""
    if high - low <= 0:
        raise ValueError("a part needs a positive height")

    def at(p: Point, z: float) -> Vec:
        return p[0] / 1e3, p[1] / 1e3, z / 1e3

    tris = []
    for a, b, c in triangulate(outer, holes):
        tris += [(at(a, high), at(b, high), at(c, high), (0.0, 0.0, 1.0)), (at(a, low), at(c, low), at(b, low), (0.0, 0.0, -1.0))]
    for loop in (_clean(outer, True), *(_clean(h, False) for h in holes)):
        for p, q in zip(loop, [*loop[1:], loop[0]]):
            far = math.dist(p, q)
            n = ((q[1] - p[1]) / far, (p[0] - q[0]) / far, 0.0)
            tris += [(at(p, low), at(q, low), at(q, high), n), (at(p, low), at(q, high), at(p, high), n)]
    return Mesh(tris)


def _circle(center: Sequence[float], diameter: float) -> List[Point]:
    # flat sides at most 0.02 mm off the circle
    sides = 4 * max(4, math.ceil(math.pi / math.acos(1 - 0.02 / max(diameter / 2, 0.1)) / 4))
    return [(center[0] + diameter / 2 * math.cos(k * math.tau / sides), center[1] + diameter / 2 * math.sin(k * math.tau / sides))
            for k in range(sides)]


def _box(x0: float, y0: float, x1: float, y1: float) -> List[Point]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def slab_meshes(slabs: Sequence[Slab]) -> List[Mesh]:
    """The slabs of a part of the generators. The middle of a tube is open at its ends, so it becomes its two walls."""
    out = []
    for low, high, (filled, empty) in slabs:
        for outer in filled:
            (x0, y0), (x1, y1) = _bounds2(outer)
            open_ = next((h for h in empty if _touches(_bounds2(h), ((x0, y0), (x1, y1)))), None)
            if open_ is None:
                out.append(prism(low, high, outer, empty))
                continue
            (a0, b0), (a1, b1) = _bounds2(open_)
            sides = [(x0, y0, x1, b0), (x0, b1, x1, y1), (x0, b0, a0, b1), (a1, b0, x1, b1)]
            out += [prism(low, high, _box(*s)) for s in sides if s[2] - s[0] > 1e-6 and s[3] - s[1] > 1e-6]
    return out


def _bounds2(poly: Sequence[Point]) -> Tuple[Point, Point]:
    xs, ys = zip(*poly)
    return (min(xs), min(ys)), (max(xs), max(ys))


def _touches(inner: Tuple[Point, Point], outer: Tuple[Point, Point]) -> bool:
    return any(abs(i[k] - o[k]) < 1e-6 for i, o in zip(inner, outer) for k in (0, 1))


def _contour(spec: Dict[str, Any]) -> List[Point]:
    given = [k for k in ("outline", "rect", "diameter") if k in spec]
    if len(given) != 1:
        raise ValueError("a contour is one of outline, rect or diameter (with `at`)")
    if "rect" in spec:
        return _box(*(_size(v) for v in spec["rect"]))
    if "diameter" in spec:
        return _circle([_size(v) for v in spec.get("at", (0, 0))], _size(spec["diameter"]))
    return [(_size(x), _size(y)) for x, y in spec["outline"]]


def _frame(at: Sequence[Any], direction: Sequence[float]) -> List[float]:
    """Frame with its Z along `direction`, at a point in mm."""
    size = math.hypot(*direction)
    if len(direction) != 3 or not size:
        raise ValueError("direction is [x, y, z]")
    d = [v / size for v in direction]
    helper = (1.0, 0.0, 0.0) if abs(d[0]) < 0.9 else (0.0, 1.0, 0.0)
    e1 = [helper[(k + 1) % 3] * d[(k + 2) % 3] - helper[(k + 2) % 3] * d[(k + 1) % 3] for k in range(3)]
    n = math.hypot(*e1)
    e1 = [v / n for v in e1]
    e2 = [d[(k + 1) % 3] * e1[(k + 2) % 3] - d[(k + 2) % 3] * e1[(k + 1) % 3] for k in range(3)]
    p = [_size(v) / 1e3 for v in at]
    return [v for k in range(3) for v in (e1[k], e2[k], d[k], p[k])] + [0.0, 0.0, 0.0, 1.0]


@lru_cache(maxsize=256)
def _round_bar(z0: float, z1: float, diameter: float) -> Mesh:
    return prism(z0, z1, _circle((0, 0), diameter))


def _screw(spec: Dict[str, Any]) -> List[Tuple[str, Mesh, bool]]:
    """(what, mesh, may be inside `into`) for the shank, the head, the nut and the room for the tool."""
    if spec["size"] not in SCREWS:
        raise ValueError(f"screw size is one of {list(SCREWS)}")
    d, head, high, nut, nut_high = SCREWS[spec["size"]]
    head, high, length = _size(spec.get("headDiameter", head)), _size(spec.get("headHeight", high)), _size(spec["length"])
    out = [(say("body", "corpo"), _round_bar(0, length, d), True), (say("head", "cabeça"), _round_bar(-high, 0, head), False)]
    if "nutAt" in spec:
        at, nut_high = _size(spec["nutAt"]), _size(spec.get("nutHeight", nut_high))
        if at >= length:
            raise ValueError("nutAt is the distance from the head to the nut, less than the length")
        out.append(("porca", _round_bar(at, at + nut_high, nut), False))
    if spec.get("access"):
        out.append((say("room for the tool", "espaço da chave"), _round_bar(-high - _size(spec["access"]), -high, head), False))
    return out


async def check_plan(store: MeshStore, definition: Optional[Dict[str, Any]], spec: Dict[str, Any],
                     generated: Sequence[Dict[str, Any]] = ()) -> Dict[str, Any]:
    """Overlaps that the plan would make. `generated`: answers of generate_set or generate_belts."""
    tol = _size(spec.get("toleranceMm", 0.1)) / 1e3
    # a solid: name, mesh, transform, group (parts of one group are not compared), ids of the parts it may enter
    new: List[Dict[str, Any]] = []
    missing: Dict[Tuple, str] = {}

    async def shape(part: Dict[str, Any], label: str) -> Optional[Mesh]:
        try:
            await store.load([part])
        except NotRemembered:
            missing[store._source(part)] = label
            return None
        return store.get(part)

    unread: List[str] = []
    for n, plan in enumerate(generated):
        for part in plan["parts"]:
            if part["kind"] != "component":  # `insert` brings its real shape
                new += [{"name": part["name"], "mesh": m, "at": PLANES[plan["plane"]], "group": f"set{n}"} for m in slab_meshes(part["slabs"])]
    for n, item in enumerate(spec.get("solids") or []):
        z0, z1 = (_size(v) for v in item["z"])
        if item.get("plane", "Top") not in PLANES:
            raise ValueError(f"plane is one of {list(PLANES)}")
        new.append({"name": item["name"], "mesh": prism(z0, z1, _contour(item), [_contour(h) for h in item.get("holes") or []]),
                    "at": PLANES[item.get("plane", "Top")], "group": f"solid{n}"})
    for n, item in enumerate(spec.get("insert") or []):
        name = item.get("key") or item.get("name") or f"insert {n + 1}"
        if item.get("isAssembly"):
            unread.append(f"{name}: an assembly, its parts are not read")
            continue
        part = {"documentId": item.get("documentId"), "documentVersion": item.get("versionId"), "elementId": item["partStudioElementId"],
                "partId": item.get("partId"), "configuration": item.get("configuration")}
        if (mesh := await shape(part, name)) is not None:
            new.append({"name": name, "mesh": mesh, "at": placement(item), "group": f"insert{n}"})
    for n, item in enumerate(spec.get("screws") or []):
        name = item.get("name") or f"parafuso {n + 1}"
        new += [{"name": f"{name}: {what}", "mesh": mesh, "at": _frame(item["at"], item["direction"]), "group": f"screw{n}",
                 "into": item.get("into") or [] if threaded else []} for what, mesh, threaded in _screw(item)]

    moves = {m["instanceId"]: placement(m) for m in spec.get("move") or []}
    away, ignored = set(spec.get("remove") or []), set(spec.get("ignore") or [])
    old: List[Dict[str, Any]] = []
    if definition is not None:
        parts = [p for p in leaf_parts(definition) if p["path"][0] not in away | ignored]
        unknown = (moves.keys() | away | ignored) - {p["path"][0] for p in leaf_parts(definition)}
        if unknown:
            raise ValueError(f"not in the assembly: {sorted(unknown)}")
        for part in parts:
            if (mesh := await shape(part, part["label"])) is None:
                continue
            first = part["path"][0]
            row = {"name": part["label"], "id": first, "mesh": mesh, "at": part["transform"], "group": first}
            if first in moves:
                m, t = moves[first], part["transform"]
                row["at"] = [sum(m[4 * r + k] * t[4 * k + c] for k in range(4)) for r in range(4) for c in range(4)]
                row["group"] = "moved"  # they move together
                new.append(row)
            else:
                old.append(row)
    if spec.get("swerve"):
        from .swerve import swerve_solids  # it imports this module

        old += [{"name": name, "mesh": mesh, "at": IDENTITY, "group": "swerve"} for name, mesh in swerve_solids(spec["swerve"])]
    if definition is None and (moves or away or ignored):
        raise ValueError("move, remove and ignore need the assembly")
    if not new and not missing and not unread:
        raise ValueError("nothing to check: pass set, belts, solids, insert, screws or move")

    for row in (*new, *old):
        row["box"] = world_box(row["mesh"], row["at"])
    found: Dict[Tuple[str, str], List[Vec]] = {}
    partial = []
    for i, a in enumerate(new):
        for b in (*new[i + 1:], *old):
            if a["group"] == b["group"] or any(
                    min(a["box"][1][k], b["box"][1][k]) - max(a["box"][0][k], b["box"][0][k]) <= tol for k in range(3)):
                continue
            if any({x["name"], x.get("id")} & set(y.get("into") or []) for x, y in ((a, b), (b, a))):
                continue
            points, complete = await asyncio.to_thread(overlap, a["mesh"], a["at"], b["mesh"], b["at"], tol)
            if points:
                found.setdefault((a["name"], b["name"]), []).extend(points)
            elif not complete:
                partial.append([a["name"], b["name"]])
    overlaps = []
    for (a, b), points in found.items():
        lo, hi = _bounds(points)
        overlaps.append({"a": a, "b": b, "found_from_mm": _mm(lo), "found_to_mm": _mm(hi)})
    out: Dict[str, Any] = {"clear": not (overlaps or partial or missing or unread), "planned_solids": len(new), "existing_parts": len(old),
                           "overlaps": overlaps}
    if partial:
        out["partly_checked"] = partial
    if unread:
        out["not_checked"] = unread
    if missing:
        out["not_remembered"] = {"calls_to_read": len(missing), "for_example": list(missing.values())[:8]}
    return out
