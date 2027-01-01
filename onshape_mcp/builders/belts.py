"""Belts and chains as smooth loops around 2 wheels, as native sketches with live dimensions. Runs offline.

The body has no teeth or links: it shows the path, the width and what the loop would hit.
Loops with the same heights and width share a sketch. Lengths are in mm.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List

from ..lang import say
from .plate import _loop, _pair
from .plate_layout import IN, ORIGIN, Vec, _entity, _mm, _place, _polyline, _text
from .set_layout import _check, _draw, _starts
from .transmission import CHAIN, _center, _loop as _length

# below and above the pitch line, and the default width: HTD backing without the teeth, and the plates of the chain
HTD5 = (0.57, 1.13, 9.0)
PLATES = {"25": (2.95, 2.95, 0.31 * IN), "35": (4.4, 4.4, 0.48 * IN)}
STRETCH = {"belt": 0.25, "chain": 1.5}  # how far the centers may be from the exact distance


def _ring(a: Vec, b: Vec, ra: float, rb: float) -> List[tuple]:
    """Arc around a, line to b, arc around b, line back, counterclockwise."""
    way = math.atan2(b[1] - a[1], b[0] - a[0])
    open_ = math.acos((ra - rb) / math.dist(a, b))

    def at(p: Vec, r: float, t: float) -> Vec:
        return p[0] + r * math.cos(t), p[1] + r * math.sin(t)

    up, down = way + open_, way - open_
    return [("c", a, ra, up, math.tau - 2 * open_), ("l", at(a, ra, down), at(b, rb, down)),
            ("c", b, rb, down, 2 * open_), ("l", at(b, rb, up), at(a, ra, up))]


def _sketch(loops: List[Dict[str, Any]]):
    entities, constraints = [], []
    for n, item in enumerate(loops, 1):
        for side, ring in (("dentro", item["inner"]), ("fora", item["outer"])):
            ids = [f"{side}{n}_{k}" for k in ("a", "ida", "b", "volta")]
            entities += [_entity(i, c) for i, c in zip(ids, ring)]
            constraints += _loop([ids[1], ids[3]], [ids[0], ids[2]])
            for arc, c in ((ids[0], ring[0]), (ids[2], ring[2])):
                constraints.append({"type": "RADIUS", "entity": arc, "value": _text(c[2])})
                if side == "fora":
                    constraints.append(_pair("COINCIDENT", f"{arc}.center", f"dentro{n}_{arc[-1]}.center"))
                else:
                    e, more = _place(f"{arc}.center", c[1], *ORIGIN)
                    entities += e
                    constraints += more
    return entities, constraints


def generate_belts(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Return `steps` (features to create, in order), `bodies`, `report` and `png`."""
    if not spec.get("loops"):
        raise ValueError("pass at least one loop")
    plane, rows, parts, warnings, groups = spec.get("plane", "Top"), [], [], [], {}
    for n, item in enumerate(spec["loops"], 1):
        title, kind = item.get("name") or f"Volta {n}", item["type"]
        if kind not in STRETCH:
            raise ValueError(f"{title}: type is belt or chain")
        size = str(item.get("size", "25"))
        if kind == "chain" and size not in CHAIN:
            raise ValueError(f"{title}: chain size is 25 or 35")
        pitch = CHAIN[size] if kind == "chain" else 5.0
        below, above, width = PLATES[size] if kind == "chain" else HTD5
        width = _mm(item.get("width", width))
        (a, ta), (b, tb) = (((_mm(w["at"][0]), _mm(w["at"][1])), int(w["teeth"])) for w in item["wheels"])
        ra, rb = (t * pitch / math.tau for t in (ta, tb))
        far = math.dist(a, b)
        if min(ta, tb) < 6 or width <= 0 or far <= ra + rb:
            raise ValueError(f"{title}: at least 6 teeth, a positive width, and wheels that do not touch")
        step = 2 if kind == "chain" else 1
        count = int(item.get("loop") or step * round(_length(far, ra, rb) / pitch / step))
        if count % step:
            raise ValueError(f"{title}: use an even number of links")
        exact = _center(count * pitch, ra, rb)
        if abs(exact - far) > STRETCH[kind]:
            warnings.append(say(f"{title}: with {count} {'links' if kind == 'chain' else 'teeth'} the right distance is {exact:.2f} mm, and the drawing has {far:.2f} mm.", f"{title}: com {count} {'elos' if kind == 'chain' else 'dentes'} a distância certa é {exact:.2f} mm, e a do desenho é {far:.2f} mm."))
        inner, outer = _ring(a, b, ra - below, rb - below), _ring(a, b, ra + above, rb + above)
        starts = _starts(item)
        loop = {"title": title, "inner": inner, "outer": outer}
        groups.setdefault((tuple(starts), width), []).append(loop)
        shape = ([_polyline(outer)], [_polyline(inner)])
        parts += [{"name": title + (f" ({i})" if i > 1 else ""), "kind": "spacer", "spot": None, "groups": set(),
                   "slabs": [(z, z + width, shape)]} for i, z in enumerate(starts, 1)]
        rows.append({"name": title, "type": kind, "teeth": [ta, tb], "loop": count, "center_mm": round(far, 3),
                     "exact_center_mm": round(exact, 3), "from_to_mm": [[round(z, 2), round(z + width, 2)] for z in starts]})
    crossed, _ = _check(parts, {})
    if crossed:
        raise ValueError("loops in the same place: " + "; ".join(crossed))
    steps: List[Dict[str, Any]] = []
    for g, ((starts, width), loops) in enumerate(groups.items(), 1):
        title = ", ".join(i["title"] for i in loops)
        steps.append({"key": f"g{g}_sketch", "name": say(f"{title}: sketch", f"{title}: desenho"), "plane": plane, "sketch": _sketch(loops)})
        steps += [{"key": f"g{g}_loop_{i}", "name": title + (f" ({i})" if i > 1 else ""), "extrude": f"g{g}_sketch", "depth": width, "start": z}
                  for i, z in enumerate(starts, 1)]
    return {"steps": steps, "bodies": len(parts), "parts": parts, "plane": plane, "components": [], "png": _draw(parts, {}, plane), "report": {
        "loops": rows, "bodies": len(parts), "warnings": warnings,
        "calls": len(steps) + 2 + (3 if spec.get("assembly") else 0),
        "not_checked": "teeth, tension, slack, what the loop touches besides the other loops of this call"}}
