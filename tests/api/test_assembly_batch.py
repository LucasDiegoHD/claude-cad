from unittest.mock import AsyncMock

import pytest

from onshape_mcp.api.assembly_batch import add_instances, placement


def _apply(m, p):
    return [sum(m[4 * r + c] * p[c] for c in range(3)) + m[4 * r + 3] for r in range(3)]


def test_rotation_about_a_point_then_translation():
    m = placement({"rotateZ": 180, "rotateAbout": [76.2, -152.4, 0], "translateX": -152.4})
    assert _apply(m, [0.0762, -0.1524, 0]) == pytest.approx([-0.0762, -0.1524, 0])
    assert _apply(m, [0.0889, -0.1524, 0]) == pytest.approx([-0.0889, -0.1524, 0])


class FakeAssembly:
    def __init__(self, fail_at=None):
        self.ids, self.fail_at, self.moved = ["old"], fail_at, []

    async def get_assembly_definition(self, *_):
        return {"rootAssembly": {"instances": [{"id": i, "name": i} for i in self.ids]}}

    async def add_instance(self, *_):
        if len(self.ids) == self.fail_at:
            raise RuntimeError("429")
        self.ids.append(f"n{len(self.ids)}")

    async def transform_occurrences(self, _d, _w, _e, occurrences, is_relative):
        assert is_relative is False
        self.moved.append(occurrences[0]["path"][0])


SPEC = {"partStudioElementId": "ps", "partId": "J"}


@pytest.mark.asyncio
async def test_inserts_and_places_each_instance():
    a = FakeAssembly()
    rows = await add_instances(a, "d", "w", "e", [SPEC, SPEC])
    assert [r["instance_id"] for r in rows] == a.moved == ["n1", "n2"]


@pytest.mark.asyncio
async def test_failure_names_what_is_already_there():
    with pytest.raises(RuntimeError, match="instance 2 of 3.*n1.*Do not send"):
        await add_instances(FakeAssembly(fail_at=2), "d", "w", "e", [SPEC] * 3)


@pytest.mark.asyncio
async def test_bad_spec_fails_before_the_first_insert():
    a = AsyncMock()
    with pytest.raises(ValueError):
        await add_instances(a, "d", "w", "e", [SPEC, {**SPEC, "translateX": "5 bananas"}])
    a.add_instance.assert_not_awaited()
