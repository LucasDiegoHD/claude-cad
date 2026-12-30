import math

import pytest

from onshape_mcp.api.delivery_check import check_part_studio


def _circle(d_in, sweep=1.0):
    r = d_in * 0.0254 / 2

    def at(turn):
        return {"x": r * math.cos(2 * math.pi * turn), "y": r * math.sin(2 * math.pi * turn), "z": 0}

    return {"id": "e", "curve": {"type": "circle", "radius": r, "origin": {"x": 0, "y": 0, "z": 0},
                                 "direction": {"x": 0, "y": 0, "z": 1}},
            "geometry": {"startPoint": at(0), "endPoint": at(sweep % 1), "midPoint": at(sweep / 2)}}


class Fake:
    def __init__(self, features, parts, edges):
        self.features, self.parts, self.edges = features, parts, edges

    async def get(self, path, params=None):
        if path.endswith("/features"):
            return {"features": [{"featureId": n, "name": n} for n in self.features],
                    "featureStates": {n: {"featureStatus": s} for n, s in self.features.items()}}
        if path.endswith("/bodydetails"):
            return {"bodies": [{"id": "J", "edges": self.edges, "faces": []}]}
        return self.parts


@pytest.mark.asyncio
async def test_clean_part_studio_passes():
    part = {"partId": "J", "name": "Gusset", "material": {"displayName": "6061-T6"}}
    # The corner arc has an odd radius, but it is not a hole.
    c = Fake({"Gusset Sketch": "OK"}, [part], [_circle(0.196), _circle(0.196), _circle(0.7, 0.25)])
    out = await check_part_studio(c, "d", "w", "e", expected_parts=1)
    assert out["passed"], out["problems"]
    assert out["parts"][0]["circle_edges_by_diameter_in"] == {0.196: 2}


@pytest.mark.asyncio
async def test_each_problem_is_named():
    c = Fake({"Sketch 1": "OK", "TESTE gerador": "OK", "Cut": "ERROR"}, [{"partId": "J", "name": "Part 1"}], [_circle(0.3)])
    text = " ".join((await check_part_studio(c, "d", "w", "e", expected_parts=2))["problems"])
    for expected in ("'Sketch 1' has a default", "looks like a test", "status ERROR", "1 parts, expected 2",
                     "'Part 1' has a default", "no material", "[0.3]"):
        assert expected in text
