"""Tests for API call counting (get_api_usage) and the call savings: translation poll
backoff, part names inside the evaluation, persistent library namespace."""

from itertools import islice
from types import SimpleNamespace
from unittest.mock import AsyncMock

from onshape_mcp.extended import exporting, library, run_tool
from onshape_mcp.extended.exporting import poll_delays, translate_and_download
from onshape_mcp.extended.library_fs import LIBRARY_MARKER

from .conftest import PS_ARGS, fs_value


async def test_client_counts_calls_per_endpoint(onshape_client):
    await onshape_client.get("/api/v9/partstudios/d/1/w/2/e/3/features")
    await onshape_client.get("/api/v9/partstudios/d/1/w/2/e/3/bodydetails")
    await onshape_client.post("/api/v6/documents", data={})
    assert onshape_client.call_count == 3
    assert onshape_client.calls_by_endpoint == {"GET partstudios": 2, "POST documents": 1}


async def test_get_api_usage_reports_and_resets(onshape_client):
    await onshape_client.get("/api/v9/documents")
    ctx = SimpleNamespace(client=onshape_client)
    text = await run_tool("get_api_usage", ctx, {"reset": True})
    assert text.startswith("1 Onshape API call(s)")
    assert "- GET documents: 1" in text and "Counter reset." in text
    assert onshape_client.call_count == 0 and not onshape_client.calls_by_endpoint


def test_poll_delays_back_off_to_cap():
    assert list(islice(poll_delays(), 7)) == [1, 2, 4, 8, 10, 10, 10]


async def test_translation_polls_with_backoff(monkeypatch):
    slept = []

    async def fake_sleep(delay):
        slept.append(delay)

    monkeypatch.setattr(exporting.asyncio, "sleep", fake_sleep)
    states = [{"requestState": "ACTIVE"}] * 3 + [
        {"requestState": "DONE", "resultExternalDataIds": ["X"]}
    ]
    client = SimpleNamespace(
        post=AsyncMock(return_value={"id": "T", "requestState": "ACTIVE"}),
        get=AsyncMock(side_effect=states),
        get_bytes=AsyncMock(return_value=b"step"),
    )
    data = await translate_and_download(SimpleNamespace(client=client), "d", "w", "e", "STEP")
    assert data == b"step"
    assert slept == [1, 2, 4, 8]
    assert client.get.await_count == 4


# --- fewer calls: part names in the evaluation, persistent library namespace ----------

PART = {"id": "JHD", "min": [0, 0, 0], "max": [10, 20, 30], "centroid": [5, 10, 15]}
PART.update(volume=6000.0, area=2200.0)


async def test_part_names_come_with_the_evaluation(ctx):
    ctx.featurescript.evaluate = AsyncMock(
        return_value={"result": fs_value({"data": [PART], "names": {"JHD": "Drawer"}})}
    )
    ctx.partstudio.get_parts = AsyncMock()
    text = await run_tool("get_part_dimensions", ctx, PS_ARGS)
    assert "Drawer (JHD): 10.0 x 20.0 x 30.0" in text
    assert ctx.featurescript.evaluate.await_count == 1
    ctx.partstudio.get_parts.assert_not_awaited()
    script = ctx.featurescript.evaluate.await_args.args[3]
    assert "PropertyType.NAME" in script and "var inner = function" in script


async def test_part_data_falls_back_to_two_calls(ctx):
    ctx.featurescript.evaluate = AsyncMock(
        side_effect=[
            {"result": None, "notices": [{"message": "syntax error"}]},
            {"result": fs_value([PART])},
        ]
    )
    ctx.partstudio.get_parts = AsyncMock(return_value=[{"partId": "JHD", "name": "Drawer"}])
    text = await run_tool("get_part_dimensions", ctx, PS_ARGS)
    assert "Drawer (JHD)" in text
    assert ctx.featurescript.evaluate.await_count == 2


async def test_library_namespace_survives_restart(ctx, namespace_cache, monkeypatch):
    ctx.client.get = AsyncMock(
        side_effect=[
            [{"name": "MCP Library", "id": "S", "microversionId": "M"}],
            {"contents": LIBRARY_MARKER},
        ]
    )
    assert await library.library_namespace(ctx, "d", "w") == "eS::mM"
    # "restart": empty memory, cache file is read again
    library._NAMESPACES.clear()
    monkeypatch.setattr(library, "_loaded", False)
    ctx.client.get.reset_mock()
    assert await library.library_namespace(ctx, "d", "w") == "eS::mM"
    ctx.client.get.assert_not_awaited()
    library.forget_namespace("d", "w")
    assert '"d/w"' not in namespace_cache.read_text()


def test_namespace_cache_ignores_other_revision(namespace_cache, monkeypatch):
    namespace_cache.write_text('{"marker": "old", "namespaces": {"d/w": "eX::mY"}}')
    monkeypatch.setattr(library, "_loaded", False)
    library._load_namespaces()
    assert ("d", "w") not in library._NAMESPACES
