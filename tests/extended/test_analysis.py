"""Tests for the FeatureScript-based analysis tools."""

import pytest

from onshape_mcp.extended import run_tool
from onshape_mcp.extended.analysis import (
    distance_script,
    edge_query,
    edges_script,
    face_query,
    faces_script,
    filter_edges,
    filter_faces,
    format_edges,
    format_faces,
    summarize_feature_states,
)

from .conftest import PS_ARGS, fs_value

IN = 0.0254
EDGES = [
    {
        "id": "E1",
        "type": "LINE",
        "length": IN,
        "radius": 0,
        "mid": [0, 0, IN / 2],
        "dir": [0, 0, -1],
    },
    {
        "id": "E2",
        "type": "LINE",
        "length": 4 * IN,
        "radius": 0,
        "mid": [2 * IN, 0, 0],
        "dir": [1, 0, 0],
    },
    {
        "id": "E3",
        "type": "CIRCLE",
        "length": 3.14 * IN,
        "radius": 0.5 * IN,
        "mid": [0, 0, 0],
        "dir": [0, 1, 0],
    },
]
FACES = [
    {
        "id": "T",
        "type": "PLANE",
        "area": 8 * IN**2,
        "centroid": [2 * IN, IN, IN],
        "normal": [0, 0, 1],
        "radius": 0,
    },
    {
        "id": "B",
        "type": "PLANE",
        "area": 8 * IN**2,
        "centroid": [2 * IN, IN, 0],
        "normal": [0, 0, -1],
        "radius": 0,
    },
    {
        "id": "C",
        "type": "CYLINDER",
        "area": 1e-4,
        "centroid": [0, 0, 0],
        "normal": [0, 0, 1],
        "radius": 0.5 * IN,
    },
]


def test_queries():
    assert edge_query({}) == "qOwnedByBody(qAllModifiableSolidBodies(), EntityType.EDGE)"
    assert "qOwnedByBody((" in edge_query({"bodyIds": ["JHD"]})
    assert edge_query({"faceIds": ["F"], "bodyIds": ["X"]}).startswith("qAdjacent(")
    assert face_query({}) == "qOwnedByBody(qAllModifiableSolidBodies(), EntityType.FACE)"
    assert '"JHD"' in face_query({"bodyIds": ["JHD"]})


def test_scripts_embed_queries():
    assert "evaluateQuery(context, QQ)" in edges_script("QQ")
    assert "evaluateQuery(context, QQ)" in faces_script("QQ")
    script = distance_script("A", "B")
    assert '"transientId": "A"' in script and '"transientId": "B"' in script


def test_filter_edges():
    assert [e["id"] for e in filter_edges(EDGES, {"parallelTo": "Z"})] == ["E1"]
    assert [e["id"] for e in filter_edges(EDGES, {"edgeType": "circle"})] == ["E3"]
    assert filter_edges(EDGES, {}) == EDGES


def test_format_edges():
    text = format_edges(EDGES)
    assert text.startswith("3 edge(s):")
    assert '- E1 LINE length 1.0000" (25.400 mm)' in text
    assert 'radius 0.5000"' in text
    assert format_edges([]) == "No matching edges."
    assert "- X LINE" in format_edges([{**EDGES[0], "id": ["X"]}])


def test_filter_faces():
    assert [f["id"] for f in filter_faces(FACES, {"normalAlong": "+Z"})] == ["T"]
    assert [f["id"] for f in filter_faces(FACES, {"normalAlong": "-Z"})] == ["B"]
    assert [f["id"] for f in filter_faces(FACES, {"faceType": "cylinder"})] == ["C"]


def test_format_faces():
    text = format_faces(FACES)
    assert "- T PLANE area 8.0000 in²" in text
    assert "normal (0.000, 0.000, 1.000)" in text
    assert "axis (0.000, 0.000, 1.000)" in text
    assert format_faces([]) == "No matching faces."


def test_summarize_feature_states():
    data = {
        "features": [
            {"featureId": "A", "name": "Sketch"},
            {"featureId": "B", "name": "Fillet"},
            {"featureId": "C", "name": "Old", "suppressed": True},
        ],
        "featureStates": {"A": {"featureStatus": "OK"}, "B": {"featureStatus": "ERROR"}},
    }
    text = summarize_feature_states(data)
    assert "3 feature(s), 1 with problems." in text
    assert "- Fillet (B): ERROR" in text
    assert "Suppressed:\n- Old (C)" in text
    ok = summarize_feature_states({"features": [{"featureId": "A", "name": "S"}]})
    assert "All active features regenerate OK." in ok


@pytest.mark.asyncio
async def test_get_edges_and_faces_tools(ctx):
    ctx.featurescript.evaluate.return_value = {"result": fs_value(EDGES)}
    text = await run_tool("get_edges", ctx, {**PS_ARGS, "parallelTo": "X"})
    assert text.startswith("1 edge(s):") and "E2" in text

    ctx.featurescript.evaluate.return_value = {"result": fs_value(FACES)}
    text = await run_tool("get_faces", ctx, {**PS_ARGS, "faceType": "PLANE"})
    assert text.startswith("2 face(s):")

    ctx.featurescript.evaluate.return_value = {"result": None}
    assert await run_tool("get_edges", ctx, PS_ARGS) == "No matching edges."


@pytest.mark.asyncio
async def test_measure_distance_tool(ctx):
    ctx.featurescript.evaluate.return_value = {
        "result": fs_value({"distance": IN, "p0": [0, 0, IN], "p1": [0, 0, 0]})
    }
    text = await run_tool("measure_distance", ctx, {**PS_ARGS, "entityId1": "T", "entityId2": "B"})
    assert text.startswith('Distance: 1.0000" (25.400 mm)')
    assert "closest point on T: (0.0000, 0.0000, 1.0000) in" in text


@pytest.mark.asyncio
async def test_check_part_studio_errors_tool(ctx):
    ctx.partstudio.get_features.return_value = {"features": [], "featureStates": {}}
    text = await run_tool("check_part_studio_errors", ctx, PS_ARGS)
    assert text.startswith("0 feature(s), 0 with problems.")
