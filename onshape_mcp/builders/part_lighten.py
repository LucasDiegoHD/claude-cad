"""The community's Part Lighten feature: pockets in a plate, from lines of a sketch.

Fixed version of the public document https://cad.onshape.com/documents/028ca8fb10baf53e1f6fce96
(listed by FRCDesign.org, by Evan Fish, team 2471). It leaves a wall around the outline, every hole
above it in the feature list, and the excluded regions, and a rib along each line.
"""

from __future__ import annotations

from typing import Any, Dict, List

from .plate_layout import _text

NAMESPACE = "d028ca8fb10baf53e1f6fce96::v821c8b51ed0953526b51926e::ea8b9e45297aac9f5688c871d::me7d7225eb0f1ed415f858f26"


def build_part_lighten(name: str, plate_feature_id: str, sketch_id: str, options: Dict[str, Any]) -> Dict[str, Any]:
    """`options`: wall, rib and radius in mm, `spots` (a point in each region that stays full, on the Top plane), `down` (from the top of the plate to its sketch plane), and `not_ribs` (ids of sketch lines).
    `copies` are the features of equal plates above this one: the same pockets go through all of them.

    Every other line of the sketch is a rib, also the ones the team draws later. Every parameter goes, also the unused ones.
    """
    def param(kind: str, key: str, **value: Any) -> Dict[str, Any]:
        return {"btType": f"BTMParameter{kind}", "parameterId": key, **value}

    def query(key: str, text: str = "") -> Dict[str, Any]:
        queries: List[Dict[str, Any]] = [{"btType": "BTMIndividualQuery-138", "queryString": f"query = {text};"}] if text else []
        return param("QueryList-148", key, queries=queries)

    down = f"vector({options.get('down', '0, 0, -1')})"
    # the face that looks down is on the plane of the sketch, so the full regions are cut to the same height
    face = f'qFarthestAlong(qParallelPlanes(qOwnedByBody(qCreatedBy(makeId("{plate_feature_id}"), EntityType.BODY), EntityType.FACE), {down}), {down})'
    regions = ", ".join(f'qContainsPoint(qSketchRegion(makeId("{sketch_id}"), false), vector({x:.4f}, {y:.4f}, 0) * millimeter)' for x, y in options["spots"])
    lines = f'qConstructionFilter(qCreatedBy(makeId("{sketch_id}"), EntityType.EDGE), ConstructionObject.NO)'
    others = ", ".join(f'sketchEntityQuery(makeId("{sketch_id}"), EntityType.EDGE, "{i}")' for i in options["not_ribs"])
    bodies = ", ".join(f'qCreatedBy(makeId("{i}"), EntityType.BODY)' for i in (plate_feature_id, *options.get("copies", ())))
    several = bool(options.get("copies"))
    lengths = {"thickness": _text(options["wall"]), "ribThickness": _text(options["rib"]), "radius": _text(options["radius"]),
               "diameter": "0.125 in", "depth": "1 in"}
    return {"btType": "BTFeatureDefinitionCall-1406", "feature": {
        "btType": "BTMFeature-134", "featureType": "lighteningGen", "name": name, "namespace": NAMESPACE, "suppressed": False,
        "parameters": [
            param("Enum-145", "lighten", namespace=NAMESPACE, enumName="lightenType", value="MANUAL"),
            query("face", face), param("Boolean-144", "exclude", value=bool(regions)),
            query("excludeRegions", f"qUnion([{regions}])" if regions else ""),
            query("locations", f"qSubtraction({lines}, qUnion([{others}]))"),
            *(param("Quantity-147", k, isInteger=False, value=0.0, units="", expression=v) for k, v in lengths.items()),
            param("Boolean-144", "overide", value=True), param("Boolean-144", "multiple", value=several), query("entities", f"qUnion([{bodies}])" if several else ""),
            param("Enum-145", "endBound", namespace=NAMESPACE, enumName="LightenBoundingType", value="THROUGH"),
            query("endBoundEntityFace"), query("endBoundEntityVertex")]}}
