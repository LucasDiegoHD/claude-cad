"""Mirror feature builder: std library `mirror`."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .sketch_constraints import face_query


def build_mirror(
    plane: str, *, body_ids: Optional[List[str]] = None, feature_ids: Optional[List[str]] = None,
    operation: str = "NEW", name: str = "Mirror",
) -> Dict[str, Any]:
    """Mirror bodies (NEW, ADD, REMOVE or INTERSECT) or features about a plane or planar face."""
    if bool(body_ids) == bool(feature_ids):
        raise ValueError("pass bodyIds or featureIds, one of the two")
    kind = "PART" if body_ids else "FEATURE"
    parameters: List[Dict[str, Any]] = [
        {"btType": "BTMParameterEnum-145", "namespace": "", "enumName": "MirrorType",
         "value": kind, "parameterId": "patternType"},
        {"btType": "BTMParameterQueryList-148", "parameterId": "mirrorPlane", "queries": [face_query(plane)]},
    ]
    if body_ids:
        parameters += [
            {"btType": "BTMParameterEnum-145", "namespace": "", "enumName": "NewBodyOperationType",
             "value": operation, "parameterId": "operationType"},
            {"btType": "BTMParameterQueryList-148", "parameterId": "entities",
             "queries": [{"btType": "BTMIndividualQuery-138", "deterministicIds": list(body_ids)}]},
            {"btType": "BTMParameterBoolean-144", "value": True, "parameterId": "defaultScope"},
        ]
    else:
        parameters.append({"btType": "BTMParameterFeatureList-1749", "parameterId": "instanceFunction",
                           "featureIds": list(feature_ids or [])})
    return {"btType": "BTFeatureDefinitionCall-1406",
            "feature": {"btType": "BTMFeature-134", "featureType": "mirror", "name": name,
                        "suppressed": False, "parameters": parameters}}
