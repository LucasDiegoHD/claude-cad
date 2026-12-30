"""Structured inspection of a BTMSketch-151 feature.

Purpose: give callers a compact, constraint-authorable view of a sketch's
entities and constraints without having to parse the raw /features JSON.
Pairs with `add_sketch_constraints` — the entity ids and sub-points returned
here are exactly the strings that tool's `localFirst`/`localSecond` accept.
"""

from __future__ import annotations

import json
import math
from typing import Any, Dict, List, Optional, Tuple


def _param_map(params: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for p in params or []:
        if isinstance(p, dict) and p.get("parameterId"):
            out[p["parameterId"]] = p
    return out


def _extract_param_value(p: Dict[str, Any]) -> Any:
    """Unwrap a single BTMParameter-* into a plain Python value."""
    btt = p.get("btType", "")
    if btt == "BTMParameterString-149":
        return p.get("value", "")
    if btt == "BTMParameterQuantity-147":
        # expression is the Onshape-editable form; value is cached meters.
        return p.get("expression") or p.get("value", 0.0)
    if btt == "BTMParameterEnum-145":
        return p.get("value", "")
    if btt == "BTMParameterQueryList-148":
        ids: List[str] = []
        for q in p.get("queries") or []:
            ids.extend(q.get("deterministicIds") or [q.get("queryString") or "?"])
        return ids
    if btt == "BTMParameterBoolean-144":
        return bool(p.get("value", False))
    return p.get("value")


def _line_endpoints(geom: Dict[str, Any], start_param: float, end_param: float) -> Tuple[Tuple[float, float], Tuple[float, float], float]:
    px = float(geom.get("pntX", 0.0))
    py = float(geom.get("pntY", 0.0))
    dx = float(geom.get("dirX", 1.0))
    dy = float(geom.get("dirY", 0.0))
    start = (px + dx * start_param, py + dy * start_param)
    end = (px + dx * end_param, py + dy * end_param)
    length = math.hypot(end[0] - start[0], end[1] - start[1])
    return start, end, length


def _arc_endpoints(geom: Dict[str, Any], start_param: float, end_param: float) -> Tuple[Tuple[float, float], Tuple[float, float], float, float, float]:
    cx = float(geom.get("xCenter", 0.0))
    cy = float(geom.get("yCenter", 0.0))
    r = float(geom.get("radius", 0.0))
    # xDir/yDir define the reference frame for the arc's angular parameters.
    # For the common case (xDir=1, yDir=0) param is just the angle from +X.
    xdx = float(geom.get("xDir", 1.0))
    xdy = float(geom.get("yDir", 0.0))
    # Build perpendicular for rotation: (ydx, ydy) = rot90(xdir) if CCW.
    clockwise = bool(geom.get("clockwise", False))
    sign = -1.0 if clockwise else 1.0

    def _point_at(t: float) -> Tuple[float, float]:
        cos_t = math.cos(t)
        sin_t = math.sin(t) * sign
        # rotate (r*cos_t, r*sin_t) into frame (xdir, ydir=perp(xdir))
        x = cx + r * (cos_t * xdx - sin_t * xdy)
        y = cy + r * (cos_t * xdy + sin_t * xdx)
        return x, y

    start = _point_at(start_param)
    end = _point_at(end_param)
    sweep = abs(end_param - start_param)
    return start, end, r, sweep, (cx, cy)


def _mm(x: float) -> str:
    return f"{x*1000:.2f}"


def _summarize_entity(entity: Dict[str, Any]) -> Dict[str, Any]:
    """Extract a compact, human-readable row for one sketch entity."""
    eid = entity.get("entityId") or ""
    btt = entity.get("btType", "")
    geom = entity.get("geometry") or {}
    gtype = geom.get("btType", "")
    is_construction = bool(entity.get("isConstruction"))

    out: Dict[str, Any] = {
        "id": eid,
        "btType": btt,
        "isConstruction": is_construction,
        "startPointId": entity.get("startPointId") or None,
        "endPointId": entity.get("endPointId") or None,
        "centerId": entity.get("centerId") or None,
    }

    if gtype == "BTCurveGeometryLine-117":
        start_param = float(entity.get("startParam", 0.0))
        end_param = float(entity.get("endParam", 0.0))
        start, end, length = _line_endpoints(geom, start_param, end_param)
        out.update({
            "kind": "line",
            "start_mm": (start[0] * 1000, start[1] * 1000),
            "end_mm": (end[0] * 1000, end[1] * 1000),
            "length_mm": length * 1000,
        })
        out["summary"] = (
            f"line  id={eid}  ({_mm(start[0])}, {_mm(start[1])}) -> "
            f"({_mm(end[0])}, {_mm(end[1])}) mm  [{_mm(length)} mm]"
            + ("  construction" if is_construction else "")
        )
    elif gtype == "BTCurveGeometryCircle-115":
        start_param = float(entity.get("startParam", 0.0))
        end_param = float(entity.get("endParam", 0.0))
        start, end, r, sweep, center = _arc_endpoints(geom, start_param, end_param)
        # Full-circle detection: either the wrapper is BTMSketchCurve-4
        # (single-entity circle topology, no start/end params), or the
        # swept BTMSketchCurveSegment-155 arc spans ~2*pi.
        is_full = btt == "BTMSketchCurve-4" or abs(sweep - 2 * math.pi) < 1e-6
        if is_full:
            out.update({
                "kind": "circle",
                "center_mm": (center[0] * 1000, center[1] * 1000),
                "radius_mm": r * 1000,
            })
            out["summary"] = (
                f"circle id={eid}  center=({_mm(center[0])}, {_mm(center[1])}) "
                f"r={_mm(r)} mm"
                + ("  construction" if is_construction else "")
            )
        else:
            out.update({
                "kind": "arc",
                "clockwise": bool(geom.get("clockwise")),
                "center_mm": (center[0] * 1000, center[1] * 1000),
                "radius_mm": r * 1000,
                "start_mm": (start[0] * 1000, start[1] * 1000),
                "end_mm": (end[0] * 1000, end[1] * 1000),
                "sweep_deg": math.degrees(sweep),
            })
            out["summary"] = (
                f"arc   id={eid}  center=({_mm(center[0])}, {_mm(center[1])}) "
                f"r={_mm(r)} mm  sweep={math.degrees(sweep):.1f} deg"
                + ("  construction" if is_construction else "")
            )
    elif btt.startswith("BTMSketchPoint-"):
        out.update({
            "kind": "point",
            "point_mm": (
                float(entity.get("x", 0.0)) * 1000,
                float(entity.get("y", 0.0)) * 1000,
            ),
        })
        out["summary"] = (
            f"point id={eid}  ({entity.get('x', 0.0)*1000:.2f}, "
            f"{entity.get('y', 0.0)*1000:.2f}) mm"
        )
    else:
        out["kind"] = "other"
        out["summary"] = f"other id={eid}  btType={btt}  geom={gtype}"

    return out


def _summarize_constraint(constraint: Dict[str, Any]) -> Dict[str, Any]:
    ctype = constraint.get("constraintType", "?")
    cid = constraint.get("entityId") or ""
    pmap = _param_map(constraint.get("parameters") or [])

    def _s(pid: str) -> Optional[str]:
        p = pmap.get(pid)
        return None if p is None else _extract_param_value(p)

    out: Dict[str, Any] = {
        "id": cid,
        "constraintType": ctype,
        "localFirst": _s("localFirst") or _s("localEntity1"),  # MIDPOINT
        "localSecond": _s("localSecond") or _s("localEntity2"),
        "externalFirst": _s("externalFirst") or _s("externalEntity1"),
        "externalSecond": _s("externalSecond") or _s("externalEntity2"),
    }
    length_expr = _s("length")
    angle_expr = _s("angle")
    direction = _s("direction")
    if length_expr is not None:
        out["length"] = length_expr
    if angle_expr is not None:
        out["angle"] = angle_expr
    if direction is not None:
        out["direction"] = direction

    # Build a one-line human summary.
    lf = out["localFirst"] or (out["externalFirst"] and f"external={out['externalFirst']}")
    ls = out["localSecond"] or (out["externalSecond"] and f"external={out['externalSecond']}")
    ext = out["externalFirst"] or out["externalSecond"]
    parts = [f"{ctype:12s}"]
    if ctype in ("DISTANCE", "LENGTH"):
        refs = lf if ls is None else f"{lf} <-> {ls}"
        parts.append(refs)
        if direction and direction != "MINIMUM":
            parts.append(f"({direction})")
        parts.append(f"= {length_expr}")
    elif ctype in ("DIAMETER", "RADIUS"):
        parts.append(f"{lf}  = {length_expr}")
    elif ctype == "ANGLE":
        parts.append(f"{lf} <-> {ls}  = {angle_expr}")
    elif ctype in ("HORIZONTAL", "VERTICAL", "FIX"):
        parts.append(str(lf))
        if ext:
            parts.append(f"(external={ext})")
    else:
        refs = lf if ls is None else f"{lf} <-> {ls}"
        parts.append(refs)
    out["summary"] = "  ".join(p for p in parts if p)
    return out


def find_sketch(
    features_doc: Dict[str, Any],
    *,
    sketch_feature_id: Optional[str] = None,
    sketch_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Locate one BTMSketch-151 feature in a /features response.

    Resolution order: `sketch_feature_id` wins if given; otherwise match by
    exact `name`. Raises ValueError with the full available-id/name list if
    no match (to make wrong lookups easy to debug).
    """
    features: List[Dict[str, Any]] = features_doc.get("features") or []
    candidates = [f for f in features if f.get("btType") == "BTMSketch-151"]

    if sketch_feature_id:
        for f in features:
            if f.get("featureId") == sketch_feature_id:
                if f.get("btType") != "BTMSketch-151":
                    raise ValueError(
                        f"feature {sketch_feature_id!r} is not a sketch "
                        f"(btType={f.get('btType')!r})"
                    )
                return f
        raise ValueError(
            f"sketchFeatureId {sketch_feature_id!r} not found. Available "
            f"feature ids: {[f.get('featureId') for f in features]}"
        )

    if sketch_name:
        matches = [f for f in candidates if f.get("name") == sketch_name]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise ValueError(
                f"multiple sketches named {sketch_name!r}; pass sketchFeatureId "
                f"instead. Matches: {[f.get('featureId') for f in matches]}"
            )
        raise ValueError(
            f"no sketch named {sketch_name!r}. Available sketches: "
            f"{[(f.get('name'), f.get('featureId')) for f in candidates]}"
        )

    if len(candidates) == 1:
        return candidates[0]
    raise ValueError(
        f"pass sketchFeatureId or sketchName. "
        f"Available sketches: {[(f.get('name'), f.get('featureId')) for f in candidates]}"
    )


def solved_geometry_script(feature: Dict[str, Any]) -> str:
    """FeatureScript that reads the solved sketch, one text row per entity.

    /features keeps the coordinates sent at creation, so a sketch driven by
    constraints has to be measured in the model. Rows, in mm on the sketch
    plane: `id;x,y` points in the order start, end, and `id;cx,cy;r` appended
    for circles and arcs.
    """
    items = ", ".join(
        f'[{json.dumps(e["id"])}, "{e["kind"]}"]'
        for e in (_summarize_entity(e) for e in feature.get("entities") or [])
        if e["id"] and e["kind"] != "other"
    )
    return """function(context is Context, queries) {
    const sid = makeId(%s);
    const pl = evOwnerSketchPlane(context, { "entity" : qNthElement(qCreatedBy(sid), 0) });
    var out = "";
    for (var item in [%s]) {
        try silent {
            var row = item[0];
            const subs = item[1] == "point" ? [""] : (item[1] == "circle" ? [] : [".start", ".end"]);
            for (var sub in subs) {
                const p = worldToPlane(pl, evVertexPoint(context, { "vertex" : sketchEntityQuery(sid, EntityType.VERTEX, item[0] ~ sub) })) / millimeter;
                row = row ~ ";" ~ p[0] ~ "," ~ p[1];
            }
            if (item[1] == "circle" || item[1] == "arc") {
                const c = evCurveDefinition(context, { "edge" : sketchEntityQuery(sid, EntityType.EDGE, item[0]) });
                const o = worldToPlane(pl, c.coordSystem.origin) / millimeter;
                row = row ~ ";" ~ o[0] ~ "," ~ o[1] ~ ";" ~ (c.radius / millimeter);
            }
            out = out ~ row ~ "\\n";
        }
    }
    return out;
}""" % (json.dumps(feature.get("featureId") or ""), items)


def _with_solved_geometry(
    feature: Dict[str, Any], solved_text: str,
) -> Tuple[List[Dict[str, Any]], int]:
    """Entities with the coordinates from `solved_geometry_script`, and how many matched."""
    rows = {}
    for line in solved_text.splitlines():
        eid, *cells = line.split(";")
        rows[eid] = [[float(n) / 1000 for n in c.split(",")] for c in cells]
    out, matched = [], 0
    for e in feature.get("entities") or []:
        row = rows.get(e.get("entityId") or "")
        if not row:
            out.append(e)
            continue
        matched += 1
        g = dict(e.get("geometry") or {})
        e = {**e, "geometry": g}
        if len(row) == 1:
            e["x"], e["y"] = row[0]
        elif len(row) == 2 and len(row[1]) == 2:
            (x, y), (x2, y2) = row
            length = math.hypot(x2 - x, y2 - y) or 1e-12
            g.update(pntX=x, pntY=y, dirX=(x2 - x) / length, dirY=(y2 - y) / length)
            e["startParam"], e["endParam"] = 0.0, length
        else:
            (cx, cy), (r,) = row[-2:]
            g.update(xCenter=cx, yCenter=cy, radius=r)
            if len(row) == 4:
                sign = -1.0 if g.get("clockwise") else 1.0
                a, b = (sign * math.atan2(y - cy, x - cx) for x, y in row[:2])
                g.update(xDir=1.0, yDir=0.0)
                e["startParam"], e["endParam"] = a, b if b > a else b + 2 * math.pi
        out.append(e)
    return out, matched


def inspect_sketch(
    features_doc: Dict[str, Any],
    *,
    sketch_feature_id: Optional[str] = None,
    sketch_name: Optional[str] = None,
    solved_text: Optional[str] = None,
) -> Dict[str, Any]:
    """Produce a compact structured + text summary of one sketch.

    Returns a dict with:
        name, feature_id, status, plane_query, entities, constraints, text
    where `entities` and `constraints` are lists of per-item summary dicts
    (see `_summarize_entity` / `_summarize_constraint`) and `text` is a
    ready-to-display multi-line string.
    """
    feature = find_sketch(
        features_doc,
        sketch_feature_id=sketch_feature_id,
        sketch_name=sketch_name,
    )
    fid = feature.get("featureId") or ""
    name = feature.get("name") or ""
    states = features_doc.get("featureStates") or {}
    status = (states.get(fid) or {}).get("featureStatus", "?")

    # sketchPlane parameter carries a BTMParameterQueryList with the target
    # plane/face deterministic ids. Surface those so callers know what the
    # sketch is sitting on.
    plane_ids: List[str] = []
    for p in feature.get("parameters") or []:
        if isinstance(p, dict) and p.get("parameterId") == "sketchPlane":
            val = _extract_param_value(p)
            if isinstance(val, list):
                plane_ids = val

    raw_entities = feature.get("entities") or []
    source = "creation seeds, NOT the solved model"
    if solved_text:
        raw_entities, matched = _with_solved_geometry(feature, solved_text)
        source = f"solved model ({matched} of {len(raw_entities)}; the others show seeds)"
    entities = [_summarize_entity(e) for e in raw_entities]
    constraints = [_summarize_constraint(c) for c in feature.get("constraints") or []]

    # Group entities by kind for a tidier display.
    header = (
        f'SKETCH "{name}"  id={fid}  status={status}\n'
        f"  plane deterministicIds: {plane_ids or '(none)'}\n"
        f"  coordinates: {source}\n"
    )
    if entities:
        entity_lines = ["ENTITIES ({}):".format(len(entities))]
        for e in entities:
            entity_lines.append(f"  {e['summary']}")
    else:
        entity_lines = ["ENTITIES: none"]

    if constraints:
        con_lines = ["CONSTRAINTS ({}):".format(len(constraints))]
        for i, c in enumerate(constraints):
            con_lines.append(f"  #{i}  {c['summary']}" + (f"  (id={c['id']})" if c["id"] else ""))
    else:
        con_lines = ["CONSTRAINTS: none"]

    text = "\n".join([header] + entity_lines + [""] + con_lines)

    return {
        "name": name,
        "feature_id": fid,
        "status": status,
        "plane_query": plane_ids,
        "entities": entities,
        "constraints": constraints,
        "text": text,
    }


def list_sketches(features_doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return a light summary of every BTMSketch-151 feature in the element."""
    out: List[Dict[str, Any]] = []
    states = features_doc.get("featureStates") or {}
    for f in features_doc.get("features") or []:
        if f.get("btType") != "BTMSketch-151":
            continue
        fid = f.get("featureId") or ""
        entities = f.get("entities") or []
        constraints = f.get("constraints") or []
        out.append({
            "feature_id": fid,
            "name": f.get("name") or "",
            "status": (states.get(fid) or {}).get("featureStatus", "?"),
            "entity_count": len(entities),
            "constraint_count": len(constraints),
        })
    return out
