"""Tests for the appearance, tab and assembly-instance management tools."""

import pytest
from unittest.mock import AsyncMock, patch

import httpx

from onshape_mcp.server import call_tool

IDS = {"documentId": "d1", "workspaceId": "w1"}


def _http_error(status: int, message: str) -> httpx.HTTPStatusError:
    request = httpx.Request("DELETE", "https://test.onshape.com")
    response = httpx.Response(status, json={"message": message}, request=request)
    return httpx.HTTPStatusError(message, request=request, response=response)


class TestSetPartAppearance:
    @pytest.mark.asyncio
    @patch("onshape_mcp.server.metadata_manager")
    async def test_several_parts_one_call(self, mock_md):
        mock_md.set_parts_appearance = AsyncMock(
            return_value={"updated": ["JHD", "JKD"], "failed": {}}
        )

        result = await call_tool(
            "set_part_appearance",
            {**IDS, "elementId": "ps1", "partIds": ["JHD", "JKD"], "color": [20, 20, 20]},
        )

        mock_md.set_parts_appearance.assert_awaited_once_with(
            "d1", "w1", "ps1", ["JHD", "JKD"], [20, 20, 20], None
        )
        assert "rgb(20, 20, 20)" in result[0].text
        assert "2 part(s): JHD, JKD" in result[0].text

    @pytest.mark.asyncio
    @patch("onshape_mcp.server.metadata_manager")
    async def test_single_part_id_and_opacity(self, mock_md):
        mock_md.set_parts_appearance = AsyncMock(return_value={"updated": ["JHD"], "failed": {}})

        result = await call_tool(
            "set_part_appearance",
            {**IDS, "elementId": "ps1", "partId": "JHD", "color": [1, 2, 3], "opacity": 128},
        )

        mock_md.set_parts_appearance.assert_awaited_once_with(
            "d1", "w1", "ps1", ["JHD"], [1, 2, 3], 128
        )
        assert "opacity 128" in result[0].text

    @pytest.mark.asyncio
    @patch("onshape_mcp.server.metadata_manager")
    async def test_reports_failed_parts(self, mock_md):
        mock_md.set_parts_appearance = AsyncMock(
            return_value={"updated": ["A"], "failed": {"B": "API returned 404"}}
        )

        result = await call_tool(
            "set_part_appearance",
            {**IDS, "elementId": "ps1", "partIds": ["A", "B"], "color": [1, 2, 3]},
        )

        assert "Failed for part B: API returned 404" in result[0].text

    @pytest.mark.asyncio
    @patch("onshape_mcp.server.metadata_manager")
    async def test_requires_a_part(self, mock_md):
        mock_md.set_parts_appearance = AsyncMock()

        result = await call_tool(
            "set_part_appearance", {**IDS, "elementId": "ps1", "color": [1, 2, 3]}
        )

        assert "give partIds or partId" in result[0].text
        mock_md.set_parts_appearance.assert_not_called()

    @pytest.mark.asyncio
    async def test_invalid_color_is_reported(self):
        result = await call_tool(
            "set_part_appearance",
            {**IDS, "elementId": "ps1", "partId": "JHD", "color": [300, 0, 0]},
        )

        assert "Error setting appearance" in result[0].text
        assert "0 to 255" in result[0].text


class TestRenameElement:
    @pytest.mark.asyncio
    @patch("onshape_mcp.server.metadata_manager")
    async def test_rename(self, mock_md):
        mock_md.rename_element = AsyncMock(return_value={})

        result = await call_tool("rename_element", {**IDS, "elementId": "e1", "name": "Imports"})

        mock_md.rename_element.assert_awaited_once_with("d1", "w1", "e1", "Imports")
        assert "Renamed element e1 to 'Imports'" in result[0].text

    @pytest.mark.asyncio
    @patch("onshape_mcp.server.metadata_manager")
    async def test_http_error(self, mock_md):
        mock_md.rename_element = AsyncMock(side_effect=_http_error(404, "Not found"))

        result = await call_tool("rename_element", {**IDS, "elementId": "e1", "name": "X"})

        assert "API returned 404: Not found" in result[0].text


class TestDeleteElement:
    @pytest.mark.asyncio
    @patch("onshape_mcp.server.document_manager")
    async def test_delete(self, mock_docs):
        mock_docs.delete_element = AsyncMock(return_value={})

        result = await call_tool("delete_element", {**IDS, "elementId": "e1"})

        mock_docs.delete_element.assert_awaited_once_with("d1", "w1", "e1")
        assert "Deleted element e1" in result[0].text

    @pytest.mark.asyncio
    @patch("onshape_mcp.server.document_manager")
    async def test_forbidden_explains_delete_scope(self, mock_docs):
        mock_docs.delete_element = AsyncMock(side_effect=_http_error(403, "Access denied."))

        result = await call_tool("delete_element", {**IDS, "elementId": "e1"})

        assert "403" in result[0].text
        assert "Delete scope" in result[0].text


class TestGetDocumentContents:
    @pytest.mark.asyncio
    @patch("onshape_mcp.server.document_manager")
    async def test_renders_folder_tree(self, mock_docs):
        mock_docs.get_document_contents = AsyncMock(
            return_value={
                "elements": [
                    {"id": "ps", "name": "Part Studio 1", "elementType": "PARTSTUDIO"},
                    {"id": "imp", "name": "board.step", "elementType": "PARTSTUDIO"},
                    {"id": "bom", "name": "BOM", "elementType": "BILLOFMATERIALS"},
                ],
                "folders": {
                    "btType": "BTElementGroup-1458",
                    "groups": [
                        {"btType": "BTDocumentElementReference-2484", "elementId": "ps"},
                        {
                            "btType": "BTElementGroup-1458",
                            "groupName": "Imports",
                            "groups": [
                                {"btType": "BTDocumentElementReference-2484", "elementId": "imp"}
                            ],
                        },
                    ],
                },
            }
        )

        result = await call_tool("get_document_contents", IDS)
        text = result[0].text

        assert "- Part Studio 1 [PARTSTUDIO] (ID: ps)" in text
        assert "+ Folder: Imports\n  - board.step [PARTSTUDIO] (ID: imp)" in text
        assert "BOM [BILLOFMATERIALS] (ID: bom) (not in the folder tree)" in text


class TestDeleteAssemblyInstance:
    @pytest.mark.asyncio
    @patch("onshape_mcp.server.assembly_manager")
    async def test_deletes_each_instance(self, mock_asm):
        mock_asm.delete_instance = AsyncMock(return_value={})

        result = await call_tool(
            "delete_assembly_instance",
            {**IDS, "elementId": "asm", "instanceIds": ["M1", "M2"], "instanceId": "M1"},
        )

        assert mock_asm.delete_instance.await_count == 2
        assert "Deleted 2 instance(s): M1, M2" in result[0].text

    @pytest.mark.asyncio
    @patch("onshape_mcp.server.assembly_manager")
    async def test_reports_failures(self, mock_asm):
        mock_asm.delete_instance = AsyncMock(side_effect=[{}, _http_error(404, "Not found")])

        result = await call_tool(
            "delete_assembly_instance",
            {**IDS, "elementId": "asm", "instanceIds": ["M1", "M2"]},
        )

        assert "Deleted 1 instance(s): M1" in result[0].text
        assert "M2: API returned 404" in result[0].text

    @pytest.mark.asyncio
    async def test_requires_an_instance(self):
        result = await call_tool("delete_assembly_instance", {**IDS, "elementId": "asm"})

        assert "give instanceIds or instanceId" in result[0].text


class TestCreateThickenMidplane:
    @pytest.mark.asyncio
    @patch("onshape_mcp.server.partstudio_manager")
    async def test_midplane_thickness_reaches_the_feature(self, mock_ps):
        """Regression: a 12 mm midplane thicken came out as 0.5 in."""
        mock_ps.add_feature = AsyncMock(return_value={"feature": {"featureId": "F1"}})
        thickness_in = 12 / 25.4

        await call_tool(
            "create_thicken",
            {
                **IDS,
                "elementId": "ps1",
                "sketchFeatureId": "sk1",
                "thickness": thickness_in,
                "midplane": True,
            },
        )

        feature = mock_ps.add_feature.call_args[0][3]["feature"]
        params = {p["parameterId"]: p for p in feature["parameters"]}
        assert params["midplane"]["value"] is True
        assert params["thickness"]["expression"] == f"{thickness_in} in"
