"""Screws and nuts for the holes of an assembly: which holes line up, what length fits, and whether there is room."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

from ..lang import say
from ..api.memory import NotRemembered
from ..builders.components import saved, stand
from .collision import MeshStore, Vec, _cross, _dot, _sub, _triangles, apply, leaf_parts
from .plan_check import SCREWS, check_plan

# mm: smallest and largest hole, screw, and whether the hole takes the thread. FRCDesign: 0.196" and 0.257" pass, 0.159" and 0.201" are tapped.
HOLES = [(3.95, 4.15, "#10-32", True), (4.85, 5.05, "#10-32", False), (5.05, 5.16, "1/4-20", True), (6.4, 6.8, "1/4-20", False)]
LENGTHS = [("3/8", 9.525), ("1/2", 12.7), ("5/8", 15.875), ("3/4", 19.05), ("7/8", 22.225), ("1", 25.4), ("1-1/4", 31.75), ("1-1/2", 38.1),
           ("1-3/4", 44.45), ("2", 50.8), ("2-1/4", 57.15), ("2-1/2", 63.5), ("3", 76.2)]
HEADS = {"#10-32": (9.17, 2.57), "1/4-20": (11.1, 3.35)}  # button head: diameter, height. The 1/4 is from ASME B18.3
NUTS = {"#10-32": [("autotravante", 6.4), ("baixa", 3.3)], "1/4-20": [("autotravante", 8.4), ("baixa", 5.6)]}
FLUSH = 0.3  # mm: a screw this much short of the end of its nut still holds
THREAD = 0.8  # mm: one thread past the nut
TOUCH, ALIGNED, NEAR, ROOM = 0.3, 0.15, 2.5, 1.0


def _cylinder(face: Dict[str, Any]) -> Optional[Tuple[Vec, Vec, float, List[Vec]]]:
    """Axis, a point of it, radius and points of a face that is the wall of a hole. In meters."""
    tris = list(_triangles({"faces": [face]}))
    if len(tris) < 4:
        return None
    first = tris[0][3]
    second = min(tris, key=lambda t: abs(_dot(first, t[3])))[3]
    axis = _cross(first, second)
    size = math.sqrt(_dot(axis, axis))
    if size < 0.3 or any(abs(_dot(t[3], axis)) > 0.02 * size for t in tris):
        return None
    axis = tuple(v / size for v in axis)
    points = [p for t in tris for p in t[:3]]
    e1, e2 = first, _cross(axis, first)
    flat = [(_dot(p, e1), _dot(p, e2)) for p in points]
    a = flat[0]
    b = max(flat, key=lambda p: math.dist(p, a))
    c = max(flat, key=lambda p: abs((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])))
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < 1e-12:
        return None
    sa, sb, sc = (p[0] ** 2 + p[1] ** 2 for p in (a, b, c))
    u = (sa * (b[1] - c[1]) + sb * (c[1] - a[1]) + sc * (a[1] - b[1])) / d
    v = (sa * (c[0] - b[0]) + sb * (a[0] - c[0]) + sc * (b[0] - a[0])) / d
    r = math.dist((u, v), a)
    if any(abs(math.dist((u, v), p) - r) > 5e-5 for p in flat):
        return None
    center = tuple(u * e1[k] + v * e2[k] for k in range(3))
    middle = [sum(p[k] for p in tris[0][:3]) / 3 for k in range(3)]
    if _dot(tris[0][3], _sub(middle, center)) > 0:
        return None  # the outside of a shaft
    return axis, center, r, points  # type: ignore


def find_holes(faces: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Round holes of a part up to 7 mm, in its own frame. A hole may come split in two or more faces."""
    found: List[Dict[str, Any]] = []
    for face in faces:
        hit = _cylinder(face)
        if not hit or hit[2] > 0.0035:
            continue
        axis, center, r, points = hit
        if max(axis, key=abs) < 0:
            axis = tuple(-v for v in axis)
        along = [_dot(p, axis) for p in points]
        low, high = min(along), max(along)
        same = next((h for h in found if _dot(h["axis"], axis) > 0.9999 and math.dist(h["center"], center) < 2e-5
                     and abs(h["r"] - r) < 2e-5 and h["low"] < high - 1e-6 and low < h["high"] - 1e-6), None)
        if same:
            same["points"] += points
            same["low"], same["high"] = min(low, same["low"]), max(high, same["high"])
        else:
            found.append({"axis": axis, "center": center, "r": r, "low": low, "high": high, "points": points})
    out = []
    for h in found:
        axis = h["axis"]
        e1 = _sub(h["points"][0], h["center"])
        e1 = _sub(e1, tuple(_dot(e1, axis) * v for v in axis))
        e2 = _cross(axis, e1)
        turns = sorted(math.atan2(_dot(_sub(p, h["center"]), e2), _dot(_sub(p, h["center"]), e1)) for p in h.pop("points"))
        gaps = [b - a for a, b in zip(turns, turns[1:])] + [turns[0] + math.tau - turns[-1]]
        if max(gaps) < 1.05:  # a slot or a rounded corner leaves an open side
            out.append(h)
    return out


def _fit(diameter: float) -> Optional[Tuple[str, bool]]:
    return next(((size, tapped) for low, high, size, tapped in HOLES if low <= diameter < high), None)


def _stacks(holes: List[Dict[str, Any]]) -> Iterator[Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]]:
    """Holes on one axis whose parts touch, and the holes nearly on that axis."""
    by_axis: Dict[Tuple, List[Dict[str, Any]]] = defaultdict(list)
    for h in holes:
        key = next((k for k in by_axis if _dot(k, h["axis"]) > 0.9999), h["axis"])
        by_axis[key].append(h)
    for group in by_axis.values():
        cells: Dict[Tuple, List[Dict[str, Any]]] = defaultdict(list)
        for h in group:
            cells[tuple(math.floor(v / 5) for v in h["at"])].append(h)
        used = set()
        for h in group:
            if id(h) in used:
                continue
            i, j, k = (math.floor(v / 5) for v in h["at"])
            near = [o for a in (i - 1, i, i + 1) for b in (j - 1, j, j + 1) for c in (k - 1, k, k + 1) for o in cells.get((a, b, c), ())]
            line = sorted((o for o in near if id(o) not in used and math.dist(o["at"], h["at"]) <= ALIGNED), key=lambda o: o["low"])
            used |= {id(o) for o in line}
            off = [o for o in near if ALIGNED < math.dist(o["at"], h["at"]) <= NEAR]
            stack: List[Dict[str, Any]] = []
            for o in line:
                if stack and o["low"] > max(s["high"] for s in stack) + TOUCH and o["part"] not in {s["part"] for s in stack}:
                    yield stack, off
                    stack = []
                stack.append(o)
            yield stack, off


def _angles(d: Sequence[float]) -> Dict[str, float]:
    """Rotation that takes +Z to `d`, as the rotateX and rotateY of an instance."""
    rx = math.degrees(math.asin(max(-1.0, min(1.0, -d[1]))))
    return {"rotateX": round(rx, 6), "rotateY": round(math.degrees(math.atan2(d[0], d[2])), 6) if math.hypot(d[0], d[2]) > 1e-9 else 0.0}


def _placed(name: str, at: Sequence[float], up: Sequence[float], face: float, length: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """Instance of a library part whose own +Z goes to `up`, with its height `face` at the point.

    None when it was never read, or when its shank does not have the `length` of its name: it was read in another configuration.
    """
    part = saved()["parts"].get(name)
    if not part or part.get("axis") != "z" or (length is not None and abs(part["low"] + length) > 0.5):
        return None
    instance = {k: v for k, v in stand({"part": name})[1].items() if not k.startswith(("rotate", "translate"))}
    return {**instance, **_angles(up), **{f"translate{a}": round(at[k] - up[k] * face, 4) for k, a in enumerate("XYZ")}}


async def plan_hardware(store: MeshStore, definition: Dict[str, Any], spec: Dict[str, Any]) -> Dict[str, Any]:
    """Screws for every group of holes in line. Nothing is sent but the reads that `store` needs."""
    only, threaded = set(spec.get("only") or []), set(spec.get("threaded") or [])
    parts = leaf_parts(definition)
    tops = {p["path"][0] for p in parts}
    if unknown := (only | threaded | set(spec.get("ignore") or [])) - tops:
        raise ValueError(f"not in the assembly: {sorted(unknown)}")
    holes, unread, known = [], [], {}
    for n, part in enumerate(parts):
        top = part["path"][0]
        if (only and top not in only) or top in (spec.get("ignore") or []):
            continue
        try:
            await store.load([part])
        except NotRemembered:
            unread.append(part["label"])
            continue
        key = (*store._source(part), part.get("partId"))
        if key not in known:
            known[key] = find_holes(store.faces(part))
        m = part["transform"]
        for h in known[key]:
            axis = tuple(sum(m[4 * r + k] * h["axis"][k] for k in range(3)) for r in range(3))
            ends = [tuple(v * 1e3 for v in apply(m, tuple(h["center"][k] + h["axis"][k] * z for k in range(3)))) for z in (h["low"], h["high"])]
            if max(axis, key=abs) < 0:
                axis, ends = tuple(-v for v in axis), ends[::-1]
            low, high = (_dot(p, axis) for p in ends)
            fit = _fit(h["r"] * 2e3)
            holes.append({"axis": axis, "at": tuple(ends[0][k] - low * axis[k] for k in range(3)), "low": low, "high": high, "part": n,
                          "label": part["label"], "top": top, "d": round(h["r"] * 2e3, 2), "fit": fit, "tapped": top in threaded or bool(fit and fit[1])})

    todo, warnings, alone, crooked = [], [], Counter(), set()
    for stack, off in _stacks(holes):
        names = list(dict.fromkeys(h["label"] for h in stack))
        low, high = min(h["low"] for h in stack), max(h["high"] for h in stack)
        for o in off:
            if o["part"] not in {h["part"] for h in stack} and o["low"] <= high + TOUCH and low <= o["high"] + TOUCH:
                pair = tuple(sorted((o["label"], names[0])))
                crooked.add((*pair, round(math.dist(o["at"], stack[0]["at"]), 2)))
        if len({h["part"] for h in stack}) < 2:
            alone[say(f"{names[0]}, {stack[0]['d']} mm hole", f"{names[0]}, furo de {stack[0]['d']} mm")] += 1
            continue
        passing = [h for h in stack if not h["tapped"]]
        fits = {h["fit"][0] for h in stack if h["fit"]}
        where = " + ".join(names)
        if len(fits) != 1 or any(not h["fit"] and not h["tapped"] for h in stack):
            warnings.append(say(f"{where}: holes of {', '.join(str(d) for d in sorted({h['d'] for h in stack}))} mm, choose the screw by hand", f"{where}: furos de {', '.join(str(d) for d in sorted({h['d'] for h in stack}))} mm, escolha o parafuso à mão"))
            continue
        size, grip, axis = fits.pop(), high - low, stack[0]["axis"]
        ways = []
        if len(passing) == len(stack):
            for nut, nut_high in NUTS[size]:
                need = grip + nut_high - FLUSH
                length = next((x for x in LENGTHS if x[1] >= need), None)
                if length:
                    ways += [{"length": length, "nut": nut, "nut_high": nut_high, "head_at": at, "d": d, "nut_at": grip}
                             for at, d in ((low, axis), (high, tuple(-v for v in axis)))]
        else:
            taps = [h for h in stack if h["tapped"]]
            t_low, t_high = min(h["low"] for h in taps), max(h["high"] for h in taps)
            p_low, p_high = (min(h["low"] for h in passing), max(h["high"] for h in passing)) if passing else (0, 0)
            first = bool(passing) and p_high <= t_low + TOUCH
            if not passing or not (first or p_low >= t_high - TOUCH):
                warnings.append(say(f"{where}: the thread is not at the tip, choose the screw by hand", f"{where}: a rosca não fica na ponta, escolha o parafuso à mão"))
                continue
            through, deep = (t_low - low, t_high - t_low) if first else (high - t_high, t_high - t_low)
            length = next((x for x in LENGTHS if through + SCREWS[size][0] <= x[1] <= through + deep), None)
            if length:
                ways = [{"length": length, "nut": None, "head_at": low if first else high, "d": axis if first else tuple(-v for v in axis),
                         "into": sorted({h["top"] for h in taps})}]
        if not ways:
            warnings.append(say(f"{where}: no stock length fits a grip of {grip:.1f} mm. For a long cross member, use threaded rod", f"{where}: aperto de {grip:.1f} mm sem comprimento comercial que sirva. Se for travessa longa, use barra roscada"))
            continue
        todo.append({"names": names, "tops": [h["top"] for h in stack], "size": size, "grip": grip, "line": stack[0]["at"], "axis": axis, "ways": ways})

    def screw(n: int, s: Dict[str, Any], w: Dict[str, Any], room: float = 0.0) -> Dict[str, Any]:
        head, high = HEADS[s["size"]]
        out = {"name": f"S{n}", "size": s["size"], "length": w["length"][1], "direction": list(w["d"]), "headDiameter": head, "headHeight": high + room,
               "at": [s["line"][k] + w["head_at"] * s["axis"][k] for k in range(3)]}
        if w["nut"]:
            out.update(nutAt=w["nut_at"], nutHeight=w["nut_high"] + room)
        if w.get("into"):
            out["into"] = w["into"]
        return out

    async def problems(chosen: Dict[int, Dict[str, Any]], room: float = 0.0) -> Dict[int, set]:
        if not chosen:
            return {}
        done = await check_plan(store, definition, {"screws": [screw(n, todo[n], w, room) for n, w in chosen.items()], "toleranceMm": 0.05})
        bad: Dict[int, set] = defaultdict(set)
        for o in done["overlaps"]:
            for mine, other in ((o["a"], o["b"]), (o["b"], o["a"])):
                n, _, what = mine.partition(": ")
                if n[1:].isdigit() and n[0] == "S" and int(n[1:]) in chosen:
                    bad[int(n[1:])].add(say(f"{what} in {other}", f"{what} em {other}"))
        return bad

    chosen: Dict[int, Dict[str, Any]] = {}
    why: Dict[int, set] = {}
    for turn in range(4):
        trying = {n: s["ways"][turn] for n, s in enumerate(todo) if n not in chosen and turn < len(s["ways"])}
        if not trying:
            continue
        bad = await problems({**chosen, **trying})
        chosen.update({n: w for n, w in trying.items() if n not in bad})
        why.update({n: b for n, b in bad.items() if n in trying and n not in why})
    tight = await problems(chosen, ROOM)

    table: Dict[Tuple, Dict[str, Any]] = {}
    insert, unknown_parts, members = [], Counter(), Counter()
    for n, s in enumerate(todo):
        where = " + ".join(s["names"])
        if n not in chosen:
            warnings.append(say(f"{where}: no {s['size']} screw fits ({'; '.join(sorted(why.get(n, {'no option'})))})", f"{where}: nenhum parafuso {s['size']} coube ({'; '.join(sorted(why.get(n, {'sem opção'})))})"))
            continue
        w = chosen[n]
        label = f"parafuso {s['size'].lstrip('#')} x {w['length'][0]} abaulado"
        row = table.setdefault((where, label, w["nut"]), {"where": where, "quantity": 0, "screw": label, "length_mm": w["length"][1],
                                                          "nut": w["nut"], "grip_mm": round(s["grip"], 2)})
        row["quantity"] += 1
        if w["nut"] and w["length"][1] - w["nut_at"] - w["nut_high"] < THREAD:
            row["flush"] = say("the tip is flush with the nut; for thread to spare, use the next length", "a ponta fica rente à porca; para sobrar rosca, use o comprimento seguinte")
        if n in tight:
            row["tight"] = say(f"less than {ROOM:g} mm free: ", f"menos de {ROOM:g} mm livres: ") + "; ".join(sorted(tight[n]))
        spec_ = screw(n, s, w)
        back = [-v for v in w["d"]]
        pieces = [(label, _placed(label, spec_["at"], back, 0.0, w["length"][1]))]
        if w["nut"]:
            nut = f"porca {s['size'].lstrip('#')} {w['nut']}"
            low = (saved()["parts"].get(nut) or {}).get("low", 0.0)
            pieces.append((nut, _placed(nut, [spec_["at"][k] + w["d"][k] * w["nut_at"] for k in range(3)], w["d"], low)))
        for name, instance in pieces:
            if instance:
                insert.append({"key": f"{name} {len(insert) + 1}", **instance})
            else:
                unknown_parts[name] += 1
        members.update(s["tops"])
    out: Dict[str, Any] = {"screws": sum(r["quantity"] for r in table.values()), "table": list(table.values()), "warnings": warnings}
    if crooked:
        out["misaligned"] = [{"a": a, "b": b, "off_mm": d} for a, b, d in sorted(crooked)]
    if alone:
        out["holes_without_a_pair"] = dict(alone.most_common(12))
    if unread:
        out["not_remembered"] = {"parts": len(unread), "for_example": unread[:6]}
    if unknown_parts:
        out["read_first"] = {"parts": dict(unknown_parts), "how": "find_library_parts for the ids, then read_component with this exact name and axis z, once: "
                             "1 call each. The screw must have its origin under the head and its head to +Z, and "
                             "`configuration` must have the length: one read with another length is refused here"}
    if insert:
        anchor = spec.get("groupWith") or members.most_common(1)[0][0]
        out["assemble"] = {"insert": insert, "groups": [{"name": spec.get("name") or "Parafusos", "members": [anchor, *(i["key"] for i in insert)]}]}
    return out
