"""Name and material of a part, through the metadata API."""

from __future__ import annotations

from typing import Any, Dict, Optional
from urllib.parse import quote

from .client import OnshapeClient


def _path(ref: Dict[str, str]) -> str:
    return (
        f"/api/v10/metadata/d/{ref['documentId']}/w/{ref['workspaceId']}"
        f"/e/{ref['elementId']}/p/{quote(ref['partId'], safe='')}"
    )


def _property(metadata: Dict[str, Any], name: str) -> Dict[str, Any]:
    for p in metadata.get("properties") or []:
        if p.get("name") == name:
            return p
    raise ValueError(f"The part has no {name!r} property")


async def set_part_properties(
    client: OnshapeClient,
    part: Dict[str, str],
    *,
    name: Optional[str] = None,
    material_from: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Set the name, and copy the material of another part.

    Onshape does not document the material value, so it is copied from a part
    that already has it instead of being built here.
    """
    if not name and not material_from:
        raise ValueError("pass name and/or materialFrom")
    current = await client.get(_path(part))
    new = {}
    if name:
        new["Name"] = name
    if material_from:
        new["Material"] = _property(await client.get(_path(material_from)), "Material").get("value")
        if not new["Material"]:
            raise ValueError("The materialFrom part has no material")
    await client.post(_path(part), data={
        "jsonType": "metadata-part",
        "partId": part["partId"],
        "properties": [
            {"propertyId": _property(current, k)["propertyId"], "value": v} for k, v in new.items()
        ],
    })
    # Read back: the POST answer does not prove that the value was accepted.
    after = await client.get(_path(part))
    material = _property(after, "Material").get("value")
    return {
        "name": _property(after, "Name").get("value"),
        "material": material.get("displayName") if isinstance(material, dict) else material,
    }
