"""Build a mechanism in one go: insert, delete, lock in groups, mate with limits, and move it to see."""

from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict, List, Optional, Set, Tuple

from ..lang import say
from ..builders.mate import build_mate_group
from .assemblies import AssemblyManager
from .assembly_batch import add_instances, placement
from .feature_apply import FeatureApplyResult, apply_assembly_feature_and_check
from .mechanism import run_positions

Where = Tuple[str, str, str]
TYPES = ("FASTENED", "REVOLUTE", "SLIDER", "CYLINDRICAL")


def _keys(spec: Dict[str, Any]) -> List[str]:
    return [i["key"] for i in (*(spec.get("insert") or []), *({"key": s["name"]} for s in spec.get("subassemblies") or []))]


def _steps(sub: str) -> Tuple[str, str, str]:
    return say(f"{sub}: create", f"{sub}: criar"), say(f"{sub}: parts", f"{sub}: peças"), say(f"{sub}: lock", f"{sub}: prender")


def plan_mechanism(spec: Dict[str, Any], existing: Optional[Set[str]] = None) -> Dict[str, Any]:
    """Steps with their cost, and warnings. Raises for what cannot work. `existing`: ids now in the assembly, if known."""
    keys, groups, mates = _keys(spec), spec.get("groups") or [], spec.get("mates") or []
    gone, positions = set(spec.get("delete") or []), spec.get("positions") or []
    moves = [m["instanceId"] for m in spec.get("move") or []]
    if len(set(moves)) < len(moves):
        raise ValueError("each instance moves once")
    subs = spec.get("subassemblies") or []
    inside = {i["key"]: s["name"] for s in subs for i in s["insert"]}
    if any(not s["insert"] for s in subs):
        raise ValueError("a subassembly needs parts")
    if len(set(keys)) < len(keys) or len(inside) < sum(len(s["insert"]) for s in subs) or set(inside) & set(keys):
        raise ValueError("each part of `insert` needs its own key")
    names = [f["name"] for f in (*groups, *mates)] + [n for s in subs for n in _steps(s["name"])]
    if {"insert", "modify", "positions", "view"} & set(names):
        raise ValueError("a group or mate cannot be called insert, modify, positions or view")
    if len(set(names)) < len(names):
        raise ValueError("groups and mates need different names")
    if wrong := sorted({m for g in groups for m in g["members"]} & set(inside)):
        raise ValueError(f"a group takes the whole subassembly by its name, not a part inside it: {wrong}")
    used = [m for g in groups for m in g["members"]] + [inside.get(m[side], m[side]) for m in mates for side in ("first", "second")]
    if gone & {*used, *moves}:
        raise ValueError(f"deleted and used at the same time: {sorted(gone & {*used, *moves})}")
    if existing is not None:
        unknown = sorted((set(used) - set(keys) | gone | set(moves)) - existing)
        if unknown:
            raise ValueError(f"neither a key of `insert` nor an instance of the assembly: {unknown}")
    if existing is not None and {*keys, *inside} & existing:
        raise ValueError("a key is equal to the id of an instance")
    warnings = []
    for g in groups:
        if len(set(g["members"])) < 2:
            raise ValueError(f"group {g['name']!r} needs 2 different members")
    for m in mates:
        if m["type"] not in TYPES:
            raise ValueError(f"mate {m['name']!r}: type is one of {list(TYPES)}")
        ends = {inside.get(m[side], m[side]) for side in ("first", "second")}
        if len(ends) < 2 or any(ends <= set(g["members"]) for g in groups):
            raise ValueError(f"mate {m['name']!r} joins two parts that a group or a subassembly already locks: it could not move")
        if whole := ends & {s["name"] for s in subs} & {m["first"], m["second"]}:
            raise ValueError(f"mate {m['name']!r}: name the part inside {sorted(whole)} that has the face")
        if ("minLimit" in m) != ("maxLimit" in m):
            raise ValueError(f"mate {m['name']!r}: pass minLimit and maxLimit together")
        if m["type"] != "FASTENED" and "minLimit" not in m:
            warnings.append(say(f"{m['name']}: without limits, the part turns or slides freely when dragged.", f"{m['name']}: sem limites, a peça gira ou corre livre ao arrastar."))
    loose = [k for k in keys if k not in used]
    if loose:
        warnings.append(say(f"Loose parts, without a group or a mate: {', '.join(loose)}.", f"Peças que ficam soltas, sem grupo nem mate: {', '.join(loose)}."))
    if subs:  # Onshape takes isFixed for an assembly, answers OK and ignores it (seen on 2026-12-31)
        warnings.append(say(
            "No subassembly is fixed, and a mate can move the base. In Onshape, right-click the one that does not move and choose Fix. "
            "To have it fixed from the start, put the base as parts in `insert`, with `fixed` in one of them.",
            "Nenhuma submontagem fica fixa, e um mate pode mover a base. No Onshape, clique com o botão direito na submontagem "
            "parada e escolha Fix. Para já nascer fixa, coloque a base como peças em `insert`, com `fixed` em uma delas."))
    steps = []
    for s in subs:
        create, parts, lock = _steps(s["name"])
        steps += [{"step": create, "what": say(f"create the subassembly {s['name']}", f"criar a submontagem {s['name']}"), "calls": 1},
                  {"step": parts, "what": say(f"put {len(s['insert'])} parts in it", f"colocar {len(s['insert'])} peças nela"), "calls": 1}]
        if len(s["insert"]) > 1:
            steps.append({"step": lock, "what": say("lock its parts", "prender as peças dela"), "calls": 1})
    if keys:
        what = [say(f"{len(spec.get('insert') or [])} parts", f"{len(spec.get('insert') or [])} peças")] * bool(spec.get("insert")) + [say(f"{len(subs)} subassemblies", f"{len(subs)} submontagens")] * bool(subs)
        steps.append({"step": "insert", "what": "colocar " + " e ".join(what), "calls": 1})
    if gone or moves:
        what = [say(f"delete {len(gone)} parts of the assembly", f"apagar {len(gone)} peças da montagem")] * bool(gone) + [say(f"move {len(moves)} parts", f"mover {len(moves)} peças")] * bool(moves)
        steps.append({"step": "modify", "what": " e ".join(what), "calls": 1})
    steps += [{"step": g["name"], "what": say(f"lock {len(set(g['members']))} parts", f"prender {len(set(g['members']))} peças"), "calls": 1} for g in groups]
    # A connector on a cylinder without an anchor fails once, and costs a delete and another try.
    steps += [{"step": m["name"], "what": f"mate {m['type']}", "calls": 3} for m in mates]
    if positions:
        limited = {m["name"] for m in mates if "minLimit" in m} & {n for p in positions for n in p}
        steps.append({"step": "positions", "what": say(f"move through {len(positions)} positions and back", f"mover por {len(positions)} posições e voltar"),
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
    subs = {n: (kind, s) for s in spec.get("subassemblies") or [] for kind, n in enumerate(_steps(s["name"]))}

    def of(ref: str) -> str:
        return done["instances"].get(ref, ref)

    def path(ref: str) -> List[str]:
        if ref in done.get("inside", {}):
            sub, instance = done["inside"][ref]
            return [of(sub), instance]
        return [of(ref)]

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
            if step in subs:
                kind, sub = subs[step]
                if kind == 0:
                    done["steps"][step] = (await assemblies.create_assembly(*where[:2], sub["name"]))["id"]
                    continue
                inner = (*where[:2], done["steps"][_steps(sub["name"])[0]])
                if kind == 1:
                    rows = sub["insert"]
                    if not any(r.get("fixed") for r in rows):
                        rows = [{**rows[0], "fixed": True}, *rows[1:]]
                    made = await add_instances(assemblies, *inner, rows, names=False)
                    done.setdefault("inside", {}).update({r["key"]: [sub["name"], m["instance_id"]] for r, m in zip(rows, made)})
                    done["steps"][step] = True
                else:
                    members = [done["inside"][r["key"]][1] for r in sub["insert"]]
                    await feature(step, await apply_assembly_feature_and_check(client, *inner, build_mate_group(members, sub["name"])))
            elif step == "insert":
                # Its parts are placed in the coordinates of the main assembly, so it goes in at the origin.
                whole = [{"partStudioElementId": done["steps"][_steps(s["name"])[0]], "isAssembly": True}
                         for s in spec.get("subassemblies") or []]
                rows = await add_instances(assemblies, *where, [*(spec.get("insert") or []), *whole], names=False)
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
                    **mate, "firstInstanceId": path(mate["first"]), "secondInstanceId": path(mate["second"])}))
    except Exception as e:  # noqa: BLE001  the steps before this one exist: report them
        text = str(e) or type(e).__name__
        if "Timeout" in type(e).__name__:
            text = ("Onshape took too long to answer and may still have done this step: the person looks at the assembly before "
                    f"anything else is sent ({type(e).__name__})")
        out.update(ok=False, failed=step, error_message=text)
    return out
