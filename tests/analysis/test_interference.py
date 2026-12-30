"""Unit tests for assembly interference detection."""

import math

import pytest

from onshape_mcp.analysis.interference import BoundingBox, get_world_aabb, transform_point


class TestTransformPoint:
    """Test the transform_point function."""

    def test_identity_transform(self):
        identity = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
        result = transform_point(identity, (1.0, 2.0, 3.0))
        assert result == pytest.approx((1.0, 2.0, 3.0))

    def test_translation_only(self):
        matrix = [1, 0, 0, 0.1, 0, 1, 0, 0.2, 0, 0, 1, 0.3, 0, 0, 0, 1]
        result = transform_point(matrix, (0.0, 0.0, 0.0))
        assert result == pytest.approx((0.1, 0.2, 0.3))

    def test_translation_with_existing_point(self):
        matrix = [1, 0, 0, 0.5, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
        result = transform_point(matrix, (1.0, 2.0, 3.0))
        assert result == pytest.approx((1.5, 2.0, 3.0))

    def test_90_degree_rotation_z(self):
        c, s = math.cos(math.pi / 2), math.sin(math.pi / 2)
        matrix = [c, -s, 0, 0, s, c, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
        result = transform_point(matrix, (1.0, 0.0, 0.0))
        assert result[0] == pytest.approx(0.0, abs=1e-10)
        assert result[1] == pytest.approx(1.0, abs=1e-10)
        assert result[2] == pytest.approx(0.0, abs=1e-10)


class TestGetWorldAABB:
    """Test the get_world_aabb function."""

    def test_identity_preserves_bbox(self):
        bbox = BoundingBox(0, 0, 0, 1, 1, 1)
        identity = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
        result = get_world_aabb(bbox, identity)
        assert result.low_x == pytest.approx(0)
        assert result.low_y == pytest.approx(0)
        assert result.low_z == pytest.approx(0)
        assert result.high_x == pytest.approx(1)
        assert result.high_y == pytest.approx(1)
        assert result.high_z == pytest.approx(1)

    def test_translation_shifts_bbox(self):
        bbox = BoundingBox(0, 0, 0, 1, 1, 1)
        matrix = [1, 0, 0, 5, 0, 1, 0, 3, 0, 0, 1, 0, 0, 0, 0, 1]
        result = get_world_aabb(bbox, matrix)
        assert result.low_x == pytest.approx(5)
        assert result.low_y == pytest.approx(3)
        assert result.high_x == pytest.approx(6)
        assert result.high_y == pytest.approx(4)

    def test_rotation_expands_bbox(self):
        bbox = BoundingBox(0, 0, 0, 1, 0.1, 1)
        angle = math.pi / 4
        c, s = math.cos(angle), math.sin(angle)
        matrix = [c, -s, 0, 0, s, c, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
        result = get_world_aabb(bbox, matrix)
        # Rotation in XY plane expands the Y extent beyond original 0.1
        assert (result.high_y - result.low_y) > 0.5
        # Z should be unchanged (rotation only in XY)
        assert (result.high_z - result.low_z) == pytest.approx(1.0)


class TestBoundingBoxFromAPI:
    """Test BoundingBox.from_api_response."""

    def test_parses_api_response(self):
        api_data = {
            "lowX": -0.01, "lowY": -0.02, "lowZ": -0.03,
            "highX": 0.01, "highY": 0.02, "highZ": 0.03,
        }
        bbox = BoundingBox.from_api_response(api_data)
        assert bbox.low_x == -0.01
        assert bbox.high_z == 0.03
