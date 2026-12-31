"""Insert several instances in an assembly and place each one, in one request."""

from __future__ import annotations

from typing import Any, Dict, List

from ..builders._units import parse_length
from ..builders.mate import build_transform_matrix
from .assemblies import AssemblyManager


def placement(spec: Dict[str, Any]) -> List[float]:
    """Rotate about `rotateAbout` (default: the origin), then translate. `plane` Right: x, y, z are those of a sketch there."""
    m = build_transform_matrix(
        spec.get("translateX", 0), spec.get("translateY", 0), spec.get("translateZ", 0),
        spec.get("rotateX", 0), spec.get("rotateY", 0), spec.get("rotateZ", 0))
    about = [parse_length(v).meters for v in spec.get("rotateAbout") or (0, 0, 0)]
    if len(about) != 3:
        raise ValueError("rotateAbout must be [x, y, z]")
    for row in range(3):
        m[4 * row + 3] += about[row] - sum(m[4 * row + c] * about[c] for c in range(3))
    if spec.get("plane") == "Right":  # its x, y and normal are the Y, Z and X of the world
        m = m[8:12] + m[:8] + m[12:]
    return m


def _instance(spec: Dict[str, Any], document_id: str) -> Dict[str, Any]:
    source = spec.get("documentId") or document_id
    if source != document_id and not spec.get("versionId"):
        raise ValueError("a part of another document needs versionId (see find_library_parts)")
    out = {"documentId": source, "elementId": spec["partStudioElementId"],
           "isAssembly": bool(spec.get("isAssembly")), "isWholePartStudio": not spec.get("isAssembly") and not spec.get("partId")}
    for key, value in (("partId", spec.get("partId")), ("versionId", spec.get("versionId")),
                       ("configuration", spec.get("configuration")), ("isFixed", spec.get("fixed"))):
        if value:
            out[key] = value
    return out


async def add_instances(
    assemblies: AssemblyManager, document_id: str, workspace_id: str, element_id: str,
    specs: List[Dict[str, Any]], names: bool = True,
) -> List[Dict[str, Any]]:
    """Returns one row per spec, in order. Onshape inserts all of them or none. `names` costs one more call."""
    where = (document_id, workspace_id, element_id)
    groups = [{"transform": placement(s), "instances": [_instance(s, document_id)]} for s in specs]
    answer = await assemblies.client.post(
        f"/api/v9/assemblies/d/{document_id}/w/{workspace_id}/e/{element_id}/transformedinstances",
        data={"transformGroups": groups})
    rows = answer.get("insertInstanceResponses") or []
    ids = [((r.get("occurrences") or [{}])[0].get("path") or [None])[0] for r in rows]
    if len(ids) != len(specs) or None in ids:
        raise RuntimeError(
            "Onshape accepted the insert but did not return the instance ids. "
            "Read them with get_assembly and do not send the insert again.")
    if not names:
        return [{"instance_id": i} for i in ids]
    doc = await assemblies.get_assembly_definition(*where)
    titles = {i["id"]: i.get("name") for i in doc.get("rootAssembly", {}).get("instances", [])}
    return [{"instance_id": i, "name": titles.get(i)} for i in ids]
