"""Unit tests for the metadata manager (part appearance, element names)."""

import pytest
from unittest.mock import AsyncMock

import httpx

from onshape_mcp.api.metadata import (
    APPEARANCE_PROPERTY_ID,
    NAME_PROPERTY_ID,
    MetadataManager,
    build_appearance_value,
)


class TestBuildAppearanceValue:
    def test_color_and_default_opacity(self):
        assert build_appearance_value([255, 128, 0]) == {
            "color": {"red": 255, "green": 128, "blue": 0},
            "opacity": 255,
        }

    def test_explicit_opacity(self):
        assert build_appearance_value((10, 20, 30), opacity=100)["opacity"] == 100

    def test_whole_float_channels_are_accepted(self):
        assert build_appearance_value([1.0, 2.0, 3.0])["color"] == {
            "red": 1,
            "green": 2,
            "blue": 3,
        }

    @pytest.mark.parametrize(
        "color",
        [[256, 0, 0], [-1, 0, 0], [0.5, 0, 0], [0, 0], [0, 0, 0, 0], ["a", 0, 0], [True, 0, 0]],
    )
    def test_invalid_color_rejected(self, color):
        with pytest.raises(ValueError):
            build_appearance_value(color)

    @pytest.mark.parametrize("opacity", [-1, 256, 0.5, True])
    def test_invalid_opacity_rejected(self, opacity):
        with pytest.raises(ValueError):
            build_appearance_value([0, 0, 0], opacity=opacity)


class TestMetadataManager:
    @pytest.fixture
    def manager(self, onshape_client):
        return MetadataManager(onshape_client)

    @pytest.mark.asyncio
    async def test_set_part_appearance_posts_appearance_property(self, manager, onshape_client):
        onshape_client.post = AsyncMock(return_value={})

        await manager.set_part_appearance("d1", "w1", "e1", "JHD", [200, 30, 40], 180)

        path = onshape_client.post.call_args[0][0]
        data = onshape_client.post.call_args[1]["data"]
        assert path == "/api/metadata/d/d1/w/w1/e/e1/p/JHD"
        assert data["jsonType"] == "metadata-part"
        assert data["partId"] == "JHD"
        assert data["properties"] == [
            {
                "propertyId": APPEARANCE_PROPERTY_ID,
                "value": {"color": {"red": 200, "green": 30, "blue": 40}, "opacity": 180},
            }
        ]

    @pytest.mark.asyncio
    async def test_part_id_is_url_encoded(self, manager, onshape_client):
        onshape_client.post = AsyncMock(return_value={})

        await manager.set_part_appearance("d1", "w1", "e1", "J/D+", [0, 0, 0])

        assert onshape_client.post.call_args[0][0].endswith("/p/J%2FD%2B")

    @pytest.mark.asyncio
    async def test_set_parts_appearance_reports_per_part(self, manager, onshape_client):
        request = httpx.Request("POST", "https://test.onshape.com")
        error = httpx.HTTPStatusError(
            "nope", request=request, response=httpx.Response(404, text="no part", request=request)
        )
        onshape_client.post = AsyncMock(side_effect=[{}, error, {}])

        result = await manager.set_parts_appearance("d1", "w1", "e1", ["A", "B", "C"], [1, 2, 3])

        assert result["updated"] == ["A", "C"]
        assert list(result["failed"]) == ["B"]
        assert "404" in result["failed"]["B"]

    @pytest.mark.asyncio
    async def test_set_parts_appearance_validates_before_any_request(self, manager, onshape_client):
        onshape_client.post = AsyncMock(return_value={})

        with pytest.raises(ValueError):
            await manager.set_parts_appearance("d1", "w1", "e1", ["A", "B"], [999, 0, 0])

        onshape_client.post.assert_not_called()

    @pytest.mark.asyncio
    async def test_rename_element_posts_name_property(self, manager, onshape_client):
        onshape_client.post = AsyncMock(return_value={})

        await manager.rename_element("d1", "w1", "e1", "Imports")

        path = onshape_client.post.call_args[0][0]
        data = onshape_client.post.call_args[1]["data"]
        assert path == "/api/metadata/d/d1/w/w1/e/e1"
        assert data["properties"] == [{"propertyId": NAME_PROPERTY_ID, "value": "Imports"}]

    @pytest.mark.asyncio
    async def test_rename_element_rejects_empty_name(self, manager, onshape_client):
        onshape_client.post = AsyncMock(return_value={})

        with pytest.raises(ValueError):
            await manager.rename_element("d1", "w1", "e1", "  ")

        onshape_client.post.assert_not_called()
