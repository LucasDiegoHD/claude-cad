"""read_component: a library part is measured once and kept on this computer."""

import pytest

from onshape_mcp.api.library import find_library_parts, read_component
from onshape_mcp.builders.components import from_box, stand

IDS = {"name": "motor", "documentId": "d", "versionId": "v", "partStudioElementId": "e", "isAssembly": True}


def box(x, y, z):
    return {f"{end}{a}": v / 1000 for a, ends in zip("XYZ", (x, y, z)) for end, v in zip(("low", "high"), ends)}


class Fake:
    def __init__(self, *answers):
        self.answers, self.sent = list(answers), []

    async def get(self, path, params=None):
        self.sent.append((path, params))
        return self.answers.pop(0)


def test_the_axis_of_a_round_part_is_found():
    assert from_box(box((-20, 20), (-5, 5), (-20.2, 19.8))) == {"axis": "y", "low": -5, "high": 5, "od": 40}
    assert from_box(box((-20, 20), (-20, 20), (-20, 20)))["axis"] is None  # any axis would do
    assert from_box(box((0, 40), (-5, 5), (-20, 20)))["axis"] is None  # no axis goes through the origin


@pytest.mark.asyncio
async def test_a_part_is_measured_once_even_when_the_axis_was_missing():
    client = Fake(box((-30, 33), (-30, 30), (-70, 20)))
    with pytest.raises(ValueError, match="Z -70.00 to 20.00"):
        await read_component(client, IDS)
    with pytest.raises(ValueError, match="never read"):
        stand({"part": "motor"})
    await read_component(client, {**IDS, "axis": "z", "seat": "origin"})
    assert client.sent == [("/api/v9/assemblies/d/d/v/v/e/e/boundingboxes", None)]
    assert stand({"part": "motor"})[2:] == (-70, 20)  # `z` places its mounting face
    assert stand({"part": "motor", "flip": True})[2:] == (-20, 70)


@pytest.mark.asyncio
async def test_another_configuration_is_measured_again():
    gear = {**IDS, "name": "gear", "isAssembly": False, "partId": "J", "configuration": "t=20"}
    client = Fake(box((-14, 14), (-14, 14), (0, 10)), box((-27, 27), (-27, 27), (0, 10)))
    assert (await read_component(client, gear))["od"] == 28
    assert (await read_component(client, {**gear, "configuration": "t=40"}))["od"] == 54
    assert client.sent[1] == ("/api/v9/parts/d/d/v/v/e/e/partid/J/boundingboxes", {"configuration": "t=40"})


@pytest.mark.asyncio
async def test_a_tab_of_a_version_is_read_once():
    client = Fake({"items": [{"partName": "Gear", "elementName": "Tab", "elementId": "e", "deterministicId": "J"}]},
                  {"configurationParameters": [{"parameterId": "t", "defaultValue": "20"}]})
    first = await find_library_parts(client, "d", version_id="v", element_id="e")
    assert await find_library_parts(client, "d", version_id="v", element_id="e") == first and first["found"] == 1
    assert (await find_library_parts(client, "d", "pulley", version_id="v", element_id="e"))["found"] == 0
    assert len(client.sent) == 2


@pytest.mark.asyncio
async def test_a_part_studio_without_part_id_is_measured_whole():
    client = Fake(box((-14, 14), (-14, 14), (0, 10)))
    await read_component(client, {**IDS, "name": "pinion", "isAssembly": False})
    assert client.sent[0][0] == "/api/v9/partstudios/d/d/v/v/e/e/boundingboxes"
    assert "isAssembly" not in stand({"part": "pinion"})[0]
