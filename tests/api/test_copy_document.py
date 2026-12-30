"""copiar_documento: link parsing and the copyWorkspace call (mocked HTTP)."""

import pytest
from unittest.mock import AsyncMock

from onshape_mcp.api.documents import DocumentManager, parse_document_url

DID = "0123456789abcdef01234567"
WID = "89abcdef0123456789abcdef"
VID = "fedcba9876543210fedcba98"
EID = "aaaaaaaaaaaaaaaaaaaaaaaa"


class TestParseDocumentUrl:
    @pytest.mark.parametrize(
        "url,kind,ref",
        [
            (f"https://cad.onshape.com/documents/{DID}/w/{WID}", "w", WID),
            (f"https://cad.onshape.com/documents/{DID}/v/{VID}", "v", VID),
            (f"https://cad.onshape.com/documents/{DID}/m/{VID}", "m", VID),
            (f"https://cad.onshape.com/documents/{DID}/w/{WID}/e/{EID}", "w", WID),
            (f"https://cad.onshape.com/documents/{DID}/v/{VID}/e/{EID}?renderMode=0#x", "v", VID),
            (f"https://cad.onshape.com/documents/{DID}", None, None),
            (f"  https://acme.onshape.com/documents/{DID}/w/{WID}/  ", "w", WID),
        ],
    )
    def test_valid_links(self, url, kind, ref):
        assert parse_document_url(url) == {"document_id": DID, "kind": kind, "ref_id": ref}

    @pytest.mark.parametrize(
        "url",
        [
            f"https://evil.example.com/documents/{DID}/w/{WID}",
            f"https://onshape.com.evil.com/documents/{DID}/w/{WID}",
            f"http://cad.onshape.com/documents/{DID}/w/{WID}",
            "https://cad.onshape.com/documents/notanid/w/alsonot",
            f"https://cad.onshape.com/documents/{DID}/x/{WID}",
            f"https://cad.onshape.com/folders/{DID}",
            "not a url",
        ],
    )
    def test_rejects_non_onshape_or_malformed(self, url):
        with pytest.raises(ValueError):
            parse_document_url(url)


class TestCopyWorkspace:
    @pytest.mark.asyncio
    async def test_posts_copy_endpoint_private_with_name(self):
        client = AsyncMock()
        client.post.return_value = {"newDocumentId": "n", "newWorkspaceId": "w"}

        result = await DocumentManager(client).copy_workspace(DID, WID, "Minha cópia")

        client.post.assert_awaited_once_with(
            f"/api/v6/documents/{DID}/workspaces/{WID}/copy",
            data={"isPublic": False, "newName": "Minha cópia"},
        )
        assert result["newDocumentId"] == "n"

    @pytest.mark.asyncio
    async def test_omits_name_when_not_given(self):
        client = AsyncMock()
        client.post.return_value = {}

        await DocumentManager(client).copy_workspace(DID, WID)

        assert client.post.await_args.kwargs["data"] == {"isPublic": False}

    @pytest.mark.asyncio
    async def test_default_workspace_id(self):
        client = AsyncMock()
        client.get.return_value = {"id": DID, "defaultWorkspace": {"id": WID}}

        assert await DocumentManager(client).get_default_workspace_id(DID) == WID
        client.get.assert_awaited_once_with(f"/api/v6/documents/{DID}")

    @pytest.mark.asyncio
    async def test_default_workspace_missing_raises(self):
        client = AsyncMock()
        client.get.return_value = {"id": DID}

        with pytest.raises(ValueError):
            await DocumentManager(client).get_default_workspace_id(DID)
