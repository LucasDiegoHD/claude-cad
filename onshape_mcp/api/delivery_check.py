"""Checks of a finished Part Studio that need no judgment. Uses no FeatureScript."""

from __future__ import annotations

import asyncio
import math
import re
from collections import Counter
from typing import Any, Dict, List, Optional

from .client import OnshapeClient
from .entities import EntityManager
from .partstudio import PartStudioManager

_DEFAULT_FEATURE = re.compile(
    r"(Sketch|Extrude|Revolve|Sweep|Loft|Thicken|Fillet|Chamfer|Shell|Draft|Hole|Boolean|Mirror|Split"
    r"|Transform|Plane|Offset Plane|Linear pattern|Circular pattern|Delete part)( \d+)?", re.I)
_TEST_NAME = re.compile(r"\b(test|teste|tmp|temp)\b", re.I)
# Diameters of skills/padrao-frc, section 5, in inches.
_STANDARD_HOLES_IN = (0.159, 0.196, 0.201, 0.257, 1.125, 1.128, 1.5)


def _holes(body: Dict[str, Any]) -> Dict[float, int]:
    """Diameter in inches -> number of full circle edges. Corner arcs are left out."""
    found: Counter = Counter()
    for e in body.get("edges") or []:
        r, length = e.get("radius"), e.get("length")
        if r and length and abs(length - 2 * math.pi * r) < 1e-6:
            found[round(2 * r / 0.0254, 3)] += 1
    return dict(sorted(found.items()))


async def check_part_studio(
    client: OnshapeClient, document_id: str, workspace_id: str, element_id: str,
    expected_parts: Optional[int] = None,
) -> Dict[str, Any]:
    where = (document_id, workspace_id, element_id)
    studio = PartStudioManager(client)
    doc, parts, entities = await asyncio.gather(
        studio.get_features(*where), studio.get_parts(*where),
        EntityManager(client).list_entities(*where, kinds=["edges"]))
    states = doc.get("featureStates") or {}
    problems: List[str] = []
    for f in doc.get("features") or []:
        name = f.get("name") or ""
        status = (states.get(f.get("featureId")) or {}).get("featureStatus", "OK")
        if status != "OK":
            problems.append(f"feature {name!r} has status {status}")
        if _DEFAULT_FEATURE.fullmatch(name.strip()):
            problems.append(f"feature {name!r} has a default name")
        if _TEST_NAME.search(name):
            problems.append(f"feature {name!r} looks like a test")
        if f.get("suppressed"):
            problems.append(f"feature {name!r} is suppressed")
    if expected_parts is not None and len(parts) != expected_parts:
        problems.append(f"{len(parts)} parts, expected {expected_parts}")
    bodies = {b["body_id"]: b for b in entities["bodies"]}
    rows = []
    for p in parts:
        name, material = p.get("name") or "", (p.get("material") or {}).get("displayName")
        if re.fullmatch(r"Part \d+", name):
            problems.append(f"part {name!r} has a default name")
        if not material:
            problems.append(f"part {name!r} has no material")
        holes = _holes(bodies.get(p.get("partId")) or {})
        odd = [d for d in holes if all(abs(d - s) > 0.0015 for s in _STANDARD_HOLES_IN)]
        if odd:
            problems.append(f"part {name!r}: circle diameters outside the hole table, in inches: {odd}")
        rows.append({"part_id": p.get("partId"), "name": name, "material": material,
                     "circle_edges_by_diameter_in": holes})
    return {"passed": not problems, "problems": problems, "parts": rows,
            "not_checked": "function, sketch constraints, material around holes, machine limits"}
