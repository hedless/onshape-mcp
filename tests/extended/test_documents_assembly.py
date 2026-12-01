"""Tests for document, assembly and variable tools."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from onshape_mcp.api.variables import VariableManager
from onshape_mcp.extended import run_tool
from onshape_mcp.extended.assembly import format_bom, modify_feature_payload

from .conftest import PS_ARGS


@pytest.mark.asyncio
async def test_rename_document(ctx):
    text = await run_tool("rename_document", ctx, {"documentId": "d", "name": "New"})
    assert text == "Updated document d: name = New"
    assert ctx.client.post.call_args[0][0] == "/api/v9/documents/d"
    assert ctx.client.post.call_args[1]["data"] == {"name": "New"}
    assert "Give 'name'" in await run_tool("rename_document", ctx, {"documentId": "d"})


@pytest.mark.asyncio
async def test_copy_and_delete_document(ctx):
    ctx.client.post.return_value = {"newDocumentId": "N", "newWorkspaceId": "NW"}
    text = await run_tool(
        "copy_document", ctx, {"documentId": "d", "workspaceId": "w", "newName": "C"}
    )
    assert text.endswith("Document ID: N, workspace ID: NW")
    assert ctx.client.post.call_args[1]["data"] == {"newName": "C", "isPublic": True}

    text = await run_tool("delete_document", ctx, {"documentId": "N"})
    assert "trash" in text
    ctx.client.delete.assert_awaited_with("/api/v9/documents/N")


@pytest.mark.asyncio
async def test_workspaces_and_versions(ctx):
    ctx.documents.get_workspaces.return_value = [SimpleNamespace(name="Main", id="W1")]
    assert "- Main (ID: W1)" in await run_tool("list_workspaces", ctx, {"documentId": "d"})
    ctx.documents.get_workspaces.return_value = []
    assert await run_tool("list_workspaces", ctx, {"documentId": "d"}) == "No workspaces found."

    ctx.client.post.return_value = {"id": "V1"}
    text = await run_tool(
        "create_version",
        ctx,
        {"documentId": "d", "workspaceId": "w", "name": "V1", "description": "first"},
    )
    assert text == "Created version 'V1'. Version ID: V1"
    assert ctx.client.post.call_args[1]["data"]["description"] == "first"

    ctx.client.get.return_value = [
        {"name": "Start", "id": "V0", "createdAt": "2026-12-01T10:00:00.000+00:00"}
    ]
    text = await run_tool("list_versions", ctx, {"documentId": "d"})
    assert "- Start (ID: V0) 2026-12-01 10:00:00" in text
    ctx.client.get.return_value = []
    assert await run_tool("list_versions", ctx, {"documentId": "d"}) == "No versions found."

    ctx.client.post.return_value = {"id": "W2"}
    text = await run_tool(
        "create_workspace",
        ctx,
        {"documentId": "d", "versionId": "V0", "name": "Try", "description": "x"},
    )
    assert text == "Created workspace 'Try'. Workspace ID: W2"
    assert ctx.client.post.call_args[1]["data"] == {
        "name": "Try",
        "versionId": "V0",
        "description": "x",
    }


@pytest.mark.asyncio
async def test_delete_element(ctx):
    text = await run_tool("delete_element", ctx, PS_ARGS)
    assert text == "Deleted element e."
    ctx.client.delete.assert_awaited_with("/api/v9/elements/d/d/w/w/e/e")


def test_modify_feature_payload():
    data = {
        "features": [{"featureId": "M1", "name": "Mate", "suppressed": False}],
        "serializationVersion": "1",
        "sourceMicroversion": "S",
    }
    payload = modify_feature_payload(data, "M1", suppressed=True, new_name="Fix")
    assert payload["feature"] == {"featureId": "M1", "name": "Fix", "suppressed": True}
    assert payload["serializationVersion"] == "1" and payload["sourceMicroversion"] == "S"
    assert data["features"][0]["name"] == "Mate"  # input not mutated
    with pytest.raises(ValueError, match="Nothing to change"):
        modify_feature_payload(data, "M1")
    with pytest.raises(ValueError, match="not found"):
        modify_feature_payload(data, "X", suppressed=True)


@pytest.mark.asyncio
async def test_update_assembly_feature(ctx):
    ctx.assembly.get_features.return_value = {"features": [{"featureId": "M1", "name": "Mate"}]}
    text = await run_tool(
        "update_assembly_feature", ctx, {**PS_ARGS, "featureId": "M1", "suppressed": False}
    )
    assert text == "Assembly feature M1 unsuppressed."
    assert ctx.client.post.call_args[0][0].endswith("/features/featureid/M1")


@pytest.mark.asyncio
async def test_delete_assembly_instance(ctx):
    text = await run_tool("delete_assembly_instance", ctx, {**PS_ARGS, "instanceId": "I1"})
    assert text == "Deleted instance I1."
    ctx.assembly.delete_instance.assert_awaited_once_with("d", "w", "e", "I1")


@pytest.mark.asyncio
async def test_assembly_mass_properties(ctx):
    ctx.client.get.return_value = {
        "volume": [1e-6],
        "mass": [0.0079],
        "hasMass": True,
        "centroid": [0, 0, 0.01],
    }
    text = await run_tool("get_assembly_mass_properties", ctx, PS_ARGS)
    assert "Assembly total:" in text
    assert "Mass: 7.900 g" in text
    assert ctx.client.get.call_args[0][0] == "/api/v9/assemblies/d/d/w/w/e/e/massproperties"


BOM = {
    "headers": [
        {"id": "h1", "name": "Item"},
        {"id": "h2", "name": "Quantity"},
        {"id": "h3", "name": "Name"},
        {"id": "h4", "name": "Material"},
        {"id": "h5", "name": "Vendor"},
    ],
    "rows": [
        {"headerIdToValue": {"h1": 1, "h2": 2, "h3": "Nut", "h4": {"displayName": "Steel"}}},
        {"headerIdToValue": {"h1": 2, "h2": 1, "h3": "Plate", "h4": None}},
    ],
}


def test_format_bom():
    text = format_bom(BOM)
    assert text.startswith("Bill of materials (2 rows):")
    assert "| Item | Quantity | Name | Material |" in text
    assert "| 1 | 2 | Nut | Steel |" in text
    assert "| 2 | 1 | Plate |  |" in text
    assert format_bom({"headers": [], "rows": []}) == "Bill of materials is empty."


@pytest.mark.asyncio
async def test_get_assembly_bom(ctx):
    ctx.client.get.return_value = BOM
    text = await run_tool("get_assembly_bom", ctx, {**PS_ARGS, "indented": True})
    assert "Nut" in text
    assert ctx.client.get.call_args[1]["params"] == {"indented": "true"}


@pytest.mark.asyncio
async def test_delete_variable_tool(ctx):
    text = await run_tool("delete_variable", ctx, {**PS_ARGS, "name": "a"})
    assert text == "Deleted variable 'a'."
    ctx.variables.delete_variable.assert_awaited_once_with("d", "w", "e", "a")


@pytest.mark.asyncio
async def test_variable_manager_delete_variable():
    client = SimpleNamespace(
        get=AsyncMock(
            return_value=[
                {
                    "variables": [
                        {"name": "a", "expression": "1 in", "type": "LENGTH"},
                        {"name": "b", "expression": "2", "description": "count"},
                    ]
                }
            ]
        ),
        post=AsyncMock(return_value={}),
    )
    manager = VariableManager(client)
    await manager.delete_variable("d", "w", "e", "a")
    assert client.post.call_args[1]["data"] == [
        {"name": "b", "expression": "2", "type": "ANY", "description": "count"}
    ]
    with pytest.raises(ValueError, match="not found"):
        await manager.delete_variable("d", "w", "e", "zzz")
