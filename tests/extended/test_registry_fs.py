"""Tests for the extended tool registry and FeatureScript helpers."""

import pytest

from onshape_mcp import server
from onshape_mcp.extended import TOOLS, run_tool
from onshape_mcp.extended.fs import evaluate, fs_string_list, fs_to_py, q_ids
from onshape_mcp.extended.registry import api_error_detail, register

from .conftest import fs_value, http_error

EXPECTED = {
    "create_sketch",
    "create_sketch_polygon",
    "create_sketch_slot",
    "create_sketch_text",
    "create_transform",
    "create_rotate_part",
    "create_delete_bodies",
    "create_offset_face",
    "create_split_part",
    "set_rollback",
    "get_edges",
    "get_faces",
    "measure_distance",
    "check_part_studio_errors",
    "get_part_properties",
    "set_part_properties",
    "set_part_appearance",
    "set_part_material",
    "rename_document",
    "copy_document",
    "delete_document",
    "list_workspaces",
    "create_version",
    "list_versions",
    "create_workspace",
    "delete_element",
    "delete_assembly_instance",
    "update_assembly_feature",
    "get_assembly_mass_properties",
    "get_assembly_bom",
    "delete_variable",
    "get_api_usage",
}


def test_all_extended_tools_registered():
    assert EXPECTED <= set(TOOLS)
    assert len(TOOLS) == 132  # 32 general + 100 monitor-stand tools


def test_schemas_are_consistent():
    for ext in TOOLS.values():
        schema = ext.tool.inputSchema
        assert schema["type"] == "object"
        assert set(schema["required"]) <= set(schema["properties"]), ext.tool.name
        assert ext.tool.description


@pytest.mark.asyncio
async def test_server_lists_and_dispatches_extended_tools(monkeypatch):
    names = [t.name for t in await server.list_tools()]
    assert EXPECTED <= set(names)
    assert len(names) == len(set(names))

    async def fake(name, ctx, args):
        assert ctx is server.extended_ctx
        return f"ran {name}"

    monkeypatch.setattr(server, "run_extended_tool", fake)
    result = await server.call_tool("list_versions", {"documentId": "d"})
    assert result[0].text == "ran list_versions"


def test_register_twice_fails():
    with pytest.raises(ValueError, match="registered twice"):
        register("create_sketch", "dup", {})(lambda ctx, a: None)


@pytest.mark.asyncio
async def test_run_tool_error_handling(ctx):
    ctx.client.get.side_effect = http_error(404, "Document not found")
    text = await run_tool("list_versions", ctx, {"documentId": "d"})
    assert text == "Error in list versions: API returned 404: Document not found"

    text = await run_tool("list_versions", ctx, {})
    assert text.startswith("Error in list versions: missing argument")

    ctx.client.post.side_effect = RuntimeError("boom")
    text = await run_tool("rename_document", ctx, {"documentId": "d", "name": "x"})
    assert text == "Error in rename document: boom"


def test_api_error_detail_without_body():
    assert api_error_detail(http_error(500)) == "API returned 500."


def test_fs_to_py_roundtrip():
    value = {"id": "JHB", "length": 0.0254, "dir": [0, 0, -1], "normal": None, "ok": True}
    assert fs_to_py(fs_value(value)) == value
    assert fs_to_py(5) == 5
    # Non-scalar map keys become JSON strings
    raw = fs_value({"k": 1})
    raw["value"][0]["key"] = fs_value([1, 2])
    assert fs_to_py(raw) == {"[1, 2]": 1}


def test_q_ids_and_string_list():
    assert q_ids([]) == "qNothing()"
    single = q_ids(["JHD"])
    assert '"transientId": "JHD"' in single and single.endswith("as Query)")
    assert q_ids(["A", "B"]).startswith("qUnion([")
    assert fs_string_list(["a", 'b"c']) == '["a", "b\\"c"]'


@pytest.mark.asyncio
async def test_evaluate_reports_featurescript_errors(ctx):
    ctx.featurescript.evaluate.return_value = {
        "result": None,
        "notices": [{"message": {"message": "bad"}}, {"message": "worse"}, "plain"],
    }
    with pytest.raises(RuntimeError, match="bad; worse; plain"):
        await evaluate(ctx, "d", "w", "e", "x")

    ctx.featurescript.evaluate.return_value = {"result": None, "notices": []}
    assert await evaluate(ctx, "d", "w", "e", "x") is None

    ctx.featurescript.evaluate.return_value = {"result": fs_value([1, 2])}
    assert await evaluate(ctx, "d", "w", "e", "x") == [1, 2]
