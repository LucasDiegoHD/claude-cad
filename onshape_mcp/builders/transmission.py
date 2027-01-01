"""Center distances, ratio and shaft positions of gears, belts and chains. Runs offline. Lengths are in mm."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

from ..lang import say
from .plate_layout import IN, _mm

CHAIN = {"25": 0.25 * IN, "35": 0.375 * IN}
TEETH = (12, 72)
BEARING = 1.125 * IN
WALL = 0.25 * IN  # the team's least between a bearing hole and what is next to it
IN_MESH = 6


def _loop(center: float, a: float, b: float) -> float:
    """Length of an open belt around circles of radius a and b."""
    lean = math.asin((b - a) / center)
    return 2 * center * math.cos(lean) + a * (math.pi - 2 * lean) + b * (math.pi + 2 * lean)


def _center(length: float, a: float, b: float) -> float:
    low, high = abs(b - a) + 1e-9, length
    if length <= _loop(a + b, a, b):
        raise ValueError("the belt or chain is too short: the two wheels would touch")
    for _ in range(80):
        middle = (low + high) / 2
        low, high = (middle, high) if _loop(middle, a, b) < length else (low, middle)
    return low


def _pair(ratio: float, sizes: List[int]) -> List[Tuple[int, int]]:
    """Pairs of teeth nearest to the ratio. Among those within 1%, the smallest wheels first."""
    def miss(p: Tuple[int, int]) -> float:
        return abs(p[1] / p[0] / ratio - 1)

    pairs = [(a, b) for a in sizes for b in sizes]
    return sorted(pairs, key=lambda p: (max(miss(p), 0.01), sum(p), miss(p)))[:5]


def plan_transmission(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Each stage turns the shaft of the next one. Shaft 1 is at `start`."""
    if not spec.get("stages"):
        raise ValueError("pass at least one stage")
    x, y = (_mm(v) for v in spec.get("start") or (0, 0))
    bearing = _mm(spec.get("bearing", BEARING))
    shafts, wheels, rows, warnings, total = [(x, y)], [], [], [], 1.0
    for n, stage in enumerate(spec["stages"], 1):
        kind, extra = stage["type"], {}
        if kind not in ("gear", "belt", "chain"):
            raise ValueError(f"stage {n}: type is gear, belt or chain")
        if "ratio" in stage:
            if "driver" in stage or "driven" in stage or float(stage["ratio"]) <= 0:
                raise ValueError(f"stage {n}: pass a positive `ratio`, or `driver` and `driven`, not both")
            sizes = [int(t) for t in stage.get("teeth") or range(TEETH[0], TEETH[1] + 1)]
            pairs = _pair(float(stage["ratio"]), sizes)
            driver, driven = pairs[0]
            extra["other_teeth"] = [list(p) for p in pairs[1:]]
            if abs(driven / driver / float(stage["ratio"]) - 1) > 0.05:
                warnings.append(say(f"Stage {n}: the closest reduction is {driven / driver:.2f}, far from the request.", f"Etapa {n}: redução mais próxima é {driven / driver:.2f}, longe do pedido."))
        else:
            driver, driven = int(stage["driver"]), int(stage["driven"])
        if min(driver, driven) < 6:
            raise ValueError(f"stage {n}: at least 6 teeth")
        if kind == "gear":
            pitch = IN / float(stage.get("dp", 20))  # diameter of each tooth
            center = (driver + driven) * pitch / 2
            sizes_od = [(t + 2) * pitch for t in (driver, driven)]
        else:
            if kind == "chain" and str(stage.get("size", "25")) not in CHAIN:
                raise ValueError(f"stage {n}: chain size is 25 or 35")
            pitch = CHAIN[str(stage.get("size", "25"))] if kind == "chain" else _mm(stage.get("pitch", 5))
            a, b = (t * pitch / math.tau for t in (driver, driven))
            step = 2 if kind == "chain" else 1  # an odd chain needs a half link
            if "loop" in stage:
                count = int(stage["loop"])
                if count % step:
                    raise ValueError(f"stage {n}: use an even number of links")
            elif "center" in stage:
                wanted = _mm(stage["center"])
                if wanted <= a + b:
                    raise ValueError(f"stage {n}: at this distance the wheels touch, use more than {a + b:.1f} mm")
                count = step * round(_loop(wanted, a, b) / pitch / step)
            else:
                raise ValueError(f"stage {n}: pass `loop` (teeth of the belt or links) or `center` (about how far)")
            center = _center(count * pitch, a, b)
            extra["loop"] = count
            mesh = min(driver, driven) * (0.5 - math.asin(abs(b - a) / center) / math.pi)
            if mesh < IN_MESH:
                warnings.append(say(f"Stage {n}: only {mesh:.1f} teeth in mesh on the small wheel, the usual minimum is {IN_MESH}.", f"Etapa {n}: só {mesh:.1f} dentes em contato na roda menor, o mínimo comum é {IN_MESH}."))
            sizes_od = [2 * a, 2 * b]
        angle = math.radians(float(stage.get("angle", 0)))
        x, y = x + center * math.cos(angle), y + center * math.sin(angle)
        shafts.append((x, y))
        wheels += [(n, driver, n - 1, sizes_od[0]), (n, driven, n, sizes_od[1])]
        total *= driven / driver
        rows.append({"stage": n, "type": kind, "driver": driver, "driven": driven, "ratio": round(driven / driver, 4),
                     "center_mm": round(center, 3), "center_in": round(center / IN, 4),
                     "diameters_mm": [round(v, 2) for v in sizes_od], **extra})

    for i, p in enumerate(shafts):
        for j, q in enumerate(shafts[:i]):
            gap = math.dist(p, q) - bearing
            if gap < WALL - 0.01:
                warnings.append(say(f"Shafts {j + 1} and {i + 1}: {gap:.1f} mm between the bearing holes, less than {WALL:.2f} mm.", f"Eixos {j + 1} e {i + 1}: {gap:.1f} mm entre os furos de rolamento, menos que {WALL:.2f} mm."))
    for n, teeth, own, od in wheels:
        for j, q in enumerate(shafts):
            if j not in (n - 1, n) and math.dist(shafts[own], q) < od / 2 + IN / 4:
                warnings.append(say(f"Stage {n}: the wheel of {teeth} teeth hits shaft {j + 1}, if it crosses that plane.", f"Etapa {n}: a roda de {teeth} dentes bate no eixo {j + 1}, se ele passar por esse plano."))
    out = {"stages": rows, "ratio": round(total, 4), "shafts_mm": [[round(v, 3) for v in p] for p in shafts], "warnings": warnings,
           "not_checked": "tooth strength, torque, tension of belt or chain, stock of the vendor, wheels of 2 stages in the same plane"}
    if spec.get("rpm"):
        out["output_rpm"] = round(float(spec["rpm"]) / total, 1)
    return out
