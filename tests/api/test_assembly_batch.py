from unittest.mock import AsyncMock

import pytest

from onshape_mcp.api.assembly_batch import add_instances, placement


def _apply(m, p):
    return [sum(m[4 * r + c] * p[c] for c in range(3)) + m[4 * r + 3] for r in range(3)]


def test_rotation_about_a_point_then_translation():
    m = placement({"rotateZ": 180, "rotateAbout": [76.2, -152.4, 0], "translateX": -152.4})
    assert _apply(m, [0.0762, -0.1524, 0]) == pytest.approx([-0.0762, -0.1524, 0])
    assert _apply(m, [0.0889, -0.1524, 0]) == pytest.approx([-0.0889, -0.1524, 0])


def _assembly(answer):
    a = AsyncMock()
    a.client.post.return_value = answer
    a.get_assembly_definition.return_value = {"rootAssembly": {"instances": [{"id": "n1", "name": "A <1>"}, {"id": "n2", "name": "B <1>"}]}}
    return a


SPEC = {"partStudioElementId": "ps", "partId": "J"}


@pytest.mark.asyncio
async def test_one_request_and_library_fields():
    a = _assembly({"insertInstanceResponses": [{"occurrences": [{"path": ["n1"]}]}, {"occurrences": [{"path": ["n2"]}]}]})
    lib = {"partStudioElementId": "lib", "isAssembly": True, "documentId": "L", "versionId": "V",
           "configuration": "Size=X", "fixed": True, "translateX": 10}
    rows = await add_instances(a, "d", "w", "e", [SPEC, lib])
    assert rows == [{"instance_id": "n1", "name": "A <1>"}, {"instance_id": "n2", "name": "B <1>"}]
    assert a.client.post.await_count == 1
    first, second = a.client.post.await_args.kwargs["data"]["transformGroups"]
    assert first["instances"] == [{"documentId": "d", "elementId": "ps", "isAssembly": False,
                                   "isWholePartStudio": False, "partId": "J"}]
    assert second["instances"] == [{"documentId": "L", "elementId": "lib", "isAssembly": True, "isWholePartStudio": False,
                                    "versionId": "V", "configuration": "Size=X", "isFixed": True}]
    assert second["transform"][3] == pytest.approx(0.01)


@pytest.mark.asyncio
async def test_answer_without_ids_says_do_not_repeat():
    with pytest.raises(RuntimeError, match="do not send the insert again"):
        await add_instances(_assembly({}), "d", "w", "e", [SPEC])


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", [{"translateX": "5 bananas"}, {"documentId": "L"}])
async def test_bad_spec_fails_before_the_insert(bad):
    a = _assembly({})
    with pytest.raises(ValueError):
        await add_instances(a, "d", "w", "e", [SPEC, {**SPEC, **bad}])
    a.client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_without_part_id_the_whole_part_studio_goes_in():
    a = _assembly({"insertInstanceResponses": [{"occurrences": [{"path": ["n1"]}]}]})
    await add_instances(a, "d", "w", "e", [{"partStudioElementId": "ps"}])
    assert a.client.post.await_args.kwargs["data"]["transformGroups"][0]["instances"] == [
        {"documentId": "d", "elementId": "ps", "isAssembly": False, "isWholePartStudio": True}]
