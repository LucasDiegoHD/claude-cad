"""Find parts of another document, such as a COTS library, to insert in an assembly."""

from __future__ import annotations

from typing import Any, Dict, Optional

from ..builders.components import from_box, save, saved
from ..builders.plate_layout import _mm
from .client import OnshapeClient


async def find_library_parts(
    client: OnshapeClient, document_id: str, query: str = "", version_id: Optional[str] = None,
    element_id: Optional[str] = None, limit: int = 40,
) -> Dict[str, Any]:
    """Parts and assemblies of a version. With `element_id`, its configuration options too.

    A tab of a version never changes: it is read once and kept on this computer.
    """
    words = query.lower().split()

    def answer(rows: list, extra: Dict[str, Any]) -> Dict[str, Any]:
        found = [r for r in rows if all(word in f"{r.get('tab')} {r['name']}".lower() for word in words)]
        return {"documentId": document_id, "versionId": version_id, "found": len(found), "items": found[:limit], **extra}

    tab = f"{document_id}/{version_id}/{element_id}"
    if version_id and element_id and tab in saved()["tabs"]:
        return answer(**saved()["tabs"][tab])
    if not version_id:
        versions = await client.get(f"/api/v9/documents/d/{document_id}/versions")
        if not versions:
            raise ValueError("the document has no version: Onshape inserts only from a version")
        version_id = max(versions, key=lambda v: v.get("createdAt") or "")["id"]
    params: Dict[str, Any] = {"includeParts": True, "includeAssemblies": True}
    if element_id:
        params["elementId"] = element_id
    doc = await client.get(f"/api/v9/documents/d/{document_id}/v/{version_id}/insertables", params=params)
    rows = []
    for i in doc.get("items") or []:
        row = {"name": i.get("partName") or i.get("name") or i.get("elementName"), "tab": i.get("elementName"),
               "partStudioElementId": i.get("elementId"), "partId": i.get("deterministicId")}
        if not row["partId"]:
            # Onshape leaves the id out for assemblies and also for some Part Studios
            row["note"] = "whole tab: leave partId out, and take isAssembly from find_cots"
            del row["partId"]
        rows.append({k: v for k, v in row.items() if v is not None})
    out: Dict[str, Any] = {}
    if doc.get("next"):
        out["note"] = "Onshape has more pages: pass elementId to read one tab"
    if element_id:
        config = await client.get(f"/api/v9/elements/d/{document_id}/v/{version_id}/e/{element_id}/configuration")
        out["configuration"] = [
            {k: v for k, v in {
                "id": p.get("parameterId"), "name": p.get("parameterName"),
                "options": [{"value": o.get("option"), "name": o.get("optionName")} for o in p.get("options") or []] or None,
                "default": p.get("defaultValue"), "range": p.get("rangeAndDefault"),
            }.items() if v is not None}
            for p in config.get("configurationParameters") or []]
        save("tabs", f"{document_id}/{version_id}/{element_id}", {"rows": rows, "extra": out})
    return answer(rows, out)


async def read_component(client: OnshapeClient, spec: Dict[str, Any]) -> Dict[str, Any]:
    """Measure a library part once, so that `generate_set` can place it by name. 1 call, or none if it was measured."""
    ids = {k: spec[k] for k in ("documentId", "versionId", "partStudioElementId", "partId", "isAssembly", "configuration") if spec.get(k)}
    if ids.get("partId") and ids.get("isAssembly"):
        raise ValueError("pass partId, or isAssembly for an assembly, or none for a whole Part Studio")
    old = saved()["parts"].get(spec["name"]) or {}
    box = old.get("box") if all(old.get(k) == ids.get(k) for k in (*ids, "configuration")) else None
    if box is None:
        kind = "assemblies" if ids.get("isAssembly") else "parts" if ids.get("partId") else "partstudios"
        tail = f"/partid/{ids['partId']}" if ids.get("partId") else ""
        params = {"configuration": ids["configuration"]} if ids.get("configuration") else None
        box = await client.get(f"/api/v9/{kind}/d/{ids['documentId']}/v/{ids['versionId']}/e/{ids['partStudioElementId']}{tail}/boundingboxes",
                               params=params)
        box = {k: box[k] for k in ("lowX", "lowY", "lowZ", "highX", "highY", "highZ")}
    part = {**ids, "box": box, **from_box(box, spec.get("axis")), "seat": spec.get("seat", "bottom")}
    for key in ("fits", "bore"):
        if spec.get(key):
            part[key] = _mm(spec[key])
    if part.get("fits") and part["axis"]:
        part["od"] = part["fits"]  # a flange is wider than the hole
    save("parts", spec["name"], part)
    if part["axis"] is None:
        raise ValueError("the axis is not clear from the size of the part: call again with `axis`, it costs nothing now. Size in mm: "
                         + ", ".join(f"{a} {box['low' + a] * 1000:.2f} to {box['high' + a] * 1000:.2f}" for a in "XYZ"))
    return {"name": spec["name"], **{k: v for k, v in part.items() if k != "box"}}
