"""Bought parts of a set: which library part, and how it lies in its own Part Studio. Runs offline.

A part is read from Onshape once (`api.library.read_component`) and kept on this computer: library
versions never change. Lengths are in mm, along the axis of the part, from its origin.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .plate_layout import IN, _mm

COMPONENTS_FILE = Path.home() / ".jarvis-onshape-mcp" / "components.json"

# Sizes read from Onshape on 2026-12-30. `fits` is the hole that takes the part.
BUILT_IN: Dict[str, Dict[str, Any]] = {
    "bearing 1/2 rounded hex": {
        "documentId": "836cd26e60025118646fa104", "versionId": "05a16c601dc8dadea7808b3a",
        "partStudioElementId": "9fe8615fbcd734feb310f8f1", "partId": "JSD",
        "axis": "z", "low": 0.0, "high": 7.94, "od": 28.575, "bore": 12.7, "fits": 28.575},
    "shaft 1/2 rounded hex": {
        "documentId": "360f7941a43b138116bd29b6", "versionId": "faaf4aa14a82c97b10bb846b",
        "partStudioElementId": "9f4aace5c3f38ced43b69179", "partId": "JHD",
        "configuration": "List_YLoeLjLh7fa4tl=Default;Length={length}", "axis": "y", "low": 0.0, "high": 0.0, "od": 12.7},
    "sprocket #25 16t": {
        "documentId": "a7548e2dd12e2a920f212fae", "versionId": "adec08a8f5ff1338e5c1976f",
        "partStudioElementId": "69c145cf4f87758547276957", "partId": "JHD",
        "configuration": "List_miHamtgOhdzyeP=_16t_Steel", "axis": "y", "low": -4.765, "high": 4.765, "od": 35.21, "bore": 12.7},
}
_IDS = ("documentId", "versionId", "partStudioElementId", "partId", "isAssembly", "configuration")
_UPRIGHT = {"x": ("rotateY", -90, 90), "y": ("rotateX", 90, -90), "z": ("rotateX", 0, 180)}  # axis up, then down


def saved() -> Dict[str, Any]:
    """`parts` by name, and `tabs` of the library already read."""
    try:
        data = json.loads(COMPONENTS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return {"parts": data.get("parts") or {}, "tabs": data.get("tabs") or {}}


def save(kind: str, key: str, value: Any) -> None:
    data = saved()
    data[kind][key] = value
    try:
        COMPONENTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        COMPONENTS_FILE.write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass  # only costs the same calls again


def stand(item: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any], float, float]:
    """The part, its instance standing along Z, and its ends measured from the height given in the set."""
    known = {**BUILT_IN, **{k: v for k, v in saved()["parts"].items() if v.get("axis")}}
    part = known.get(item["part"])
    if part is None:
        raise ValueError(f"component {item['part']!r} was never read. Known: {sorted(known)}. For another one use find_cots, "
                         "find_library_parts and read_component, with the approval of the user: they spend calls once")
    low, high = part["low"], part["high"]
    instance = {k: part[k] for k in _IDS if part.get(k)}
    if "{length}" in part.get("configuration", ""):
        length = _mm(item["length"]) if item.get("length") else 0
        if length <= 0:
            raise ValueError(f"{item['part']}: pass a positive `length`")
        high = low + length
        instance["configuration"] = part["configuration"].format(length=f"{length / IN:.4f} in")
    elif item.get("length"):
        raise ValueError(f"{item['part']}: its length is fixed, leave `length` out")
    flip = bool(item.get("flip"))
    turn, up, down = _UPRIGHT[part["axis"]]
    instance[turn] = down if flip else up
    if item.get("turn"):
        instance["rotateZ"] = float(item["turn"])
    if flip:
        low, high = -high, -low
    lift = 0.0 if part.get("seat") == "origin" else -low
    return part, {**instance, "translateZ": lift}, low + lift, high + lift


def from_box(box: Dict[str, float], axis: str | None = None) -> Dict[str, Any]:
    """Axis, ends and diameter of a round part, from its bounding box in meters."""
    ends = {a: (box[f"low{a.upper()}"] * 1000, box[f"high{a.upper()}"] * 1000) for a in "xyz"}

    def off_center(a: str) -> float:
        sides = [ends[b] for b in "xyz" if b != a]
        size = max(high - low for low, high in sides)
        lean = max(abs(low + high) / 2 for low, high in sides)
        return max(lean, abs((sides[0][1] - sides[0][0]) - (sides[1][1] - sides[1][0]))) / size

    if axis is None:
        round_about: List[str] = [a for a in "xyz" if off_center(a) < 0.03]  # odd numbers of teeth are not symmetrical
        if len(round_about) != 1:
            return {"axis": None}
        axis = round_about[0]
    low, high = ends[axis]
    return {"axis": axis, "low": round(low, 3), "high": round(high, 3),
            "od": round(max(ends[b][1] - ends[b][0] for b in "xyz" if b != axis), 3)}
