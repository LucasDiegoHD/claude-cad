"""Read a flat plate as it is now in a Part Studio: outline, holes, cutouts and an earlier relief."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Tuple

from ..builders.relief_layout import NAMES
from .client import OnshapeClient
from .feature_apply import _unwrap_fsvalue
from .featurescript import FeatureScriptManager
from .fs_notices import format_notices
from .partstudio import PartStudioManager

# Holes of each plate at its last relief, to tell what the team changed. Only on this computer.
HISTORY_FILE = Path.home() / ".jarvis-onshape-mcp" / "relief.json"

# The plate is the body with the largest flat face that looks up. OLD: cuts of the earlier relief, whose
# edges are left out. SKETCHES: circles that a cut cannot show, because they fall inside a pocket.
_READ_FS = """function(context is Context, queries) {
    const owners = @OWNERS;
    const old = @OLD;
    const sketches = @SKETCHES;
    var top = undefined;
    var plate = undefined;
    var largest = 0 * meter ^ 2;
    const bodies = evaluateQuery(context, qAllModifiableSolidBodies());
    for (var body in bodies) {
        for (var face in evaluateQuery(context, qGeometry(qOwnedByBody(body, EntityType.FACE), GeometryType.PLANE))) {
            const normal = evFaceTangentPlane(context, { "face" : face, "parameter" : vector(0.5, 0.5) }).normal;
            const extent = evArea(context, { "entities" : face });
            if (normal[2] > 0.999999 && extent > largest) {
                largest = extent;
                top = face;
                plate = body;
            }
        }
    }
    if (plate == undefined)
        return { "bodies" : size(bodies) };
    var skip = [];
    for (var name in old)
        skip = append(skip, qCreatedBy(makeId(name), EntityType.EDGE));
    var edges = [];
    for (var edge in evaluateQuery(context, qSubtraction(qAdjacent(top, AdjacencyType.EDGE, EntityType.EDGE), qUnion(skip)))) {
        const curve = evCurveDefinition(context, { "edge" : edge, "returnBSplinesAsOther" : true });
        var row = [curve is Line ? 0 : (curve is Circle ? 1 : 2)];
        for (var spot in evEdgeTangentLines(context, { "edge" : edge, "parameters" : [0, 0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875, 1] }))
            row = concatenateArrays([row, [spot.origin[0] / millimeter, spot.origin[1] / millimeter]]);
        if (curve is Circle)
            row = concatenateArrays([row, [curve.coordSystem.origin[0] / millimeter, curve.coordSystem.origin[1] / millimeter, curve.radius / millimeter]]);
        edges = append(edges, row);
    }
    var circles = [];
    for (var name in sketches) {
        for (var edge in evaluateQuery(context, qConstructionFilter(qGeometry(qCreatedBy(makeId(name), EntityType.EDGE), GeometryType.CIRCLE), ConstructionObject.NO))) {
            const curve = evCurveDefinition(context, { "edge" : edge });
            if (abs(curve.coordSystem.zAxis[2]) > 0.999999)
                circles = append(circles, [curve.coordSystem.origin[0] / millimeter, curve.coordSystem.origin[1] / millimeter, curve.radius / millimeter]);
        }
    }
    var owner = "";
    for (var name in owners) {
        if (owner == "" && !isQueryEmpty(context, qIntersection([qCreatedBy(makeId(name), EntityType.BODY), plate])))
            owner = name;
    }
    const bounds = evBox3d(context, { "topology" : plate, "tight" : true });
    return {
        "bodies" : size(bodies),
        "owner" : owner,
        "old_edges" : size(evaluateQuery(context, qUnion(skip))),
        "thickness" : (bounds.maxCorner[2] - bounds.minCorner[2]) / millimeter,
        "volume" : evVolume(context, { "entities" : plate, "accuracy" : VolumeAccuracy.HIGH }) / millimeter ^ 3,
        "edges" : edges,
        "circles" : circles
    };
}"""


def _curves(row: List[float]) -> List[Tuple[tuple, bool]]:
    """Curves of an edge, and whether it is a straight line."""
    points = [(row[i], row[i + 1]) for i in range(1, 19, 2)]
    if row[0] == 0:
        return [(("l", points[0], points[-1]), True)]
    if row[0] == 2:
        return [(("l", a, b), False) for a, b in zip(points, points[1:])]
    cx, cy, r = row[19:22]
    angles = [math.atan2(y - cy, x - cx) for x, y in points]
    sweep = sum((b - a + math.pi) % math.tau - math.pi for a, b in zip(angles, angles[1:]))
    return [(("c", (cx, cy), r, angles[0], sweep), False)]


async def read_plate(client: OnshapeClient, document_id: str, workspace_id: str, element_id: str) -> Dict[str, Any]:
    """2 calls, or 3 when there are features below an earlier relief."""
    where = (document_id, workspace_id, element_id)
    features = (await PartStudioManager(client).get_features(*where)).get("features") or []
    ids = [f.get("featureId") for f in features]
    mine = [i for i, f in enumerate(features) if any(n in (f.get("name") or "") for n in NAMES)]
    sketches = [features[i] for i in mine if features[i].get("btType") == "BTMSketch-151"]
    cuts = [features[i] for i in mine if features[i] not in sketches]
    if len(cuts) > 1 or len(sketches) > 1 or cuts and not (sketches and cuts[0].get("featureType") == "lighteningGen"):
        raise ValueError(f"the features named {' or '.join(NAMES)!r} are not one sketch and one Part Lighten: the user deletes them all and asks again")
    below = [f for i, f in enumerate(features) if mine and i > mine[0] and i not in mine]

    async def look(rollback: int, others: List[str]) -> Dict[str, Any]:
        script = _READ_FS
        for key, value in (("@OWNERS", ids), ("@OLD", [f["featureId"] for f in cuts]), ("@SKETCHES", others)):
            script = script.replace(key, json.dumps(value))
        response = await FeatureScriptManager(client).evaluate(*where, script, rollback)
        found = _unwrap_fsvalue(response.get("result"))
        if not isinstance(found, dict) or "edges" not in found:
            raise ValueError(f"the plate could not be read: {format_notices(response.get('notices')) or 'no flat part parallel to Top'}")
        return found

    now = await look(mine[0] if mine else -1, [])
    if now["old_edges"]:
        raise ValueError("Onshape did not go back to before the earlier relief: nothing was changed")
    extra: Dict[str, Any] = {"holes": [], "edges": [], "names": [f.get("name") for f in below]}
    if below:
        after = await look(-1, [f["featureId"] for f in below if f.get("btType") == "BTMSketch-151"])
        curves = [c for row in after["edges"] for c in _curves(row)]
        extra["holes"] = after["circles"] + [[*c[1], c[2]] for c, _ in curves if c[0] == "c" and abs(c[4]) > math.tau - 1e-3]
        before = [c for row in now["edges"] for c, _ in _curves(row)]
        extra["edges"] = [(c, line) for c, line in curves if not any(_same(c, b) for b in before)]
    owner = next((f for f in features if f.get("featureId") == now["owner"]), None)
    if owner is None:
        raise ValueError("the feature that creates the plate was not found")
    return {"name": owner.get("name"), "owner": now["owner"], "relief": {"sketch": sketches[0] if sketches else None, "cut": cuts[0] if cuts else None},
            "thickness": now["thickness"], "volume": now["volume"], "below": extra,
            "edges": [c for row in now["edges"] for c in _curves(row)]}


def _same(a: tuple, b: tuple) -> bool:
    flat = [[v for part in c[1:] for v in (part if isinstance(part, tuple) else (part,))] for c in (a, b)]
    return a[0] == b[0] and all(abs(x - y) < 0.01 for x, y in zip(*flat))


def _history() -> Dict[str, Any]:
    try:
        return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def changed_holes(element_id: str, holes: List[tuple]) -> Any:
    """Holes that came and went since the last relief made on this computer."""
    old = _history().get(element_id)
    if old is None:
        return "no earlier relief recorded on this computer"

    def missing(some: list, others: list) -> list:
        return [list(h) for h in some if not any(math.dist(h, o) < 0.02 for o in others)]

    return {"new_x_y_radius_mm": missing(holes, old), "gone_x_y_radius_mm": missing(old, holes)}


def remember_holes(element_id: str, holes: List[tuple]) -> None:
    try:
        HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        HISTORY_FILE.write_text(json.dumps({**_history(), element_id: holes}), encoding="utf-8")
    except OSError:
        pass  # the relief exists: only the next comparison is lost
