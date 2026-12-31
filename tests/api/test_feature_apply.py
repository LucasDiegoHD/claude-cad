"""Unit tests for update_feature_params_and_check.

apply_feature_and_check itself is covered end-to-end by
tests/real/test_feature_apply_real.py; these tests pin the
param-merge behavior of the update helper without hitting Onshape.
"""

from unittest.mock import AsyncMock

import pytest

from onshape_mcp.api.feature_apply import (
    apply_assembly_feature_and_check,
    apply_feature_and_check,
    update_feature_params_and_check,
    FeatureApplyResult,
)
from onshape_mcp.api.sketch_edit import edit_sketch


class TestApplyAssemblyFeatureAndCheck:
    """Pin the contract of the assembly-side wire-truth helper."""

    @pytest.mark.asyncio
    async def test_posts_to_assemblies_path(self, onshape_client):
        onshape_client.post = AsyncMock(return_value={
            "feature": {"featureId": "f1", "name": "MC", "featureType": "mateConnector"},
            "featureState": {"featureStatus": "OK"},
        })
        result = await apply_assembly_feature_and_check(
            onshape_client, "docA", "wsA", "asmA", {"feature": {}},
        )
        assert isinstance(result, FeatureApplyResult)
        assert result.ok is True
        assert result.status == "OK"
        assert result.feature_id == "f1"
        assert result.feature_type == "mateConnector"
        # Path targets the assemblies endpoint.
        posted_path = onshape_client.post.await_args[0][0]
        assert "/api/v9/assemblies/d/docA/w/wsA/e/asmA/features" in posted_path

    @pytest.mark.asyncio
    async def test_error_status_surfaces_as_ok_false(self, onshape_client):
        """Onshape-reported featureStatus=ERROR becomes ok=False with message."""
        onshape_client.post = AsyncMock(return_value={
            "feature": {"featureId": "badMate", "name": "m", "featureType": "mate"},
            "featureState": {
                "featureStatus": "ERROR",
                "message": "Solver rejected: over-constrained",
            },
        })
        result = await apply_assembly_feature_and_check(
            onshape_client, "d", "w", "e", {"feature": {}},
        )
        assert result.ok is False
        assert result.status == "ERROR"
        assert "over-constrained" in (result.error_message or "")

    @pytest.mark.asyncio
    async def test_update_operation_uses_featureid_path(self, onshape_client):
        onshape_client.post = AsyncMock(return_value={
            "feature": {"featureId": "fixed"},
            "featureState": {"featureStatus": "OK"},
        })
        await apply_assembly_feature_and_check(
            onshape_client, "d", "w", "e", {"feature": {}},
            operation="update", feature_id="fixed",
        )
        posted_path = onshape_client.post.await_args[0][0]
        assert posted_path.endswith("/features/featureid/fixed")

    @pytest.mark.asyncio
    async def test_update_without_feature_id_rejects(self, onshape_client):
        with pytest.raises(ValueError):
            await apply_assembly_feature_and_check(
                onshape_client, "d", "w", "e", {"feature": {}},
                operation="update",
            )


def _extrude_feature(
    feature_id: str = "fId",
    depth_expr: str = "10 mm",
    depth_value: float = 0.01,
) -> dict:
    return {
        "featureId": feature_id,
        "name": "Extrude 10mm",
        "featureType": "extrude",
        "parameters": [
            {
                "btType": "BTMParameterQuantity-147",
                "parameterId": "depth",
                "expression": depth_expr,
                "value": depth_value,
                "units": "meter",
            },
            {
                "btType": "BTMParameterBoolean-144",
                "parameterId": "oppositeDirection",
                "value": False,
            },
            {
                "btType": "BTMParameterEnum-145",
                "parameterId": "operationType",
                "value": "NEW",
            },
        ],
    }


@pytest.mark.asyncio
async def test_update_merges_expression_and_clears_numeric(onshape_client):
    """Quantity update with only `expression` must zero stale numeric value."""
    onshape_client.get = AsyncMock(
        return_value={"features": [_extrude_feature(depth_expr="10 mm", depth_value=0.01)]}
    )
    onshape_client.post = AsyncMock(
        return_value={
            "feature": {"featureId": "fId", "name": "Extrude 10mm", "featureType": "extrude"},
            "featureState": {"featureStatus": "OK"},
        }
    )

    result = await update_feature_params_and_check(
        onshape_client, "d", "w", "e", "fId",
        [{"parameterId": "depth", "expression": "15 mm"}],
    )

    assert isinstance(result, FeatureApplyResult)
    assert result.ok is True
    sent_payload = onshape_client.post.await_args[1]["data"]
    depth_param = next(
        p for p in sent_payload["feature"]["parameters"]
        if p["parameterId"] == "depth"
    )
    assert depth_param["expression"] == "15 mm"
    # Stale numeric cleared so Onshape re-evaluates.
    assert depth_param["value"] == 0.0
    # Other params untouched.
    assert sent_payload["feature"]["parameters"][1]["value"] is False


@pytest.mark.asyncio
async def test_update_preserves_explicit_value(onshape_client):
    """If the caller passes `value` along with `expression`, keep both as given."""
    onshape_client.get = AsyncMock(
        return_value={"features": [_extrude_feature(depth_expr="10 mm", depth_value=0.01)]}
    )
    onshape_client.post = AsyncMock(
        return_value={
            "feature": {"featureId": "fId"},
            "featureState": {"featureStatus": "OK"},
        }
    )

    await update_feature_params_and_check(
        onshape_client, "d", "w", "e", "fId",
        [{"parameterId": "depth", "expression": "20 mm", "value": 0.02}],
    )
    sent = onshape_client.post.await_args[1]["data"]
    depth = next(p for p in sent["feature"]["parameters"] if p["parameterId"] == "depth")
    assert depth["expression"] == "20 mm"
    assert depth["value"] == 0.02


@pytest.mark.asyncio
async def test_update_boolean_and_enum(onshape_client):
    """Non-quantity updates write `value` straight through."""
    onshape_client.get = AsyncMock(
        return_value={"features": [_extrude_feature()]}
    )
    onshape_client.post = AsyncMock(
        return_value={
            "feature": {"featureId": "fId"},
            "featureState": {"featureStatus": "OK"},
        }
    )

    await update_feature_params_and_check(
        onshape_client, "d", "w", "e", "fId",
        [
            {"parameterId": "oppositeDirection", "value": True},
            {"parameterId": "operationType", "value": "ADD"},
        ],
    )
    sent = onshape_client.post.await_args[1]["data"]
    by_id = {p["parameterId"]: p for p in sent["feature"]["parameters"]}
    assert by_id["oppositeDirection"]["value"] is True
    assert by_id["operationType"]["value"] == "ADD"
    # depth expression left alone.
    assert by_id["depth"]["expression"] == "10 mm"


@pytest.mark.asyncio
async def test_update_hits_update_path(onshape_client):
    """POST must go to the featureid update path, not the list path."""
    onshape_client.get = AsyncMock(return_value={"features": [_extrude_feature()]})
    onshape_client.post = AsyncMock(
        return_value={
            "feature": {"featureId": "fId"},
            "featureState": {"featureStatus": "OK"},
        }
    )

    await update_feature_params_and_check(
        onshape_client, "d", "w", "e", "fId",
        [{"parameterId": "depth", "expression": "15 mm"}],
    )
    posted_path = onshape_client.post.await_args[0][0]
    assert posted_path.endswith("/features/featureid/fId")


@pytest.mark.asyncio
async def test_update_raises_for_unknown_feature(onshape_client):
    onshape_client.get = AsyncMock(return_value={"features": []})
    onshape_client.post = AsyncMock()
    with pytest.raises(ValueError) as exc:
        await update_feature_params_and_check(
            onshape_client, "d", "w", "e", "missing",
            [{"parameterId": "depth", "expression": "15 mm"}],
        )
    assert "not found" in str(exc.value)
    onshape_client.post.assert_not_called()


@pytest.mark.asyncio
async def test_update_raises_for_unknown_parameter(onshape_client):
    """parameterId that doesn't exist on the feature is a driver error."""
    onshape_client.get = AsyncMock(return_value={"features": [_extrude_feature()]})
    onshape_client.post = AsyncMock()
    with pytest.raises(ValueError) as exc:
        await update_feature_params_and_check(
            onshape_client, "d", "w", "e", "fId",
            [{"parameterId": "nope", "expression": "15 mm"}],
        )
    assert "nope" in str(exc.value)
    onshape_client.post.assert_not_called()


@pytest.mark.asyncio
async def test_update_rejects_missing_fields(onshape_client):
    onshape_client.get = AsyncMock(return_value={"features": [_extrude_feature()]})
    onshape_client.post = AsyncMock()

    with pytest.raises(ValueError):
        await update_feature_params_and_check(
            onshape_client, "d", "w", "e", "fId", [{"expression": "15 mm"}],
        )
    with pytest.raises(ValueError):
        await update_feature_params_and_check(
            onshape_client, "d", "w", "e", "fId", [],
        )
    with pytest.raises(ValueError):
        await update_feature_params_and_check(
            onshape_client, "d", "w", "e", "", [{"parameterId": "depth"}],
        )
    onshape_client.post.assert_not_called()


@pytest.mark.asyncio
async def test_update_reports_post_error_status(onshape_client):
    """If the post-patch featureStatus is ERROR, ok=False bubbles through."""
    onshape_client.get = AsyncMock(return_value={"features": [_extrude_feature()]})
    onshape_client.post = AsyncMock(
        return_value={
            "feature": {"featureId": "fId"},
            "featureState": {
                "featureStatus": "ERROR",
                "message": "Depth must be positive",
            },
        }
    )

    result = await update_feature_params_and_check(
        onshape_client, "d", "w", "e", "fId",
        [{"parameterId": "depth", "expression": "-15 mm"}],
    )
    assert result.ok is False
    assert result.status == "ERROR"
    assert "positive" in (result.error_message or "")


def _sketch_client(onshape_client, statuses, state_before="OK"):
    """Client whose feature POSTs report `statuses` in order; records feature POST bodies."""
    states = iter(statuses)
    posted = []

    async def post(path, data=None, **_):
        if path.endswith("/featurescript"):
            return {}
        posted.append(data["feature"])
        return {
            "feature": {"featureId": "F/1", "name": "s", "btType": "BTMSketch-151"},
            "featureState": {"featureStatus": next(states)},
        }

    onshape_client.post = AsyncMock(side_effect=post)
    onshape_client.delete = AsyncMock(return_value={})
    onshape_client.get = AsyncMock(return_value={
        "features": [{
            "featureId": "F/1", "btType": "BTMSketch-151",
            "entities": [{"entityId": "l1"}], "constraints": [],
        }],
        "featureStates": {"F/1": {"featureStatus": state_before}},
    })
    return posted


class TestFailedSketchRollback:
    """A rejected sketch must not stay red in the user's feature tree."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("status, bt_type, deleted", [
        ("WARNING", "BTMSketch-151", True),
        ("ERROR", "BTMSketch-151", True),
        ("OK", "BTMSketch-151", False),
        ("INFO", "BTMSketch-151", False),
        ("STRANGE", "BTMSketch-151", False),
        ("ERROR", "BTMFeature-134", False),
    ])
    async def test_create(self, onshape_client, status, bt_type, deleted):
        _sketch_client(onshape_client, [status])
        result = await apply_feature_and_check(
            onshape_client, "d", "w", "e", {"feature": {"btType": bt_type}},
        )
        assert result.rolled_back is deleted
        assert onshape_client.delete.await_count == int(deleted)
        if deleted:
            assert onshape_client.delete.await_args[0][0].endswith("/features/featureid/F%2F1")

    @pytest.mark.asyncio
    async def test_delete_failure_keeps_the_original_error(self, onshape_client):
        _sketch_client(onshape_client, ["WARNING"])
        onshape_client.delete = AsyncMock(side_effect=RuntimeError("boom"))
        result = await apply_feature_and_check(
            onshape_client, "d", "w", "e", {"feature": {"btType": "BTMSketch-151"}},
        )
        assert result.status == "WARNING"
        assert result.rolled_back is False

    @pytest.mark.asyncio
    @pytest.mark.parametrize("before, statuses, rolled_back", [
        ("OK", ["WARNING", "OK"], True),
        ("OK", ["WARNING", "WARNING"], False),
        ("OK", ["OK"], False),
        ("WARNING", ["WARNING"], False),
    ])
    async def test_edit(self, onshape_client, before, statuses, rolled_back):
        posted = _sketch_client(onshape_client, statuses, state_before=before)
        result = await edit_sketch(
            onshape_client, "d", "w", "e", "F/1",
            add_constraints=[{"id": "h", "type": "HORIZONTAL", "entity": "l1"}],
        )
        assert result.apply.status == statuses[0]
        assert result.apply.rolled_back is rolled_back
        assert len(posted) == len(statuses)
        assert len(posted[0]["constraints"]) == 1
        if len(posted) == 2:
            assert posted[1]["constraints"] == []
        onshape_client.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_of_a_mate_goes_to_the_assembly(onshape_client):
    limit = {"btType": "BTMParameterNullableQuantity-807", "parameterId": "limitAxialZMax", "expression": "0.0 rad", "value": 1.0}
    onshape_client.get = AsyncMock(return_value={"features": [{"btType": "BTMMate-64", "featureId": "M/1", "parameters": [limit]}]})
    onshape_client.post = AsyncMock(return_value={"feature": {"featureId": "M/1"}, "featureState": {"featureStatus": "OK"}})

    result = await update_feature_params_and_check(
        onshape_client, "d", "w", "e", "M/1", [{"parameterId": "limitAxialZMax", "expression": "118 deg"}], element_type="ASSEMBLY")

    assert result.ok
    assert onshape_client.get.await_args[0][0] == "/api/v9/assemblies/d/d/w/w/e/e/features"
    assert onshape_client.post.await_args[0][0] == "/api/v9/assemblies/d/d/w/w/e/e/features/featureid/M%2F1"
    sent = onshape_client.post.await_args[1]["data"]["feature"]["parameters"][0]
    assert sent["expression"] == "118 deg" and sent["value"] == 0.0


@pytest.mark.asyncio
async def test_limits_go_on_a_mate_made_without_them(onshape_client):
    mate = {"btType": "BTMMate-64", "featureId": "m", "parameters": [{"parameterId": "mateType", "value": "REVOLUTE"}]}
    onshape_client.get = AsyncMock(return_value={"features": [mate]})
    onshape_client.post = AsyncMock(return_value={"feature": {"featureId": "m"}, "featureState": {"featureStatus": "OK"}})
    await update_feature_params_and_check(onshape_client, "d", "w", "e", "m", [
        {"parameterId": "limitsEnabled", "value": True}, {"parameterId": "limitAxialZMin", "expression": "-118 deg"}], element_type="ASSEMBLY")
    sent = {p["parameterId"]: p for p in onshape_client.post.await_args[1]["data"]["feature"]["parameters"]}
    assert sent["limitsEnabled"]["value"] is True
    assert sent["limitAxialZMin"]["expression"] == "-118 deg" and sent["limitAxialZMin"]["isNull"] is False
    with pytest.raises(ValueError, match="not found"):
        await update_feature_params_and_check(onshape_client, "d", "w", "e", "m", [{"parameterId": "nope", "value": 1}], element_type="ASSEMBLY")
