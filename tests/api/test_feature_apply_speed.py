"""S1: track_changes snapshots fire bodydetails + massproperties concurrently."""

import asyncio

import pytest
from unittest.mock import AsyncMock

from onshape_mcp.api.feature_apply import apply_feature_and_check

BODY = {"bodies": [{"id": "B", "faces": [], "edges": []}]}
MASS = {"bodies": {"-all-": {"volume": [1e-6]}}}


def _overlap_client():
    """GETs block until both snapshot requests of a pair are in flight."""
    in_flight = {"n": 0}
    both = asyncio.Event()

    async def get(path, params=None):
        if path.endswith("/bodydetails") or path.endswith("/massproperties"):
            in_flight["n"] += 1
            if in_flight["n"] % 2 == 0:
                both.set()
            await asyncio.wait_for(both.wait(), timeout=1)
            if in_flight["n"] % 2 == 0:
                both.clear()
                in_flight["n"] = 0
            return BODY if path.endswith("/bodydetails") else MASS
        return {}

    client = AsyncMock()
    client.get.side_effect = get
    client.post.return_value = {
        "featureState": {"featureStatus": "OK"},
        "feature": {"featureId": "F1", "name": "E", "featureType": "extrude"},
    }
    return client


@pytest.mark.asyncio
async def test_snapshots_run_concurrently_and_diff_is_kept():
    client = _overlap_client()
    result = await apply_feature_and_check(
        client, "d", "w", "e", {"feature": {}}, track_changes=True
    )
    assert result.ok
    assert result.changes is not None  # a sequential pair would time out and drop the diff
    assert client.get.await_count == 4


@pytest.mark.asyncio
async def test_snapshot_failure_only_skips_diff():
    client = AsyncMock()
    client.get.side_effect = RuntimeError("boom")
    client.post.return_value = {"featureState": {"featureStatus": "OK"}, "feature": {"featureId": "F1"}}
    result = await apply_feature_and_check(client, "d", "w", "e", {"feature": {}}, track_changes=True)
    assert result.ok and result.changes is None
