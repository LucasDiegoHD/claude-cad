"""Find parts of another document, such as a COTS library, to insert in an assembly."""

from __future__ import annotations

from typing import Any, Dict, Optional

from .client import OnshapeClient


async def find_library_parts(
    client: OnshapeClient, document_id: str, query: str = "", version_id: Optional[str] = None,
    element_id: Optional[str] = None, limit: int = 40,
) -> Dict[str, Any]:
    """Parts and assemblies of a version. With `element_id`, its configuration options too."""
    if not version_id:
        versions = await client.get(f"/api/v9/documents/d/{document_id}/versions")
        if not versions:
            raise ValueError("the document has no version: Onshape inserts only from a version")
        version_id = max(versions, key=lambda v: v.get("createdAt") or "")["id"]
    params: Dict[str, Any] = {"includeParts": True, "includeAssemblies": True}
    if element_id:
        params["elementId"] = element_id
    doc = await client.get(f"/api/v9/documents/d/{document_id}/v/{version_id}/insertables", params=params)
    words = query.lower().split()
    rows = []
    for i in doc.get("items") or []:
        text = " ".join(str(i.get(k) or "") for k in ("elementName", "partName", "name")).lower()
        if all(word in text for word in words):
            row = {"name": i.get("partName") or i.get("name") or i.get("elementName"), "tab": i.get("elementName"),
                   "partStudioElementId": i.get("elementId"), "partId": i.get("deterministicId")}
            if not row["partId"]:
                row["isAssembly"] = True
                del row["partId"]
            rows.append({k: v for k, v in row.items() if v is not None})
    out: Dict[str, Any] = {"documentId": document_id, "versionId": version_id, "found": len(rows), "items": rows[:limit]}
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
    return out
