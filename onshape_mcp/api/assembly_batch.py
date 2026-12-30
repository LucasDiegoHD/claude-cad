"""Insert several instances in an assembly and place each one, in one call."""

from __future__ import annotations

from typing import Any, Dict, List

from ..builders._units import parse_length
from ..builders.mate import build_transform_matrix
from .assemblies import AssemblyManager


def placement(spec: Dict[str, Any]) -> List[float]:
    """Rotate about `rotateAbout` (default: the origin), then translate."""
    m = build_transform_matrix(
        spec.get("translateX", 0), spec.get("translateY", 0), spec.get("translateZ", 0),
        spec.get("rotateX", 0), spec.get("rotateY", 0), spec.get("rotateZ", 0))
    about = [parse_length(v).meters for v in spec.get("rotateAbout") or (0, 0, 0)]
    if len(about) != 3:
        raise ValueError("rotateAbout must be [x, y, z]")
    for row in range(3):
        m[4 * row + 3] += about[row] - sum(m[4 * row + c] * about[c] for c in range(3))
    return m


async def add_instances(
    assemblies: AssemblyManager, document_id: str, workspace_id: str, element_id: str,
    specs: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Returns one row per spec. A failure names the instances already inserted."""
    where = (document_id, workspace_id, element_id)
    matrices = [placement(s) for s in specs]  # a bad spec must fail before the first insert

    async def instances() -> List[Dict[str, Any]]:
        doc = await assemblies.get_assembly_definition(*where)
        return doc.get("rootAssembly", {}).get("instances", [])

    known = {i["id"] for i in await instances()}
    done: List[Dict[str, Any]] = []
    try:
        for spec, matrix in zip(specs, matrices):
            await assemblies.add_instance(*where, spec["partStudioElementId"], spec["partId"])
            # The insert answers {}, so the new id comes from the instance list.
            new = [i for i in await instances() if i["id"] not in known]
            if len(new) != 1:
                raise RuntimeError(f"expected 1 new instance, found {len(new)}")
            known.add(new[0]["id"])
            done.append({"instance_id": new[0]["id"], "name": new[0].get("name"), "placed": False})
            await assemblies.transform_occurrences(
                *where, [{"path": [new[0]["id"]], "transform": matrix}], is_relative=False)
            done[-1]["placed"] = True
    except Exception as e:
        raise RuntimeError(
            f"Stopped at instance {len(done) + (not done or done[-1]['placed'])} of {len(specs)}: {e}. "
            f"Already in the assembly: {done}. Do not send those again."
        ) from e
    return done
