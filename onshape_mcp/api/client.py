"""Onshape API client for REST API communication."""

import base64
import json
import os
import re
import time
from collections import Counter
from datetime import datetime, timedelta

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

JSON_TYPE = "application/json;charset=UTF-8; qs=0.09"
SECRET_KEYS = {
    "authorization",
    "api_key",
    "secret",
    "password",
    "token",
    "access_key",
    "secret_key",
}

_DOC_ID = re.compile(r"/(?:d/)?([0-9a-f]{24})(?=/|$)")
# Status endpoints that are polled until they change must never be cached.
_NEVER_CACHE = ("/translations",)


class RateLimitError(httpx.HTTPStatusError):
    """Onshape answered 429: the plan's API rate limit is used up for a while."""


def rate_limit_message(response: httpx.Response) -> str:
    try:
        wait = int(response.headers.get("retry-after", ""))
    except ValueError:
        return "Onshape API rate limit reached (429 Too many requests); try again later."
    until = datetime.now() + timedelta(seconds=wait)
    span = f"{wait / 3600:.1f} h" if wait >= 3600 else f"{max(wait // 60, 1)} min"
    return (
        f"Onshape API rate limit reached (429 Too many requests): Onshape accepts these "
        f"requests again in about {span} (at {until:%H:%M}). Cached reads still work."
    )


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
        # key -> (expiry time, document ID, raw JSON response); re-parsing the bytes is
        # faster than deep-copying the parsed result and keeps cached values immutable.
        self._cache: Dict[Any, Tuple[float, str, bytes]] = {}
        token = base64.b64encode(f"{credentials.access_key}:{credentials.secret_key}".encode())
        self._auth = f"Basic {token.decode()}"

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
        return json.loads(entry[2])

    def _store(self, key, doc: str, raw: bytes) -> None:
        now = time.monotonic()
        if len(self._cache) >= 500:  # drop expired entries now and then
            self._cache = {k: v for k, v in self._cache.items() if v[0] >= now}
        self._cache[key] = (now + self.cache_ttl, doc, raw)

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
        """Basic Auth header value (computed once from the credentials)."""
        return self._auth

    def _sanitize_for_logging(self, data: Any, max_length: int = 200) -> str:
        """Sanitize sensitive data for logging.

        Args:
            data: Data to sanitize
            max_length: Maximum length of output string

        Returns:
            Sanitized string safe for logging
        """
        if isinstance(data, dict):
            sanitized = {
                k: "***REDACTED***" if str(k).lower() in SECRET_KEYS else v for k, v in data.items()
            }
            return str(sanitized)[:max_length]

        result = str(data)
        if len(result) > max_length:
            return result[:max_length] + "... (truncated)"
        return result

    def _log(self, label: str, value: Any, max_length: int = 200) -> None:
        """Debug log; the (possibly large) value is only formatted when debug is on."""
        logger.opt(lazy=True).debug(
            "{} {}", lambda: label, lambda: self._sanitize_for_logging(value, max_length)
        )

    async def _send(self, method: str, path: str, params=None, data=None, accept=JSON_TYPE):
        """Send one counted request and raise for HTTP errors."""
        self._ensure_client()
        url = f"{self.base_url}{path}"
        headers = {"Authorization": self._auth, "Accept": accept}
        kwargs: Dict[str, Any] = {"params": params, "headers": headers}
        if method == "POST":
            headers["Content-Type"] = JSON_TYPE
            kwargs["json"] = data
            self._log(f"POST {url} data:", data, 1000)
        elif method == "GET" and accept != JSON_TYPE:
            kwargs["follow_redirects"] = True  # file downloads redirect to storage
        self._log(f"{method} {url} with params:", params)
        self._count_call(method, path)
        response = await getattr(self._client, method.lower())(url, **kwargs)
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError:
            try:
                detail = self._sanitize_for_logging(response.json())
            except Exception:
                detail = response.text[:500]
            logger.error(f"{method} {url} failed with status {response.status_code}: {detail}")
            if response.status_code == 429:
                raise RateLimitError(
                    rate_limit_message(response), request=response.request, response=response
                ) from None
            raise
        return response

    async def _json(self, method: str, path: str, params=None, data=None, cache=None):
        response = await self._send(method, path, params, data)
        if not response.content:
            return {}
        result = response.json()
        self._log(f"{method} {path} response:", result, 500)
        if cache:
            self._store(*cache, response.content)
        return result

    async def get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """GET JSON from the Onshape API (served from the read cache when possible).

        Args:
            path: API endpoint path (e.g., "/api/v9/documents")
            params: Query parameters
        """
        cache = self._cache_key("GET", path, params)
        if cache and (hit := self._cached(cache[0])) is not None:
            return hit
        return await self._json("GET", path, params, cache=cache)

    async def post(
        self,
        path: str,
        data: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """POST JSON to the Onshape API.

        FeatureScript evaluations are read-only and cached; every other POST may change
        the document and drops its cached reads.

        Args:
            path: API endpoint path
            data: JSON body data
            params: Query parameters
        """
        cache = None
        if path.endswith("/featurescript"):
            cache = self._cache_key("POST", path, params, data)
            if cache and (hit := self._cached(cache[0])) is not None:
                return hit
        else:
            self.clear_cache(path)
        return await self._json("POST", path, params, data, cache=cache)

    async def delete(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """DELETE in the Onshape API; drops the cached reads of the document."""
        self.clear_cache(path)
        return await self._json("DELETE", path, params)

    async def get_bytes(
        self,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        accept: str = "application/octet-stream",
    ) -> bytes:
        """GET binary content (e.g. STL or translated files), following redirects.

        httpx drops the Authorization header on redirects to another host.
        """
        return (await self._send("GET", path, params, accept=accept)).content

    async def close(self):
        """Close the HTTP client and clean up resources."""
        if self._client and self._own_client:
            await self._client.aclose()
            self._client = None
