"""GDACS (UN / EU) keyless global disaster feed fetcher & GeoJSON parser."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from src.signals.fetchers.common import fetch_json_with_retry
from src.signals.schemas import HazardType, LiveWorldSignal, make_signal_id

GDACS_SEARCH_URL = (
    "https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH"
    "?eventlist=TC;FL;EQ;TS&alertlevel=red;orange"
)

_EVENT_TYPE_MAP: dict[str, HazardType] = {
    "TC": "cyclone",
    "FL": "flood",
    "EQ": "earthquake",
    "TS": "flood",
}

_ALERT_SEVERITY: dict[str, float] = {
    "red": 0.95,
    "orange": 0.65,
    "green": 0.30,
}

_DEFAULT_RADIUS_KM: dict[HazardType, float] = {
    "cyclone": 850.0,
    "flood": 350.0,
    "earthquake": 450.0,
    "marine_storm": 300.0,
    "port_strike": 180.0,
    "chokepoint_drop": 500.0,
}


def _parse_gdacs_datetime(raw: Any, fallback: datetime) -> datetime:
    if not raw or not isinstance(raw, str):
        return fallback
    cleaned = raw.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(cleaned)
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except ValueError:
        return fallback


def parse_gdacs_geojson(
    payload: dict[str, Any],
    *,
    now: datetime | None = None,
) -> list[LiveWorldSignal]:
    """Normalize a GDACS GeoJSON FeatureCollection into canonical LiveWorldSignals."""
    current = now or datetime.now(UTC)
    features = payload.get("features")
    if not isinstance(features, list):
        return []

    signals: list[LiveWorldSignal] = []
    for feat in features:
        if not isinstance(feat, dict):
            continue
        props = feat.get("properties") or {}
        geom = feat.get("geometry") or {}
        coords = geom.get("coordinates")
        if not isinstance(coords, list) or len(coords) < 2:
            continue

        try:
            lon = float(coords[0])
            lat = float(coords[1])
        except (TypeError, ValueError):
            continue
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            continue

        raw_type = str(props.get("eventtype") or "").upper()
        hazard = _EVENT_TYPE_MAP.get(raw_type)
        if hazard is None:
            continue

        alert_level = str(props.get("alertlevel") or "").lower()
        if alert_level not in ("red", "orange"):
            continue

        severity = _ALERT_SEVERITY[alert_level]
        event_id = str(props.get("eventid") or props.get("episodeid") or f"{raw_type}-{lat:.2f}")
        title = str(props.get("name") or props.get("htmldescription") or f"GDACS {raw_type} Alert")
        title = title.strip()[:220]

        observed = _parse_gdacs_datetime(
            props.get("fromdate") or props.get("datemodified"),
            current,
        )
        # Keep active alerts valid for 72h past observation (or 48h from now if ongoing)
        expires = max(observed + timedelta(hours=72), current + timedelta(hours=36))

        url_block = props.get("url")
        report_url = None
        if isinstance(url_block, dict):
            report_url = url_block.get("report") or url_block.get("details")
        elif isinstance(url_block, str) and url_block.startswith("http"):
            report_url = url_block
        if not report_url:
            report_url = (
                f"https://www.gdacs.org/report.aspx?eventtype={raw_type}&eventid={event_id}"
            )

        raw_metrics: dict[str, float | str] = {
            "alert_level": alert_level.upper(),
            "event_type": raw_type,
            "attribution": "GDACS (UN/EU)",
        }
        if props.get("country"):
            raw_metrics["country"] = str(props["country"])
        if isinstance(props.get("alertscore"), (int, float)):
            raw_metrics["alert_score"] = round(float(props["alertscore"]), 2)

        signals.append(
            LiveWorldSignal(
                signal_id=make_signal_id("gdacs", f"{raw_type}-{event_id}"),
                source="gdacs",
                hazard_type=hazard,
                title=title,
                severity=severity,
                lat=lat,
                lon=lon,
                blast_radius_km=_DEFAULT_RADIUS_KM[hazard],
                affected_chokepoint_id=None,
                observed_at=observed,
                expires_at=expires,
                source_url=report_url,
                raw_metrics=raw_metrics,
            )
        )

    return signals


async def fetch_gdacs_signals(
    client: httpx.AsyncClient,
    *,
    now: datetime | None = None,
) -> list[LiveWorldSignal]:
    """Fetch active Orange/Red tropical cyclones, floods, earthquakes, and tsunamis from GDACS."""
    payload = await fetch_json_with_retry(client, GDACS_SEARCH_URL)
    if not isinstance(payload, dict):
        return []
    return parse_gdacs_geojson(payload, now=now)
