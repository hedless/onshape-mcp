"""Tests for the extended Part Studio feature tools."""

import math

import pytest

from onshape_mcp.builders.sketch import SketchBuilder
from onshape_mcp.extended import run_tool
from onshape_mcp.extended.features import (
    add_sketch_entity,
    add_text,
    add_slot,
    build_delete_bodies,
    build_offset_face,
    build_rotate,
    build_split_part,
    build_translate,
    rollback_index,
)

from .conftest import PS_ARGS, fs_value


def params(payload):
    return {p["parameterId"]: p for p in payload["feature"]["parameters"]}


def test_build_translate():
    payload = build_translate("T", ["JHD"], 1, 2, -3, copy=True)
    assert payload["feature"]["featureType"] == "transform"
    p = params(payload)
    assert p["transformType"]["value"] == "TRANSLATION_3D"
    assert p["entities"]["queries"][0]["deterministicIds"] == ["JHD"]
    assert [p[k]["expression"] for k in ("dx", "dy", "dz")] == ["1 in", "2 in", "-3 in"]
    assert p["makeCopy"]["value"] is True


def test_build_rotate():
    p = params(build_rotate("R", ["JHD"], "AX", 45))
    assert p["transformType"]["value"] == "ROTATION"
    assert p["transformAxis"]["queries"][0]["deterministicIds"] == ["AX"]
    assert p["angle"]["expression"] == "45 deg"
    assert p["makeCopy"]["value"] is False


def test_build_offset_face_direction():
    p = params(build_offset_face("O", ["F"], -0.25))
    assert p["moveFaceType"]["value"] == "OFFSET"
    assert p["offsetDistance"]["expression"] == "0.25 in"
    assert p["oppositeDirection"]["value"] is True
    assert params(build_offset_face("O", ["F"], 0.5))["oppositeDirection"]["value"] is False


def test_build_split_and_delete():
    p = params(build_split_part("S", ["JHD"], "Right"))
    assert p["tool"]["queries"][0]["deterministicIds"] == ["JEC"]
    assert p["targets"]["queries"][0]["deterministicIds"] == ["JHD"]
    assert build_delete_bodies("D", ["JHD"])["feature"]["featureType"] == "deleteBodies"


@pytest.mark.parametrize(
    "builder",
    [
        lambda: build_translate("T", [], 0, 0, 0),
        lambda: build_rotate("R", [], "AX", 1),
        lambda: build_delete_bodies("D", []),
        lambda: build_offset_face("O", [], 1),
        lambda: build_split_part("S", [], "Top"),
    ],
)
def test_builders_require_entities(builder):
    with pytest.raises(ValueError):
        builder()


def test_add_slot_geometry():
    sketch = SketchBuilder(plane_id="JDC")
    add_slot(sketch, (0, 0), (3, 0), 1)
    kinds = [e["geometry"]["btType"] for e in sketch.entities]
    assert kinds.count("BTCurveGeometryLine-117") == 2
    assert kinds.count("BTCurveGeometryCircle-115") == 2
    line = sketch.entities[0]["geometry"]
    assert math.isclose(line["pntY"], 0.5 * 0.0254)
    with pytest.raises(ValueError):
        add_slot(sketch, (1, 1), (1, 1), 1)
    with pytest.raises(ValueError):
        add_slot(sketch, (0, 0), (1, 0), 0)


@pytest.mark.parametrize(
    "entity,count",
    [
        ({"type": "rectangle", "corner1": [0, 0], "corner2": [1, 1]}, 4),
        ({"type": "circle", "center": [0, 0], "radius": 1}, 2),  # circle = two half arcs
        ({"type": "line", "start": [0, 0], "end": [1, 0], "construction": True}, 1),
        ({"type": "arc", "center": [0, 0], "radius": 1, "startAngle": 0, "endAngle": 90}, 1),
        ({"type": "polygon", "center": [0, 0], "sides": 6, "radius": 1}, 6),
        ({"type": "slot", "start": [0, 0], "end": [2, 0], "width": 0.5}, 4),
        ({"type": "text", "text": "A", "height": 0.2}, 1),
    ],
)
def test_add_sketch_entity(entity, count):
    sketch = SketchBuilder(plane_id="JDC")
    add_sketch_entity(sketch, entity)
    assert len(sketch.entities) == count


def test_add_sketch_entity_unknown():
    with pytest.raises(ValueError, match="Unknown sketch entity"):
        add_sketch_entity(SketchBuilder(plane_id="JDC"), {"type": "spline"})


def test_rollback_index():
    feats = [{"featureId": "A"}, {"featureId": "B"}]
    assert rollback_index(feats, None) == 2
    assert rollback_index(feats, "B") == 1
    with pytest.raises(ValueError):
        rollback_index(feats, "X")


@pytest.mark.asyncio
async def test_create_sketch_on_named_plane(ctx):
    text = await run_tool(
        "create_sketch",
        ctx,
        {
            **PS_ARGS,
            "plane": "Top",
            "entities": [{"type": "circle", "center": [0, 0], "radius": 1}],
        },
    )
    assert text == "Created sketch 'Sketch' with 1 entities. Feature ID: F1"
    payload = ctx.partstudio.add_feature.call_args[0][3]
    assert payload["feature"]["parameters"][0]["queries"][0]["deterministicIds"] == ["JDC"]


@pytest.mark.asyncio
async def test_create_sketch_on_plane_feature(ctx):
    ctx.featurescript.evaluate.return_value = {"result": fs_value(["JPL"])}
    await run_tool(
        "create_sketch_polygon",
        ctx,
        {**PS_ARGS, "planeFeatureId": "Fplane", "center": [0, 0], "sides": 6, "radius": 1},
    )
    script = ctx.featurescript.evaluate.call_args[0][3]
    assert 'makeId("Fplane")' in script
    payload = ctx.partstudio.add_feature.call_args[0][3]
    assert payload["feature"]["parameters"][0]["queries"][0]["deterministicIds"] == ["JPL"]

    ctx.featurescript.evaluate.return_value = {"result": fs_value([])}
    text = await run_tool(
        "create_sketch_slot",
        ctx,
        {**PS_ARGS, "planeFeatureId": "Fnone", "start": [0, 0], "end": [1, 0], "width": 0.2},
    )
    assert "has no plane/face" in text


@pytest.mark.asyncio
async def test_create_sketch_requires_entities(ctx):
    text = await run_tool("create_sketch", ctx, {**PS_ARGS, "entities": []})
    assert "At least one entity" in text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool,args,feature_type",
    [
        ("create_transform", {"bodyIds": ["JHD"], "dz": 1}, "transform"),
        ("create_rotate_part", {"bodyIds": ["JHD"], "angle": 30, "axis": "X"}, "transform"),
        ("create_delete_bodies", {"bodyIds": ["JHD"]}, "deleteBodies"),
        ("create_offset_face", {"faceIds": ["F"], "distance": 0.1}, "moveFace"),
        ("create_split_part", {"bodyIds": ["JHD"], "tool": "Top"}, "splitPart"),
    ],
)
async def test_feature_tools(ctx, tool, args, feature_type):
    text = await run_tool(tool, ctx, {**PS_ARGS, **args})
    assert text.endswith("Feature ID: F1")
    assert ctx.partstudio.add_feature.call_args[0][3]["feature"]["featureType"] == feature_type


@pytest.mark.asyncio
async def test_rotate_uses_axis_edge(ctx):
    await run_tool("create_rotate_part", ctx, {**PS_ARGS, "bodyIds": ["B"], "angle": 5})
    ctx.axis_edge.assert_awaited_once_with("d", "w", "e", "Z")
    p = params(ctx.partstudio.add_feature.call_args[0][3])
    assert p["transformAxis"]["queries"][0]["deterministicIds"] == ["AXIS1"]


@pytest.mark.asyncio
async def test_split_with_plane_feature_and_missing_tool(ctx):
    ctx.featurescript.evaluate.return_value = {"result": fs_value(["JPL"])}
    await run_tool("create_split_part", ctx, {**PS_ARGS, "bodyIds": ["B"], "toolFeatureId": "Fp"})
    p = params(ctx.partstudio.add_feature.call_args[0][3])
    assert p["tool"]["queries"][0]["deterministicIds"] == ["JPL"]

    text = await run_tool("create_split_part", ctx, {**PS_ARGS, "bodyIds": ["B"]})
    assert "Give 'tool' or 'toolFeatureId'" in text


@pytest.mark.asyncio
async def test_set_rollback(ctx):
    ctx.partstudio.get_features.return_value = {
        "features": [{"featureId": "A"}, {"featureId": "B"}, {"featureId": "C"}]
    }
    text = await run_tool("set_rollback", ctx, {**PS_ARGS, "beforeFeatureId": "B"})
    assert text == "Rollback bar moved before B (index 1)."
    path = ctx.client.post.call_args[0][0]
    assert path == "/api/v9/partstudios/d/d/w/w/e/e/features/rollback"
    assert ctx.client.post.call_args[1]["data"] == {"rollbackIndex": 1}

    text = await run_tool("set_rollback", ctx, PS_ARGS)
    assert text == "Rollback bar moved to the end (index 3)."


def test_add_text_entity():
    sketch = SketchBuilder(plane_id="JDC")
    add_text(sketch, "+24V", (1, 2), 0.5, "OpenSans-Bold.ttf", angle=90)
    (ent,) = sketch.entities
    assert ent["btType"] == "BTMSketchTextEntity-1761"
    params = {p["parameterId"]: p["value"] for p in ent["parameters"]}
    assert params == {"text": "+24V", "fontName": "OpenSans-Bold.ttf"}
    assert math.isclose(ent["ascent"], 0.5 * 0.0254)
    assert math.isclose(ent["baselineStartX"], 0.0254)
    assert math.isclose(ent["baselineStartY"], 2 * 0.0254)
    assert math.isclose(ent["baselineDirectionX"], 0, abs_tol=1e-12)
    assert math.isclose(ent["baselineDirectionY"], 1)
    with pytest.raises(ValueError, match="empty"):
        add_text(sketch, "  ", (0, 0), 1)
    with pytest.raises(ValueError, match="positive"):
        add_text(sketch, "A", (0, 0), 0)


@pytest.mark.asyncio
async def test_create_sketch_text_tool(ctx):
    text = await run_tool(
        "create_sketch_text", ctx, {**PS_ARGS, "plane": "Top", "text": "GND", "height": 0.3}
    )
    assert text == "Created sketch 'Text' with 1 entities. Feature ID: F1"
    payload = ctx.partstudio.add_feature.call_args[0][3]
    ent = payload["feature"]["entities"][0]
    params = {p["parameterId"]: p["value"] for p in ent["parameters"]}
    assert params == {"text": "GND", "fontName": "OpenSans-Regular.ttf"}
    assert ent["baselineStartX"] == 0
