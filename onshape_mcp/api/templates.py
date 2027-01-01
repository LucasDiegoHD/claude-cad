"""Team templates: Part Studios that are ready, copied to the document of the robot with other measures.

The measures of a template are the variables inside its own Part Studio, because the copy takes them along.
The list stays on this computer: the ids belong to the team, not to the plugin.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

import httpx

from ..lang import say
from .client import OnshapeClient
from .feature_apply import update_features_and_check, variables_of

TEMPLATES_FILE = Path.home() / ".jarvis-onshape-mcp" / "templates.json"
_UNIT = {"LENGTH": " mm", "ANGLE": " deg"}


def templates() -> Dict[str, Dict[str, Any]]:
    try:
        return json.loads(TEMPLATES_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:  # never write over a list that could not be read
        raise RuntimeError(f"the list of templates could not be read, fix or move {TEMPLATES_FILE}: {e}") from e


async def register(client: OnshapeClient, name: str, spec: Dict[str, Any]) -> Dict[str, Any]:
    """Read the variables of a Part Studio and keep it as a template. 1 call."""
    known = templates()
    ids = {k: spec[k] for k in ("documentId", "workspaceId", "elementId")}
    doc = await client.get(f"/api/v9/partstudios/d/{ids['documentId']}/w/{ids['workspaceId']}/e/{ids['elementId']}/features")
    measures = {n: {"type": v["type"], "value": v["parameter"].get("expression")} for n, v in variables_of(doc.get("features") or []).items()}
    known[name] = {**ids, "note": spec.get("note", ""), "measures": measures}
    TEMPLATES_FILE.parent.mkdir(parents=True, exist_ok=True)
    TEMPLATES_FILE.write_text(json.dumps(known, ensure_ascii=False, indent=1), encoding="utf-8")
    out = {"registered": name, **known[name]}
    if not measures:
        out["warning"] = "no variable inside this Part Studio: it can be copied, but no measure can change. Variables of a Variable Studio do not go with the copy"
    return out


def plan_template(name: str, measures: Dict[str, Any], finishing: bool = False) -> Dict[str, Any]:
    """What a copy would have, and its cost. `finishing`: the copy is already there."""
    known = templates()
    if name not in known:
        raise ValueError(f"no template {name!r}. There are: {sorted(known)}")
    have = known[name]["measures"]
    if unknown := sorted(set(measures) - set(have)):
        raise ValueError(f"{name}: no measure {unknown}. There are: {sorted(have)}")
    new = {}
    for key, value in measures.items():
        text = str(value).strip()
        try:
            float(text)
            text += _UNIT.get(have[key]["type"], "")
        except ValueError:
            pass
        if not text:
            raise ValueError(f"{key}: empty value")
        new[key] = text
    return {"template": name, "calls": (not finishing) + 3 * bool(new),
            "measures": {k: {"from": v["value"], "to": new.get(k, v["value"])} for k, v in have.items()}, "changes": new}


async def use(client: OnshapeClient, target: Tuple[str, str], plan: Dict[str, Any], element_id: str | None = None) -> Dict[str, Any]:
    """Copy the tab and change its measures. With `element_id` the copy is already there."""
    client.require(plan["calls"], f"O modelo {plan['template']}")
    out: Dict[str, Any] = {}
    if not element_id:
        source = templates()[plan["template"]]
        try:
            made = await client.post(f"/api/v10/elements/copyelement/{target[0]}/workspace/{target[1]}", data={
                "documentIdSource": source["documentId"], "workspaceIdSource": source["workspaceId"],
                "elementIdSource": source["elementId"], "isGroupAnchor": False})
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 400:
                raise
            return {"ok": False, "error_message": say(
                "Onshape refused to copy the tab, and that costs no call. Open the tab of the template in the browser, update the "
                "FeatureScript version if it asks, and try again. If it refuses again, use the generator of the part",
                "o Onshape recusou a cópia da aba, e isso não gasta chamada. Abra a aba do modelo no navegador, atualize a versão "
                "do FeatureScript se ele pedir, e tente de novo. Se recusar outra vez, use o gerador da peça")}
        element_id = made["id"]
    out["elementId"] = element_id
    try:
        changes: List[Dict[str, Any]] = [{"variable": k, "expression": v} for k, v in plan["changes"].items()]
        done = await update_features_and_check(client, *target, element_id, changes) if changes else {"ok": True}
    except Exception as e:  # noqa: BLE001  the copy exists: its id must not get lost
        done = {"ok": False, "error_message": str(e) or type(e).__name__}
    if not done["ok"]:
        out["note"] = "the copy is in the document: call again with this elementId to change its measures without another copy"
    return {**out, **done}
