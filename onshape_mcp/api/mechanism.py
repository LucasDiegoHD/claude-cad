"""Move mates, couple them and check the mechanism along its travel."""

from __future__ import annotations

import asyncio
import math
from typing import Any, Awaitable, Callable, Dict, List, Optional, Union

import anyio

from ..lang import say
from ..analysis.collision import MeshStore, check_collisions
from ..builders._units import parse_angle, parse_length
from ..builders.mate import build_mate_relation
from .assemblies import AssemblyManager
from .client import OnshapeClient
from .feature_apply import FeatureApplyResult, apply_assembly_feature_and_check

Where = tuple  # (document_id, workspace_id, assembly element_id)


def _parameter(feature: Dict[str, Any], parameter_id: str) -> Dict[str, Any]:
    return next((p for p in feature.get("parameters") or [] if p.get("parameterId") == parameter_id), {})


async def _mates(client: OnshapeClient, where: Where) -> List[Dict[str, Any]]:
    return _only_mates((await AssemblyManager(client).get_features(*where)).get("features") or [])


def _only_mates(features: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [f for f in features if f.get("btType") == "BTMMate-64" or f.get("featureType") == "mate"]


def _find(mates: List[Dict[str, Any]], ref: str) -> Dict[str, Any]:
    hits = [m for m in mates if ref in (m.get("featureId"), m.get("name"))]
    if len(hits) != 1:
        raise ValueError(f"mate {ref!r}: {len(hits)} matches. Mates: {[m.get('name') for m in mates]}")
    return hits[0]


async def create_relation(
    client: OnshapeClient, where: Where, relation_type: str, mate_refs: List[str], **options: Any
) -> FeatureApplyResult:
    mates = await _mates(client, where)
    picked = [_find(mates, r) for r in mate_refs]
    payload = build_mate_relation(
        relation_type,
        [(m["featureId"], _parameter(m, "mateType").get("value", "")) for m in picked], **options)
    return await apply_assembly_feature_and_check(client, *where, payload)


def _coupled(features: List[Dict[str, Any]], moved: set) -> set:
    """`moved` plus the mates that relations tie to them."""
    groups = [{q.get("featureId") for q in _parameter(f, "matesQuery").get("queries") or []}
              for f in features if f.get("featureType") == "mateRelation" and not f.get("suppressed")]
    out = set(moved)
    while grown := set().union(*(g for g in groups if g & out)) - out:
        out |= grown
    return out


class MateDriver:
    """Reads and writes mate values. Version 10 of the API or later: older ones ignore writes."""

    def __init__(self, client: OnshapeClient, where: Where):
        self.client, self.where = client, where
        did, wid, eid = where
        self.path = f"/api/v10/assemblies/d/{did}/w/{wid}/e/{eid}/matevalues"

    async def read(self) -> List[Dict[str, Any]]:
        rows = (await self.client.get(self.path)).get("mateValues") or []
        return [r for r in rows if not r.get("ownerOccurrencePath")]  # mates of this assembly only

    async def write(self, rows: List[Dict[str, Any]]) -> None:
        await self.client.post(self.path, data={"mateValues": rows})

    async def move(self, targets: Dict[str, Dict[str, float]],
                   now: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
        """`targets`: feature id -> {translationZ: meters, rotationZ: radians}. `now`: values just read, to save a call."""
        rows = {r["featureId"]: r for r in (now or await self.read())}
        missing = [t for t in targets if t not in rows]
        if missing:
            raise ValueError(f"no movable value for the mates {missing}")
        for fid, wanted in targets.items():
            absent = [k for k in wanted if k not in rows[fid]]
            if absent:
                raise ValueError(f"mate {rows[fid].get('mateName')!r} has no {absent}")
        await self.write([{**rows[f], **v, "ownerOccurrencePath": []} for f, v in targets.items()])
        after = {r["featureId"]: r for r in await self.read()}
        # Onshape answers 200 even when it does not move the mate.
        stuck = [f"{rows[f].get('mateName')} {k}: asked {x}, is {after.get(f, {}).get(k)}"
                 for f, v in targets.items() for k, x in v.items() if not _same(k, x, after.get(f, {}).get(k))]
        if stuck:
            raise RuntimeError(f"Onshape did not move (m, rad): {stuck}. Another mate or a relation holds it.")
        return list(after.values())


def _same(key: str, a: float, b: Any) -> bool:
    if not isinstance(b, (int, float)):
        return False
    if key.startswith("translation"):
        return abs(a - b) < 1e-6
    return abs(math.remainder(a - b, 2 * math.pi)) < 1e-5


def _target(mate: Dict[str, Any], value: Union[int, float, str]) -> Dict[str, float]:
    kind = _parameter(mate, "mateType").get("value")
    if kind == "SLIDER":
        return {"translationZ": parse_length(value).meters}
    if kind == "REVOLUTE":
        return {"rotationZ": parse_angle(value).radians}
    if kind == "CYLINDRICAL":
        if isinstance(value, str) and any(u in value for u in ("deg", "rad", "\u00b0")):
            return {"rotationZ": parse_angle(value).radians}
        return {"translationZ": parse_length(value).meters}
    raise ValueError(f"mate {mate.get('name')!r} is {kind}: only SLIDER, REVOLUTE and CYLINDRICAL move")


def _check_limits(mate: Dict[str, Any], target: Dict[str, float]) -> None:
    for key, low, high, read in (("translationZ", "limitZMin", "limitZMax", lambda e: parse_length(e).meters),
                                 ("rotationZ", "limitAxialZMin", "limitAxialZMax", lambda e: parse_angle(e).radians)):
        if key not in target:
            continue
        for pid, sign in ((low, -1), (high, 1)):
            p = _parameter(mate, pid)
            if p and not p.get("isNull") and p.get("expression"):
                limit = read(p["expression"])
                if sign * (target[key] - limit) > 1e-6:
                    raise ValueError(f"{mate.get('name')!r}: {target[key]} is past the limit {p['expression']} (m, rad)")


async def run_positions(
    client: OnshapeClient, where: Where, positions: List[Dict[str, Union[int, float, str]]],
    *, check: bool, tolerance_mm: float = 0.1, overlaps: bool = True,
    picture: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None,
) -> Dict[str, Any]:
    """Put the mates at each position.

    With `check`, measure overlaps and size at each one and then go back.
    `overlaps` False skips that measure, and `picture` is called at each position.
    Without it, stay at the last position. Limits are turned off while the
    mates move, because Onshape ignores writes to a mate with limits.
    """
    features = (await AssemblyManager(client).get_features(*where)).get("features") or []
    mates = _only_mates(features)
    plan = []
    for position in positions:
        targets = {}
        for ref, value in position.items():
            mate = _find(mates, ref)
            targets[mate["featureId"]] = _target(mate, value)
            if _parameter(mate, "limitsEnabled").get("value") is True:
                _check_limits(mate, targets[mate["featureId"]])
        plan.append(targets)

    driver, assemblies = MateDriver(client, where), AssemblyManager(client)
    store = MeshStore(client, where[0], where[1])
    now: Optional[List[Dict[str, Any]]] = await driver.read()
    start = {r["featureId"]: r for r in now or []}
    moved = {f for targets in plan for f in targets}
    # The limits of a mate that only follows also hold the whole chain.
    linked = _coupled(features, moved)
    limited = {m["featureId"]: m for m in mates
               if m["featureId"] in linked and _parameter(m, "limitsEnabled").get("value") is True}
    home = {f: {k: start[f][k] for t in plan if f in t for k in t[f] if k in start.get(f, {})} for f in moved}

    async def set_limits(mate: Dict[str, Any], on: bool) -> FeatureApplyResult:
        params = [{**p, "value": on} if p.get("parameterId") == "limitsEnabled" else p for p in mate["parameters"]]
        return await apply_assembly_feature_and_check(
            client, *where, {"feature": {**mate, "parameters": params}},
            operation="update", feature_id=mate["featureId"])

    back_home = 2 + len(limited)
    client.require(len(limited) + len(positions) * (2 + bool(picture) + bool(check and overlaps)) + back_home,
                   say("This motion test", "Este teste de movimento"))
    client.held = back_home  # reading shapes must not spend the calls that put the mechanism back
    results: List[Dict[str, Any]] = []
    not_restored: List[str] = []
    finished = False
    try:
        for mate in limited.values():
            done = await set_limits(mate, False)
            if not done.ok:
                raise RuntimeError(f"could not turn off the limits of {mate.get('name')!r}: {done.error_message}")
        for position, targets in zip(positions, plan):
            try:
                before, now = now, None  # a move that fails leaves values nobody read
                now = await driver.move(targets, before)
                row: Dict[str, Any] = {"position": position}
                if picture:
                    await picture(row)
                for r in now:
                    if r["featureId"] in limited:
                        _check_limits(limited[r["featureId"]], {
                            k: v for k, v in r.items() if k in ("translationZ", "rotationZ")})
                if check and overlaps:
                    row.update(await check_collisions(
                        store, await assemblies.get_assembly_definition(*where), tolerance_mm))
            except (ValueError, RuntimeError) as e:
                if not check:
                    raise
                row = {"position": position, "clear": False, "error": str(e)}
            results.append(row)
        finished = True
    finally:
        client.held = 0
        # Shielded: a cancelled call must still put mates and limits back.
        with anyio.CancelScope(shield=True):
            if check or not finished:
                try:
                    await driver.move(home, now)
                except Exception as e:  # noqa: BLE001
                    not_restored.append(f"position: {e}")
            for mate in limited.values():
                try:
                    back = await set_limits(mate, True)
                    if not back.ok:
                        not_restored.append(f"limits of {mate.get('name')!r}: {back.error_message}")
                except Exception as e:  # noqa: BLE001
                    not_restored.append(f"limits of {mate.get('name')!r}: {e}")
            if not_restored and not finished:
                raise RuntimeError(f"The assembly was NOT put back: {not_restored}")
    out: Dict[str, Any] = {"results": results, "restored": check and not not_restored}
    if check and overlaps:
        out["clear"] = all(r.get("clear") for r in results)
    if not_restored:
        out["not_restored"] = not_restored
    return out


def values_for_reading(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for r in rows:
        row = {"mate_id": r["featureId"], "name": r.get("mateName")}
        for k, v in r.items():
            if isinstance(v, (int, float)) and k.startswith("translation"):
                row[f"{k}_mm"] = round(v * 1e3, 4)
            elif isinstance(v, (int, float)) and k.startswith("rotation"):
                row[f"{k}_deg"] = round(math.degrees(v), 4)
        out.append(row)
    return out


async def assembly_report(client: OnshapeClient, where: Where) -> Dict[str, Any]:
    """Mass, center of mass and part list."""
    from ..analysis.collision import leaf_parts

    did, wid, eid = where
    definition, mass, features = await asyncio.gather(
        AssemblyManager(client).get_assembly_definition(*where),
        client.get(f"/api/v9/assemblies/d/{did}/w/{wid}/e/{eid}/massproperties"),
        AssemblyManager(client).get_features(*where))
    count: Dict[tuple, Dict[str, Any]] = {}
    for p in leaf_parts(definition):
        key = (p.get("documentId"), p.get("elementId"), p.get("partId"), p.get("fullConfiguration"))
        name = (p.get("name") or "").rsplit(" <", 1)[0]
        row = count.setdefault(key, {"name": name, "quantity": 0, "from_library": p.get("documentId") != did})
        row["quantity"] += 1
    states = features.get("featureStates") or {}
    bad = [f"{f.get('name')} ({states[f['featureId']].get('featureStatus')})" for f in features.get("features") or []
           if states.get(f.get("featureId"), {}).get("featureStatus", "OK") not in ("OK", "INFO")]
    return {
        "mass_kg": round((mass.get("mass") or [0])[0], 4),
        "center_of_mass_mm": [round(v * 1e3, 2) for v in (mass.get("centroid") or [])[:3]],
        "parts_without_mass": mass.get("massMissingCount"),
        "parts": sorted(count.values(), key=lambda r: r["name"]),
        "features_not_ok": bad,
    }
