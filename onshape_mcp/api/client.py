"""Onshape API client for REST API communication."""

import base64
import copy
import json
import os
import re
import time
from collections import Counter
from datetime import datetime

import httpx
from typing import Any, Dict, Optional, Tuple
from pydantic import BaseModel
from loguru import logger


class OnshapeCredentials(BaseModel):
    """Onshape API credentials."""

    access_key: str
    secret_key: str
    base_url: str = "https://cad.onshape.com"


# Seconds a read (GET or FeatureScript evaluation) is reused while nothing in its document
# changes through this server; 0 disables the cache. Every saved read is one API call less.
CACHE_TTL = float(os.environ.get("ONSHAPE_MCP_CACHE_TTL", "120"))

_DOC_ID = re.compile(r"/(?:d/)?([0-9a-f]{24})(?=/|$)")
# Status endpoints that are polled until they change must never be cached.
_NEVER_CACHE = ("/translations",)


def document_of(path: str) -> Optional[str]:
    """The document ID in an API path, if any."""
    m = _DOC_ID.search(path)
    return m.group(1) if m else None


class OnshapeClient:
    """Client for interacting with Onshape REST API.

    Use as an async context manager to ensure proper cleanup:
        async with OnshapeClient(credentials) as client:
            result = await client.get("/api/v9/documents")
    """

    def __init__(self, credentials: OnshapeCredentials):
        """Initialize the Onshape client.

        Args:
            credentials: Onshape API credentials (access key and secret key)
        """
        self.credentials = credentials
        self.base_url = credentials.base_url
        self._client: Optional[httpx.AsyncClient] = None
        self._own_client = False
        # API calls made by this client (each one counts against the Onshape plan quota)
        self.calls_by_endpoint: Counter = Counter()
        self.reset_usage()
        self.cache_ttl = CACHE_TTL
        # key -> (expiry time, document ID, response)
        self._cache: Dict[Any, Tuple[float, str, Any]] = {}

    def _count_call(self, method: str, path: str) -> None:
        """Record one API call, grouped by method and resource (e.g. "GET partstudios")."""
        parts = path.strip("/").split("/")
        resource = parts[2] if len(parts) > 2 and parts[0] == "api" else parts[0]
        self.call_count += 1
        self.calls_by_endpoint[f"{method} {resource}"] += 1

    def reset_usage(self) -> None:
        """Reset the API call counter."""
        self.call_count = 0
        self.cache_hits = 0
        self.calls_by_endpoint.clear()
        self.counting_since = datetime.now()

    # --- read cache ------------------------------------------------------------------

    def _cache_key(self, method: str, path: str, params: Any, data: Any = None):
        """Cache key for a read in a document, or None if it must not be cached."""
        if self.cache_ttl <= 0 or any(p in path for p in _NEVER_CACHE):
            return None
        doc = document_of(path)
        if doc is None:
            return None
        return (method, path, json.dumps([params, data], sort_keys=True, default=str)), doc

    def _cached(self, key) -> Any:
        entry = self._cache.get(key)
        if entry is None or entry[0] < time.monotonic():
            self._cache.pop(key, None)
            return None
        self.cache_hits += 1
        return copy.deepcopy(entry[2])

    def _store(self, key, doc: str, value: Any) -> None:
        now = time.monotonic()
        if len(self._cache) >= 500:  # drop expired entries now and then
            self._cache = {k: v for k, v in self._cache.items() if v[0] >= now}
        self._cache[key] = (now + self.cache_ttl, doc, copy.deepcopy(value))

    def clear_cache(self, path: Optional[str] = None) -> None:
        """Drop cached reads of the document in ``path`` (all reads if it has none)."""
        doc = document_of(path) if path else None
        if doc is None:
            self._cache.clear()
        else:
            self._cache = {k: v for k, v in self._cache.items() if v[1] != doc}

    async def __aenter__(self):
        """Async context manager entry."""
        self._client = httpx.AsyncClient(timeout=30.0)
        self._own_client = True
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit - ensures cleanup."""
        await self.close()
        return False

    def _ensure_client(self):
        """Ensure HTTP client is initialized."""
        if self._client is None:
            # Create client if not using context manager (backwards compatibility)
            self._client = httpx.AsyncClient(timeout=30.0)
            self._own_client = True

    def _get_auth_header(self) -> str:
        """Generate Basic Auth header from credentials.

        Returns:
            Authorization header value
        """
        auth_string = f"{self.credentials.access_key}:{self.credentials.secret_key}"
        encoded = base64.b64encode(auth_string.encode()).decode()
        return f"Basic {encoded}"

    def _sanitize_for_logging(self, data: Any, max_length: int = 200) -> str:
        """Sanitize sensitive data for logging.

        Args:
            data: Data to sanitize
            max_length: Maximum length of output string

        Returns:
            Sanitized string safe for logging
        """
        if isinstance(data, dict):
            sanitized = {}
            for k, v in data.items():
                if k.lower() in {
                    "authorization",
                    "api_key",
                    "secret",
                    "password",
                    "token",
                    "access_key",
                    "secret_key",
                }:
                    sanitized[k] = "***REDACTED***"
                else:
                    sanitized[k] = v
            return str(sanitized)[:max_length]

        result = str(data)
        if len(result) > max_length:
            return result[:max_length] + "... (truncated)"
        return result

    async def get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Make a GET request to Onshape API.

        Args:
            path: API endpoint path (e.g., "/api/v9/documents")
            params: Query parameters

        Returns:
            JSON response data
        """
        cache = self._cache_key("GET", path, params)
        if cache and (hit := self._cached(cache[0])) is not None:
            logger.debug(f"GET {path} served from cache")
            return hit
        url = f"{self.base_url}{path}"
        headers = {
            "Authorization": self._get_auth_header(),
            "Accept": "application/json;charset=UTF-8; qs=0.09",
        }

        self._ensure_client()
        logger.debug(f"GET {url} with params: {self._sanitize_for_logging(params)}")
        self._count_call("GET", path)
        response = await self._client.get(url, params=params, headers=headers)
        response.raise_for_status()
        result = response.json()
        logger.debug(f"GET {url} response: {self._sanitize_for_logging(result, max_length=500)}")
        if cache:
            self._store(*cache, result)
        return result

    async def post(
        self,
        path: str,
        data: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Make a POST request to Onshape API.

        Args:
            path: API endpoint path
            data: JSON body data
            params: Query parameters

        Returns:
            JSON response data
        """
        # FeatureScript evaluation is read-only; every other POST may change the document.
        read_only = path.endswith("/featurescript")
        cache = self._cache_key("POST", path, params, data) if read_only else None
        if cache and (hit := self._cached(cache[0])) is not None:
            logger.debug(f"POST {path} served from cache")
            return hit
        if not read_only:
            self.clear_cache(path)
        url = f"{self.base_url}{path}"
        headers = {
            "Authorization": self._get_auth_header(),
            "Accept": "application/json;charset=UTF-8; qs=0.09",
            "Content-Type": "application/json;charset=UTF-8; qs=0.09",
        }

        self._ensure_client()
        logger.debug(f"POST {url} with params: {self._sanitize_for_logging(params)}")
        logger.debug(f"POST {url} data: {self._sanitize_for_logging(data, max_length=1000)}")
        self._count_call("POST", path)
        response = await self._client.post(url, json=data, params=params, headers=headers)

        # Log error details if request failed
        if response.status_code >= 400:
            try:
                error_body = response.json()
                logger.error(
                    f"POST {url} failed with status {response.status_code}: {self._sanitize_for_logging(error_body)}"
                )
            except Exception:
                logger.error(
                    f"POST {url} failed with status {response.status_code}: {response.text[:500]}"
                )

        response.raise_for_status()
        if not response.content:
            logger.debug(f"POST {url} returned empty body (status {response.status_code})")
            return {}
        result = response.json()
        logger.debug(f"POST {url} response: {self._sanitize_for_logging(result, max_length=500)}")
        if cache:
            self._store(*cache, result)
        return result

    async def delete(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Make a DELETE request to Onshape API.

        Args:
            path: API endpoint path
            params: Query parameters

        Returns:
            JSON response data
        """
        url = f"{self.base_url}{path}"
        headers = {
            "Authorization": self._get_auth_header(),
            "Accept": "application/json;charset=UTF-8; qs=0.09",
        }

        self._ensure_client()
        self.clear_cache(path)
        self._count_call("DELETE", path)
        response = await self._client.delete(url, params=params, headers=headers)
        response.raise_for_status()
        if not response.content:
            return {}
        return response.json()

    async def get_bytes(
        self,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        accept: str = "application/octet-stream",
    ) -> bytes:
        """GET binary content (e.g. STL or translated files), following redirects.

        httpx drops the Authorization header on redirects to another host.
        """
        headers = {"Authorization": self._get_auth_header(), "Accept": accept}
        self._ensure_client()
        url = f"{self.base_url}{path}"
        self._count_call("GET", path)
        response = await self._client.get(
            url, params=params, headers=headers, follow_redirects=True
        )
        if response.status_code >= 400:
            logger.error(f"GET {url} failed with status {response.status_code}")
        response.raise_for_status()
        return response.content

    async def close(self):
        """Close the HTTP client and clean up resources."""
        if self._client and self._own_client:
            await self._client.aclose()
            self._client = None
