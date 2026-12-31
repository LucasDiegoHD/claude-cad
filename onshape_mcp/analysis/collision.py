"""Solid interference between assembly instances, from Onshape's tessellation.

Bounding boxes flag every part inside a tube or a U-shaped frame. Here two
parts overlap only when a point of one is inside the other, deeper than the
tolerance. Contact and zero-clearance fits do not count.
"""

from __future__ import annotations

import asyncio
import math
from collections import defaultdict
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

Vec = Tuple[float, float, float]
IDENTITY = [1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0]
_CELLS = 32
_MAX_SAMPLES = 1500
_ENOUGH_POINTS = 12


def _sub(a: Sequence[float], b: Sequence[float]) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Sequence[float], b: Sequence[float]) -> Vec:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def apply(m: Sequence[float], p: Sequence[float]) -> Vec:
    return tuple(m[r] * p[0] + m[r + 1] * p[1] + m[r + 2] * p[2] + m[r + 3] for r in (0, 4, 8))  # type: ignore


def relative(a: Sequence[float], b: Sequence[float]) -> List[float]:
    """Transform from the frame of `a` to the frame of `b`: inverse(b) * a, both rigid."""
    out = []
    for r in range(3):
        col = (b[r], b[4 + r], b[8 + r])
        out += [_dot(col, (a[c], a[4 + c], a[8 + c])) for c in range(3)]
        out.append(_dot(col, (a[3] - b[3], a[7] - b[7], a[11] - b[11])))
    return out + [0.0, 0.0, 0.0, 1.0]


def _bounds(points: Sequence[Sequence[float]]) -> Tuple[Vec, Vec]:
    return (tuple(min(p[i] for p in points) for i in range(3)),  # type: ignore
            tuple(max(p[i] for p in points) for i in range(3)))


def _edges(triangles: Sequence[Tuple[Vec, Vec, Vec, Vec]]) -> List[Tuple[Vec, Vec]]:
    return list({(p, q) if p < q else (q, p): None for t in triangles for p, q in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0]))})


class Mesh:
    """Triangles of one solid in its own frame, with grids for fast lookups."""

    def __init__(self, triangles: List[Tuple[Vec, Vec, Vec, Vec]]):
        """Each triangle is (a, b, c, outward normal)."""
        if not triangles:
            raise ValueError("empty mesh")
        self.tris = triangles
        self.points = list({p for t in triangles for p in t[:3]})
        self.lo, self.hi = _bounds(self.points)
        self._cell = max(_sub(self.hi, self.lo)) / _CELLS or 1.0
        self._space: Dict[Tuple[int, int, int], List[int]] = defaultdict(list)
        self._rays: Dict[Tuple[int, int], List[int]] = defaultdict(list)
        for i, t in enumerate(triangles):
            lo, hi = _bounds(t[:3])
            for key in self._keys(lo, hi):
                self._space[key].append(i)
            for cy in range(self._at(lo[1], 1), self._at(hi[1], 1) + 1):
                for cz in range(self._at(lo[2], 2), self._at(hi[2], 2) + 1):
                    self._rays[cy, cz].append(i)
        self.edges = _edges(triangles)

    def _at(self, value: float, axis: int) -> int:
        return int(math.floor((value - self.lo[axis]) / self._cell))

    def _keys(self, lo: Sequence[float], hi: Sequence[float]) -> Iterator[Tuple[int, int, int]]:
        ranges = [range(max(self._at(lo[i], i), 0), min(self._at(hi[i], i), _CELLS) + 1) for i in range(3)]
        for x in ranges[0]:
            for y in ranges[1]:
                for z in ranges[2]:
                    yield x, y, z

    def near(self, lo: Sequence[float], hi: Sequence[float]) -> List[int]:
        return list({i for key in self._keys(lo, hi) for i in self._space.get(key, ())})

    def contains(self, p: Sequence[float]) -> bool:
        """Parity of the triangles crossed by a ray along +X."""
        # A tiny offset keeps the ray away from shared edges and vertices.
        y, z = p[1] + 1.37e-8, p[2] + 2.11e-8
        crossed = 0
        for i in self._rays.get((self._at(y, 1), self._at(z, 2)), ()):
            a, b, c, _ = self.tris[i]
            det = (b[1] - a[1]) * (c[2] - a[2]) - (c[1] - a[1]) * (b[2] - a[2])
            if det == 0:
                continue
            u = ((y - a[1]) * (c[2] - a[2]) - (c[1] - a[1]) * (z - a[2])) / det
            v = ((b[1] - a[1]) * (z - a[2]) - (y - a[1]) * (b[2] - a[2])) / det
            if u >= 0 and v >= 0 and u + v <= 1:
                crossed += a[0] + u * (b[0] - a[0]) + v * (c[0] - a[0]) > p[0]
        return crossed % 2 == 1

    def is_deep(self, p: Vec, tol: float) -> bool:
        """Inside the solid and farther than `tol` from its surface."""
        if any(p[i] < self.lo[i] + tol or p[i] > self.hi[i] - tol for i in range(3)):
            return False
        if not self.contains(p):
            return False
        box = tuple(v - tol for v in p), tuple(v + tol for v in p)
        return all(_distance(p, self.tris[i]) > tol for i in self.near(*box))


def _distance(p: Vec, t: Tuple[Vec, Vec, Vec, Vec]) -> float:
    """Distance from a point to a triangle."""
    a, b, c, _ = t
    n = _cross(_sub(b, a), _sub(c, a))
    nn = _dot(n, n)
    if nn > 0 and all(_dot(_cross(_sub(q, s), _sub(p, s)), n) >= 0 for s, q in ((a, b), (b, c), (c, a))):
        return abs(_dot(_sub(p, a), n)) / math.sqrt(nn)
    best = math.inf
    for s, q in ((a, b), (b, c), (c, a)):
        d = _sub(q, s)
        k = max(0.0, min(1.0, _dot(_sub(p, s), d) / (_dot(d, d) or 1.0)))
        best = min(best, math.dist(p, (s[0] + k * d[0], s[1] + k * d[1], s[2] + k * d[2])))
    return best


def _hit(p: Vec, d: Vec, t: Tuple[Vec, Vec, Vec, Vec]) -> Optional[float]:
    """Where the segment p + k*d, 0 <= k <= 1, crosses the triangle."""
    e1, e2 = _sub(t[1], t[0]), _sub(t[2], t[0])
    h = _cross(d, e2)
    det = _dot(e1, h)
    if abs(det) < 1e-18:
        return None
    s = _sub(p, t[0])
    u = _dot(s, h) / det
    q = _cross(s, e1)
    v, k = _dot(d, q) / det, _dot(e2, q) / det
    return k if u >= 0 and v >= 0 and u + v <= 1 and 0 <= k <= 1 else None


def _points_inside(a: Mesh, b: Mesh, to_b: Sequence[float], tol: float) -> Tuple[List[Vec], bool]:
    """Points of `a` deep inside `b`, in the frame of `b`; and whether every candidate was tried."""
    lo, hi = b.lo, b.hi
    # Only the triangles of `a` near the box of `b`: a screw does not need the whole plate.
    to_a = relative(IDENTITY, to_b)
    corners = [apply(to_a, (x, y, z)) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    near_lo, near_hi = _bounds(corners)
    tris = [a.tris[i] for i in sorted(a.near([v - tol for v in near_lo], [v + tol for v in near_hi]))]
    edges = a.edges if len(tris) == len(a.tris) else _edges(tris)

    def meets(points: Sequence[Vec]) -> bool:
        return all(min(p[i] for p in points) <= hi[i] and max(p[i] for p in points) >= lo[i] for i in range(3))

    found: List[Vec] = []
    tried = 0

    def test(p: Vec) -> None:
        nonlocal tried
        tried += 1
        if b.is_deep(p, tol):
            found.append(p)

    moved = {p: apply(to_b, p) for p in {p for t in tris for p in t[:3]}}
    # A point just under each triangle: finds duplicates and parts fully inside.
    for t in tris:
        tri = [moved[p] for p in t[:3]]
        if not meets(tri):
            continue
        n = [_dot(to_b[r:r + 3], t[3]) for r in (0, 4, 8)]
        test(tuple(sum(p[i] for p in tri) / 3 - 2 * tol * n[i] for i in range(3)))  # type: ignore
        if len(found) >= _ENOUGH_POINTS or tried >= _MAX_SAMPLES:
            break
    complete = tried < _MAX_SAMPLES
    tried = 0
    # Between two crossings an edge of `a` is either all inside `b` or all outside.
    for p0, q0 in edges:
        if len(found) >= _ENOUGH_POINTS:
            break
        if tried >= _MAX_SAMPLES:
            complete = False
            break
        p, q = moved[p0], moved[q0]
        if not meets((p, q)):
            continue
        d = _sub(q, p)
        box = tuple(min(p[i], q[i]) for i in range(3)), tuple(max(p[i], q[i]) for i in range(3))
        hits = sorted(k for i in b.near(*box) if (k := _hit(p, d, b.tris[i])) is not None)
        if hits:
            stops = [0.0, *hits, 1.0]
            for k0, k1 in zip(stops, stops[1:]):
                if (k1 - k0) * math.dist(p, q) > 2 * tol:
                    k = (k0 + k1) / 2
                    test((p[0] + k * d[0], p[1] + k * d[1], p[2] + k * d[2]))
    return found, complete


def overlap(a: Mesh, ta: Sequence[float], b: Mesh, tb: Sequence[float], tol: float) -> Tuple[List[Vec], bool]:
    """World points where the two solids overlap, and whether the search was complete."""
    into_a, done_a = _points_inside(b, a, relative(tb, ta), tol)
    into_b, done_b = _points_inside(a, b, relative(ta, tb), tol)
    points = [apply(ta, p) for p in into_a] + [apply(tb, p) for p in into_b]
    return points, bool(points) or (done_a and done_b)


def world_box(mesh: Mesh, transform: Sequence[float]) -> Tuple[Vec, Vec]:
    return _bounds([apply(transform, p) for p in mesh.points])


def leaf_parts(definition: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Every visible part of the assembly, at any depth, with its world transform."""
    def key(x: Dict[str, Any]) -> Tuple:
        return (x.get("documentId"), x.get("elementId"), x.get("documentMicroversion"),
                x.get("fullConfiguration") or x.get("configuration"))

    root = definition.get("rootAssembly") or {}
    subs = {key(s): s for s in definition.get("subAssemblies") or []}
    out = []
    for occ in root.get("occurrences") or []:
        level, names, inst = root, [], None
        for node in occ.get("path") or []:
            inst = next((i for i in (level or {}).get("instances") or [] if i.get("id") == node), None)
            if inst is None or inst.get("suppressed"):
                inst = None
                break
            names.append(inst.get("name") or node)
            level = subs.get(key(inst)) if inst.get("type") == "Assembly" else None
        if inst and inst.get("type") == "Part":
            out.append({**inst, "path": occ["path"], "label": " / ".join(names),
                        "transform": occ.get("transform") or IDENTITY, "hidden": bool(occ.get("hidden"))})
    return out


class MeshStore:
    """Tessellation of the parts of an assembly: one request per Part Studio."""

    def __init__(self, client: Any, document_id: str, workspace_id: str):
        self.client, self.did, self.wid = client, document_id, workspace_id
        self._bodies: Dict[Tuple, Dict[Optional[str], Dict[str, Any]]] = {}
        self._meshes: Dict[Tuple, Optional[Mesh]] = {}

    def _source(self, part: Dict[str, Any]) -> Tuple:
        did = part.get("documentId") or self.did
        if part.get("documentVersion"):
            where = f"v/{part['documentVersion']}"
        elif did == self.did:
            where = f"w/{self.wid}"
        else:
            where = f"m/{part['documentMicroversion']}"
        return did, where, part["elementId"], part.get("fullConfiguration") or part.get("configuration") or ""

    def get(self, part: Dict[str, Any]) -> Optional[Mesh]:
        """The solid of the part. Without a partId, the first one of its Part Studio."""
        source = self._source(part)
        key = (*source, part.get("partId"))
        if key not in self._meshes:
            bodies = self._bodies.get(source, {})
            ids = [part["partId"]] if part.get("partId") else list(bodies)
            tris = next((t for i in ids if (t := list(_triangles(bodies.get(i) or {})))), None)
            self._meshes[key] = Mesh(tris) if tris else None
        return self._meshes[key]

    def faces(self, part: Dict[str, Any]) -> List[Dict[str, Any]]:
        bodies = self._bodies.get(self._source(part), {})
        body = bodies.get(part["partId"]) if part.get("partId") else next(iter(bodies.values()), None)
        return (body or {}).get("faces") or []

    async def load(self, parts: List[Dict[str, Any]]) -> None:
        async def fetch(source: Tuple) -> None:
            did, where, eid, config = source
            # No partId: the whole Part Studio costs the same call, and one answer then serves every part of it.
            params: Dict[str, Any] = {"chordTolerance": 0.00005, "angleTolerance": 0.35}
            if config and config != "default":
                params["configuration"] = config
            if did != self.did:
                params["linkDocumentId"] = self.did
            doc = await self.client.get(f"/api/v9/partstudios/d/{did}/{where}/e/{eid}/tessellatedfaces", params=params)
            self._bodies[source] = {body.get("id"): body for body in doc.get("bodies") or []}

        await asyncio.gather(*(fetch(s) for s in {self._source(p) for p in parts} - self._bodies.keys()))


def _triangles(body: Dict[str, Any]) -> Iterator[Tuple[Vec, Vec, Vec, Vec]]:
    for face in body.get("faces") or []:
        for facet in face.get("facets") or []:
            pts = [(v["x"], v["y"], v["z"]) for v in facet.get("vertices") or []]
            for i in range(1, len(pts) - 1):
                a, b, c = pts[0], pts[i], pts[i + 1]
                n = _cross(_sub(b, a), _sub(c, a))
                size = math.sqrt(_dot(n, n))
                if size == 0:
                    continue
                given = facet.get("normal")
                sign = -1.0 if given and _dot(n, (given["x"], given["y"], given["z"])) < 0 else 1.0
                yield a, b, c, tuple(sign * v / size for v in n)  # type: ignore


def _mm(p: Sequence[float]) -> List[float]:
    return [round(v * 1e3, 2) for v in p]


async def check_collisions(
    store: MeshStore, definition: Dict[str, Any], tolerance_mm: float = 0.1, only: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Overlapping pairs and the size of the assembly at its current position. `only`: ids of the instances to read."""
    tol = tolerance_mm / 1e3
    parts = leaf_parts(definition)
    if only:
        unknown = set(only) - {p["path"][0] for p in parts}
        if unknown:
            raise ValueError(f"no visible part in the instances {sorted(unknown)}")
        parts = [p for p in parts if p["path"][0] in only]
    await store.load(parts)
    solids, unread = [], []
    for p in parts:
        mesh = store.get(p)
        if mesh is None:
            unread.append(p["label"])
        else:
            solids.append((p, mesh, world_box(mesh, p["transform"])))
    overlaps, partial, compared = [], [], 0
    for i, (pa, ma, ba) in enumerate(solids):
        for pb, mb, bb in solids[i + 1:]:
            if any(min(ba[1][k], bb[1][k]) - max(ba[0][k], bb[0][k]) <= tol for k in range(3)):
                continue
            compared += 1
            points, complete = await asyncio.to_thread(
                overlap, ma, pa["transform"], mb, pb["transform"], tol)
            if points:
                lo, hi = _bounds(points)
                overlaps.append({"a": pa["label"], "b": pb["label"], "found_from_mm": _mm(lo), "found_to_mm": _mm(hi)})
            elif not complete:
                partial.append([pa["label"], pb["label"]])
    out: Dict[str, Any] = {
        "clear": not (overlaps or partial or unread),
        "parts": len(parts),
        "pairs_with_crossing_boxes": compared,
        "overlaps": overlaps,
    }
    if solids:
        lo = [min(s[2][0][k] for s in solids) for k in range(3)]
        hi = [max(s[2][1][k] for s in solids) for k in range(3)]
        out["assembly_box_mm"] = {"min": _mm(lo), "max": _mm(hi), "size": _mm(_sub(hi, lo))}
    if unread:
        out["not_checked"] = unread
    if partial:
        out["partly_checked"] = partial
    return out
