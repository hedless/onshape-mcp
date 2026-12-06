"""Unit tests for PartStudioManager.modify_feature and get_mass_properties."""

from unittest.mock import AsyncMock

import pytest

from onshape_mcp.api.partstudio import PartStudioManager


@pytest.fixture
def manager(onshape_client):
    return PartStudioManager(onshape_client)


FEATURES = {
    "features": [
        {"featureId": "F1", "name": "Extrude 1", "suppressed": False, "parameters": []},
        {"featureId": "F2", "name": "Fillet 1", "suppressed": False, "parameters": []},
    ],
    "serializationVersion": "1.2.3",
    "sourceMicroversion": "mv42",
}


class TestModifyFeature:
    @pytest.mark.asyncio
    async def test_suppress_and_rename(self, manager, onshape_client):
        onshape_client.get = AsyncMock(
            return_value={**FEATURES, "features": [dict(f) for f in FEATURES["features"]]}
        )
        onshape_client.post = AsyncMock(return_value={"feature": {"featureId": "F2"}})

        await manager.modify_feature("d", "w", "e", "F2", suppressed=True, new_name="Round")

        (path,) = onshape_client.post.call_args[0]
        payload = onshape_client.post.call_args[1]["data"]
        assert path.endswith("/features/featureid/F2")
        assert payload["btType"] == "BTFeatureDefinitionCall-1406"
        assert payload["feature"]["suppressed"] is True
        assert payload["feature"]["name"] == "Round"
        assert payload["serializationVersion"] == "1.2.3"
        assert payload["sourceMicroversion"] == "mv42"

    @pytest.mark.asyncio
    async def test_unsuppress_keeps_name(self, manager, onshape_client):
        feats = {"features": [{"featureId": "F1", "name": "Extrude 1", "suppressed": True}]}
        onshape_client.get = AsyncMock(return_value=feats)
        onshape_client.post = AsyncMock(return_value={})

        await manager.modify_feature("d", "w", "e", "F1", suppressed=False)

        payload = onshape_client.post.call_args[1]["data"]
        assert payload["feature"]["suppressed"] is False
        assert payload["feature"]["name"] == "Extrude 1"
        assert "serializationVersion" not in payload

    @pytest.mark.asyncio
    async def test_unknown_feature(self, manager, onshape_client):
        onshape_client.get = AsyncMock(return_value=FEATURES)
        with pytest.raises(ValueError, match="not found"):
            await manager.modify_feature("d", "w", "e", "NOPE", suppressed=True)

    @pytest.mark.asyncio
    async def test_nothing_to_change(self, manager):
        with pytest.raises(ValueError, match="Nothing to change"):
            await manager.modify_feature("d", "w", "e", "F1")


class TestMassProperties:
    @pytest.mark.asyncio
    async def test_all_parts(self, manager, onshape_client):
        onshape_client.get = AsyncMock(return_value={"bodies": {}})
        await manager.get_mass_properties("d", "w", "e")
        path = onshape_client.get.call_args[0][0]
        params = onshape_client.get.call_args[1]["params"]
        assert path == "/api/v9/partstudios/d/d/w/w/e/e/massproperties"
        assert params == {"massAsGroup": "false"}

    @pytest.mark.asyncio
    async def test_selected_parts(self, manager, onshape_client):
        onshape_client.get = AsyncMock(return_value={"bodies": {}})
        await manager.get_mass_properties("d", "w", "e", part_ids=["JHD", "JKD"])
        assert onshape_client.get.call_args[1]["params"]["partId"] == ["JHD", "JKD"]
