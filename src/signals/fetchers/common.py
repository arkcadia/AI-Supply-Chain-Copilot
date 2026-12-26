"""Shared resilient async HTTP JSON client with retries, timeouts, and HTML-200 guards."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

DEFAULT_USER_AGENT = "AI-Supply-Chain-Copilot/0.1 (+https://github.com/arkcadia/AI-Supply-Chain-Copilot)"


class UpstreamFeedError(RuntimeError):
    """Raised when an upstream global signal API fails or returns non-JSON content."""


async def fetch_json_with_retry(
    client: httpx.AsyncClient,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    retries: int = 2,
    backoff_seconds: float = 0.75,
    timeout_seconds: float = 12.0,
) -> Any:
    """Fetch JSON from an upstream API with bounded retries and strict HTML-200 protection."""
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = await client.get(
                url,
                params=params,
                timeout=timeout_seconds,
                headers={"User-Agent": DEFAULT_USER_AGENT, "Accept": "application/json"},
            )
            resp.raise_for_status()

            # Guard against APIs (notably GDELT) that return HTTP 200 with HTML error pages
            content_type = resp.headers.get("content-type", "").lower()
            body_preview = resp.text.lstrip()[:64].lower()
            if (
                "text/html" in content_type
                or body_preview.startswith("<!doctype")
                or body_preview.startswith("<html")
            ):
                raise UpstreamFeedError(
                    f"Upstream returned HTML instead of JSON for {url} (status {resp.status_code})"
                )

            try:
                return resp.json()
            except ValueError as exc:
                raise UpstreamFeedError(f"Invalid JSON payload from {url}: {exc}") from exc

        except (httpx.HTTPError, UpstreamFeedError) as exc:
            last_exc = exc
            if attempt < retries:
                await asyncio.sleep(backoff_seconds * (2**attempt))

    raise UpstreamFeedError(f"Failed fetching {url} after {retries + 1} attempts: {last_exc}")
