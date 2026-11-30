"""Server-level tests for the extended tools."""

from unittest.mock import AsyncMock, patch

import httpx
import pytest

from onshape_mcp.builders.mate import MateType
from onshape_mcp.server import _format_mass_properties, call_tool, list_tools

BASE = {"documentId": "d", "workspaceId": "w", "elementId": "e"}
NEW_TOOLS = {
    "create_shell",
    "create_mirror",
    "create_offset_plane",
    "update_feature",
    "get_mass_properties",
    "create_planar_mate",
    "create_ball_mate",
    "create_parallel_mate",
}


def _http_error(status: int) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "https://cad.onshape.com")
    return httpx.HTTPStatusError(
        "err", request=request, response=httpx.Response(status, request=request)
    )


@pytest.mark.asyncio
async def test_new_tools_listed_with_valid_schema():
    tools = {t.name: t for t in await list_tools()}
    assert NEW_TOOLS <= tools.keys()
    for name in NEW_TOOLS:
        schema = tools[name].inputSchema
        assert set(schema["required"]) <= set(schema["properties"])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool,args,feature_type",
    [
        ("create_shell", {"thickness": 0.1, "faceIds": ["F1"]}, "shell"),
        ("create_shell", {"thickness": 0.1, "faceIds": ["F1"], "variableThickness": "t"}, "shell"),
        ("create_mirror", {"entityIds": ["JHD"], "plane": "Top"}, "mirror"),
        ("create_mirror", {"entityIds": ["F1"], "mirrorType": "FEATURE"}, "mirror"),
        ("create_offset_plane", {"offset": 2}, "cPlane"),
        ("create_offset_plane", {"offset": 2, "variableOffset": "h"}, "cPlane"),
    ],
)
@patch("onshape_mcp.server.partstudio_manager")
async def test_feature_tools_success(mock_ps, tool, args, feature_type):
    mock_ps.add_feature = AsyncMock(return_value={"feature": {"featureId": "FX1"}})
    result = await call_tool(tool, {**BASE, **args})
    assert "FX1" in result[0].text
    sent = mock_ps.add_feature.call_args[0][3]
    assert sent["feature"]["featureType"] == feature_type


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool,args",
    [
        ("create_shell", {"thickness": 0.1, "faceIds": ["F1"]}),
        ("create_mirror", {"entityIds": ["JHD"]}),
        ("create_offset_plane", {"offset": 1}),
    ],
)
@pytest.mark.parametrize("error", [_http_error(400), RuntimeError("boom")])
@patch("onshape_mcp.server.partstudio_manager")
async def test_feature_tools_errors(mock_ps, tool, args, error):
    mock_ps.add_feature = AsyncMock(side_effect=error)
    result = await call_tool(tool, {**BASE, **args})
    assert result[0].text.startswith("Error")


@pytest.mark.asyncio
async def test_shell_validation_error_reported():
    result = await call_tool("create_shell", {**BASE, "thickness": 0.1, "faceIds": []})
    assert "At least one face" in result[0].text


@pytest.mark.asyncio
@patch("onshape_mcp.server.partstudio_manager")
async def test_update_feature_success(mock_ps):
    mock_ps.modify_feature = AsyncMock(return_value={})
    result = await call_tool(
        "update_feature", {**BASE, "featureId": "F1", "suppressed": True, "newName": "Box"}
    )
    assert "suppressed" in result[0].text and "Box" in result[0].text
    assert mock_ps.modify_feature.call_args[1] == {"suppressed": True, "new_name": "Box"}

    result = await call_tool("update_feature", {**BASE, "featureId": "F1", "suppressed": False})
    assert "unsuppressed" in result[0].text


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [_http_error(409), ValueError("Feature 'X' not found")])
@patch("onshape_mcp.server.partstudio_manager")
async def test_update_feature_errors(mock_ps, error):
    mock_ps.modify_feature = AsyncMock(side_effect=error)
    result = await call_tool("update_feature", {**BASE, "featureId": "X", "suppressed": True})
    assert result[0].text.startswith("Error updating feature")


MASS_RESPONSE = {
    "bodies": {
        "JHD": {
            "volume": [3.2774e-05, 0, 0],
            "periphery": [0.0064516, 0, 0],
            "mass": [0.0885, 0, 0],
            "hasMass": True,
            "centroid": [0.0508, 0.0381, 0.0127, 0, 0, 0, 0, 0, 0],
            "principalInertia": [1e-5, 2e-5, 3e-5],
        },
        "JKD": {
            "volume": [1e-06, 0, 0],
            "mass": [0.0, 0, 0],
            "hasMass": False,
            "centroid": [0, 0, 0],
        },
    }
}


def test_format_mass_properties():
    text = _format_mass_properties(MASS_RESPONSE)
    assert "Part JHD" in text and "Part JKD" in text
    assert "32.774 cm³" in text
    assert "88.500 g" in text
    assert "(50.800, 38.100, 12.700) mm" in text
    assert "Principal inertia: 10.0000, 20.0000, 30.0000 kg·mm²" in text
    assert "no material assigned" in text
    assert "Centroid: n/a" in text


def test_format_mass_properties_empty():
    assert "No parts" in _format_mass_properties({"bodies": {}})


@pytest.mark.asyncio
@patch("onshape_mcp.server.partstudio_manager")
async def test_get_mass_properties_tool(mock_ps):
    mock_ps.get_mass_properties = AsyncMock(return_value=MASS_RESPONSE)
    result = await call_tool("get_mass_properties", {**BASE, "partIds": ["JHD"]})
    assert "Part JHD" in result[0].text
    assert mock_ps.get_mass_properties.call_args[1] == {"part_ids": ["JHD"]}


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [_http_error(404), RuntimeError("x")])
@patch("onshape_mcp.server.partstudio_manager")
async def test_get_mass_properties_errors(mock_ps, error):
    mock_ps.get_mass_properties = AsyncMock(side_effect=error)
    result = await call_tool("get_mass_properties", BASE)
    assert result[0].text.startswith("Error getting mass properties")


MATE_ARGS = {
    **BASE,
    "firstInstanceId": "i1",
    "secondInstanceId": "i2",
    "firstFaceId": "f1",
    "secondFaceId": "f2",
}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool,mate_type",
    [
        ("create_planar_mate", MateType.PLANAR),
        ("create_ball_mate", MateType.BALL),
        ("create_parallel_mate", MateType.PARALLEL),
    ],
)
@patch("onshape_mcp.server.assembly_manager")
async def test_simple_mates(mock_asm, tool, mate_type):
    mock_asm.add_feature = AsyncMock(return_value={"feature": {"featureId": "M1"}})
    result = await call_tool(tool, {**MATE_ARGS, "firstOffsetZ": 0.5})
    assert "M1" in result[0].text
    assert mock_asm.add_feature.call_count == 3
    mate = mock_asm.add_feature.call_args_list[2][1]["feature_data"]
    params = {p["parameterId"]: p for p in mate["feature"]["parameters"]}
    assert params["mateType"]["value"] == mate_type.value
    assert "limitsEnabled" not in params


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [_http_error(400), RuntimeError("x")])
@patch("onshape_mcp.server.assembly_manager")
async def test_simple_mate_errors(mock_asm, error):
    mock_asm.add_feature = AsyncMock(side_effect=error)
    result = await call_tool("create_ball_mate", MATE_ARGS)
    assert result[0].text.startswith("Error creating mate")
