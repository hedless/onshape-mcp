"""Tests for the MCP Library (generated Feature Studio) and a smoke test that runs every
monitor-stand tool against mocked Onshape managers."""

import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from onshape_mcp.extended import TOOLS, run_tool
from onshape_mcp.extended.library import _NAMESPACES, centered_grid, library_namespace
from onshape_mcp.extended.library_fs import (
    FEATURES,
    LIBRARY_MARKER,
    eval_script,
    library_payload,
    library_source,
    resolve_values,
)

from .conftest import PS_ARGS

MODULES = ["library", "studio", "printing", "assembly_more", "exporting", "config", "calc"]
NEW_TOOLS = sorted(
    name for name, t in TOOLS.items() if t.handler.__module__.rsplit(".", 1)[-1] in MODULES
)


def test_exactly_100_new_tools():
    assert len(NEW_TOOLS) == 100


def test_library_source_defines_every_feature():
    src = library_source()
    assert src.startswith("FeatureScript")
    assert LIBRARY_MARKER in src
    for name in FEATURES:
        assert re.search(rf"export const {name} = defineFeature", src), name
    assert src.count("{") == src.count("}")
    assert src.count("(") == src.count(")")


def test_resolve_values_fills_defaults_and_checks():
    f = FEATURES["mcpCuboid"]
    values = resolve_values(f, {"sx": 10, "sy": 20, "sz": 30})
    assert values["sx"] == 10 and set(values) == set(f.param_map)
    with pytest.raises(ValueError, match="Unknown"):
        resolve_values(f, {"bogus": 1})


def test_resolve_values_rejects_bad_enum_and_count():
    f = FEATURES["mcpHoles"]
    required = {p.id: 1 for p in f.params if p.default is None and p.kind != "parts"}
    with pytest.raises(ValueError, match="must be one of"):
        resolve_values(f, {**required, "direction": "sideways"})
    count = next(p.id for p in f.params if p.kind == "count")
    with pytest.raises(ValueError, match="whole number"):
        resolve_values(f, {**required, count: 1.5})


def test_library_payload_units_and_namespace():
    payload = library_payload("mcpCuboid", {"sx": 10, "sy": 20, "sz": 30}, "Box", "eS::mM")
    feat = payload["feature"]
    assert feat["featureType"] == "mcpCuboid"
    assert feat["namespace"] == "eS::mM"
    params = {p["parameterId"]: p for p in feat["parameters"]}
    assert params["sx"]["expression"] == "10.0 mm"


def test_eval_script_contains_calls():
    script = eval_script([{"feature": "mcpCuboid", "values": {"sx": 10, "sy": 20, "sz": 30}}])
    assert script.startswith("function(context is Context, queries)")
    assert 'mcpCuboid(context, makeId("t0")' in script
    assert "10.0 * millimeter" in script


def test_centered_grid():
    v = centered_grid({"centerX": 0, "centerY": 0}, {"countU": 2, "countV": 2}, 100, 100)
    assert v["x"] == pytest.approx(-50) and v["y"] == pytest.approx(-50)


# --- smoke test of all 100 tools ---------------------------------------------------------


def smart_get(path, params=None):
    params = params or {}
    if path.endswith("/elements"):
        if params.get("elementType") == "FEATURESTUDIO":
            return [{"name": "MCP Library", "id": "S", "microversionId": "M"}]
        if params.get("elementId"):
            return [{"id": params["elementId"], "microversionId": "M"}]
        return [{"name": "Vars", "id": "V"}]
    if "/featurestudios/" in path:
        return {"contents": f"FeatureScript 3132;\n{LIBRARY_MARKER}\n", "serializationVersion": "1"}
    if "/metadata/" in path:
        return {"properties": [{"name": "Name", "propertyId": "p"}]}
    if "/variables" in path:
        return [{"variables": [{"name": "a", "expression": "1 mm", "type": "LENGTH"}]}]
    if path.endswith("/bom"):
        return {"headers": [{"id": "n", "name": "Name"}], "rows": [{"headerIdToValue": {"n": "X"}}]}
    if "/translations/" in path:
        return {"requestState": "DONE", "resultExternalDataIds": ["X"]}
    return {}


@pytest.fixture
def full_ctx(ctx):
    feature = {
        "featureId": "F1",
        "name": "Extrude 1",
        "featureType": "extrude",
        "parameters": [
            {"btType": "BTMParameterQuantity-147", "parameterId": "depth", "expression": "4 mm"}
        ],
    }
    ctx.client.get = AsyncMock(side_effect=smart_get)
    ctx.client.post = AsyncMock(
        return_value={"id": "NEW", "requestState": "DONE", "resultExternalDataIds": ["X"]}
    )
    ctx.client.get_bytes = AsyncMock(return_value=b"solid")
    ctx.partstudio.get_parts = AsyncMock(return_value=[{"partId": "JHD", "name": "Drawer"}])
    ctx.partstudio.delete_feature = AsyncMock(return_value={})
    _NAMESPACES.clear()
    ctx.partstudio.get_features = AsyncMock(
        return_value={"features": [feature], "featureStates": {"F1": {"featureStatus": "OK"}}}
    )
    ctx.assembly.create_assembly = AsyncMock(return_value={"id": "A"})
    ctx.assembly.add_instance = AsyncMock(return_value={})
    ctx.assembly.delete_feature = AsyncMock(return_value={})
    ctx.assembly.transform_occurrences = AsyncMock(return_value={})
    ctx.assembly.get_assembly_definition = AsyncMock(
        return_value={
            "rootAssembly": {
                "instances": [
                    {
                        "id": "I1",
                        "name": "Drawer",
                        "type": "Part",
                        "partId": "JHD",
                        "elementId": "e",
                    }
                ],
                "occurrences": [],
            }
        }
    )
    ctx.variables.get_variables = AsyncMock(return_value=[{"name": "a", "expression": "1 mm"}])
    ctx.variables.get_configuration_definition = AsyncMock(return_value={})
    ctx.visuals = SimpleNamespace(capture_part_studio=AsyncMock(return_value={}))
    return ctx


def sample_args(name, tmp_path: Path):
    schema = TOOLS[name].tool.inputSchema
    args = dict(PS_ARGS)
    for key in schema.get("required", []):
        if key in args:
            continue
        prop = schema["properties"][key]
        if key in ("outputPath",):
            args[key] = str(tmp_path / "out.bin")
        elif key == "outputFolder":
            args[key] = str(tmp_path / "out")
        elif "enum" in prop:
            args[key] = prop["enum"][0]
        elif prop.get("type") == "array":
            args[key] = [27] if prop.get("items", {}).get("type") == "number" else ["JHD", "JKD"]
        elif prop.get("type") in ("number", "integer"):
            args[key] = 10
        elif prop.get("type") == "object":
            args[key] = {"depth": 5} if "values" in key or key == "parameters" else {"a": "2 mm"}
        elif prop.get("type") == "boolean":
            args[key] = True
        else:
            args[key] = "F1" if "eature" in key else ("x = 1;" if key == "code" else "name")
    return args


# Tools whose real work happens in FeatureScript: the empty mocked evaluation result
# makes them report "no data", which is fine here; the check is that nothing crashes.
CRASH_MARKERS = (
    "has no attribute",
    "object is not",
    "takes",
    "unexpected keyword",
    "missing argument",
)


@pytest.mark.parametrize("name", NEW_TOOLS)
async def test_every_new_tool_runs(name, full_ctx, tmp_path):
    text = await run_tool(name, full_ctx, sample_args(name, tmp_path))
    assert isinstance(text, str) and text
    assert not any(m in text for m in CRASH_MARKERS), text


async def test_library_namespace_is_cached_per_workspace(full_ctx):
    first = await library_namespace(full_ctx, "d", "w")
    calls = full_ctx.client.get.await_count
    assert first == "eS::mM"
    assert await library_namespace(full_ctx, "d", "w") == first
    assert full_ctx.client.get.await_count == calls
    full_ctx.client.post.reset_mock()
    await library_namespace(full_ctx, "d", "w", force=True)
    assert full_ctx.client.post.await_count == 1  # library source rewritten


async def test_run_tool_applies_schema_defaults():
    text = await run_tool("calc_unit_convert", None, {"value": 2})
    assert text == "2 in = 50.8 mm"
