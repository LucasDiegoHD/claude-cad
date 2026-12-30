"""The Onshape API is off unless a person turns it on: nothing may be sent."""

import pytest

CALLS = [("get", "get"), ("get_raw", "get"), ("post", "post"), ("delete", "delete")]


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [None, "", "desligada", "1"])
@pytest.mark.parametrize("method", [m for m, _ in CALLS])
async def test_nothing_is_sent_while_off(onshape_client, mock_httpx_client, monkeypatch, method, value):
    if value is None:
        monkeypatch.delenv("ONSHAPE_API")
    else:
        monkeypatch.setenv("ONSHAPE_API", value)
    with pytest.raises(RuntimeError, match="desligada"):
        await getattr(onshape_client, method)("/api/v9/documents")
    assert mock_httpx_client.mock_calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("method,sent", CALLS)
async def test_calls_go_out_when_on(onshape_client, mock_httpx_client, method, sent):
    mock_httpx_client.get.return_value.content = b"{}"
    await getattr(onshape_client, method)("/api/v9/documents")
    assert getattr(mock_httpx_client, sent).await_count == 1
