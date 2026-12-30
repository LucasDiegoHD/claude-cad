"""Version reads (/v/ + linkDocumentId) for parts linked from public documents."""

import pytest
from unittest.mock import AsyncMock, Mock

import httpx

from onshape_mcp import server
from onshape_mcp.api.client import OnshapeClient, OnshapeCredentials

DID, VID, LINK, EID = "a" * 24, "b" * 24, "c" * 24, "e" * 24


def _ok(json_body):
    resp = Mock()
    resp.raise_for_status.return_value = None
    resp.status_code = 200
    resp.json.return_value = json_body
    resp.content = b"{}"
    return resp


@pytest.fixture
def client():
    c = OnshapeClient(OnshapeCredentials(access_key="k", secret_key="s", base_url="https://x"))
    c._client = AsyncMock()
    c._client.get.return_value = _ok({})
    c._client.post.return_value = _ok({})
    return c


class TestClientVersionRead:
    @pytest.mark.asyncio
    async def test_get_rewritten_to_version_with_link(self, client):
        with client.version_read(DID, VID, LINK):
            await client.get(f"/api/v9/parts/d/{DID}/w/placeholder/e/{EID}", params={"a": 1})

        url = client._client.get.await_args.args[0]
        assert url == f"https://x/api/v9/parts/d/{DID}/v/{VID}/e/{EID}"
        assert client._client.get.await_args.kwargs["params"] == {"a": 1, "linkDocumentId": LINK}

    @pytest.mark.asyncio
    async def test_featurescript_eval_allowed_and_rewritten(self, client):
        with client.version_read(DID, VID):
            await client.post(f"/api/v8/partstudios/d/{DID}/w/x/e/{EID}/featurescript", data={})

        assert f"/d/{DID}/v/{VID}/" in client._client.post.await_args.args[0]

    @pytest.mark.asyncio
    async def test_featurescript_eval_refused_through_link(self, client):
        # Live probe (PROGRESS.md A4): Onshape answers 403 for FS eval via linkDocumentId.
        with client.version_read(DID, VID, LINK):
            with pytest.raises(PermissionError, match="linkDocumentId"):
                await client.post(f"/api/v8/partstudios/d/{DID}/w/x/e/{EID}/featurescript", data={})
        client._client.post.assert_not_called()

    @pytest.mark.asyncio
    async def test_bounding_box_uses_get_in_version_mode(self, client):
        from onshape_mcp.api.featurescript import FeatureScriptManager
        from onshape_mcp.api.describe import _parse_bbox_response

        client._client.get.return_value = _ok(
            {"lowX": -0.01, "lowY": 0.0, "lowZ": 0.0, "highX": 0.02, "highY": 0.005, "highZ": 0.127}
        )
        with client.version_read(DID, VID, LINK):
            raw = await FeatureScriptManager(client).get_bounding_box(DID, "x", EID)

        url = client._client.get.await_args.args[0]
        assert url == f"https://x/api/v9/partstudios/d/{DID}/v/{VID}/e/{EID}/boundingboxes"
        client._client.post.assert_not_called()
        assert _parse_bbox_response(raw) == {
            "minCorner": {"x": -0.01, "y": 0.0, "z": 0.0},
            "maxCorner": {"x": 0.02, "y": 0.005, "z": 0.127},
        }

    @pytest.mark.asyncio
    @pytest.mark.parametrize("path", [f"/api/v9/partstudios/d/{DID}/w/x/e/{EID}/features", "/api/v10/documents"])
    async def test_writes_refused_inside_version_read(self, client, path):
        with client.version_read(DID, VID, LINK):
            with pytest.raises(PermissionError):
                await client.post(path, data={})
        client._client.post.assert_not_called()

    @pytest.mark.asyncio
    async def test_other_documents_and_outside_scope_untouched(self, client):
        other = "f" * 24
        with client.version_read(DID, VID, LINK):
            await client.get(f"/api/v9/parts/d/{other}/w/W/e/{EID}")
        await client.get(f"/api/v9/parts/d/{DID}/w/W/e/{EID}")

        urls = [c.args[0] for c in client._client.get.await_args_list]
        params = [c.kwargs.get("params") for c in client._client.get.await_args_list]
        assert urls == [f"https://x/api/v9/parts/d/{other}/w/W/e/{EID}", f"https://x/api/v9/parts/d/{DID}/w/W/e/{EID}"]
        assert params == [None, None]


class TestServerVersionRead:
    @pytest.mark.asyncio
    async def test_get_parts_by_version_hits_v_path_with_link(self, monkeypatch):
        http = AsyncMock()
        http.get.return_value = _ok([{"partId": "ZQQBD", "name": "bumper wood back"}])
        monkeypatch.setattr(server.client, "_client", http)

        result = await server.call_tool(
            "get_parts",
            {"documentId": DID, "elementId": EID, "versionId": VID, "linkDocumentId": LINK},
        )

        assert f"/api/v9/parts/d/{DID}/v/{VID}/e/{EID}" in http.get.await_args.args[0]
        assert http.get.await_args.kwargs["params"]["linkDocumentId"] == LINK
        assert "bumper wood back" in result[0].text

    @pytest.mark.asyncio
    async def test_missing_workspace_and_version_is_an_error(self):
        result = await server.call_tool("get_parts", {"documentId": DID, "elementId": EID})
        assert result[0].text.startswith("Error")

    @pytest.mark.asyncio
    async def test_http_error_body_still_surfaces(self, monkeypatch):
        http = AsyncMock()
        req = httpx.Request("GET", "https://x")
        http.get.return_value = httpx.Response(403, request=req, json={"message": "no access via link"})
        monkeypatch.setattr(server.client, "_client", http)

        result = await server.call_tool(
            "get_parts", {"documentId": DID, "elementId": EID, "versionId": VID, "linkDocumentId": LINK}
        )

        assert "no access via link" in result[0].text


class TestMicroversionRead:
    MID = "d" * 24

    @pytest.mark.asyncio
    async def test_client_rewrites_to_m_path(self, client):
        with client.version_read(DID, self.MID, kind="m"):
            await client.get(f"/api/v9/parts/d/{DID}/w/x/e/{EID}")
        assert client._client.get.await_args.args[0] == f"https://x/api/v9/parts/d/{DID}/m/{self.MID}/e/{EID}"

    @pytest.mark.asyncio
    async def test_writes_refused_in_microversion(self, client):
        with client.version_read(DID, self.MID, kind="m"):
            with pytest.raises(PermissionError):
                await client.post(f"/api/v9/partstudios/d/{DID}/w/x/e/{EID}/features", data={})

    @pytest.mark.asyncio
    async def test_server_get_parts_by_microversion(self, monkeypatch):
        http = AsyncMock()
        http.get.return_value = _ok([{"partId": "P", "name": "peca"}])
        monkeypatch.setattr(server.client, "_client", http)

        result = await server.call_tool(
            "get_parts", {"documentId": DID, "elementId": EID, "microversionId": self.MID}
        )

        assert f"/api/v9/parts/d/{DID}/m/{self.MID}/e/{EID}" in http.get.await_args.args[0]
        assert "peca" in result[0].text

    @pytest.mark.asyncio
    async def test_version_and_microversion_together_is_an_error(self):
        result = await server.call_tool(
            "get_parts",
            {"documentId": DID, "elementId": EID, "versionId": VID, "microversionId": self.MID},
        )
        assert result[0].text.startswith("Error")

    @pytest.mark.asyncio
    async def test_every_version_read_tool_advertises_microversion(self):
        tools = {t.name: t for t in await server.list_tools()}
        for name in server._VERSION_READ_TOOLS:
            assert "microversionId" in tools[name].inputSchema["properties"], name
