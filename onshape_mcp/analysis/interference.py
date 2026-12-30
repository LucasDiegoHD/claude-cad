"""Bounding boxes of assembly instances. For interference see collision.py."""

from dataclasses import dataclass
from typing import Any, Dict, List, Tuple


@dataclass
class BoundingBox:
    """Axis-aligned bounding box in meters."""

    low_x: float
    low_y: float
    low_z: float
    high_x: float
    high_y: float
    high_z: float

    @classmethod
    def from_api_response(cls, data: Dict[str, Any]) -> "BoundingBox":
        """Create from Onshape API response dict."""
        return cls(
            low_x=data["lowX"],
            low_y=data["lowY"],
            low_z=data["lowZ"],
            high_x=data["highX"],
            high_y=data["highY"],
            high_z=data["highZ"],
        )


def transform_point(
    matrix: List[float], point: Tuple[float, float, float]
) -> Tuple[float, float, float]:
    """Apply a 4x4 row-major transformation matrix to a 3D point.

    Args:
        matrix: 16-element row-major 4x4 transform matrix
        point: (x, y, z) coordinates

    Returns:
        Transformed (x, y, z) coordinates
    """
    x, y, z = point
    new_x = matrix[0] * x + matrix[1] * y + matrix[2] * z + matrix[3]
    new_y = matrix[4] * x + matrix[5] * y + matrix[6] * z + matrix[7]
    new_z = matrix[8] * x + matrix[9] * y + matrix[10] * z + matrix[11]
    return (new_x, new_y, new_z)


def get_world_aabb(local_bbox: BoundingBox, transform: List[float]) -> BoundingBox:
    """Compute world-space AABB by transforming all 8 corners of the local bbox.

    Correctly handles rotation: the resulting AABB encloses the rotated local
    box. For axis-aligned parts (no rotation), this produces exact results.
    For rotated parts, the result is conservative (may be slightly larger).

    Args:
        local_bbox: Bounding box in local/part coordinates (meters)
        transform: 16-element row-major 4x4 transform matrix

    Returns:
        World-space axis-aligned bounding box (meters)
    """
    corners = [
        (local_bbox.low_x, local_bbox.low_y, local_bbox.low_z),
        (local_bbox.low_x, local_bbox.low_y, local_bbox.high_z),
        (local_bbox.low_x, local_bbox.high_y, local_bbox.low_z),
        (local_bbox.low_x, local_bbox.high_y, local_bbox.high_z),
        (local_bbox.high_x, local_bbox.low_y, local_bbox.low_z),
        (local_bbox.high_x, local_bbox.low_y, local_bbox.high_z),
        (local_bbox.high_x, local_bbox.high_y, local_bbox.low_z),
        (local_bbox.high_x, local_bbox.high_y, local_bbox.high_z),
    ]

    transformed = [transform_point(transform, c) for c in corners]

    xs = [p[0] for p in transformed]
    ys = [p[1] for p in transformed]
    zs = [p[2] for p in transformed]

    return BoundingBox(
        low_x=min(xs), low_y=min(ys), low_z=min(zs),
        high_x=max(xs), high_y=max(ys), high_z=max(zs),
    )
