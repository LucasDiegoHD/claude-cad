"""S3: one retry on HTTP 429 for GET only; POST never retries (no duplicate features)."""

import httpx
import pytest
from unittest.mock import AsyncMock

from onshape_mcp.api import client as client_mod
from onshape_mcp.api.client import OnshapeClient, OnshapeCredentials

REQ = httpx.Request("GET", "https://x/api")


def _resp(status, headers=None, body=None):
    return httpx.Response(status, request=REQ, headers=headers or {}, json=body or {})


@pytest.fixture
def client(monkeypatch):
    sleeps = []

    async def fake_sleep(s):
        sleeps.append(s)

    monkeypatch.setattr(client_mod.asyncio, "sleep", fake_sleep)
    c = OnshapeClient(OnshapeCredentials(access_key="k", secret_key="s", base_url="https://x"))
    c._client = AsyncMock()
    c.sleeps = sleeps
    return c


@pytest.mark.asyncio
async def test_get_retries_once_after_429(client):
    client._client.get.side_effect = [_resp(429, {"Retry-After": "3"}), _resp(200, body={"ok": 1})]
    assert await client.get("/api/v9/x") == {"ok": 1}
    assert client._client.get.await_count == 2
    assert client.sleeps == [3.0]


@pytest.mark.asyncio
async def test_get_wait_is_capped_and_second_429_raises(client):
    client._client.get.side_effect = [_resp(429, {"Retry-After": "120"}), _resp(429)]
    with pytest.raises(httpx.HTTPStatusError):
        await client.get("/api/v9/x")
    assert client._client.get.await_count == 2
    assert client.sleeps == [10.0]


@pytest.mark.asyncio
async def test_post_429_is_not_retried(client):
    client._client.post.return_value = _resp(429, {"Retry-After": "1"})
    with pytest.raises(httpx.HTTPStatusError):
        await client.post("/api/v9/features", data={})
    assert client._client.post.await_count == 1
    assert client.sleeps == []


@pytest.mark.asyncio
@pytest.mark.parametrize("headers, text", [
    ({"Retry-After": "5400"}, "wait 5400 s (about 90 min)"),
    ({}, "did not say when"),
])
async def test_429_message_shows_the_wait(client, headers, text):
    client._client.post.return_value = _resp(429, headers)
    with pytest.raises(httpx.HTTPStatusError) as e:
        await client.post("/api/v9/features", data={})
    assert text in str(e.value)


@pytest.mark.asyncio
async def test_featurescript_eval_retries_only_a_short_wait(client):
    client._client.post.side_effect = [_resp(429, {"Retry-After": "2"}), _resp(200, body={"ok": 1})]
    assert await client.post("/api/v8/x/featurescript", data={}) == {"ok": 1}
    client._client.post.side_effect = [_resp(429, {"Retry-After": "600"})]
    with pytest.raises(httpx.HTTPStatusError):
        await client.post("/api/v8/x/featurescript", data={})
    assert client.sleeps == [2.0]
