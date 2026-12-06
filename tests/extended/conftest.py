"""Fixtures for the extended tool tests: a context with mocked managers."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

PS_ARGS = {"documentId": "d", "workspaceId": "w", "elementId": "e"}


@pytest.fixture(autouse=True)
def namespace_cache(tmp_path, monkeypatch):
    """Keep the library namespace cache in memory and a temporary file during tests."""
    from onshape_mcp.extended import library

    monkeypatch.setattr(library, "CACHE_FILE", tmp_path / "ns.json")
    monkeypatch.setattr(library, "_loaded", True)
    library._NAMESPACES.clear()
    return tmp_path / "ns.json"


@pytest.fixture
def ctx():
    return SimpleNamespace(
        client=SimpleNamespace(
            get=AsyncMock(return_value={}),
            post=AsyncMock(return_value={}),
            delete=AsyncMock(return_value={}),
        ),
        partstudio=SimpleNamespace(
            add_feature=AsyncMock(return_value={"feature": {"featureId": "F1"}}),
            get_features=AsyncMock(return_value={"features": []}),
        ),
        featurescript=SimpleNamespace(evaluate=AsyncMock(return_value={"result": None})),
        assembly=SimpleNamespace(
            delete_instance=AsyncMock(return_value={}),
            get_features=AsyncMock(return_value={"features": []}),
        ),
        documents=SimpleNamespace(get_workspaces=AsyncMock(return_value=[])),
        variables=SimpleNamespace(delete_variable=AsyncMock(return_value={})),
        axis_edge=AsyncMock(return_value="AXIS1"),
    )


def http_error(status: int, message: str = "") -> httpx.HTTPStatusError:
    request = httpx.Request("GET", "https://cad.onshape.com")
    response = httpx.Response(
        status, request=request, json={"message": message} if message else None
    )
    return httpx.HTTPStatusError("err", request=request, response=response)


def fs_value(value):
    """Encode a Python value the way the FeatureScript endpoint returns it."""
    prefix = "com.belmonttech.serialize.fsvalue."
    if isinstance(value, list):
        return {"btType": prefix + "BTFSValueArray", "value": [fs_value(v) for v in value]}
    if isinstance(value, dict):
        return {
            "btType": prefix + "BTFSValueMap",
            "value": [
                {"btType": "BTFSValueMapEntry-2077", "key": fs_value(k), "value": fs_value(v)}
                for k, v in value.items()
            ],
        }
    if value is None:
        return {"btType": prefix + "BTFSValueUndefined"}
    if isinstance(value, str):
        return {"btType": prefix + "BTFSValueString", "value": value}
    return {"btType": prefix + "BTFSValueNumber", "value": value}
