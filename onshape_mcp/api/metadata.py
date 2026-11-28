"""Metadata operations for Onshape: part appearance and element names.

Onshape stores a part's colour and an element's (tab's) name as metadata
properties. Both are changed through the metadata API by property id. The ids
below are Onshape's standard property ids and are the same in every document.
"""

from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import quote

from .client import OnshapeClient

APPEARANCE_PROPERTY_ID = "57f3fb8efa3416c06701d60c"
NAME_PROPERTY_ID = "57f3fb8efa3416c06701d60d"


def build_appearance_value(color: Sequence[int], opacity: Optional[int] = None) -> Dict[str, Any]:
    """Build the value of the Appearance property.

    Args:
        color: [red, green, blue], each an integer from 0 to 255
        opacity: Optional opacity from 0 (invisible) to 255 (opaque); defaults to 255

    Returns:
        Appearance value as Onshape expects it

    Raises:
        ValueError: If a colour channel or the opacity is out of range
    """
    if len(color) != 3:
        raise ValueError("color must be [red, green, blue]")
    channels = []
    for channel in color:
        if isinstance(channel, bool) or not isinstance(channel, (int, float)):
            raise ValueError("color channels must be numbers from 0 to 255")
        if channel != int(channel) or not 0 <= channel <= 255:
            raise ValueError("color channels must be whole numbers from 0 to 255")
        channels.append(int(channel))
    if opacity is None:
        opacity = 255
    if isinstance(opacity, bool) or opacity != int(opacity) or not 0 <= opacity <= 255:
        raise ValueError("opacity must be a whole number from 0 to 255")
    red, green, blue = channels
    return {
        "color": {"red": red, "green": green, "blue": blue},
        "opacity": int(opacity),
    }


class MetadataManager:
    """Manager for Onshape metadata (part appearance, element names)."""

    def __init__(self, client: OnshapeClient):
        """Initialize the metadata manager.

        Args:
            client: Onshape API client
        """
        self.client = client

    async def get_part_metadata(
        self, document_id: str, workspace_id: str, element_id: str, part_id: str
    ) -> Dict[str, Any]:
        """Get the metadata of one part in a Part Studio."""
        path = (
            f"/api/metadata/d/{document_id}/w/{workspace_id}/e/{element_id}"
            f"/p/{quote(part_id, safe='')}"
        )
        return await self.client.get(path)

    async def set_part_appearance(
        self,
        document_id: str,
        workspace_id: str,
        element_id: str,
        part_id: str,
        color: Sequence[int],
        opacity: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Set the colour and opacity of one part in a Part Studio.

        Args:
            document_id: Document ID
            workspace_id: Workspace ID
            element_id: Part Studio element ID
            part_id: Deterministic part id, as get_parts returns it (e.g. "JHD")
            color: [red, green, blue], 0-255
            opacity: Optional opacity, 0-255 (255 = opaque)

        Returns:
            API response
        """
        value = build_appearance_value(color, opacity)
        path = (
            f"/api/metadata/d/{document_id}/w/{workspace_id}/e/{element_id}"
            f"/p/{quote(part_id, safe='')}"
        )
        data = {
            "jsonType": "metadata-part",
            "partId": part_id,
            "properties": [{"propertyId": APPEARANCE_PROPERTY_ID, "value": value}],
        }
        return await self.client.post(path, data=data)

    async def set_parts_appearance(
        self,
        document_id: str,
        workspace_id: str,
        element_id: str,
        part_ids: List[str],
        color: Sequence[int],
        opacity: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Set the same colour and opacity on several parts of one Part Studio.

        Validates the colour once before any request, so bad input changes nothing.

        Returns:
            {"updated": [part ids], "failed": {part id: error text}}
        """
        build_appearance_value(color, opacity)
        updated: List[str] = []
        failed: Dict[str, str] = {}
        for part_id in part_ids:
            try:
                await self.set_part_appearance(
                    document_id, workspace_id, element_id, part_id, color, opacity
                )
                updated.append(part_id)
            except Exception as e:  # report per part, keep going
                response = getattr(e, "response", None)
                if response is not None:
                    failed[part_id] = f"API returned {response.status_code}: {response.text[:200]}"
                else:
                    failed[part_id] = str(e)
        return {"updated": updated, "failed": failed}

    async def rename_element(
        self, document_id: str, workspace_id: str, element_id: str, name: str
    ) -> Dict[str, Any]:
        """Rename an element (tab).

        Args:
            document_id: Document ID
            workspace_id: Workspace ID
            element_id: Element (tab) ID
            name: New name

        Returns:
            API response
        """
        if not name or not name.strip():
            raise ValueError("name must not be empty")
        path = f"/api/metadata/d/{document_id}/w/{workspace_id}/e/{element_id}"
        data = {
            "jsonType": "metadata-element",
            "properties": [{"propertyId": NAME_PROPERTY_ID, "value": name}],
        }
        return await self.client.post(path, data=data)
