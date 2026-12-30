"""Audit 1-2: closed circles have a single seam vertex; bbox and lengths must use the curve."""

import math

from onshape_mcp.api.entities import _classify_edge
from onshape_mcp.api.geometry_diff import _body_bbox, _edge_length_m


def _circle_edge(cx, cy, z, r, seam=(1, 0)):
    p = {"x": cx + r * seam[0], "y": cy + r * seam[1], "z": z}
    return {
        "id": "E",
        "curve": {"type": "circle", "radius": r,
                  "origin": {"x": cx, "y": cy, "z": z}, "direction": {"x": 0, "y": 0, "z": 1}},
        "geometry": {"startPoint": p, "endPoint": p, "midPoint": {"x": cx - r, "y": cy, "z": z}},
    }


def _pin(cx, cy, r=0.005, h=0.005):
    # A cylinder pin as bodydetails reports it: 2 circle edges, 1 seam vertex each.
    edges = [_circle_edge(cx, cy, 0.0, r), _circle_edge(cx, cy, h, r)]
    vertices = [{"point": e["geometry"]["startPoint"]} for e in edges]
    return {"edges": edges, "vertices": vertices}


def test_bbox_covers_whole_circles():
    bb = _body_bbox([_pin(-0.030, 0.0), _pin(-0.060, 0.020)])
    assert math.isclose(bb["x_min_mm"], -65.0) and math.isclose(bb["x_max_mm"], -25.0)
    assert math.isclose(bb["y_min_mm"], -5.0) and math.isclose(bb["y_max_mm"], 25.0)
    assert math.isclose(bb["z_max_mm"], 5.0)


def test_closed_circle_length_is_circumference():
    e = _circle_edge(0, 0, 0, 0.005)
    assert math.isclose(_edge_length_m(e), 2 * math.pi * 0.005)
    assert math.isclose(_classify_edge(e)["length"], 2 * math.pi * 0.005)


def test_quarter_arc_length():
    r = 0.002
    e = {
        "curve": {"type": "circle", "radius": r, "origin": {"x": 0, "y": 0, "z": 0},
                  "direction": {"x": 0, "y": 0, "z": 1}},
        "geometry": {"startPoint": {"x": r, "y": 0, "z": 0}, "endPoint": {"x": 0, "y": r, "z": 0},
                     "midPoint": {"x": r / math.sqrt(2), "y": r / math.sqrt(2), "z": 0}},
    }
    assert math.isclose(_edge_length_m(e), math.pi * r / 2)


def test_line_length_unchanged():
    e = {"curve": {"type": "line"},
         "geometry": {"startPoint": {"x": 0, "y": 0, "z": 0}, "endPoint": {"x": 0.03, "y": 0.04, "z": 0}}}
    assert math.isclose(_edge_length_m(e), 0.05)
