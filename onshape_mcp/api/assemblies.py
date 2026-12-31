"""Assembly management for Onshape."""

from typing import Any, Dict, List
from urllib.parse import quote

import httpx

from .client import OnshapeClient


class AssemblyManager:
    """Manager for Onshape Assemblies."""

    def __init__(self, client: OnshapeClient):
        """Initialize the Assembly manager.

        Args:
            client: Onshape API client
        """
        self.client = client

    async def get_assembly_definition(
        self,
        document_id: str,
        workspace_id: str,
        element_id: str,
        params: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        """Get the definition of an assembly.

        Args:
            document_id: Document ID
            workspace_id: Workspace ID
            element_id: Assembly element ID
            params: Optional query parameters (e.g. includeMateFeatures)

        Returns:
            Assembly definition data
        """
        path = f"/api/v9/assemblies/d/{document_id}/w/{workspace_id}/e/{element_id}"
        return await self.client.get(path, params=params)

    async def create_assembly(
        self, document_id: str, workspace_id: str, name: str
    ) -> Dict[str, Any]:
        """Create a new Assembly in a document.

        Args:
            document_id: Document ID
            workspace_id: Workspace ID
            name: Name for the new Assembly

        Returns:
            API response with new Assembly info
        """
        path = f"/api/v9/assemblies/d/{document_id}/w/{workspace_id}"
        data = {"name": name}
        return await self.client.post(path, data=data)

    async def add_instance(
        self,
        document_id: str,
        workspace_id: str,
        element_id: str,
        part_studio_element_id: str,
        part_id: str | None = None,
        is_assembly: bool = False,
    ) -> Dict[str, Any]:
        """Add an instance to an assembly.

        Args:
            document_id: Document ID
            workspace_id: Workspace ID
            element_id: Assembly element ID
            part_studio_element_id: Element ID of the Part Studio or Assembly to insert
            part_id: Part ID to insert (None for whole Part Studio)
            is_assembly: Whether the instance is an assembly

        Returns:
            API response
        """
        path = (
            f"/api/v9/assemblies/d/{document_id}/w/{workspace_id}/e/{element_id}"
            f"/instances"
        )
        if is_assembly:
            data: Dict[str, Any] = {
                "documentId": document_id,
                "elementId": part_studio_element_id,
                "isAssembly": True,
            }
        else:
            data = {
                "documentId": document_id,
                "elementId": part_studio_element_id,
                "partId": part_id,
                "isAssembly": False,
                "isWholePartStudio": part_id is None,
            }
        return await self.client.post(path, data=data)

    async def delete_instance(
        self, document_id: str, workspace_id: str, element_id: str, node_id: str
    ) -> Dict[str, Any]:
        """Delete an instance from an assembly.

        Args:
            document_id: Document ID
            workspace_id: Workspace ID
            element_id: Assembly element ID
            node_id: Node ID of the instance to delete

        Returns:
            API response
        """
        path = (
            f"/api/v9/assemblies/d/{document_id}/w/{workspace_id}/e/{element_id}"
            f"/instance/nodeid/{quote(node_id, safe='')}"
        )
        return await self.client.delete(path)

    async def delete_instances(
        self, document_id: str, workspace_id: str, element_id: str, node_ids: List[str]
    ) -> Dict[str, Any]:
        """Delete several instances in one call."""
        return await self.client.post(
            f"/api/v9/assemblies/d/{document_id}/w/{workspace_id}/e/{element_id}/modify",
            data={"deleteInstances": node_ids})

    async def modify(
        self, document_id: str, workspace_id: str, element_id: str, delete: List[str], moves: Dict[str, List[float]]
    ) -> None:
        """Delete and move instances in one call. `moves`: instance id -> 4x4 transform from where it is now."""
        where = (document_id, workspace_id, element_id)
        path = f"/api/v9/assemblies/d/{document_id}/w/{workspace_id}/e/{element_id}/modify"
        try:
            await self.client.post(path, data={
                **({"deleteInstances": delete} if delete else {}),
                "transformDefinitions": [{"isRelative": True, "occurrences": [{"path": [i]}], "transform": m[:12]} for i, m in moves.items()]})
        except httpx.HTTPStatusError as e:
            # The docs list both fields but not together. A refused call is free, so fall back to one call for each.
            if e.response.status_code != 400:
                raise
            self.client.require(bool(delete) + len(moves), "Apagar e mover, um por vez")
            if delete:
                await self.delete_instances(*where, delete)
            for i, m in moves.items():
                await self.transform_occurrences(*where, [{"path": [i], "transform": m}])

    async def transform_occurrences(
        self,
        document_id: str,
        workspace_id: str,
        element_id: str,
        occurrences: List[Dict[str, Any]],
        is_relative: bool = True,
    ) -> Dict[str, Any]:
        """Apply transforms to assembly occurrences.

        Args:
            document_id: Document ID
            workspace_id: Workspace ID
            element_id: Assembly element ID
            occurrences: List of occurrence transforms, each with "path"
                (list of instance IDs) and "transform" (16-element 4x4 matrix)
            is_relative: If True (default), transform is applied relative to
                current position. If False, transform sets absolute position.

        Returns:
            API response
        """
        path = (
            f"/api/v9/assemblies/d/{document_id}/w/{workspace_id}/e/{element_id}"
            f"/occurrencetransforms"
        )
        data = {
            "isRelative": is_relative,
            "occurrences": [{"path": occ["path"]} for occ in occurrences],
            "transform": occurrences[0]["transform"],
        }
        return await self.client.post(path, data=data)

    async def add_feature(
        self, document_id: str, workspace_id: str, element_id: str, feature_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Add a feature to an assembly (mates, mate connectors, etc.).

        Args:
            document_id: Document ID
            workspace_id: Workspace ID
            element_id: Assembly element ID
            feature_data: Feature definition JSON

        Returns:
            API response
        """
        path = f"/api/v9/assemblies/d/{document_id}/w/{workspace_id}/e/{element_id}/features"
        return await self.client.post(path, data=feature_data)

    async def delete_feature(
        self, document_id: str, workspace_id: str, element_id: str, feature_id: str
    ) -> Dict[str, Any]:
        """Delete a feature from an assembly (mates, mate connectors, etc.).

        Args:
            document_id: Document ID
            workspace_id: Workspace ID
            element_id: Assembly element ID
            feature_id: Feature ID to delete

        Returns:
            API response
        """
        encoded_fid = quote(feature_id, safe="")
        path = (
            f"/api/v9/assemblies/d/{document_id}/w/{workspace_id}/e/{element_id}"
            f"/features/featureid/{encoded_fid}"
        )
        return await self.client.delete(path)

    async def get_features(
        self, document_id: str, workspace_id: str, element_id: str
    ) -> Dict[str, Any]:
        """Get all features from an assembly (mates, mate connectors, etc.).

        Args:
            document_id: Document ID
            workspace_id: Workspace ID
            element_id: Assembly element ID

        Returns:
            Features data including feature list with states
        """
        path = f"/api/v9/assemblies/d/{document_id}/w/{workspace_id}/e/{element_id}/features"
        return await self.client.get(path)
