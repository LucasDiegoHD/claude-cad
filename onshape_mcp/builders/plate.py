"""Expand a short plate description into constraint-first sketch specs.

A plate is drawn from the inside out: holes tied to other geometry, an arc
around each corner hole, tangent lines between the arcs, and pockets whose
edges follow a reference line. Written by hand that is about 100 constraints.
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple

from ._units import parse_length
from .sketch_constraints import _expr_length

Vec = Tuple[float, float]


def _mm(value: Any, default: Optional[float] = None) -> float:
    """Seed in mm. A `#variable` has no number here, so it takes the default."""
    try:
        return parse_length(value).meters * 1000
    except ValueError:
        if default is None:
            raise
        return default


def _unit(a: Vec, b: Vec) -> Vec:
    length = math.hypot(b[0] - a[0], b[1] - a[1])
    if length < 1e-6:
        raise ValueError(f"Two corners are at the same place: {a}")
    return ((b[0] - a[0]) / length, (b[1] - a[1]) / length)


def _cross(a: Vec, b: Vec) -> float:
    return a[0] * b[1] - a[1] * b[0]


def _deg(v: Vec) -> float:
    return math.degrees(math.atan2(v[1], v[0]))


def _pair(kind: str, a: str, b: str, **extra: Any) -> Dict[str, Any]:
    return {"type": kind, "entities": [a, b], **extra}


def _loop(lines: List[str], arcs: List[str]) -> List[Dict[str, Any]]:
    """Line i runs from the end of arc i to the start of arc i+1, tangent to both."""
    out = []
    for i, line in enumerate(lines):
        a, b = arcs[i], arcs[(i + 1) % len(arcs)]
        out += [_pair("COINCIDENT", f"{line}.start", f"{a}.end"),
                _pair("COINCIDENT", f"{line}.end", f"{b}.start"),
                _pair("TANGENT", line, a), _pair("TANGENT", line, b)]
    return out


def _sized(kind: str, items: List[Tuple[str, str]]) -> List[Dict[str, Any]]:
    """One dimension per different size; the other circles or arcs are EQUAL to it."""
    first: Dict[str, str] = {}
    out = []
    for eid, size in items:
        if size in first:
            out.append(_pair("EQUAL", first[size], eid))
        else:
            first[size] = eid
            out.append({"type": kind, "entity": eid, "value": size})
    return out


def _loop_corners(lines: List[str]) -> List[Dict[str, Any]]:
    """Each line ends where the next one starts."""
    return [_pair("COINCIDENT", f"{a}.end", f"{b}.start") for a, b in zip(lines, lines[1:] + lines[:1])]


def position(point: str, axis: str, spec: Any) -> Dict[str, Any]:
    """`[ref, "#d"]` puts the point at ref + d on the axis, `[ref, "-#d"]` at ref - d."""
    if not isinstance(spec, (list, tuple)) or len(spec) != 2:
        raise ValueError(f"{point!r}: `{axis}` must be [pointRef, distance]")
    ref, value = spec[0], str(spec[1]).strip()
    refs = [ref, point]
    if value.startswith("-"):
        value = outside = value[1:].strip()
        while (inner := re.sub(r"\([^()]*\)", "", outside)) != outside:
            outside = inner
        if re.search(r"[+-]", outside):
            raise ValueError(f"{point!r}: write -(a+b), not -a+b, in `{axis}`")
        refs.reverse()
    kind = "HORIZONTAL_DISTANCE" if axis == "x" else "VERTICAL_DISTANCE"
    return _pair(kind, refs[0], refs[1], value=value, signed=True)


def _outline(ids: List[str], holes: Dict[str, Dict[str, Any]], margin: str):
    if len(ids) < 3 or len(set(ids)) != len(ids) or any(i not in holes for i in ids):
        raise ValueError("`outline` needs 3 or more different hole ids, counterclockwise")
    centers = [holes[i]["at"] for i in ids]
    radii = [holes[i]["r"] + _mm(margin, 6.35) for i in ids]
    n = len(ids)
    normals = []  # outward normal of the tangent line from corner i to i+1
    for i in range(n):
        a, b = centers[i], centers[(i + 1) % n]
        u = _unit(a, b)
        k = (radii[i] - radii[(i + 1) % n]) / math.dist(a, b)
        if abs(k) >= 1:
            raise ValueError(f"Holes {ids[i]!r} and {ids[(i + 1) % n]!r} are too close for this margin")
        s = math.sqrt(1 - k * k)
        normals.append((u[0] * k + u[1] * s, u[1] * k - u[0] * s))
    for i, m in enumerate(normals):
        for hole, c, r in zip(ids, centers, radii):
            if (c[0] - centers[i][0]) * m[0] + (c[1] - centers[i][1]) * m[1] + r > radii[i] + 1e-6:
                raise ValueError(
                    f"Hole {hole!r} crosses the edge {ids[i]!r}-{ids[(i + 1) % n]!r}: list only the "
                    "corner holes, counterclockwise. Concave outlines are not supported."
                )
    entities, constraints, arcs, lines, sizes = [], [], [], [], []
    for i, hole in enumerate(ids):
        before, after = normals[i - 1], normals[i]
        turn = math.degrees(math.atan2(_cross(before, after),
                                       before[0] * after[0] + before[1] * after[1])) % 360
        if turn < 0.5:
            raise ValueError(
                f"Hole {hole!r} is not an outer corner: list only the corner holes, "
                "counterclockwise. Concave outlines are not supported."
            )
        arcs.append(f"arc_{hole}")
        entities.append({"id": arcs[-1], "type": "arc", "center": list(centers[i]),
                         "radius": radii[i], "start_angle": _deg(before),
                         "end_angle": _deg(before) + turn, "short_arc": False})
        constraints.append(_pair("CONCENTRIC", arcs[-1], hole))
        sizes.append((arcs[-1], f"({holes[hole]['diameter']})/2+{margin}"))
    for i, hole in enumerate(ids):
        j = (i + 1) % n
        lines.append(f"edge_{hole}_{ids[j]}")
        entities.append({"id": lines[-1], "type": "line", **{
            key: [centers[c][d] + radii[c] * normals[i][d] for d in (0, 1)]
            for key, c in (("start", i), ("end", j))}})
    return entities, constraints + _sized("RADIUS", sizes) + _loop(lines, arcs)


def _pocket(spec: Dict[str, Any]):
    pid = spec["id"]
    corners = [tuple(_mm(v) for v in c) for c in spec["corners"]]
    edges, radius = spec["edges"], str(spec["radius"])
    n = len(corners)
    if n < 3 or len(edges) != n:
        raise ValueError(f"pocket {pid!r}: needs 3 or more corners and one edge per corner")
    dirs = [_unit(corners[i], corners[(i + 1) % n]) for i in range(n)]
    turns = []
    for i in range(n):
        a, b = dirs[i - 1], dirs[i]
        turn = math.atan2(_cross(a, b), a[0] * b[0] + a[1] * b[1])
        if turn < 0.01:
            raise ValueError(f"pocket {pid!r}: corners must be convex and counterclockwise")
        turns.append(turn)
    if sum(turns) > 2 * math.pi + 0.01:
        raise ValueError(f"pocket {pid!r}: the edges cross each other, check the corner order")
    tans = [math.tan(t / 2) for t in turns]
    # A variable radius has no number here, so its seed shrinks to fit the edges.
    fits = min(math.dist(corners[i], corners[(i + 1) % n]) / (tans[i] + tans[(i + 1) % n]) for i in range(n))
    r = _mm(spec["radius"], min(4.7625, 0.8 * fits))
    setback = [(r * tan, math.degrees(turn)) for tan, turn in zip(tans, turns)]
    entities, constraints = [], []
    lines = [f"{pid}_edge{i}" for i in range(n)]
    arcs = [f"{pid}_arc{i}" for i in range(n)]
    for i in range(n):
        (px, py), a, (t, turn) = corners[i], dirs[i - 1], setback[i]
        entities.append({
            "id": arcs[i], "type": "arc", "radius": r, "short_arc": False,
            "center": [px - a[0] * t - a[1] * r, py - a[1] * t + a[0] * r],
            "start_angle": _deg((a[1], -a[0])), "end_angle": _deg((a[1], -a[0])) + turn})
        j = (i + 1) % n
        if math.dist(corners[i], corners[j]) <= t + setback[j][0]:
            raise ValueError(f"pocket {pid!r}: edge {i} is too short for the corner radius")
        entities.append({
            "id": lines[i], "type": "line",
            "start": [corners[i][d] + dirs[i][d] * t for d in (0, 1)],
            "end": [corners[j][d] - dirs[i][d] * setback[j][0] for d in (0, 1)]})
        edge = edges[i]
        if edge.get("offset") is None:
            constraints += [_pair("COINCIDENT", f"{lines[i]}.{e}", edge["ref"]) for e in ("start", "end")]
        else:
            if not edge.get("side"):
                raise ValueError(f"pocket {pid!r}: edge {i} has an offset, so it needs `side`")
            constraints += [_pair("PARALLEL", lines[i], edge["ref"]),
                            _pair("DISTANCE", f"{lines[i]}.start", edge["ref"],
                                  value=str(edge["offset"]), side=edge["side"])]
    return entities, constraints + _loop(lines, arcs), [(a, radius) for a in arcs]


def expand_plate(plate: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Return (entities, constraints) for create_sketch. See the tool description."""
    entities: List[Dict[str, Any]] = []
    constraints: List[Dict[str, Any]] = []
    holes: Dict[str, Dict[str, Any]] = {}
    for h in plate.get("holes") or []:
        diameter = str(h.get("diameter") or plate.get("diameter") or "")
        if not diameter:
            raise ValueError(f"hole {h['id']!r}: no diameter, on the hole or on the plate")
        diameter = _expr_length(diameter)
        r = _mm(diameter, 5.0) / 2
        holes[h["id"]] = {"at": tuple(_mm(v) for v in h["at"]), "r": r, "diameter": diameter}
        entities.append({"id": h["id"], "type": "circle", "center": list(holes[h["id"]]["at"]), "radius": r})
        constraints += [position(f"{h['id']}.center", axis, h.get(axis)) for axis in ("x", "y")]
    constraints += _sized("DIAMETER", [(i, h["diameter"]) for i, h in holes.items()])
    if plate.get("outline"):
        if not plate.get("margin"):
            raise ValueError("`outline` needs `margin`, the material beyond the hole edge")
        e, c = _outline(plate["outline"], holes, _expr_length(str(plate["margin"])))
        entities += e
        constraints += c
    radii: List[Tuple[str, str]] = []
    for pocket in plate.get("pockets") or []:
        e, c, sizes = _pocket(pocket)
        entities += e
        constraints += c
        radii += sizes
    constraints += _sized("RADIUS", radii)
    if not entities:
        raise ValueError("`plate` needs holes or pockets")
    return entities, constraints
