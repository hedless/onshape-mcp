"""Tests for part metadata and material tools."""

import pytest

from onshape_mcp.extended import run_tool
from onshape_mcp.extended.parts import (
    MATERIAL_FEATURE_CODE,
    find_property,
    format_value,
    material_density,
    material_feature,
    metadata_path,
    parse_color,
    property_updates,
)

from .conftest import PS_ARGS

PROPS = [
    {"name": "Name", "propertyId": "p-name", "value": "Part 1", "editable": True},
    {"name": "Part number", "propertyId": "p-num", "value": None, "editable": True},
    {
        "name": "Appearance",
        "propertyId": "p-app",
        "editable": True,
        "value": {"color": {"red": 1, "green": 2, "blue": 3}, "opacity": 255},
    },
    {"name": "Material", "propertyId": "p-mat", "value": {"displayName": "Steel"}},
    {"name": "Mass", "propertyId": "p-mass", "value": "1 kg", "editable": False},
]
PART = {**PS_ARGS, "partId": "JHD"}


def test_metadata_path_quotes_part_id():
    assert metadata_path("d", "w", "e", "J/HD") == "/api/v9/metadata/d/d/w/w/e/e/p/J%2FHD"


def test_find_property_case_insensitive():
    assert find_property(PROPS, "part NUMBER")["propertyId"] == "p-num"
    assert find_property(PROPS, "nope") is None


def test_property_updates():
    assert property_updates(PROPS, {"Name": "X"}) == [{"propertyId": "p-name", "value": "X"}]
    with pytest.raises(ValueError, match="no property"):
        property_updates(PROPS, {"Color": 1})
    with pytest.raises(ValueError, match="read-only"):
        property_updates(PROPS, {"Mass": 2})


def test_format_value():
    assert format_value(PROPS[2]["value"]) == "RGB(1, 2, 3) opacity 255"
    assert format_value({"displayName": "Steel"}) == "Steel"
    assert format_value(None) == ""
    assert format_value(3) == "3"


@pytest.mark.parametrize(
    "text,expected",
    [("#FF8800", (255, 136, 0)), ("10, 20, 30", (10, 20, 30)), (" #000000 ", (0, 0, 0))],
)
def test_parse_color(text, expected):
    c = parse_color(text)
    assert (c["red"], c["green"], c["blue"]) == expected


@pytest.mark.parametrize("bad", ["red", "1,2", "300,0,0"])
def test_parse_color_invalid(bad):
    with pytest.raises(ValueError):
        parse_color(bad)


def test_material_density():
    assert material_density("Steel", None) == 7850
    assert material_density("anything", 1234) == 1234
    with pytest.raises(ValueError, match="Unknown material"):
        material_density("Unobtainium", None)
    with pytest.raises(ValueError, match="positive"):
        material_density("Steel", 0)


def test_material_feature_payload():
    payload = material_feature("Steel", ["JHD"], 7850.0, "eS::mM")
    f = payload["feature"]
    assert f["featureType"] == "mcpMaterial" and f["namespace"] == "eS::mM"
    p = {x["parameterId"]: x for x in f["parameters"]}
    assert p["parts"]["queries"][0]["deterministicIds"] == ["JHD"]
    assert p["materialName"]["value"] == "Steel"
    assert p["density"]["value"] == 7850.0
    assert "export const mcpMaterial" in MATERIAL_FEATURE_CODE


@pytest.mark.asyncio
async def test_get_part_properties(ctx):
    ctx.client.get.return_value = {"properties": PROPS}
    text = await run_tool("get_part_properties", ctx, PART)
    assert "- Name: Part 1" in text
    assert "- Mass: 1 kg (read-only)" in text
    assert "Part number" not in text  # empty values are skipped


@pytest.mark.asyncio
async def test_set_part_properties(ctx):
    ctx.client.get.return_value = {"properties": PROPS}
    text = await run_tool("set_part_properties", ctx, {**PART, "name": "Nut", "partNumber": "N1"})
    assert text == "Updated part JHD: Name = Nut, Part number = N1"
    body = ctx.client.post.call_args[1]["data"]
    assert body["jsonType"] == "metadata-part" and body["partId"] == "JHD"
    assert body["properties"] == [
        {"propertyId": "p-name", "value": "Nut"},
        {"propertyId": "p-num", "value": "N1"},
    ]
    text = await run_tool("set_part_properties", ctx, PART)
    assert "at least one property" in text


@pytest.mark.asyncio
async def test_set_part_appearance(ctx):
    ctx.client.get.return_value = {"properties": PROPS}
    text = await run_tool("set_part_appearance", ctx, {**PART, "color": "#010203", "opacity": 100})
    assert text == "Set appearance of part JHD to RGB(1, 2, 3) opacity 100."
    value = ctx.client.post.call_args[1]["data"]["properties"][0]["value"]
    assert value == {"color": {"red": 1, "green": 2, "blue": 3}, "opacity": 100}
    text = await run_tool("set_part_appearance", ctx, {**PART, "color": "#010203", "opacity": 300})
    assert "Opacity must be 0..255" in text


@pytest.mark.asyncio
async def test_set_part_material_creates_studio_once(ctx):
    studio = {"id": "S1", "name": "MCP Material", "microversionId": "MV"}
    ctx.client.get.side_effect = [
        [],  # no feature studio yet
        {"serializationVersion": "1.2", "sourceMicroversion": "SM"},
        [studio],
    ]
    ctx.client.post.return_value = {"id": "S1"}
    ctx.partstudio.add_feature.return_value = {
        "feature": {"featureId": "FM"},
        "featureState": {"featureStatus": "OK"},
    }
    text = await run_tool(
        "set_part_material", ctx, {**PS_ARGS, "partIds": ["A", "B"], "material": "PLA"}
    )
    assert text == "Assigned 'PLA' (1240 kg/m³) to 2 part(s). Feature ID: FM"
    create_call, content_call = ctx.client.post.call_args_list
    assert create_call[0][0] == "/api/v9/featurestudios/d/d/w/w"
    assert content_call[1]["data"]["contents"] == MATERIAL_FEATURE_CODE
    assert content_call[1]["data"]["sourceMicroversion"] == "SM"
    assert ctx.partstudio.add_feature.call_args[0][3]["feature"]["namespace"] == "eS1::mMV"


@pytest.mark.asyncio
async def test_set_part_material_reuses_studio_and_reports_failure(ctx):
    ctx.client.get.side_effect = None
    ctx.client.get.return_value = [{"id": "S1", "name": "MCP Material", "microversionId": "MV"}]
    ctx.partstudio.add_feature.return_value = {"featureState": {"featureStatus": "ERROR"}}
    text = await run_tool(
        "set_part_material", ctx, {**PS_ARGS, "partIds": ["A"], "material": "X", "density": 900}
    )
    assert "status ERROR" in text
    ctx.client.post.assert_not_called()
    text = await run_tool("set_part_material", ctx, {**PS_ARGS, "partIds": [], "material": "PLA"})
    assert "At least one part ID" in text
