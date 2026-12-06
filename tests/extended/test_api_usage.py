"""Tests for API call counting (get_api_usage) and the translation poll backoff."""

from itertools import islice
from types import SimpleNamespace
from unittest.mock import AsyncMock

from onshape_mcp.extended import run_tool
from onshape_mcp.extended import exporting
from onshape_mcp.extended.exporting import poll_delays, translate_and_download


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
