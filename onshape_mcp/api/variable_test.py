"""Try values of a variable, measure the Part Studio at each one, then restore.

A parametric model can regenerate with status OK and still be wrong (a pocket
on the wrong side of its line). Volume and size against the current value show it.
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List

import anyio

from .client import OnshapeClient
from .geometry_diff import _body_bbox
from .partstudio import PartStudioManager
from .variables import VariableManager

async def _measure(client: OnshapeClient, did: str, wid: str, eid: str) -> Dict[str, Any]:
    """Per solid body: volume (mm3), faces, min xyz, max xyz (mm). No FeatureScript: it has a low limit."""
    base = f"/api/v9/partstudios/d/{did}/w/{wid}/e/{eid}"
    details, mass, features = await asyncio.gather(
        client.get(f"{base}/bodydetails"),
        client.get(f"{base}/massproperties", params={"massAsGroup": False}),
        PartStudioManager(client).get_features(did, wid, eid),
    )
    bodies = {}
    for body in details.get("bodies") or []:
        volume = ((mass.get("bodies") or {}).get(body.get("id")) or {}).get("volume")
        # shortcut: size comes from vertices and full circles, so a domed face reads small
        box = _body_bbox([body])
        if volume and box:
            bodies[body["id"]] = [volume[0] * 1e9, len(body.get("faces") or []),
                                  *(box[f"{a}_{end}_mm"] for end in ("min", "max") for a in "xyz")]
    if details.get("bodies") and not bodies:
        raise RuntimeError("Could not measure the Part Studio: no volume per body")
    states = features.get("featureStates") or {}
    return {
        "bodies": bodies,
        "not_ok": [
            f"{f.get('name')} ({states[f['featureId']].get('featureStatus')})"
            for f in features.get("features") or []
            if states.get(f.get("featureId"), {}).get("featureStatus", "OK") not in ("OK", "INFO")
        ],
    }


def _compare(base: Dict[str, Any], now: Dict[str, Any]) -> Dict[str, Any]:
    """What changed against the current value of the variable."""
    out: Dict[str, Any] = {"features_not_ok": now["not_ok"]}
    if base["bodies"].keys() != now["bodies"].keys():
        out["body_count"] = [len(base["bodies"]), len(now["bodies"])]
        return out
    out["bodies"] = []
    for body_id, a in base["bodies"].items():
        b = now["bodies"][body_id]
        moved = [round(b[i] - a[i], 3) + 0.0 for i in (2, 3, 4)]
        resized = [round((b[i + 3] - b[i]) - (a[i + 3] - a[i]), 3) + 0.0 for i in (2, 3, 4)]
        d_volume = round(b[0] - a[0], 2) + 0.0
        same = not any(resized) and abs(d_volume) <= 1e-4 * a[0] and a[1] == b[1]
        out["bodies"].append({
            "body_id": body_id,
            "same_shape": same,
            "min_corner_moved_mm": moved,
            "size_change_mm": resized,
            "volume_change_mm3": d_volume,
            "faces": [int(a[1]), int(b[1])],
        })
    return out


async def test_variable(
    client: OnshapeClient,
    document_id: str,
    workspace_id: str,
    variable_studio_id: str,
    part_studio_id: str,
    name: str,
    values: List[str],
) -> Dict[str, Any]:
    """Measure the Part Studio at each value. The original value always comes back."""
    variables = VariableManager(client)
    rows = await variables.get_variables(document_id, workspace_id, variable_studio_id)
    original = next((v for v in rows if v.name == name), None)
    if original is None:
        raise ValueError(f"Variable {name!r} not found. Available: {[v.name for v in rows]}")

    async def put(expression: str) -> None:
        await variables.set_variables(
            document_id, workspace_id, variable_studio_id,
            [{**original.model_dump(exclude={"value"}), "expression": expression}],
        )

    async def measure() -> Dict[str, Any]:
        return await _measure(client, document_id, workspace_id, part_studio_id)

    base = await measure()
    results = []
    try:
        for value in values:
            try:
                await put(value)
                results.append({"value": value, **_compare(base, await measure())})
            except Exception as e:  # noqa: BLE001 - one bad value must not hide the others
                results.append({"value": value, "error": str(e)})
    finally:
        # Shielded: a cancelled call must still put the original value back.
        with anyio.CancelScope(shield=True):
            for wait in (2, 10, None):  # the client does not repeat a POST after a 429
                try:
                    await put(original.expression)
                    break
                except Exception as e:
                    if wait is None:
                        raise RuntimeError(
                            f"Variable {name!r} was NOT restored. Set it back to "
                            f"{original.expression!r} by hand. Cause: {e}"
                        ) from e
                    await asyncio.sleep(wait)
    end = _compare(base, await measure())
    matches = end["features_not_ok"] == base["not_ok"] and all(
        b["same_shape"] and not any(b["min_corner_moved_mm"]) for b in end.get("bodies", [{"same_shape": False}])
    )
    return {
        "variable": name,
        "restored_to": original.expression,
        "restored_model_matches": matches,
        "features_not_ok_before": base["not_ok"],
        "results": results,
    }


test_variable.__test__ = False  # not a pytest test
