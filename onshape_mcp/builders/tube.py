"""Expand a rectangular tube section into constraint-first sketch specs."""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from .plate import _loop_corners, _mm, _pair, position

# side: (start corner, end corner, axis fixed by the side), counterclockwise
_SIDES = (("bottom", 0, 1, "y"), ("right", 1, 2, "x"), ("top", 2, 3, "y"), ("left", 3, 0, "x"))


def expand_tube(tube: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Return (entities, constraints): outer rectangle on its four refs, inner one at `wall`."""
    if not tube.get("wall"):
        raise ValueError("`tube` needs `wall`")
    missing = [side for side, *_ in _SIDES if not tube.get(side)]
    if missing:
        raise ValueError(f"`tube` needs a pointRef or [pointRef, distance] for: {missing}")
    x0, y0, x1, y1 = (_mm(v) for v in tube["at"])
    if x1 <= x0 or y1 <= y0:
        raise ValueError("`at` must be [left, bottom, right, top]")
    pid, wall = tube.get("id") or "tube", str(tube["wall"])
    seed = min(_mm(wall, 3.175), 0.4 * min(x1 - x0, y1 - y0))
    entities: List[Dict[str, Any]] = []
    constraints: List[Dict[str, Any]] = []
    for ring, d in (("outer", 0.0), ("inner", seed)):
        pts = [[x0 + d, y0 + d], [x1 - d, y0 + d], [x1 - d, y1 - d], [x0 + d, y1 - d]]
        lines = [f"{pid}_{ring}_{side}" for side, *_ in _SIDES]
        for line, (_, a, b, axis) in zip(lines, _SIDES):
            entities.append({"id": line, "type": "line", "start": pts[a], "end": pts[b]})
            constraints.append({"type": "HORIZONTAL" if axis == "y" else "VERTICAL", "entity": line})
        constraints += _loop_corners(lines)
    for side, _, _, axis in _SIDES:
        line, spec = f"{pid}_outer_{side}", tube[side]
        if isinstance(spec, str):
            constraints.append(_pair("COINCIDENT", spec, line))
        else:
            constraints.append(position(f"{line}.start", axis, spec))
    outer, inner = f"{pid}_outer", f"{pid}_inner"
    for axis in ("x", "y"):
        constraints += [position(f"{inner}_bottom.start", axis, [f"{outer}_bottom.start", wall]),
                        position(f"{outer}_top.start", axis, [f"{inner}_top.start", wall])]
    return entities, constraints
