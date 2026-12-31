"""Draw the layout (master sketch) of a robot or mechanism in 2 sketches. Runs offline.

The origin is the robot center on the floor. The side view lies on the Right plane: x is forward,
y is up. The top view lies on the Top plane: x is across, y is forward. It has no plates and no
screw holes: generate_set ties the parts to its shafts. Lengths are in mm.
"""

from __future__ import annotations

import io
import math
import re
from typing import Any, Dict, List, Tuple

from PIL import Image, ImageDraw, ImageFont

from .plate import _loop_corners, _pair, _sized, position
from .plate_layout import ORIGIN, Vec, _mm, _place, _text

VIEWS = {"side": ("Right", "MS Lateral"), "top": ("Top", "MS Superior")}
COLORS = {"frame": "#4b5563", "game": "#d6336c", "roller": "#1a7f37", "motor": "#7a3db8", "shaft": "#1f4e8c",
          "chain": "#d9730d", "gear": "#b8860b", "belt": "#008b8b", "limit": "#c00000"}
SHAPES = ("circle", "box", "line")


def _tangents(a: Vec, ra: float, b: Vec, rb: float) -> List[Tuple[Vec, Vec]]:
    """The 2 outer tangent lines of a belt around circles a and b."""
    far = math.dist(a, b)
    if far <= ra + rb:
        raise ValueError("the wheels of a loop touch each other")
    u, k = ((b[0] - a[0]) / far, (b[1] - a[1]) / far), (ra - rb) / far
    s, out = math.sqrt(1 - k * k), []
    for side in (1, -1):
        n = u[0] * k - side * u[1] * s, u[1] * k + side * u[0] * s
        out.append(((a[0] + ra * n[0], a[1] + ra * n[1]), (b[0] + rb * n[0], b[1] + rb * n[1])))
    return out


class _Sketch:
    def __init__(self) -> None:
        self.entities: List[Dict[str, Any]] = []
        self.constraints: List[Dict[str, Any]] = []
        self.sizes: List[Tuple[str, str]] = []

    def add(self, made: tuple) -> None:
        self.entities += made[0]
        self.constraints += made[1]

    def line(self, eid: str, a: Vec, b: Vec, construction: bool) -> None:
        self.entities.append({"id": eid, "type": "line", "start": list(a), "end": list(b), "construction": construction})

    def circle(self, eid: str, p: Vec, r: float, construction: bool) -> None:
        self.entities.append({"id": eid, "type": "circle", "center": list(p), "radius": r, "construction": construction})

    def box(self, eid: str, corners: List[Vec], p: Vec, construction: bool) -> None:
        """Rectangle around its center: both halves of the diagonal are equal and parallel."""
        sides, (first, second) = [f"{eid}_{i}" for i in range(4)], (f"{eid}_a", f"{eid}_b")
        for s, a, b in zip(sides, corners, corners[1:] + corners[:1]):
            self.line(s, a, b, construction)
        self.line(first, corners[0], p, True)
        self.line(second, p, corners[2], True)
        size = corners[2][0] - corners[0][0], corners[2][1] - corners[0][1]
        self.constraints += _loop_corners(sides) + [{"type": t, "entity": s} for s, t in zip(sides, ("HORIZONTAL", "VERTICAL") * 2)]
        self.constraints += [
            _pair("COINCIDENT", f"{first}.start", f"{sides[0]}.start"), _pair("COINCIDENT", f"{second}.start", f"{first}.end"),
            _pair("COINCIDENT", f"{second}.end", f"{sides[2]}.start"), _pair("EQUAL", first, second), _pair("PARALLEL", first, second),
            position(f"{sides[0]}.end", "x", [f"{sides[0]}.start", _text(size[0])]),
            position(f"{sides[1]}.end", "y", [f"{sides[1]}.start", _text(size[1])])]


def generate_layout(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Return `steps` (the sketches), `report` and `png`."""
    name, items = spec["name"], {}
    points: Dict[str, Tuple[str, str, Vec]] = {}  # ref of the input: view, ref in its sketch, place
    sketches = {view: _Sketch() for view in VIEWS}
    drawn: Dict[str, List[tuple]] = {view: [] for view in VIEWS}  # shape, geometry, kind, dashed, label

    def new(iid: Any) -> str:
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", str(iid)) or str(iid) in items:
            raise ValueError(f"id {iid!r} must be new, with letters without accents and digits only")
        return str(iid)

    def base(ref: Any, view: str) -> Tuple[str, Vec]:
        if ref is None:
            return ORIGIN
        if ref not in points:
            raise ValueError(f"`from` {ref!r} is not above in the list. Known: {sorted(points)}")
        home, inner, p = points[ref]
        if home == view:
            return inner, p
        if home == "top":
            raise ValueError(f"{ref!r} is in the top view, drawn after the side view: tie the top view to the side view instead")
        return f"ext:{home}/{inner}", (0.0, p[0])  # seen from above, only its forward position is left

    def place(at: Any, b: Vec) -> Vec:
        x, y = at if at is not None else (None, None)
        return (b[0] if x is None else _mm(x), b[1] if y is None else _mm(y))

    # the side view first: the top view hangs from it
    for item in sorted(spec["items"], key=lambda i: i.get("view", "side") == "top"):
        iid, view, shape = new(item["id"]), item.get("view", "side"), item.get("shape", "circle")
        kind, dashed = item.get("kind", "shaft"), bool(item.get("dashed", item.get("kind") in ("frame", "game", "limit")))
        if view not in VIEWS or shape not in SHAPES or kind not in COLORS:
            raise ValueError(f"{iid}: view is one of {list(VIEWS)}, shape one of {SHAPES}, kind one of {list(COLORS)}")
        sketch, (ref, b) = sketches[view], base(item.get("from"), view)
        p, items[iid] = place(item.get("at"), b), {"view": view, "shape": shape, "kind": kind}
        if shape == "line":
            q = place(item["to"], p)
            if math.dist(p, q) < 0.01:
                raise ValueError(f"{iid}: the line has no length")
            sketch.line(iid, p, q, dashed)
            sketch.add(_place(f"{iid}.start", p, ref, b))
            for axis, flat, d in zip("xy", ("VERTICAL", "HORIZONTAL"), (q[0] - p[0], q[1] - p[1])):
                sketch.constraints.append({"type": flat, "entity": iid} if abs(d) < 1e-3 else position(f"{iid}.end", axis, [f"{iid}.start", _text(d)]))
            points.update({iid: (view, f"{iid}.start", p), f"{iid}.1": (view, f"{iid}.end", q)})
            drawn[view].append(("line", (p, q), kind, dashed, iid))
            continue
        if shape == "box":
            w, h = (_mm(v) for v in item["size"])
            if min(w, h) <= 0:
                raise ValueError(f"{iid}: `size` must be positive")
            center = f"{iid}_a.end"
            corners = [(p[0] + sx * w / 2, p[1] + sy * h / 2) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            sketch.box(iid, corners, p, dashed)
            points.update({f"{iid}.{i}": (view, f"{iid}_{i}.start", c) for i, c in enumerate(corners)})
            drawn[view].append(("box", (corners[0], corners[2]), kind, dashed, iid))
        else:
            r, center = _mm(item["d"]) / 2, f"{iid}.center"
            if r <= 0:
                raise ValueError(f"{iid}: `d` must be positive")
            sketch.circle(iid, p, r, dashed)
            sketch.sizes.append((iid, _text(2 * r)))
            items[iid].update(at=p, r=r)
            drawn[view].append(("circle", (p, r), kind, dashed, iid))
        points[iid] = (view, center, p)
        d = p[0] - b[0], p[1] - b[1]
        if item.get("centers") and min(map(abs, d)) > 1e-3:
            # the center distance, and the smaller offset: the other one is what is left
            axis = 0 if abs(d[0]) < abs(d[1]) else 1
            sketch.constraints += [_pair("DISTANCE", center, ref, value=_text(math.hypot(*d))), position(center, "xy"[axis], [ref, _text(d[axis])])]
        else:
            sketch.add(_place(center, p, ref, b))

    def circle(iid: Any, view: str | None = None) -> Dict[str, Any]:
        found = items.get(iid)
        if not found or found["shape"] != "circle" or view not in (None, found["view"]):
            raise ValueError(f"{iid!r} must be a circle of the layout, in the same view as the others")
        return found

    for n, loop in enumerate(spec.get("loops") or []):
        ids, kind = loop["around"], loop.get("kind", "belt")
        if len(ids) != 2 or kind not in COLORS:
            raise ValueError("a loop goes around 2 circles")
        a = circle(ids[0])
        view, b = a["view"], circle(ids[1], a["view"])
        for side, ends in enumerate(_tangents(a["at"], a["r"], b["at"], b["r"])):
            eid = f"volta{n}_{side}"
            sketches[view].line(eid, *ends, False)
            sketches[view].constraints += [c for end, i in zip(("start", "end"), ids)
                                           for c in (_pair("COINCIDENT", f"{eid}.{end}", i), _pair("TANGENT", eid, i))]
            drawn[view].append(("line", ends, kind, False, ""))

    turned = spec.get("stowed")
    if turned:
        pivot, angle = circle(turned["pivot"]), float(turned["angle"])
        if not 1 <= abs(angle) <= 179:
            raise ValueError("stowed `angle` is between 1 and 179 degrees, positive is counterclockwise")
        view, c, turn = pivot["view"], pivot["at"], math.radians(angle)
        sketch, center, first = sketches[view], f"{turned['pivot']}.center", None

        def equal(name: str, opened: Tuple[str, Vec, str, Vec], closed: Tuple[str, Vec, str, Vec]) -> None:
            """The same distance, open and stowed, with one construction line in each."""
            for eid, (ref, p, other, q) in ((f"{name}_aberto", opened), (f"{name}_fechado", closed)):
                sketch.line(eid, p, q, True)
                sketch.constraints.extend((_pair("COINCIDENT", f"{eid}.start", ref), _pair("COINCIDENT", f"{eid}.end", other)))
            sketch.constraints.append(_pair("EQUAL", f"{name}_aberto", f"{name}_fechado"))

        # No ANGLE: Onshape could not solve one after another dimension changed. The first copy lies on a
        # fixed direction, and the others keep their distances to the pivot and to it, as in a rigid body.
        for iid in turned["items"]:
            item, copy = circle(iid, view), f"{iid}_recolhido"
            p, r = item["at"], item["r"]
            d = p[0] - c[0], p[1] - c[1]
            if math.hypot(*d) < 0.01:
                raise ValueError(f"stowed: {iid} is on the pivot, leave it out")
            e = d[0] * math.cos(turn) - d[1] * math.sin(turn), d[0] * math.sin(turn) + d[1] * math.cos(turn)
            q = c[0] + e[0], c[1] + e[1]
            sketch.circle(copy, q, r, True)
            sketch.constraints.append(_pair("EQUAL", iid, copy))
            equal(iid, (center, c, f"{iid}.center", p), (center, c, f"{copy}.center", q))
            if first is None:
                first = iid, p, q, d
                ray = c[0] + 1.25 * e[0], c[1] + 1.25 * e[1]
                sketch.line("direcao_recolhido", c, ray, True)
                sketch.constraints += [_pair("COINCIDENT", "direcao_recolhido.start", center),
                                       _pair("COINCIDENT", f"{copy}.center", "direcao_recolhido")]
                sketch.add(_place("direcao_recolhido.end", ray, center, c))
            else:
                one, p1, q1, d1 = first
                if abs(d[0] * d1[1] - d[1] * d1[0]) < 0.05 * math.hypot(*d) * math.hypot(*d1):
                    raise ValueError(f"stowed: {iid} is in line with {one} and the pivot, leave it out")
                equal(f"{iid}_{one}", (f"{one}.center", p1, f"{iid}.center", p), (f"{one}_recolhido.center", q1, f"{copy}.center", q))
            drawn[view].append(("circle", (q, r), item["kind"], True, f"{iid} recolhido"))

    steps = []
    for view, (plane, title) in VIEWS.items():
        s = sketches[view]
        if s.entities:
            steps.append({"key": view, "name": f"{title}: {name}", "plane": plane, "sketch": (s.entities, s.constraints + _sized("DIAMETER", s.sizes))})
    if not steps:
        raise ValueError("pass at least one item")
    return {"steps": steps, "png": _draw(drawn), "report": {
        "sketches": {s["name"]: {"plane": s["plane"], "entities": len(s["sketch"][0]), "constraints": len(s["sketch"][1])} for s in steps},
        "shafts_mm": {i: [round(v, 3) for v in item["at"]] for i, item in items.items() if "at" in item},
        "reach_mm": {view: _reach(d) for view, d in drawn.items() if d}, "calls": len(steps),
        "not_checked": "rules of the season, what touches what, belt and chain lengths (plan_transmission)"}}


def _bounds(shape: str, g: tuple) -> List[Vec]:
    if shape == "circle":
        (x, y), r = g
        return [(x - r, y - r), (x + r, y + r)]
    return list(g)


def _reach(drawn: List[tuple]) -> Dict[str, List[float]]:
    """From and to, of what is neither field nor game piece nor limit, open and stowed."""
    points = [p for shape, g, kind, _, _ in drawn if kind not in ("game", "limit") for p in _bounds(shape, g)]
    return {axis: [round(min(v), 1), round(max(v), 1)] for axis, v in zip("xy", zip(*points))}


def _draw(drawn: Dict[str, List[tuple]]) -> bytes:
    """One view above the other, on the same scale."""
    spans = {}
    for view, shapes in drawn.items():
        if shapes:
            xs, ys = zip(*(p for shape, g, *_ in shapes for p in _bounds(shape, g)))
            spans[view] = min(xs), max(xs), min(ys), max(ys)
    pad, width = 60, max(b - a for a, b, _, _ in spans.values())
    scale = min(1500 / width, 1700 / sum(d - c for _, _, c, d in spans.values()))
    size = int(width * scale) + 2 * pad, int(sum((d - c) * scale + 2 * pad for _, _, c, d in spans.values())) + 40
    image = Image.new("RGB", size, "white")
    pen, font, big = ImageDraw.Draw(image), ImageFont.load_default(15), ImageFont.load_default(20)
    floor = 0.0
    titles = {"side": "MS Lateral (Right): frente para a direita, o zero fica no piso", "top": "MS Superior (Top): frente para cima"}
    for view, (x0, _, y0, y1) in spans.items():
        pen.text((pad, floor + 12), titles[view], fill="#111111", font=big)
        floor += (y1 - y0) * scale + 2 * pad

        def px(p: Vec) -> Vec:
            return pad + (p[0] - x0) * scale, floor - pad + 20 - (p[1] - y0) * scale

        def stroke(a: Vec, b: Vec, color: str, dashed: bool) -> None:
            (ax, ay), (bx, by) = px(a), px(b)
            n = max(1, int(math.dist((ax, ay), (bx, by)) / 7)) if dashed else 1
            for i in range(0, n, 2):
                u, v = i / n, min(1.0, (i + 1) / n)
                pen.line([(ax + (bx - ax) * u, ay + (by - ay) * u), (ax + (bx - ax) * v, ay + (by - ay) * v)], fill=color, width=2)

        taken: List[Tuple[float, float, float, float]] = []
        for shape, g, kind, dashed, label in drawn[view]:
            color = COLORS[kind]
            if shape == "circle":
                (cx, cy), r = px(g[0]), g[1] * scale
                step = 12 if dashed else 360
                for a in range(0, 360, step):
                    pen.arc([cx - r, cy - r, cx + r, cy + r], a, a + step * (0.55 if dashed else 1), fill=color, width=2)
            elif shape == "box":
                (ax, ay), (bx, by) = g
                corners = [(ax, ay), (bx, ay), (bx, by), (ax, by)]
                for a, b in zip(corners, corners[1:] + corners[:1]):
                    stroke(a, b, color, dashed)
            else:
                stroke(*g, color, dashed)
            if label:
                low, high = _bounds(shape, g)
                x, y = px(((low[0] + high[0]) / 2, max(low[1], high[1])))
                w = pen.textlength(label, font=font)
                box = (x - w / 2, y - 18, x + w / 2, y - 2)
                while any(box[0] < t[2] and box[2] > t[0] and box[1] < t[3] and box[3] > t[1] for t in taken):
                    box = (box[0], box[1] - 16, box[2], box[3] - 16)
                taken.append(box)
                pen.text(box[:2], label, fill=color, font=font)
        origin = px((0.0, 0.0))
        pen.line([origin[0] - 9, origin[1], origin[0] + 9, origin[1]], fill="#c00000", width=3)
        pen.line([origin[0], origin[1] - 9, origin[0], origin[1] + 9], fill="#c00000", width=3)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()
