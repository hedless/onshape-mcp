"""Tests for API call counting (get_api_usage) and the call savings: translation poll
backoff, part names inside the evaluation, persistent library namespace, read cache."""

from itertools import islice
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx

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


# --- read cache -------------------------------------------------------------------------

DOC = "1d22af446d0bf5b7d1536857"
FEATURES = f"/api/v9/partstudios/d/{DOC}/w/{'a' * 24}/e/{'b' * 24}/features"


async def test_repeated_reads_are_served_from_cache(onshape_client, mock_httpx_client):
    first = await onshape_client.get(FEATURES)
    first["changed"] = True  # callers may mutate results without touching the cache
    second = await onshape_client.get(FEATURES)
    assert "changed" not in second
    assert mock_httpx_client.get.await_count == 1
    assert onshape_client.call_count == 1 and onshape_client.cache_hits == 1


async def test_writes_to_the_document_invalidate_its_reads(onshape_client, mock_httpx_client):
    other = f"/api/v9/documents/d/{'c' * 24}/w/{'a' * 24}/elements"
    await onshape_client.get(FEATURES)
    await onshape_client.get(other)
    await onshape_client.post(FEATURES, data={"feature": {}})  # adds a feature
    await onshape_client.get(FEATURES)
    await onshape_client.get(other)
    assert mock_httpx_client.get.await_count == 3  # only the changed document re-read


async def test_featurescript_evaluation_is_cached_per_script(onshape_client, mock_httpx_client):
    path = FEATURES.replace("/features", "/featurescript")
    await onshape_client.post(path, data={"script": "a"})
    await onshape_client.post(path, data={"script": "a"})
    await onshape_client.post(path, data={"script": "b"})
    assert mock_httpx_client.post.await_count == 2
    await onshape_client.get(FEATURES)
    await onshape_client.post(path, data={"script": "a"})  # evaluation does not invalidate
    await onshape_client.get(FEATURES)
    assert mock_httpx_client.get.await_count == 1


async def test_polled_and_document_less_reads_are_not_cached(onshape_client, mock_httpx_client):
    for _ in range(2):
        await onshape_client.get(f"/api/v6/translations/{'f' * 24}")
        await onshape_client.get("/api/v9/documents", params={"q": "x"})
    assert mock_httpx_client.get.await_count == 4


async def test_cache_expires_and_can_be_disabled(onshape_client, mock_httpx_client, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr("onshape_mcp.api.client.time.monotonic", lambda: clock[0])
    await onshape_client.get(FEATURES)
    clock[0] += onshape_client.cache_ttl + 1
    await onshape_client.get(FEATURES)
    onshape_client.cache_ttl = 0
    await onshape_client.get(FEATURES)
    assert mock_httpx_client.get.await_count == 3


async def test_get_api_usage_clears_cache(onshape_client, mock_httpx_client):
    await onshape_client.get(FEATURES)
    await onshape_client.get(FEATURES)
    text = await run_tool(
        "get_api_usage", SimpleNamespace(client=onshape_client), {"clearCache": True}
    )
    assert "1 read(s) served from the cache" in text and "Cache cleared." in text
    await onshape_client.get(FEATURES)
    assert mock_httpx_client.get.await_count == 2


async def test_suppressing_features_reads_the_list_once(ctx):
    feats = [{"featureId": f, "name": f, "suppressed": False} for f in ("F1", "F2", "F3")]
    ctx.partstudio.get_features = AsyncMock(
        return_value={"features": feats, "sourceMicroversion": "m0", "serializationVersion": "1"}
    )
    ctx.client.post = AsyncMock(side_effect=[{"sourceMicroversion": f"m{i}"} for i in (1, 2, 3)])
    args = {**PS_ARGS, "featureIds": ["F1", "F2", "F3"]}
    await run_tool("set_features_suppressed", ctx, args)
    assert ctx.partstudio.get_features.await_count == 1
    sent = [c.kwargs["data"] for c in ctx.client.post.await_args_list]
    assert [p["sourceMicroversion"] for p in sent] == ["m0", "m1", "m2"]
    assert all(p["feature"]["suppressed"] for p in sent)


async def test_rate_limit_gives_a_readable_error(onshape_client, mock_httpx_client):
    response = httpx.Response(
        429,
        headers={"retry-after": "25046"},
        json={"message": "Too many requests.", "status": 429},
        request=httpx.Request("GET", "https://cad.onshape.com" + FEATURES),
    )
    mock_httpx_client.get.return_value = response
    ctx = SimpleNamespace(
        client=onshape_client,
        partstudio=SimpleNamespace(get_features=lambda *a: onshape_client.get(FEATURES)),
    )
    text = await run_tool("check_part_studio_errors", ctx, PS_ARGS)
    assert "rate limit reached" in text and "about 7.0 h" in text
