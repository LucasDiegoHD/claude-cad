"""Build a mechanism in one go: insert, delete, lock in groups, mate with limits, and move it to see."""

from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict, List, Optional, Set, Tuple

from ..builders.mate import build_mate_group
from .assemblies import AssemblyManager
from .assembly_batch import add_instances, placement
from .feature_apply import FeatureApplyResult, apply_assembly_feature_and_check
from .mechanism import run_positions

Where = Tuple[str, str, str]
TYPES = ("FASTENED", "REVOLUTE", "SLIDER", "CYLINDRICAL")


def _keys(spec: Dict[str, Any]) -> List[str]:
    return [i["key"] for i in spec.get("insert") or []]


def plan_mechanism(spec: Dict[str, Any], existing: Optional[Set[str]] = None) -> Dict[str, Any]:
    """Steps with their cost, and warnings. Raises for what cannot work. `existing`: ids now in the assembly, if known."""
    keys, groups, mates = _keys(spec), spec.get("groups") or [], spec.get("mates") or []
    gone, positions = set(spec.get("delete") or []), spec.get("positions") or []
    moves = [m["instanceId"] for m in spec.get("move") or []]
    if len(set(moves)) < len(moves):
        raise ValueError("each instance moves once")
    if len(set(keys)) < len(keys):
        raise ValueError("each part of `insert` needs its own key")
    names = [f["name"] for f in (*groups, *mates)]
    if {"insert", "modify", "positions", "view"} & set(names):
        raise ValueError("a group or mate cannot be called insert, modify, positions or view")
    if len(set(names)) < len(names):
        raise ValueError("groups and mates need different names")
    used = [m for g in groups for m in g["members"]] + [m[side] for m in mates for side in ("first", "second")]
    if gone & {*used, *moves}:
        raise ValueError(f"deleted and used at the same time: {sorted(gone & {*used, *moves})}")
    if existing is not None:
        unknown = sorted((set(used) - set(keys) | gone | set(moves)) - existing)
        if unknown:
            raise ValueError(f"neither a key of `insert` nor an instance of the assembly: {unknown}")
    if existing is not None and set(keys) & existing:
        raise ValueError("a key is equal to the id of an instance")
    warnings = []
    for g in groups:
        if len(set(g["members"])) < 2:
            raise ValueError(f"group {g['name']!r} needs 2 different members")
    for m in mates:
        if m["type"] not in TYPES:
            raise ValueError(f"mate {m['name']!r}: type is one of {list(TYPES)}")
        if m["first"] == m["second"] or any({m["first"], m["second"]} <= set(g["members"]) for g in groups):
            raise ValueError(f"mate {m['name']!r} joins two parts that a group already locks: it could not move")
        if ("minLimit" in m) != ("maxLimit" in m):
            raise ValueError(f"mate {m['name']!r}: pass minLimit and maxLimit together")
        if m["type"] != "FASTENED" and "minLimit" not in m:
            warnings.append(f"{m['name']}: sem limites, a peça gira ou corre livre ao arrastar.")
    loose = [k for k in keys if k not in used]
    if loose:
        warnings.append(f"Peças que ficam soltas, sem grupo nem mate: {', '.join(loose)}.")
    steps = []
    if keys:
        steps.append({"step": "insert", "what": f"colocar {len(keys)} peças", "calls": 1})
    if gone or moves:
        what = [f"apagar {len(gone)} peças da montagem"] * bool(gone) + [f"mover {len(moves)} peças"] * bool(moves)
        steps.append({"step": "modify", "what": " e ".join(what), "calls": 1})
    steps += [{"step": g["name"], "what": f"prender {len(set(g['members']))} peças", "calls": 1} for g in groups]
    # A connector on a cylinder without an anchor fails once, and costs a delete and another try.
    steps += [{"step": m["name"], "what": f"mate {m['type']}", "calls": 3} for m in mates]
    if positions:
        limited = {m["name"] for m in mates if "minLimit" in m} & {n for p in positions for n in p}
        steps.append({"step": "positions", "what": f"mover por {len(positions)} posições e voltar",
                      "calls": 2 + 2 * len(limited) + len(positions) * (2 + bool(spec.get("view"))) + 2})
    elif spec.get("view"):
        steps.append({"step": "view", "what": "imagem no fim", "calls": 1})
    if not steps:
        raise ValueError("nothing to do")
    return {"steps": steps, "calls": sum(s["calls"] for s in steps), "warnings": warnings}


async def assemble(
    client: Any, where: Where, spec: Dict[str, Any], plan: Dict[str, Any],
    make_mate: Callable[[Dict[str, Any]], Awaitable[FeatureApplyResult]],
    picture: Callable[[Dict[str, Any]], Awaitable[None]],
) -> Dict[str, Any]:
    """Do the plan, one step after the other. `done` goes back in as `resume` when it stops midway."""
    done: Dict[str, Any] = {"instances": {}, "steps": {}, **(spec.get("resume") or {})}
    out: Dict[str, Any] = {"done": done}
    client.require(sum(s["calls"] for s in plan["steps"] if s["step"] not in done["steps"]), "Este mecanismo", resumes=True)
    assemblies, step = AssemblyManager(client), ""

    def of(ref: str) -> str:
        return done["instances"].get(ref, ref)

    async def feature(name: str, result: FeatureApplyResult) -> None:
        if result.status != "OK":
            if result.feature_id and not result.rolled_back:
                out["left_with_error"] = result.feature_id
            raise RuntimeError(f"{result.status}: {result.error_message}")
        done["steps"][name] = result.feature_id

    try:
        for item in plan["steps"]:
            step = item["step"]
            if step in done["steps"]:
                continue
            if step == "insert":
                rows = await add_instances(assemblies, *where, spec["insert"], names=False)
                done["instances"] = {k: r["instance_id"] for k, r in zip(_keys(spec), rows)}
                done["steps"][step] = True
            elif step == "modify":
                moves = {m["instanceId"]: placement(m) for m in spec.get("move") or []}
                if moves:
                    await assemblies.modify(*where, spec.get("delete") or [], moves)
                else:
                    await assemblies.delete_instances(*where, spec["delete"])
                done["steps"][step] = True
            elif step == "positions":
                moved = await run_positions(client, where, spec["positions"], check=True, overlaps=False,
                                            picture=picture if spec.get("view") else None)
                out["motion"] = moved
                if not moved["restored"] or any("error" in r for r in moved["results"]):
                    raise RuntimeError("the motion did not go as asked: see `motion`")
                done["steps"][step] = True
            elif step == "view":
                await picture(out)
                done["steps"][step] = True
            elif group := next((g for g in spec.get("groups") or [] if g["name"] == step), None):
                members = list(dict.fromkeys(of(m) for m in group["members"]))
                await feature(step, await apply_assembly_feature_and_check(client, *where, build_mate_group(members, step)))
            else:
                mate = next(m for m in spec["mates"] if m["name"] == step)
                await feature(step, await make_mate({
                    **mate, "firstInstanceId": of(mate["first"]), "secondInstanceId": of(mate["second"])}))
    except Exception as e:  # noqa: BLE001  the steps before this one exist: report them
        text = str(e) or type(e).__name__
        if "Timeout" in type(e).__name__:
            text = ("Onshape took too long to answer and may still have done this step: the person looks at the assembly before "
                    f"anything else is sent ({type(e).__name__})")
        out.update(ok=False, failed=step, error_message=text)
    return out
