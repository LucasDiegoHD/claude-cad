"""Design a drilled rectangular tube or spacers, as native sketches with live dimensions. Runs offline.

The tube runs along X from the origin, with the width along Y and the height along Z, and one
corner on the origin: rows are measured from the edge of the tube. A hole goes through both
walls. In a grid the first gap has the pitch dimension and the other gaps are equal to it, so
one number moves the whole grid. Spacers stand on the Top plane, equal ones in the same sketch.
Lengths are in mm.
"""

from __future__ import annotations

import io
import math
from typing import Any, Dict, List, Tuple

from PIL import Image, ImageDraw, ImageFont

from ..lang import say
from .plate import _loop_corners, _pair, _sized
from .plate_layout import IN, MATERIALS, ORIGIN, Vec, _mm, _place, _text
from .tube import expand_tube
from .tube_converter import converter_holes, converter_options

FACES = {"top": "Top", "side": "Front"}  # face with the holes: plane of its sketch
END, CRUSH = 0.25 * IN, 0.0625 * IN  # least from a hole to the tube end; wall that needs a crush block
SPACER_WALL, SLIDE = 0.0625 * IN, 0.005 * IN  # least wall of a spacer; least play of a hex on its shaft


def odd_section(width: float, height: float, wall: float) -> List[str]:
    """Warning for a tube outside the sections common in FRC, in mm."""
    small, big = sorted((width / IN, height / IN))
    common = any(abs(small - a) < 0.01 and abs(big - b) < 0.01 for a, b in ((1, 1), (1, 2), (1, 3), (1.5, 1.5), (2, 2)))
    if common and any(abs(wall / IN - w) < 0.004 for w in (0.0625, 0.09, 0.1, 0.125)):
        return []
    return [say(f'a {small:.3g}" x {big:.3g}" tube with a {wall / IN:.3g}" wall is not a common size in FRC. Confirm that the team has it.', f'tubo de {small:.3g}" x {big:.3g}" com parede de {wall / IN:.3g}" não é medida comum em FRC. Confirme que a equipe tem esse tubo.')]


def _segment(r: float, d: float) -> float:
    """Area of a circle of radius r beyond a line at distance d from its center."""
    return 0.0 if d >= r else r * r * math.acos(d / r) - d * math.sqrt(r * r - d * d)


def _grid(group: Dict[str, Any], length: float, across: float) -> List[List[Tuple[Vec, bool]]]:
    """Nodes of each row; False is a gap left by `skip`."""
    pitch = _mm(group.get("pitch", "0.5 in"))
    start = _mm(group.get("start", pitch))
    end = _mm(group.get("end", start))
    if min(pitch, start, end) <= 0:
        raise ValueError("pitch, start and end must be positive")
    skip = [sorted((_mm(a), _mm(b))) for a, b in group.get("skip") or []]
    xs = [start + i * pitch for i in range(max(0, int((length - end - start) / pitch + 1e-6) + 1))]
    keep = [not any(a - 1e-6 <= x <= b + 1e-6 for a, b in skip) for x in xs]
    while keep and not keep[-1]:
        keep.pop()
    if not keep:
        raise ValueError("the grid has no hole: check start, end, pitch and skip")
    return [[((x, _mm(row)), k) for x, k in zip(xs, keep)] for row in group.get("rows") or [across / 2]]


def _hole_sketch(rows: List[Tuple[float, List[Tuple[Vec, bool]], bool]]):
    """`rows` holds (diameter, nodes, whether it repeats the pitch of the row before)."""
    entities, constraints, circles = [], [], []
    pitch_line = ""
    for r, (d, nodes, same_pitch) in enumerate(rows):
        gaps = [f"passo{r}_{i}" for i in range(len(nodes) - 1)]
        points = [f"{g}.start" for g in gaps] + [f"{gaps[-1]}.end" if gaps else ""]
        for i, (p, keep) in enumerate(nodes):
            if keep:
                circles.append((f"furo{r}_{i}", _text(d)))
                entities.append({"id": f"furo{r}_{i}", "type": "circle", "center": list(p), "radius": d / 2})
                if gaps:
                    constraints.append(_pair("COINCIDENT", f"furo{r}_{i}.center", points[i]))
        for i, gap in enumerate(gaps):
            a, b = nodes[i][0], nodes[i + 1][0]
            entities.append({"id": gap, "type": "line", "start": list(a), "end": list(b), "construction": True})
            constraints.append({"type": "HORIZONTAL", "entity": gap})
            if i:
                constraints.append(_pair("COINCIDENT", f"{gaps[i - 1]}.end", f"{gap}.start"))
            if i or same_pitch and pitch_line:
                constraints.append(_pair("EQUAL", pitch_line, gap))
            else:
                pitch_line = gap
                constraints.append(_pair("HORIZONTAL_DISTANCE", f"{gap}.start", f"{gap}.end", value=_text(b[0] - a[0]), signed=True))
        e, c = _place(points[0] or f"furo{r}_0.center", nodes[0][0], "ext:origin", (0.0, 0.0))
        entities += e
        constraints += c
    return entities, _sized("DIAMETER", circles) + constraints


def _check_face(title: str, holes: List[Tuple[Vec, float]], length: float, across: float, wall: float, through: float):
    """Warnings, and the volume the holes of a face take off its 2 walls. `through` is the size along the holes."""
    warnings, removed, near_end, near_corner = [], 0.0, 0, 0
    for i, ((x, y), r) in enumerate(holes):
        if min(x, length - x, y, across - y) <= r:
            raise ValueError(f"hole at ({x:.2f}, {y:.2f}) of the {title} face is outside the tube or crosses its edge")
        for (u, v), q in holes[:i]:
            if math.dist((x, y), (u, v)) <= r + q:
                raise ValueError(f"holes at ({u:.2f}, {v:.2f}) and ({x:.2f}, {y:.2f}) of the {title} face cross: use `skip`")
        near_end += min(x, length - x) - r < END - 0.01
        eaten = _segment(r, y - wall) + _segment(r, across - wall - y) if min(y, across - y) - r < wall else 0.0
        near_corner += eaten > 0
        removed += (math.pi * r * r - eaten) * 2 * wall + eaten * through
    if near_end:
        warnings.append(say(f"Face {title}: {near_end} hole(s) less than {END:.2f} mm from the end of the tube.", f"Face {title}: {near_end} furo(s) a menos de {END:.2f} mm da ponta do tubo."))
    if near_corner:
        warnings.append(say(f"Face {title}: {near_corner} hole(s) cut the next wall, near the corner.", f"Face {title}: {near_corner} furo(s) cortam a parede vizinha, perto da quina."))
    return warnings, removed


def generate_tube(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Return `steps` (features to create, in order), `report` and `png`."""
    name = spec["name"]
    if spec.get("spacers"):
        if any(k in spec for k in ("width", "height", "wall", "length", "holes", "converter")):
            raise ValueError("pass `spacers` or a tube, not both")
        return _spacers(name, spec["spacers"], spec.get("material"))
    options = None
    if spec.get("converter") is not None:
        if spec.get("holes"):
            raise ValueError("pass `holes` or `converter`, not both")
        if str(spec.get("material", "6061")).lower() != "6061":
            raise ValueError("the Tube Converter always sets 6061-T6: use `holes` for another material")
        options = converter_options({**({"wall": spec["wall"]} if "wall" in spec else {}), **spec["converter"]})
        spec = {**spec, "wall": options["wall"]}
    missing = [k for k in ("width", "height", "wall", "length") if k not in spec]
    if missing:
        raise ValueError(f"a tube needs {missing}")
    width, height, wall, length = (_mm(spec[k]) for k in ("width", "height", "wall", "length"))
    if min(width, height, wall, length) <= 0 or 2 * wall >= min(width, height):
        raise ValueError("width, height, wall and length must be positive, and 2 walls must fit in the section")
    if options and length <= max(width, height):
        raise ValueError("the Tube Converter takes the longest edge as the length: use `holes` for a tube this short")
    material = MATERIALS.get(str(spec.get("material", "6061")).lower())
    if material is None:
        raise ValueError(f"material must be one of {sorted(MATERIALS)}")

    rows: Dict[str, list] = {face: [] for face in FACES}
    for group in spec.get("holes") or []:
        face = group.get("face", "top")
        if face not in FACES:
            raise ValueError(f"face must be one of {list(FACES)}")
        d = _mm(group.get("diameter", "0.196 in"))
        if d <= 0:
            raise ValueError("hole diameter must be positive")
        if group.get("at"):
            rows[face] += [(d, [((_mm(x), _mm(y)), True)], False) for x, y in group["at"]]
        else:
            rows[face] += [(d, row, i > 0) for i, row in enumerate(_grid(group, length, width if face == "top" else height))]

    warnings: List[str] = []
    holes = {face: [(p, d / 2) for d, nodes, _ in rows[face] for p, keep in nodes if keep] for face in FACES}
    if options:
        holes = {"top": converter_holes(options, length, width), "side": converter_holes(options, length, height)}
    removed = 0.0
    for face, title, across, through in (("top", say("top", "de cima"), width, height), ("side", say("side", "do lado"), height, width)):
        found, taken = _check_face(title, holes[face], length, across, wall, through)
        warnings += found
        # the converter drills only as deep as the wall
        removed += sum(math.pi * r * r for _, r in holes[face]) * 2 * wall if options else taken
    warnings += odd_section(width, height, wall)
    if any(holes.values()) and wall <= CRUSH + 0.01:
        warnings.append(say('Wall of 1/16" or less: a screw through the tube needs a crush block.', 'Parede de 1/16" ou menos: parafuso que atravessa o tubo pede crush block.'))
    if any(abs(a[0] - b[0]) < r + q for a, r in holes["top"] for b, q in holes["side"]):
        warnings.append(say("Holes of both directions at the same point of the tube: two screws would hit each other there.", "Furos das duas direções no mesmo ponto do tubo: dois parafusos ali se batem."))

    volume = (width * height - (width - 2 * wall) * (height - 2 * wall)) * length - removed
    section = expand_tube({"at": [0, 0, width, height], "wall": _text(wall), "left": "ext:origin", "bottom": "ext:origin",
                           "right": ["ext:origin", _text(width)], "top": ["ext:origin", _text(height)]})
    if options:  # the converter starts from a solid bar
        section = ([e for e in section[0] if "_inner_" not in e["id"]], [c for c in section[1] if "_inner_" not in str(c)])
    steps: List[Dict[str, Any]] = [
        {"key": "section_sketch", "name": say(f"{name}: section", f"{name}: seção"), "plane": "Right", "sketch": section},
        {"key": "tube", "name": name, "extrude": "section_sketch", "depth": _text(length)}]
    if options:
        steps.append({"key": "converter", "name": name, "convert": "tube", "options": options, "volume": volume})
    for face, title in (("top", say("top holes", "furos de cima")), ("side", say("side holes", "furos do lado"))):
        if rows[face]:
            steps += [{"key": f"{face}_sketch", "name": f"{name}: {title}", "plane": FACES[face], "sketch": _hole_sketch(rows[face])},
                      {"key": f"{face}_holes", "name": say(f"{name}: cut, {title}", f"{name}: corte dos {title}"), "extrude": f"{face}_sketch", "cut": ["tube"]}]
    return {
        "steps": steps,
        "png": _draw(width, height, wall, length, holes),
        "report": {
            "volume_mm3": round(volume, 1), "mass_g": round(volume * material[1] / 1000, 1), "material": material[0],
            "holes": {face: len(h) for face, h in holes.items()}, "size_mm": [round(v, 3) for v in (length, width, height)],
            "warnings": warnings, "not_checked": "strength, loads, what touches the tube, and its place in the robot: pass it to check_plan, in `solids`, with `swerve`",
        },
    }


def _hexagon(eid: str, center: Vec, flats: float, first: str):
    """Hexagon with a flat at the bottom. `first` is the hexagon it copies the size from, if any."""
    r = flats / math.sqrt(3)
    p = [(center[0] + r * math.cos(math.radians(a)), center[1] + r * math.sin(math.radians(a))) for a in range(240, 600, 60)]
    sides = [f"{eid}_{i}" for i in range(6)]
    entities = [{"id": f"{eid}_guia", "type": "circle", "center": list(center), "radius": r, "construction": True}]
    entities += [{"id": s, "type": "line", "start": list(p[i]), "end": list(p[(i + 1) % 6])} for i, s in enumerate(sides)]
    constraints = _loop_corners(sides) + [_pair("COINCIDENT", f"{s}.start", f"{eid}_guia") for s in sides]
    constraints += [_pair("EQUAL", sides[0], s) for s in sides[1:]] + [{"type": "HORIZONTAL", "entity": sides[0]}]
    constraints.append(_pair("EQUAL", f"{first}_guia", f"{eid}_guia") if first else
                       _pair("VERTICAL_DISTANCE", f"{sides[0]}.start", f"{sides[3]}.start", value=_text(flats), signed=True))
    return entities, constraints


def _spacer_size(n: int, item: Dict[str, Any], bore: Any = "0.196 in"):
    """Outside diameter, hole, whether it is a hexagon, length, area and warnings of spacer `n`."""
    hexagonal = bool(item.get("hex"))
    if hexagonal and (item.get("bore") or not item.get("od") or item.get("clearance") is None):
        raise ValueError(f"spacer {n}: a hex one needs `od` and `clearance`, and takes no `bore`")
    od, length = _mm(item.get("od", "0.375 in")), _mm(item["length"])
    hole = _mm(item["hex"]) + _mm(item["clearance"]) if hexagonal else _mm(item.get("bore", bore))
    wall = od / 2 - hole / (math.sqrt(3) if hexagonal else 2)  # at the corners of the hexagon
    if min(length, hole) <= 0 or wall <= 0:
        raise ValueError(f"spacer {n}: the hole must fit in the outside diameter, and sizes must be positive")
    warnings = []
    if wall < SPACER_WALL - 0.01:
        warnings.append(say(f'Spacer {n}: wall of {wall:.2f} mm, less than 1/16".', f'Espaçador {n}: parede de {wall:.2f} mm, menos que 1/16".'))
    if hexagonal and _mm(item["clearance"]) < SLIDE - 0.001:
        warnings.append(say(f'Spacer {n}: clearance below 0.005", the shaft may not go in.', f'Espaçador {n}: folga menor que 0,005", o eixo pode não entrar.'))
    area = math.pi * od * od / 4 - (hole * hole * math.sqrt(3) / 2 if hexagonal else math.pi * hole * hole / 4)
    return od, hole, hexagonal, length, area, warnings


def _spacer_sketch(centers: List[Tuple[Vec, str, Vec]], od: float, hole: float, hexagonal: bool):
    """Equal spacers. `centers` holds (center, ref it is placed from, position of that ref)."""
    entities, constraints, circles, first = [], [], [], ""
    for i, (center, ref, base) in enumerate(centers):
        circles.append((f"fora{i}", _text(od)))
        entities.append({"id": f"fora{i}", "type": "circle", "center": list(center), "radius": od / 2})
        if hexagonal:
            e, c = _hexagon(f"hex{i}", center, hole, first)
            first = first or "hex0"
            c.append(_pair("CONCENTRIC", f"hex{i}_guia", f"fora{i}"))
        else:
            circles.append((f"furo{i}", _text(hole)))
            e = [{"id": f"furo{i}", "type": "circle", "center": list(center), "radius": hole / 2}]
            c = [_pair("CONCENTRIC", f"furo{i}", f"fora{i}")]
        ge, gc = _place(f"fora{i}.center", center, ref, base)
        entities += e + ge
        constraints += c + gc
    return entities, _sized("DIAMETER", circles) + constraints


def _spacers(name: str, items: List[Dict[str, Any]], material: Any) -> Dict[str, Any]:
    if material is not None and str(material).lower() not in MATERIALS:
        raise ValueError(f"material must be one of {sorted(MATERIALS)}")
    steps, parts, warnings, total, y, drawn = [], [], [], 0.0, 0.0, []
    for n, item in enumerate(items, 1):
        od, hole, hexagonal, length, area, found = _spacer_size(n, item)
        count = int(item.get("quantity", 1))
        if count < 1:
            raise ValueError(f"spacer {n}: quantity must be 1 or more")
        warnings += found
        y += od / 2 if n > 1 else 0.0
        sketch = _spacer_sketch([((i * (od + 5), y), *ORIGIN) for i in range(count)], od, hole, hexagonal)
        total += area * length * count
        parts.append({"quantity": count, "od_mm": round(od, 3), "hex_mm" if hexagonal else "bore_mm": round(hole, 3),
                      "length_mm": round(length, 3), "volume_mm3_each": round(area * length, 1)})
        title = f"{name} {n}" if len(items) > 1 else name
        steps += [{"key": f"sketch_{n}", "name": say(f"{title}: profile", f"{title}: perfil"), "plane": "Top", "sketch": sketch},
                  {"key": f"spacer_{n}", "name": title, "extrude": f"sketch_{n}", "depth": _text(length)}]
        drawn.append((od, hole, hexagonal, length, count))
        y += od / 2 + 5
    report = {"volume_mm3": round(total, 1), "spacers": parts, "warnings": warnings, "not_checked": "strength, loads, fit on the shaft"}
    if material:
        label, density = MATERIALS[str(material).lower()]
        report.update(mass_g=round(total * density / 1000, 1), material=label)
    return {"steps": steps, "png": _draw_spacers(drawn), "report": report}


def _draw_spacers(items: List[Tuple[float, float, bool, float, int]]) -> bytes:
    """Top and side view of each kind, on the same scale."""
    pad = 40
    scale = min(16.0, 1000 / max(od + length for od, _, _, length, _ in items))
    tops = [pad]
    for od, *_ in items:
        tops.append(tops[-1] + int(od * scale) + pad)
    image = Image.new("RGB", (1400, tops[-1]), "white")
    pen, font = ImageDraw.Draw(image), ImageFont.load_default(18)
    for n, ((od, hole, hexagonal, length, count), top) in enumerate(zip(items, tops), 1):
        r, h, left = od * scale / 2, hole * scale / 2, 2 * pad + od * scale
        cx, cy = pad + r, top + r
        pen.text((pad, top - 24), say(f"{n}: {count}x  outside {od:.3f}  {'hex' if hexagonal else 'hole'} {hole:.3f}  length {length:.3f} mm", f"{n}: {count}x  fora {od:.3f}  {'sextavado' if hexagonal else 'furo'} {hole:.3f}  comprimento {length:.3f} mm"),
                 fill="#b91c1c", font=font)
        pen.ellipse([cx - r, cy - r, cx + r, cy + r], fill="#c9d3e0", outline="#1f2937", width=2)
        if hexagonal:
            pen.regular_polygon((cx, cy, h * 2 / math.sqrt(3)), 6, fill="white", outline="#1f2937")
        else:
            pen.ellipse([cx - h, cy - h, cx + h, cy + h], fill="white", outline="#1f2937", width=2)
        pen.rectangle([left, top, left + length * scale, top + 2 * r], fill="#c9d3e0", outline="#1f2937", width=2)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _draw(width: float, height: float, wall: float, length: float, holes: Dict[str, list]) -> bytes:
    """Both drilled faces, one above the other, and the section."""
    pad, scale = 40, 1320 / length
    zoom = 160 / max(width, height)
    size = (1320 + 2 * pad, int((width + height) * scale + height * zoom) + 4 * pad)
    image = Image.new("RGB", size, "white")
    pen, font = ImageDraw.Draw(image), ImageFont.load_default(18)
    top = pad
    for face, title, across in (("top", say("top", "de cima"), width), ("side", say("side", "do lado"), height)):
        pen.text((pad, top - 24), say(f"{title}: {length:.2f} x {across:.2f} mm, {len(holes[face])} holes", f"{title}: {length:.2f} x {across:.2f} mm, {len(holes[face])} furos"), fill="#b91c1c", font=font)
        low = top + across * scale
        pen.rectangle([pad, top, pad + length * scale, low], fill="#c9d3e0", outline="#1f2937", width=2)
        for (x, y), r in holes[face]:
            cx, cy, r = pad + x * scale, low - y * scale, r * scale
            pen.ellipse([cx - r, cy - r, cx + r, cy + r], fill="white", outline="#1f2937", width=1)
        top = low + pad
    pen.text((pad, top - 24), say(f"end: {width:.2f} x {height:.2f} mm, wall {wall:.3f} mm", f"ponta: {width:.2f} x {height:.2f} mm, parede {wall:.3f} mm"), fill="#b91c1c", font=font)
    for d, fill in ((0.0, "#c9d3e0"), (wall, "white")):
        pen.rectangle([pad + d * zoom, top + d * zoom, pad + (width - d) * zoom, top + (height - d) * zoom], fill=fill, outline="#1f2937", width=2)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()
