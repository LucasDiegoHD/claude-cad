"""Design a drilled rectangular tube, as native sketches with live dimensions. Runs offline.

The tube runs along X from the origin, with the width along Y and the height along Z, and one
corner on the origin: rows are measured from the edge of the tube. A hole goes through both
walls. In a grid the first gap has the pitch dimension and the other gaps are equal to it, so
one number moves the whole grid. Lengths are in mm.
"""

from __future__ import annotations

import io
import math
from typing import Any, Dict, List, Tuple

from PIL import Image, ImageDraw, ImageFont

from .plate import _pair, _sized
from .plate_layout import IN, MATERIALS, Vec, _mm, _place, _text
from .tube import expand_tube

FACES = {"top": "Top", "side": "Front"}  # face with the holes: plane of its sketch
END, CRUSH = 0.25 * IN, 0.0625 * IN  # least from a hole to the tube end; wall that needs a crush block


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


def generate_tube(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Return `steps` (features to create, in order), `report` and `png`."""
    name = spec["name"]
    width, height, wall, length = (_mm(spec[k]) for k in ("width", "height", "wall", "length"))
    if min(width, height, wall, length) <= 0 or 2 * wall >= min(width, height):
        raise ValueError("width, height, wall and length must be positive, and 2 walls must fit in the section")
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
    removed = 0.0
    for face, title, across, through in (("top", "de cima", width, height), ("side", "do lado", height, width)):
        near_end = near_corner = 0
        for i, ((x, y), r) in enumerate(holes[face]):
            if min(x, length - x, y, across - y) <= r:
                raise ValueError(f"hole at ({x:.2f}, {y:.2f}) of the {face} face is outside the tube or crosses its edge")
            for (u, v), q in holes[face][:i]:
                if math.dist((x, y), (u, v)) <= r + q:
                    raise ValueError(f"holes at ({u:.2f}, {v:.2f}) and ({x:.2f}, {y:.2f}) of the {face} face cross: use `skip`")
            near_end += min(x, length - x) - r < END - 0.01
            eaten = _segment(r, y - wall) + _segment(r, across - wall - y) if min(y, across - y) - r < wall else 0.0
            near_corner += eaten > 0
            removed += (math.pi * r * r - eaten) * 2 * wall + eaten * through
        if near_end:
            warnings.append(f"Face {title}: {near_end} furo(s) a menos de {END:.2f} mm da ponta do tubo.")
        if near_corner:
            warnings.append(f"Face {title}: {near_corner} furo(s) cortam a parede vizinha, perto da quina.")
    if any(holes.values()) and wall <= CRUSH + 0.01:
        warnings.append('Parede de 1/16" ou menos: parafuso que atravessa o tubo pede crush block.')
    if any(abs(a[0] - b[0]) < r + q for a, r in holes["top"] for b, q in holes["side"]):
        warnings.append("Furos das duas direções no mesmo ponto do tubo: dois parafusos ali se batem.")

    volume = (width * height - (width - 2 * wall) * (height - 2 * wall)) * length - removed
    section = expand_tube({"at": [0, 0, width, height], "wall": _text(wall), "left": "ext:origin", "bottom": "ext:origin",
                           "right": ["ext:origin", _text(width)], "top": ["ext:origin", _text(height)]})
    steps: List[Dict[str, Any]] = [
        {"key": "section_sketch", "name": f"{name}: seção", "plane": "Right", "sketch": section},
        {"key": "tube", "name": name, "extrude": "section_sketch", "depth": _text(length)}]
    for face, title in (("top", "furos de cima"), ("side", "furos do lado")):
        if rows[face]:
            steps += [{"key": f"{face}_sketch", "name": f"{name}: {title}", "plane": FACES[face], "sketch": _hole_sketch(rows[face])},
                      {"key": f"{face}_holes", "name": f"{name}: corte dos {title}", "extrude": f"{face}_sketch", "cut": "tube"}]
    return {
        "steps": steps,
        "png": _draw(width, height, wall, length, holes),
        "report": {
            "volume_mm3": round(volume, 1), "mass_g": round(volume * material[1] / 1000, 1), "material": material[0],
            "holes": {face: len(h) for face, h in holes.items()}, "size_mm": [round(v, 3) for v in (length, width, height)],
            "warnings": warnings, "not_checked": "strength, loads, what touches the tube",
        },
    }


def _draw(width: float, height: float, wall: float, length: float, holes: Dict[str, list]) -> bytes:
    """Both drilled faces, one above the other, and the section."""
    pad, scale = 40, 1320 / length
    zoom = 160 / max(width, height)
    size = (1320 + 2 * pad, int((width + height) * scale + height * zoom) + 4 * pad)
    image = Image.new("RGB", size, "white")
    pen, font = ImageDraw.Draw(image), ImageFont.load_default(18)
    top = pad
    for face, title, across in (("top", "de cima", width), ("side", "do lado", height)):
        pen.text((pad, top - 24), f"{title}: {length:.2f} x {across:.2f} mm, {len(holes[face])} furos", fill="#b91c1c", font=font)
        low = top + across * scale
        pen.rectangle([pad, top, pad + length * scale, low], fill="#c9d3e0", outline="#1f2937", width=2)
        for (x, y), r in holes[face]:
            cx, cy, r = pad + x * scale, low - y * scale, r * scale
            pen.ellipse([cx - r, cy - r, cx + r, cy + r], fill="white", outline="#1f2937", width=1)
        top = low + pad
    pen.text((pad, top - 24), f"ponta: {width:.2f} x {height:.2f} mm, parede {wall:.3f} mm", fill="#b91c1c", font=font)
    for d, fill in ((0.0, "#c9d3e0"), (wall, "white")):
        pen.rectangle([pad + d * zoom, top + d * zoom, pad + (width - d) * zoom, top + (height - d) * zoom], fill=fill, outline="#1f2937", width=2)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()
