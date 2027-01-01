"""Design a set of plates, tubes and spacers from one master sketch. Runs offline.

The master sketch lies on the Top or Right plane and holds the groups of holes and the outline of each
tube; `layout` ties its holes to the shafts of a layout sketch. Every part is drawn on the same plane, tied to it, and extruded at its height, so moving
a hole there moves the parts that use it. Heights are numbers of each extrude: they do not
follow each other. Lengths are in mm. On the Right plane x is forward,
y is up and z goes to the right of the robot.
"""

from __future__ import annotations

import io
import math
import re
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

from ..lang import say
from .components import stand
from .plate import _loop_corners, _pair, _sized
from .plate_layout import (
    MATERIALS, ORIGIN, SCREW, Vec, _hole_places, _mm, _place, _polyline, _text, generate_plate, plate_steps,
)
from .tube_layout import CRUSH, _check_face, _spacer_size, _spacer_sketch, odd_section

Poly = List[Vec]
Shape = Tuple[List[Poly], List[Poly]]  # filled, then emptied
Part = Dict[str, Any]  # name, kind, groups, slabs: [(bottom, top, Shape)]
PLATE_KEYS = ("outline", "ribs", "wall", "ribWidth", "border", "cornerRadius", "material")
COLORS = {"plate": "#9db8d9", "tube": "#c8cbd0", "spacer": "#e8c48a", "component": "#a7c4a0"}
DOWN = {"Top": "0, 0, -1", "Right": "-1, 0, 0"}  # against the normal of the plane
TOUCH = 0.01
NEAR = 12.7  # an end of a tube this close to a part was meant to reach it
END_GAP = 0.8  # pictures of a whole robot have 0.35 mm a pixel
FIT = 0.3  # a bearing hole may be this much off its nominal size


def _circle(p: Vec, r: float) -> Poly:
    return _polyline([("c", p, r, 0.0, math.tau)])


def _box(x: float, y: float, w: float, h: float) -> Poly:
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def _starts(item: Dict[str, Any]) -> List[float]:
    z = item.get("z", 0)
    out = [_mm(v) for v in (z if isinstance(z, list) else [z])]
    if not out:
        raise ValueError("`z` needs at least one height")
    return out


def _material(item: Dict[str, Any], default: Optional[str]) -> Tuple[Optional[str], float]:
    name = item.get("material", default)
    if name is None:
        return None, 0.0
    if str(name).lower() not in MATERIALS:
        raise ValueError(f"material must be one of {sorted(MATERIALS)}")
    return MATERIALS[str(name).lower()]


def _rectangle(eid: str, box: Poly, corner: Tuple[str, Vec], opposite: Optional[Tuple[str, Vec]] = None):
    """Rectangle placed by its first corner, and by the opposite one or by its size."""
    sides = [f"{eid}_{i}" for i in range(4)]
    entities = [{"id": s, "type": "line", "start": list(a), "end": list(b)} for s, a, b in zip(sides, box, box[1:] + box[:1])]
    constraints = _loop_corners(sides) + [{"type": t, "entity": s} for s, t in zip(sides, ("HORIZONTAL", "VERTICAL") * 2)]
    places = [_place(f"{sides[0]}.start", box[0], *corner),
              _place(f"{sides[2]}.start", box[2], *(opposite or (f"{sides[0]}.start", box[0])))]
    return entities + [e for p in places for e in p[0]], constraints + [c for p in places for c in p[1]]


def generate_set(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Return `steps` (features to create, in order), `bodies`, `report` and `png`."""
    name, plane, layout = spec["name"], spec.get("plane", "Top"), (spec.get("layout") or {}).get("holes") or {}
    if plane not in DOWN:
        raise ValueError(f"plane is one of {list(DOWN)}")
    holes: Dict[str, Dict[str, Any]] = {}
    groups: Dict[str, Dict[str, Any]] = {}
    for g in spec["holes"]:
        gid = str(g["id"])
        if not re.fullmatch(r"[A-Za-z]+", gid) or gid in groups or not g["at"]:
            raise ValueError(f"hole group id {gid!r} must be different letters, such as A or B, with at least one hole")
        d = _mm(g["diameter"])
        if d <= 0:
            raise ValueError("hole diameter must be positive")
        groups[gid] = {"id": gid, "diameter": d, "at": [[_mm(x), _mm(y)] for x, y in g["at"]]}
        for i, (x, y) in enumerate(groups[gid]["at"], 1):
            holes[f"{gid}{i}"] = {"at": (x, y), "d": d, "first": f"{gid}1", "group": gid}
    if any(i not in holes for i in layout):
        raise ValueError(f"`layout` takes holes of the set: {list(holes)}")
    for i, shaft in layout.items():
        holes[i]["on"] = f"ext:layout/{shaft}.center"
    # what is not on the layout is measured from the first hole that is
    base = next(((f"{i}.center", holes[i]["at"]) for i in layout), ORIGIN)

    def used(item: Dict[str, Any], what: str) -> List[Dict[str, Any]]:
        ids = item.get("holes") or []
        if any(i not in groups for i in ids) or len(set(ids)) != len(ids):
            raise ValueError(f"{what}: `holes` takes different group ids of the set: {list(groups)}")
        return [groups[i] for i in ids]

    parts: List[Part] = []
    rows: List[Dict[str, Any]] = []
    steps: List[Dict[str, Any]] = []
    warnings: List[str] = []
    master = [{"id": i, "type": "circle", "center": list(h["at"]), "radius": h["d"] / 2} for i, h in holes.items()]
    ties = _sized("DIAMETER", [(i, _text(h["d"])) for i, h in holes.items()])
    for place in _hole_places(holes, base):
        e, c = _place(*place)
        master += e
        ties += c

    def add(kind: str, title: str, own: List[Dict[str, Any]], copies: List[List[Tuple[float, float, Shape]]],
            volume: float, material: Tuple[Optional[str], float], size: List[float], spots: Tuple[Vec, ...] = (None,)) -> None:
        for i, slabs in enumerate(copies, 1):
            parts.append({"name": title + (f" ({i})" if len(copies) > 1 else ""), "kind": kind, "spot": spots[(i - 1) % len(spots)],
                          "groups": {g["id"] for g in own}, "slabs": slabs})
        rows.append({"name": title, "quantity": len(copies), "size_mm": [round(v, 3) for v in size], "volume_mm3_each": round(volume, 1),
                     "material": material[0], "mass_g_each": round(volume * material[1] / 1000, 1) if material[0] else None,
                     "total": volume * len(copies), "mass": volume * len(copies) * material[1] / 1000})

    for n, item in enumerate(spec.get("plates") or [], 1):
        title, own, starts = item["name"], used(item, item["name"]), _starts(item)
        if not own:
            raise ValueError(f"{title}: a plate needs `holes`, to be tied to the master sketch")
        plate = generate_plate({**{k: item[k] for k in PLATE_KEYS if k in item}, "name": title,
                                "thickness": item["thickness"], "holes": own}, in_set=True)
        steps += plate_steps(title, plate, f"p{n}_", tuple(starts))
        warnings += [f"{title}: {w}" for w in plate["report"]["warnings"]]
        t = _mm(item["thickness"])
        outline, pockets = plate["shape"]
        shape = ([outline], pockets + [_circle((x, y), g["diameter"] / 2) for g in own for x, y in g["at"]])
        add("plate", title, own, [[(z, z + t, shape)] for z in starts], plate["report"]["volume_mm3"], _material(item, "6061"),
            plate["report"]["size_mm"])

    for n, item in enumerate(spec.get("tubes") or [], 1):
        title, own, starts, along = item["name"], used(item, item["name"]), _starts(item), item.get("along", "x")
        length, width, height, wall = (_mm(item[k]) for k in ("length", "width", "height", "wall"))
        if min(length, width, height, wall) <= 0 or 2 * wall >= min(width, height):
            raise ValueError(f"{title}: sizes must be positive, and 2 walls must fit in the section")
        if along not in ("x", "y", "z") or along == "z" and own:
            raise ValueError(f"{title}: `along` is x, y or z, and a tube along z takes no `holes`: its walls are not in the master sketch")
        warnings += [f"{title}: {w}" for w in odd_section(width, height, wall)]
        (x, y), key = (_mm(v) for v in item["at"]), f"t{n}_"
        w, h = {"x": (length, width), "y": (width, length), "z": (width, height)}[along]
        outer = _box(x, y, w, h)
        first = next(iter(own), None)
        anchor = (f"{first['id']}1.center", tuple(first["at"][0])) if first else base
        e, c = _rectangle(f"{key}tubo", outer, anchor)
        master += e
        ties += c
        # The outline of the part copies the 4 corners of the master sketch.
        sides = [f"lado{i}" for i in range(4)]
        entities = [{"id": s, "type": "line", "start": list(a), "end": list(b)} for s, a, b in zip(sides, outer, outer[1:] + outer[:1])]
        constraints = _loop_corners(sides) + [
            _pair("COINCIDENT", f"{s}.start", f"ext:master_sketch/{key}tubo_{i}.start") for i, s in enumerate(sides)]
        sketch, profile = f"{key}sketch", {"name": say(f"{title}: outline", f"{title}: contorno"), "plane": "Top"}
        copies = [f"{key}tube" + (f"_{i}" if i > 1 else "") for i in range(1, len(starts) + 1)]
        names = [title + (f" ({i})" if i > 1 else "") for i in range(1, len(starts) + 1)]
        solid = (width * height - (width - 2 * wall) * (height - 2 * wall)) * length
        if along == "z":
            inner = _box(x + wall, y + wall, w - 2 * wall, h - 2 * wall)
            e, c = _rectangle("dentro", inner, ("lado0.start", outer[0]), ("lado2.start", outer[2]))
            steps.append({"key": sketch, **profile, "sketch": (entities + e, constraints + c)})
            steps += [{"key": k, "name": t, "extrude": sketch, "depth": _text(length), "start": z} for k, t, z in zip(copies, names, starts)]
            slabs = [[(z, z + length, ([outer], [inner]))] for z in starts]
        else:
            local = [((px - x, py - y) if along == "x" else (py - y, px - x), g["diameter"] / 2) for g in own for px, py in g["at"]]
            found, removed = _check_face(title, local, length, width, wall, height)
            warnings += found
            solid -= removed
            if own and wall <= CRUSH + 0.01:
                warnings.append(say(f'{title}: wall of 1/16" or less, a screw through it needs a crush block.', f'{title}: parede de 1/16" ou menos, parafuso que atravessa pede crush block.'))
            names_of = [f"{g['id']}{i}" for g in own for i in range(1, len(g["at"]) + 1)]
            entities += [{"id": i, "type": "circle", "center": list(holes[i]["at"]), "radius": holes[i]["d"] / 2} for i in names_of]
            constraints += _sized("DIAMETER", [(i, _text(holes[i]["d"])) for i in names_of])
            constraints += [_pair("COINCIDENT", f"{i}.center", f"ext:master_sketch/{i}.center") for i in names_of]
            steps.append({"key": sketch, **profile, "sketch": (entities, constraints)})
            steps += [{"key": k, "name": t, "extrude": sketch, "depth": _text(height), "start": z} for k, t, z in zip(copies, names, starts)]
            inner = _box(x, y + wall, w, h - 2 * wall) if along == "x" else _box(x + wall, y, w - 2 * wall, h)
            steps.append({"key": f"{key}inside_sketch", "name": say(f"{title}: inside", f"{title}: vão interno"), "plane": "Top", "sketch": _rectangle(
                "dentro", inner, (f"ext:{sketch}/lado0.start", outer[0]), (f"ext:{sketch}/lado2.start", outer[2]))})
            steps += [{"key": f"{k}_inside", "name": say(f"{t}: inside cut", f"{t}: corte do vão"), "extrude": f"{key}inside_sketch", "cut": [k],
                       "depth": _text(height - 2 * wall), "start": z + wall} for k, t, z in zip(copies, names, starts)]
            drilled = [_circle(tuple(p), g["diameter"] / 2) for g in own for p in g["at"]]
            slabs = [[(z, z + wall, ([outer], drilled)), (z + wall, z + height - wall, ([outer], [inner] + drilled)),
                      (z + height - wall, z + height, ([outer], drilled))] for z in starts]
        add("tube", title, own, slabs, solid, _material(item, "6061"), [length, width, height])
        for part in parts[-len(starts):]:
            part["along"] = along

    for n, item in enumerate(spec.get("spacers") or [], 1):
        title = item.get("name") or say(f"Spacer {n}", f"Espaçador {n}")
        own, starts, key = used(item, title), _starts(item), f"e{n}_"
        if not own:
            raise ValueError(f"{title}: a spacer needs `holes`: there is one in each hole of those groups")
        if "bore" not in item and not item.get("hex") and len({g["diameter"] for g in own}) > 1:
            raise ValueError(f"{title}: these groups have different diameters, pass `bore`")
        od, hole, hexagonal, length, area, found = _spacer_size(n, item, own[0]["diameter"])
        warnings += found
        centers = {f"{g['id']}{i}": tuple(p) for g in own for i, p in enumerate(g["at"], 1)}
        steps.append({"key": f"{key}sketch", "name": say(f"{title}: profile", f"{title}: perfil"), "plane": "Top", "sketch": _spacer_sketch(
            [(p, f"ext:master_sketch/{i}.center", p) for i, p in centers.items()], od, hole, hexagonal)})
        steps += [{"key": f"{key}spacer" + (f"_{i}" if i > 1 else ""), "name": title + (f" ({i})" if i > 1 else ""),
                   "extrude": f"{key}sketch", "depth": _text(length), "start": z} for i, z in enumerate(starts, 1)]
        # shortcut: the hexagon counts as its inscribed circle in the overlap check, change it if shafts enter the set
        add("spacer", title, own, [[(z, z + length, ([_circle(p, od / 2)], [_circle(p, hole / 2)]))] for z in starts for p in centers.values()],
            area * length, _material(item, None), [od, od, length], tuple(centers.values()))

    bodies, instances, bought = len(parts), [], []
    for item in spec.get("components") or []:
        title, own, starts = item.get("name") or item["part"], used(item, item["part"]), _starts(item)
        if not own:
            raise ValueError(f"{title}: a component needs `holes`: there is one in each hole of those groups")
        part, instance, low, high = stand(item)
        spots = [(g, tuple(p), z) for g in own for p in g["at"] for z in starts]
        for g, p, z in spots:
            shape = ([_circle(p, part["od"] / 2)], [_circle(p, part["bore"] / 2)] if part.get("bore") else [])
            parts.append({"name": say(f"{title} at {g['id']}{g['at'].index(list(p)) + 1}", f"{title} em {g['id']}{g['at'].index(list(p)) + 1}"), "kind": "component", "spot": p, "groups": {g["id"]},
                          "slabs": [(z + low, z + high, shape)]})
            instances.append({**instance, "plane": plane, "translateX": p[0], "translateY": p[1], "translateZ": z + instance["translateZ"]})
        bought.append({"part": item["part"], "quantity": len(spots), "holes": [g["id"] for g in own],
                       "from_to_mm": [[round(z + low, 2), round(z + high, 2)] for z in starts]})
        for g in own:
            if part.get("fits") and abs(g["diameter"] - part["fits"]) > FIT:
                warnings.append(say(f"{title}: fits a hole of {part['fits']:.2f} mm, and hole {g['id']} has {g['diameter']:.2f} mm.", f"{title}: encaixa em furo de {part['fits']:.2f} mm, e o furo {g['id']} tem {g['diameter']:.2f} mm."))

    if len(parts) < 2 or not bodies:
        raise ValueError("a set needs 2 or more parts, not only components: use generate_plate or generate_tube for one")
    if len({r["name"] for r in rows}) < len(rows):
        raise ValueError("parts need different names")
    crossed, found = _check(parts, holes)
    if crossed:
        raise ValueError("parts in the same place: " + "; ".join(crossed))
    if spec.get("swerve"):
        from ..analysis.swerve import swerve_hits  # it imports the builders

        hits = swerve_hits(parts, plane, spec["swerve"])
        # of 113 parts of real robots, none enters the structure or the wheel, but 3 cross the motor of this model
        if solid := [h for h in hits if not h.endswith(": motor")]:
            raise ValueError("parts inside the swerve: " + "; ".join(solid))
        warnings += [say(f"{h}. Check the position and the motor used.", f"{h}. Confira a posição e o motor usado.") for h in hits]
    warnings += found
    bolts, found = _bolts(parts, groups)
    warnings += found
    if any(r["mass_g_each"] is None for r in rows):
        warnings.append(say("The total mass leaves out the spacers without a material.", "A massa total não inclui os espaçadores sem material."))
    if bought:
        warnings.append(say("The total mass leaves out the bought components.", "A massa total não inclui os componentes comprados."))
    volume, mass = (sum(r.pop(k) for r in rows) for k in ("total", "mass"))
    steps.insert(0, {"key": "master_sketch", "name": f"{name}: Master Sketch", "plane": "Top", "sketch": (master, ties)})
    for step in steps:
        if "plane" in step:
            step["plane"] = plane
        if "lighten" in step:
            step["options"] = {**step["options"], "down": DOWN[plane]}
    points = [p for part in parts for _, _, (filled, _) in part["slabs"] for poly in filled for p in poly]
    heights = [z for part in parts for bottom, top, _ in part["slabs"] for z in (bottom, top)]
    size = [max(v) - min(v) for v in (*zip(*points), heights)]
    return {
        "steps": steps, "bodies": bodies, "parts": parts, "plane": plane, "components": instances, "png": _draw(parts, holes, plane),
        "report": {
            "parts": rows, "components": bought, "bodies": bodies, "volume_mm3": round(volume, 1), "mass_g": round(mass, 1),
            "size_mm": [round(v, 2) for v in size], "screws": bolts, "warnings": warnings,
            "swerve_checked": bool(spec.get("swerve")),
            "tube_ends": {p["name"]: p["ends"] for p in parts if "ends" in p},
            # features, measures and image of the Part Studio, then the assembly
            # Part Lighten answers with a notice, and reading it is one more
            "calls": len(steps) + 2 + 5 + sum("lighten" in s for s in steps),
            "not_checked": "strength, loads, room for tools and screw heads; heights do not follow a change of thickness, and components do not follow a hole that moves",
        },
    }


# ---------- checks ----------


def _masks(parts: List[Part]):
    """Picture of each slab, at 0.1 mm a pixel or 2000 pixels for the whole set."""
    points = [p for part in parts for _, _, (filled, _) in part["slabs"] for poly in filled for p in poly]
    xs, ys = zip(*points)
    step = max(0.1, max(max(xs) - min(xs), max(ys) - min(ys)) / 2000)
    size = tuple(int((max(v) - min(v)) / step) + 5 for v in (xs, ys))

    def px(p: Vec) -> Vec:
        return (p[0] - min(xs)) / step + 2, (p[1] - min(ys)) / step + 2

    cache: Dict[int, Image.Image] = {}

    def mask(shape: Shape) -> Image.Image:
        if id(shape) not in cache:
            image = Image.new("L", size)
            pen = ImageDraw.Draw(image)
            for polys, fill in zip(shape, (255, 0)):
                for poly in polys:
                    pen.polygon([px(p) for p in poly], fill=fill)
            cache[id(shape)] = image
        return cache[id(shape)]

    return mask, px


def _common(a: Image.Image, b: Image.Image) -> bool:
    """Whether 2 pictures share more than a line: an area at least 5 pixels thick."""
    boxes = a.getbbox(), b.getbbox()
    if None in boxes:
        return False
    box = tuple(f(p, q) for f, p, q in zip((max, max, min, min), *boxes))
    if box[0] >= box[2] or box[1] >= box[3]:
        return False
    both = ImageChops.darker(a.crop(box), b.crop(box))
    found = both.getbbox()
    # without the black margin the filter copies the edge outwards, and a thin contact counts as an area
    return bool(found) and ImageOps.expand(both.crop(found), 2).filter(ImageFilter.MinFilter(5)).getbbox() is not None


def _check(parts: List[Part], holes: Dict[str, Dict[str, Any]]) -> Tuple[List[str], List[str]]:
    """Pairs of parts in the same place, and warnings about loose parts and covered holes."""
    mask, px = _masks(parts)
    crossed, warnings, joined = [], [], list(range(len(parts)))
    for i, a in enumerate(parts):
        for j, b in enumerate(parts[:i]):
            meet = touch = False
            for z0, z1, shape in a["slabs"]:
                for w0, w1, other in b["slabs"]:
                    gap = max(z0, w0) - min(z1, w1)
                    if gap > TOUCH or meet or not _common(mask(shape), mask(other)):
                        continue
                    meet, touch = gap < -TOUCH, True
            if "component" in (a["kind"], b["kind"]):
                if meet:  # its shape is only a cylinder here
                    warnings.append(say(f"{a['name']} and {b['name']} may hit each other: check the image.", f"{a['name']} e {b['name']} podem bater: confira na imagem."))
                bought, other = (a, b) if a["kind"] == "component" else (b, a)
                same_hole = other["spot"] == bought["spot"] if other["spot"] else bool(bought["groups"] & other["groups"])
                touch = touch or same_hole and any(
                    max(z0, w0) - min(z1, w1) <= TOUCH for z0, z1, _ in a["slabs"] for w0, w1, _ in b["slabs"])
            elif meet:
                crossed.append(f"{b['name']} and {a['name']}")
            if touch and joined[i] != joined[j]:
                old = joined[i]
                joined = [joined[j] if k == old else k for k in joined]
    loose = [p["name"] for p, k in zip(parts, joined) if k != joined[0]]
    if loose:
        warnings.append(say(f"Not touching {parts[0]['name']}, not even through another part: {', '.join(loose)}. Check the heights.", f"Sem contato com {parts[0]['name']}, nem por outra peça: {', '.join(loose)}. Confira as alturas."))
    for p in parts:
        if "along" in p:
            p["ends"] = [_end(p, side, parts, mask, px) for side in (0, 1)]
            warnings += [say(f"{p['name']}: end {e['end']} is {e['gap_mm']:g} mm from {e['to']}. Check the length.", f"{p['name']}: ponta {e['end']} a {e['gap_mm']:g} mm de {e['to']}. Confira o comprimento.")
                         for e in p["ends"] if e.get("gap_mm")]
    for name, h in holes.items():
        with_hole = [s for p in parts if h["group"] in p["groups"] for s in p["slabs"]]
        if not with_hole:
            continue
        low, high = min(s[0] for s in with_hole), max(s[1] for s in with_hole)
        spots = [h["at"]] + [(h["at"][0] + 0.4 * h["d"] * math.cos(k * math.pi / 4), h["at"][1] + 0.4 * h["d"] * math.sin(k * math.pi / 4))
                             for k in range(8)]
        for p in parts:
            if h["group"] not in p["groups"] and any(
                    z0 < high - TOUCH and z1 > low + TOUCH and _covers(mask(shape), [px(s) for s in spots]) for z0, z1, shape in p["slabs"]):
                warnings.append(say(f"Hole {name} covered by {p['name']}.", f"Furo {name} tapado por {p['name']}."))
    return crossed, warnings


def _end(tube: Part, side: int, parts: List[Part], mask, px) -> Dict[str, Any]:
    """What one end of a tube meets in the next `NEAR` mm. Side 0 is the end with the smallest coordinate."""
    low, high, outer = tube["slabs"][0][0], tube["slabs"][-1][1], tube["slabs"][0][2][0][0]
    (x0, x1), (y0, y1) = ((min(v), max(v)) for v in zip(*outer))
    found = []
    for other in parts:
        if other is tube or other["kind"] == "component":
            continue
        for z0, z1, shape in other["slabs"]:
            if tube["along"] == "z":
                gap = low - z1 if side == 0 else z0 - high
                if -TOUCH <= gap <= NEAR and _common(mask(tube["slabs"][0][2]), mask(shape)):
                    found.append((gap, other["name"]))
                continue
            if min(z1, high) - max(z0, low) <= TOUCH:
                continue
            # a strip ahead of the end, a little narrower than the tube, so that a part beside it does not count
            if tube["along"] == "x":
                strip = (x0 - NEAR, y0 + 1, x0, y1 - 1) if side == 0 else (x1, y0 + 1, x1 + NEAR, y1 - 1)
            else:
                strip = (x0 + 1, y0 - NEAR, x1 - 1, y0) if side == 0 else (x0 + 1, y1, x1 - 1, y1 + NEAR)
            (left, top), (right, bottom) = px(strip[:2]), px(strip[2:])
            image = mask(shape)
            box = (max(0, int(left)), max(0, int(top)), min(image.width, int(right) + 1), min(image.height, int(bottom) + 1))
            seen = image.crop(box).getbbox() if box[0] < box[2] and box[1] < box[3] else None
            if seen:
                scale = px((1, 0))[0] - px((0, 0))[0]
                k = 0 if tube["along"] == "x" else 1
                ahead = box[k] + seen[k] - (right, bottom)[k] + NEAR * scale if side else (left, top)[k] + NEAR * scale - box[k] - seen[k + 2]
                found.append((max(0.0, ahead / scale), other["name"]))
    name = "+-"[1 - side] + tube["along"]
    if not found:
        return {"end": name, "to": None}
    gap, to = min(found)
    return {"end": name, "to": to, "gap_mm": round(gap, 1) if gap > END_GAP else 0}


def _covers(image: Image.Image, spots: List[Vec]) -> bool:
    return any(0 <= x < image.width and 0 <= y < image.height and image.getpixel((int(x), int(y))) for x, y in spots)


def _bolts(parts: List[Part], groups: Dict[str, Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[str]]:
    """What a screw through each group holds, and the gaps it would close."""
    out, warnings = [], []
    for gid, g in groups.items():
        spans = sorted({(p["slabs"][0][0], p["slabs"][-1][1]) for p in parts if gid in p["groups"] and p["kind"] != "component"})
        if not spans:
            warnings.append(say(f"No part uses the hole group {gid}.", f"Grupo de furos {gid} não é usado por nenhuma peça."))
            continue
        if g["diameter"] > SCREW:
            continue
        top, gaps = spans[0][1], []
        for low, high in spans[1:]:
            if low > top + TOUCH:
                gaps.append(low - top)
            top = max(top, high)
        out.append({"holes": gid, "quantity": len(g["at"]), "diameter_mm": round(g["diameter"], 3), "grip_mm": round(top - spans[0][0], 3)})
        if gaps:
            warnings.append(say(f"Holes {gid}: gap of {max(gaps):.2f} mm without a part. A screw across it bends the plates.", f"Furos {gid}: vão de {max(gaps):.2f} mm sem peça. Parafuso que atravessa ali dobra as chapas."))
    return out, warnings


# ---------- drawing ----------


def _draw(parts: List[Part], holes: Dict[str, Dict[str, Any]], plane: str) -> bytes:
    """The set from above, from the front and from the side, on the same scale."""
    slabs = [(p, *s) for p in parts for s in p["slabs"]]
    xs, ys = zip(*(p for _, _, _, (filled, _) in slabs for poly in filled for p in poly))
    zs = [z for _, low, high, _ in slabs for z in (low, high)]
    spans = [(min(v), max(v) - min(v)) for v in (xs, ys, zs)]
    (x0, w), (y0, d), (z0, h) = spans
    pad = 44
    scale = min(1000 / (w + d), 1200 / (d + h))
    size = int((w + d) * scale) + 3 * pad, int((d + h) * scale) + 3 * pad
    image = Image.new("RGB", size, "white")
    pen, font = ImageDraw.Draw(image), ImageFont.load_default(16)
    low = pad + d * scale  # bottom of the view from above
    floor = low + pad + h * scale

    def top(p: Vec) -> Vec:
        return pad + (p[0] - x0) * scale, low - (p[1] - y0) * scale

    for part, _, _, (filled, empty) in sorted(slabs, key=lambda s: s[2]):
        for poly in filled:
            pen.polygon([top(p) for p in poly], fill=COLORS[part["kind"]], outline="#1f2937")
        for poly in empty:
            pen.polygon([top(p) for p in poly], fill="white", outline="#1f2937")
    for _, _, _, (filled, _) in slabs:  # what is below shows through
        for poly in filled:
            pen.polygon([top(p) for p in poly], outline="#64748b")
    for name, hole in holes.items():
        pen.text(top(hole["at"]), name, fill="#b91c1c", font=font, anchor="mm")
    for axis, left, start in ((0, pad, x0), (1, 2 * pad + w * scale, y0)):
        for part in parts:
            for bottom, high, (filled, _) in part["slabs"]:
                v = [p[axis] for poly in filled for p in poly]
                pen.rectangle([left + (min(v) - start) * scale, floor - (high - z0) * scale,
                               left + (max(v) - start) * scale, floor - (bottom - z0) * scale],
                              fill=COLORS[part["kind"]], outline="#1f2937")
    main, second, third = (say("top", "de cima"), say("front: height", "de frente: altura"), say("side", "do lado")) if plane == "Top" else (say("side", "de lado"), say("top: width", "de cima: largura"), say("front", "de frente"))
    for x, y, text in ((pad, pad, f"{main}: {w:.1f} x {d:.1f} mm"), (pad, low + pad, f"{second} {h:.1f} mm"),
                       (2 * pad + w * scale, low + pad, third)):
        pen.text((x, y - 22), text, fill="#b91c1c", font=font)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()
