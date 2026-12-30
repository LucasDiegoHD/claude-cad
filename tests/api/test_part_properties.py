from unittest.mock import AsyncMock, MagicMock

import pytest

from onshape_mcp.api.part_properties import set_part_colors, set_part_properties

PART = {"documentId": "d", "workspaceId": "w", "elementId": "e", "partId": "J/D"}
SOURCE = {**PART, "partId": "SRC"}


def _meta(name, material):
    return {"properties": [{"name": "Name", "propertyId": "n", "value": name},
                           {"name": "Material", "propertyId": "m", "value": material}]}


@pytest.mark.asyncio
async def test_sets_name_and_copies_material():
    alu = {"displayName": "6061", "id": "x"}
    client = MagicMock(post=AsyncMock(), get=AsyncMock(
        side_effect=[_meta("Part 1", None), _meta("Tube", alu), _meta("Gusset", alu)]))
    out = await set_part_properties(client, PART, name="Gusset", material_from=SOURCE)
    assert out == {"name": "Gusset", "material": "6061"}
    path, body = client.post.call_args.args[0], client.post.call_args.kwargs["data"]
    assert path.endswith("/p/J%2FD")
    assert body["properties"] == [{"propertyId": "n", "value": "Gusset"},
                                  {"propertyId": "m", "value": alu}]


@pytest.mark.asyncio
async def test_source_without_material_changes_nothing():
    client = MagicMock(post=AsyncMock(), get=AsyncMock(return_value=_meta("Part 1", None)))
    with pytest.raises(ValueError):
        await set_part_properties(client, PART, material_from=SOURCE)
    client.post.assert_not_called()


STUDIO = {k: PART[k] for k in ("documentId", "workspaceId", "elementId")}


@pytest.mark.asyncio
@pytest.mark.parametrize("kept", [200, 10])
async def test_colors_are_read_back(kept):
    meta = {"properties": [{"name": "Appearance", "propertyId": "a", "value": {}}]}
    parts = [{"partId": "A", "appearance": {"color": {"red": kept, "green": 203, "blue": 208}}}]
    client = MagicMock(post=AsyncMock(), get=AsyncMock(side_effect=[meta, parts]))
    if kept == 200:
        assert await set_part_colors(client, STUDIO, {"A": "#C8CBD0"}) == {"painted": 1}
        value = client.post.call_args.kwargs["data"]["properties"][0]["value"]
        assert value["color"] == {"red": 200, "green": 203, "blue": 208}
    else:
        with pytest.raises(RuntimeError, match="A"):
            await set_part_colors(client, STUDIO, {"A": "#C8CBD0"})


@pytest.mark.asyncio
async def test_bad_color_changes_nothing():
    client = MagicMock(post=AsyncMock(), get=AsyncMock())
    with pytest.raises(ValueError):
        await set_part_colors(client, STUDIO, {"A": "blue"})
    client.get.assert_not_called()
