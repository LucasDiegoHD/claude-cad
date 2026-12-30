"""editar_documento: update a document's name/description (mocked HTTP)."""

import pytest
from unittest.mock import AsyncMock, Mock

from onshape_mcp import server
from onshape_mcp.api.documents import DocumentManager

DID = "0123456789abcdef01234567"


def _ok(body):
    resp = Mock()
    resp.raise_for_status.return_value = None
    resp.status_code = 200
    resp.json.return_value = body
    resp.content = b"{}"
    return resp


@pytest.mark.asyncio
async def test_update_document_sends_only_given_fields():
    client = AsyncMock()
    client.post.return_value = {"id": DID}
    await DocumentManager(client).update_document(DID, description="Equipe: 2813")

    path = client.post.await_args.args[0]
    assert path == f"/api/v10/documents/{DID}"
    assert client.post.await_args.kwargs["data"] == {"description": "Equipe: 2813"}


@pytest.mark.asyncio
async def test_update_document_requires_a_field():
    with pytest.raises(ValueError):
        await DocumentManager(AsyncMock()).update_document(DID)


@pytest.mark.asyncio
async def test_tool_is_listed():
    names = {t.name for t in await server.list_tools()}
    assert "editar_documento" in names


@pytest.mark.asyncio
async def test_tool_without_fields_is_an_error_and_makes_no_call(monkeypatch):
    http = AsyncMock()
    monkeypatch.setattr(server.client, "_client", http)
    result = await server.call_tool("editar_documento", {"documentId": DID})
    assert result[0].text.startswith("Error")
    http.post.assert_not_called()


@pytest.mark.asyncio
async def test_tool_updates_description(monkeypatch):
    http = AsyncMock()
    http.post.return_value = _ok({"id": DID, "name": "Peça", "description": "Equipe: 2813"})
    monkeypatch.setattr(server.client, "_client", http)
    result = await server.call_tool(
        "editar_documento", {"documentId": DID, "descricao": "Equipe: 2813"}
    )
    assert f"/api/v10/documents/{DID}" in http.post.await_args.args[0]
    assert "Equipe: 2813" in result[0].text
