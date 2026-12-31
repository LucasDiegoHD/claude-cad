"""The community's Tube Converter feature: turns a solid bar into a drilled tube, in one feature.

Fixed version of the public document https://cad.onshape.com/documents/95c00401c440b44ad8799ef5
(listed by FRCDesign.org, original code from JJ Sessa). Hole positions follow its source.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

from .plate_layout import IN, Vec, _mm, _text

NAMESPACE = "d95c00401c440b44ad8799ef5::v8c57684b10a0dd810f1a0877::e7f62400703032fab9a7a3320::mfd1a825a7ff078f0d72ff512"
DEFAULTS = {"wall": "0.125 in", "spacing": "0.5 in", "diameter": "0.196 in", "wideFace": "HIGHTIDE", "narrowFace": "ONEROW"}
LIMITS = {"wall": (0.01, 0.25), "spacing": (0.25, 4), "diameter": (0.01, 100)}  # inches, from its source
# rows of a face, inches from its center; a face wider than 1.5 in is a wide one
WIDE = {"HIGHTIDE": (-0.75, 0.75), "CITRUS": (-0.5, 0.5), "BOB": (-0.75, -0.25, 0.25, 0.75)}
NARROW = {"ONEROW": (0.0,), "TWOROW": (-0.25, 0.25)}


def converter_options(given: Dict[str, Any]) -> Dict[str, Any]:
    unknown = sorted(set(given) - set(DEFAULTS))
    if unknown:
        raise ValueError(f"`converter` takes {list(DEFAULTS)}, not {unknown}")
    options = {**DEFAULTS, **given}
    if options["wideFace"] not in WIDE or options["narrowFace"] not in NARROW:
        raise ValueError(f"wideFace must be one of {list(WIDE)} and narrowFace one of {list(NARROW)}")
    for key, (low, high) in LIMITS.items():
        options[key] = _mm(options[key])
        if not low * IN - 1e-6 <= options[key] <= high * IN + 1e-6:
            raise ValueError(f"the Tube Converter takes a {key} from {low} to {high} in")
    return options


def converter_holes(options: Dict[str, Any], length: float, across: float) -> List[Tuple[Vec, float]]:
    """(position, radius) of the holes of a face: along the tube, and from its edge."""
    spacing, d = options["spacing"], options["diameter"]
    each_side = math.floor((length / 2 - d) / spacing + 1e-9)
    if each_side < 1:
        raise ValueError("the tube is too short for the Tube Converter to drill")
    rows = WIDE[options["wideFace"]] if across > 1.5 * IN + 1e-6 else NARROW[options["narrowFace"]]
    return [((length / 2 + i * spacing, across / 2 + row * IN), d / 2) for row in rows for i in range(-each_side, each_side + 1)]


def build_tube_converter(name: str, body_feature_id: str, options: Dict[str, Any]) -> Dict[str, Any]:
    """Every parameter goes, also the unused ones: a missing one fails without a message."""
    def param(kind: str, key: str, **value: Any) -> Dict[str, Any]:
        return {"btType": f"BTMParameter{kind}", "parameterId": key, **value}

    def query(key: str, entity: str, queries: List[Dict[str, Any]]) -> Dict[str, Any]:
        return param("QueryList-148", key, queries=queries, filter={"btType": "BTEntityTypeFilter-124", "entityType": entity})

    lengths = {"wall": _text(options["wall"]), "holeSpacing": _text(options["spacing"]), "rowDist": "1 in",
               "myHoleSize": _text(options["diameter"]), "holeMargin": "0 in", "patternOfs": "0 in", "marginOffset": "0 in"}
    enums = (("TwoInStyle", "TwoInStyle", options["wideFace"]), ("OneInStyle", "OneInStyle", options["narrowFace"]),
             ("patternBase", "PatternBase", "CENTERED"), ("maxStyle", "MAXStyle", "NORMAL"))
    flags = {"do_holes": True, "mike": False, "is_custom_name": True, "is_metric_name": False}
    body = {"btType": "BTMIndividualQuery-138", "queryString": f'query = qCreatedBy(makeId("{body_feature_id}"), EntityType.BODY);'}
    return {"btType": "BTFeatureDefinitionCall-1406", "feature": {
        "btType": "BTMFeature-134", "featureType": "myFeature", "name": name, "namespace": NAMESPACE, "suppressed": False,
        "parameters": [
            query("body", "BODY", [body]), query("directionHint", "EDGE", []),
            query("excRegions", "FACE", []), query("fixedFace", "FACE", []),
            *(param("Quantity-147", k, isInteger=False, value=0.0, units="", expression=v) for k, v in lengths.items()),
            *(param("Enum-145", k, namespace=NAMESPACE, enumName=enum, value=v) for k, enum, v in enums),
            *(param("Boolean-144", k, value=v) for k, v in flags.items()),
            param("String-149", "custom_name", value=name)]}}
