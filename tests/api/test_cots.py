import pytest

from onshape_mcp.api import cots

PART = {"groupId": "g", "documentId": "D", "versionId": "V", "elementId": "E", "isVisible": True,
        "elementType": "ASSEMBLY", "isConfigurable": True, "vendors": ["WCP"]}


@pytest.mark.asyncio
async def test_every_word_must_match_and_hidden_parts_stay_out(monkeypatch):
    monkeypatch.setattr(cots, "_catalogue", {
        "groups": {"g": {"name": "Linear"}},
        "insertables": {"1": {**PART, "name": "Bearing Block - Inline"}, "2": {**PART, "name": "Bearing Block"},
                        "3": {**PART, "name": "Inline Block", "isVisible": False}}})
    out = await cots.find_cots("wcp inline block")
    assert out == {"found": 1, "items": [{
        "name": "Bearing Block - Inline", "group": "Linear", "documentId": "D", "versionId": "V",
        "partStudioElementId": "E", "isAssembly": True, "hasOptions": True}]}
    with pytest.raises(ValueError):
        await cots.find_cots(" ")
