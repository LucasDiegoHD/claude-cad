"""Extrude feature builder for Onshape."""

from typing import Any, Dict, List, Optional, Union
from enum import Enum

from ._units import parse_quantity


class ExtrudeType(Enum):
    """Extrude operation type."""

    NEW = "NEW"
    ADD = "ADD"
    REMOVE = "REMOVE"
    INTERSECT = "INTERSECT"


class ExtrudeEndType(Enum):
    """End-condition for an extrude.

    Values map to Onshape's public extrude feature spec. BLIND and
    SYMMETRIC are the only ones confirmed live. THROUGH_ALL follows the std
    source (extrude.fs) and is not confirmed live yet.
    UP_TO_FACE / UP_TO_VERTEX exist in Onshape but are
    omitted here until a dogfooder needs them. (Live probe: the public
    extrude feature rejects `endBound: SYMMETRIC` as "does not match its
    feature spec"; it uses a simple boolean `symmetric: true` parameter
    instead. The builder translates our enum into that boolean.)

    BLIND: one-directional, `depth` is the extrusion length away from the
        sketch plane (flipped by `opposite_direction`).
    SYMMETRIC: `depth` is the TOTAL extrusion length centered on the sketch
        plane — the body straddles the plane with depth/2 on each side.
        `opposite_direction` has no effect on symmetric extrudes.
    THROUGH_ALL: both sides of the sketch plane, without end. `depth` is not used.
    """

    BLIND = "BLIND"
    SYMMETRIC = "SYMMETRIC"
    THROUGH_ALL = "THROUGH_ALL"


class ExtrudeBuilder:
    """Builder for creating Onshape extrude features."""

    def __init__(
        self,
        name: str = "Extrude",
        sketch_feature_id: Optional[str] = None,
        depth: Union[float, int, str] = 1.0,
        operation_type: ExtrudeType = ExtrudeType.NEW,
        opposite_direction: bool = False,
        end_type: ExtrudeEndType = ExtrudeEndType.BLIND,
        start_offset: Union[float, int, str, None] = None,
        region_points: Optional[List[List[float]]] = None,
        target_feature_ids: Optional[List[str]] = None,
        more_sketch_ids: Optional[List[str]] = None,
    ):
        """Initialize extrude builder.

        Args:
            name: Name of the extrude feature
            sketch_feature_id: ID of the sketch to extrude
            depth: Extrude depth. Bare numbers default to millimeters; pass a
                string like "1.5 in" for explicit units. For SYMMETRIC end
                type this is the TOTAL length (body gets depth/2 each side).
            operation_type: Type of extrude operation
            opposite_direction: If True, extrude against the sketch normal.
                Essential for REMOVE on a +Z face (cut into material, not air).
                Ignored when end_type is SYMMETRIC.
            end_type: BLIND (one-sided) or SYMMETRIC (both sides of sketch
                plane). Defaults to BLIND for backwards compatibility.
            start_offset: Distance from the sketch plane to the start of the
                extrude, along the sketch normal even with opposite_direction.
                Negative goes the other way.
            region_points: World points [x, y, z] in mm. Only the sketch regions
                that contain one of them are extruded. None extrudes all.
            target_feature_ids: For ADD, REMOVE and INTERSECT, touch only the
                bodies created by these features. None touches every body.
            more_sketch_ids: Other sketches to extrude in the same feature.
        """
        self.name = name
        self.sketch_feature_id = sketch_feature_id
        self.depth: Union[float, int, str] = depth
        self.operation_type = operation_type
        self.depth_variable: Optional[str] = None
        self.opposite_direction = opposite_direction
        self.end_type = end_type
        self.start_offset = start_offset
        self.region_points = region_points
        self.target_feature_ids = target_feature_ids
        self.more_sketch_ids = more_sketch_ids or []

    def set_depth(
        self,
        depth: Union[float, int, str],
        variable_name: Optional[str] = None,
    ) -> "ExtrudeBuilder":
        """Set extrude depth.

        Args:
            depth: Depth. Bare numbers are mm; pass "0.5 in" / "15 mm" etc.
                for explicit units.
            variable_name: Optional variable name to reference

        Returns:
            Self for chaining
        """
        self.depth = depth
        self.depth_variable = variable_name
        return self

    def set_sketch(self, sketch_feature_id: str) -> "ExtrudeBuilder":
        """Set the sketch to extrude.

        Args:
            sketch_feature_id: Feature ID of the sketch

        Returns:
            Self for chaining
        """
        self.sketch_feature_id = sketch_feature_id
        return self

    def _regions_queries(self) -> List[Dict[str, Any]]:
        if not self.region_points:
            return [{
                "btType": "BTMIndividualSketchRegionQuery-140",
                "filterInnerLoops": True,
                "queryString": f'query = qSketchRegion(id + "{sketch}", true);',
                "featureId": sketch,
            } for sketch in (self.sketch_feature_id, *self.more_sketch_ids)]
        if any(len(p) != 3 for p in self.region_points):
            raise ValueError("region_points needs world points [x, y, z] in mm")
        regions = f'qSketchRegion(makeId("{self.sketch_feature_id}"), false)'
        picks = ", ".join(
            f"qContainsPoint({regions}, vector({', '.join(str(float(v)) for v in p)}) * millimeter)"
            for p in self.region_points
        )
        return [{"btType": "BTMIndividualQuery-138", "queryString": f"query = qUnion([{picks}]);"}]

    def _optional_parameters(self) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        if self.end_type == ExtrudeEndType.THROUGH_ALL:
            out.append({"btType": "BTMParameterEnum-145", "enumName": "BoundingType",
                        "value": "THROUGH_ALL", "parameterId": "endBound"})
        if self.start_offset is not None:
            start = parse_quantity(self.start_offset, None)
            out += [
                {"btType": "BTMParameterBoolean-144", "value": True, "parameterId": "startOffset"},
                {"btType": "BTMParameterEnum-145", "enumName": "StartOffsetType",
                 "value": "BLIND", "parameterId": "startOffsetBound"},
                {"btType": "BTMParameterQuantity-147", "isInteger": False, "value": start.meters,
                 "units": "", "expression": start.expression, "parameterId": "startOffsetDistance"},
                # extrude.fs has no default for it: without it the feature fails with no message
                {"btType": "BTMParameterBoolean-144", "value": False, "parameterId": "startOffsetOppositeDirection"},
            ]
        if self.target_feature_ids:
            if self.operation_type == ExtrudeType.NEW:
                raise ValueError("target_feature_ids needs ADD, REMOVE or INTERSECT")
            bodies = ", ".join(f'qCreatedBy(makeId("{f}"), EntityType.BODY)' for f in self.target_feature_ids)
            out += [
                {"btType": "BTMParameterBoolean-144", "value": False, "parameterId": "defaultScope"},
                {"btType": "BTMParameterQueryList-148", "parameterId": "booleanScope", "queries": [
                    {"btType": "BTMIndividualQuery-138", "queryString": f"query = qUnion([{bodies}]);"}]},
            ]
        return out

    def build(self) -> Dict[str, Any]:
        """Build the extrude feature JSON.

        Returns:
            Feature definition for Onshape API
        """
        if not self.sketch_feature_id:
            raise ValueError("Sketch feature ID must be set before building extrude")

        parsed = parse_quantity(self.depth, self.depth_variable)
        depth_expression = parsed.expression
        depth_value_m = parsed.meters

        # Keep this payload minimal. Onshape's v9 deserializer rejected the
        # older shape (queryStatement/parameterName/libraryRelationType/empty
        # deterministicIds) with HTTP 400 BTWeirdStringValueException.
        return {
            "btType": "BTFeatureDefinitionCall-1406",
            "feature": {
                "btType": "BTMFeature-134",
                "featureType": "extrude",
                "name": self.name,
                "suppressed": False,
                "parameters": [
                    {
                        "btType": "BTMParameterQueryList-148",
                        "queries": self._regions_queries(),
                        "parameterId": "entities",
                    },
                    {
                        "btType": "BTMParameterEnum-145",
                        "enumName": "NewBodyOperationType",
                        "value": self.operation_type.value,
                        "parameterId": "operationType",
                    },
                    {
                        "btType": "BTMParameterQuantity-147",
                        "isInteger": False,
                        "value": depth_value_m,
                        "units": "",
                        "expression": depth_expression,
                        "parameterId": "depth",
                    },
                    {
                        "btType": "BTMParameterBoolean-144",
                        "value": self.opposite_direction,
                        "parameterId": "oppositeDirection",
                    },
                    {
                        "btType": "BTMParameterBoolean-144",
                        "value": self.end_type != ExtrudeEndType.BLIND,
                        "parameterId": "symmetric",
                    },
                    *self._optional_parameters(),
                ],
            },
        }
