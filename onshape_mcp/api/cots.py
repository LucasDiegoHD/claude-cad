"""Search the public catalogue of FRCDesignApp, the parts library of FRCDesign.org.

The app serves it to anyone, without sign-in, and it costs no Onshape API call.
https://github.com/frcdesign/FRCDesignApp
"""

from __future__ import annotations

from typing import Any, Dict

import httpx

BASE_URL = "https://app.frcdesign.org"
LIBRARY = "frc-design-lib"
_catalogue: Dict[str, Any] = {}


async def _load() -> Dict[str, Any]:
    """Download once per session."""
    if not _catalogue:
        async with httpx.AsyncClient(base_url=BASE_URL, timeout=30.0) as web:
            versions = await web.get("/api/versions")
            versions.raise_for_status()
            data = await web.get(f"/api/library-data/library/{LIBRARY}",
                                 params={"v": versions.json()["libraries"][LIBRARY]})
            data.raise_for_status()
            _catalogue.update(data.json())
    return _catalogue


async def find_cots(query: str, limit: int = 40) -> Dict[str, Any]:
    """Parts whose name, group or vendor has every word of `query`."""
    words = query.lower().split()
    if not words:
        raise ValueError("pass at least one word")
    data = await _load()
    rows = []
    for part in data["insertables"].values():
        group = (data["groups"].get(part["groupId"]) or {}).get("name", "")
        text = f"{part['name']} {group} {' '.join(part.get('vendors') or [])}".lower()
        if part.get("isVisible") and all(w in text for w in words):
            rows.append({"name": part["name"], "group": group, "documentId": part["documentId"],
                         "versionId": part["versionId"], "partStudioElementId": part["elementId"],
                         "isAssembly": part["elementType"] == "ASSEMBLY",
                         "hasOptions": bool(part.get("isConfigurable"))})
    rows.sort(key=lambda r: (r["group"], r["name"]))
    return {"found": len(rows), "items": rows[:limit]}
