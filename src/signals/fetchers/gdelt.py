"""GDELT 2.0 DOC API keyless port-strike & blockage fetcher with z-score spike gating."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

import httpx

from src.signals.fetchers.common import fetch_json_with_retry
from src.signals.geography import HUB_GEO, HubGeoSpec
from src.signals.schemas import LiveWorldSignal, make_signal_id

GDELT_DOC_URL = "https://api.gdeltproject.org/api/v2/doc/doc"

# High-signal maritime & financial news domains to filter clickbait noise
TRUSTED_NEWS_DOMAINS: frozenset[str] = frozenset(
    {
        "reuters.com",
        "bloomberg.com",
        "lloydslist.com",
        "joc.com",
        "theloadstar.com",
        "freightwaves.com",
        "maritime-executive.com",
        "gcaptain.com",
        "splash247.com",
        "apnews.com",
        "bbc.com",
        "bbc.co.uk",
        "ft.com",
        "cnbc.com",
        "wsj.com",
    }
)

SPIKE_ZSCORE_THRESHOLD = 2.5


def _extract_domain(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _compute_timeline_zscore(timeline_payload: dict[str, Any]) -> float:
    """Compute z-score of the latest volume intensity bucket vs. trailing baseline."""
    series = timeline_payload.get("timeline")
    if not isinstance(series, list) or not series:
        return 0.0
    data_points = series[0].get("data") if isinstance(series[0], dict) else None
    if not isinstance(data_points, list) or len(data_points) < 4:
        return 0.0

    values = [
        float(pt["value"])
        for pt in data_points
        if isinstance(pt, dict) and isinstance(pt.get("value"), (int, float))
    ]
    if len(values) < 4:
        return 0.0

    baseline = values[:-1]
    latest = values[-1]
    mean = sum(baseline) / len(baseline)
    variance = sum((v - mean) ** 2 for v in baseline) / len(baseline)
    std = math.sqrt(variance)
    # Use a floor on std to avoid exploding z-scores on quiet baselines
    effective_std = max(std, mean * 0.25, 0.05)
    raw_z = (latest - mean) / effective_std
    return max(0.0, min(12.0, raw_z))


def _compute_baseline_ratio(timeline_payload: dict[str, Any]) -> float:
    """Compute ratio of latest volume bucket to trailing 7-day baseline mean."""
    series = timeline_payload.get("timeline")
    if not isinstance(series, list) or not series:
        return 1.0
    data_points = series[0].get("data") if isinstance(series[0], dict) else None
    if not isinstance(data_points, list) or len(data_points) < 4:
        return 1.0
    values = [
        float(pt["value"])
        for pt in data_points
        if isinstance(pt, dict) and isinstance(pt.get("value"), (int, float))
    ]
    if len(values) < 4:
        return 1.0
    mean = sum(values[:-1]) / len(values[:-1])
    if mean <= 1e-6:
        return 1.0
    return round(min(25.0, max(0.0, values[-1] / mean)), 1)


def parse_gdelt_hub_response(
    hub: HubGeoSpec,
    artlist_payload: dict[str, Any],
    timeline_payload: dict[str, Any],
    *,
    now: datetime | None = None,
) -> LiveWorldSignal | None:
    """Emit a port_strike signal only when trusted articles AND a >2.5σ volume spike align."""
    current = now or datetime.now(UTC)
    articles = artlist_payload.get("articles")
    if not isinstance(articles, list) or not articles:
        return None

    zscore = _compute_timeline_zscore(timeline_payload)
    if zscore < SPIKE_ZSCORE_THRESHOLD:
        return None

    trusted = [
        a
        for a in articles
        if isinstance(a, dict)
        and isinstance(a.get("url"), str)
        and _extract_domain(a["url"]) in TRUSTED_NEWS_DOMAINS
    ]
    if not trusted:
        return None

    lead = trusted[0]
    article_url = str(lead["url"])
    article_title = str(lead.get("title") or f"Port disruption reported near {hub.name}").strip()
    severity = round(min(1.0, max(0.45, 0.45 + 0.12 * (zscore - SPIKE_ZSCORE_THRESHOLD))), 3)

    ratio = _compute_baseline_ratio(timeline_payload)
    return LiveWorldSignal(
        signal_id=make_signal_id("gdelt", f"{hub.warehouse_id}-strike"),
        source="gdelt",
        hazard_type="port_strike",
        title=f"{hub.name}: {article_title[:165]}",
        severity=severity,
        lat=hub.lat,
        lon=hub.lon,
        blast_radius_km=200.0,
        affected_chokepoint_id=None,
        observed_at=current,
        expires_at=current + timedelta(hours=48),
        source_url=article_url,
        raw_metrics={
            "warehouse_id": hub.warehouse_id,
            "timeline_zscore": round(zscore, 2),
            "baseline_ratio": f"{ratio:.1f}x 7d avg",
            "trusted_article_count": len(trusted),
            "lead_domain": _extract_domain(article_url),
        },
    )


async def fetch_gdelt_signals(
    client: httpx.AsyncClient,
    *,
    now: datetime | None = None,
) -> list[LiveWorldSignal]:
    """Query GDELT 2.0 DOC API for verified port strike / blockage clusters near hubs."""
    signals: list[LiveWorldSignal] = []
    for hub in HUB_GEO.values():
        port_clause = " OR ".join(f'"{term}"' for term in hub.port_query_terms)
        query = f'({port_clause}) ("strike" OR "blockage" OR "shutdown" OR "congestion")'
        artlist = await fetch_json_with_retry(
            client,
            GDELT_DOC_URL,
            params={
                "query": query,
                "mode": "artlist",
                "format": "json",
                "timespan": "24h",
                "maxrecords": 15,
            },
        )
        timeline = await fetch_json_with_retry(
            client,
            GDELT_DOC_URL,
            params={
                "query": query,
                "mode": "timelinevol",
                "format": "json",
                "timespan": "7d",
            },
        )
        if isinstance(artlist, dict) and isinstance(timeline, dict):
            sig = parse_gdelt_hub_response(hub, artlist, timeline, now=now)
            if sig is not None:
                signals.append(sig)
    return signals
