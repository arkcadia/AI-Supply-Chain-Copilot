"""Open-Meteo Marine + Forecast keyless sea-state & wind-gust fetcher at offshore hub anchorages."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from src.signals.fetchers.common import fetch_json_with_retry
from src.signals.geography import HUB_GEO, HubGeoSpec
from src.signals.schemas import LiveWorldSignal, make_signal_id

OPEN_METEO_MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"
OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

WAVE_STORM_THRESHOLD_M = 3.0
WIND_STORM_THRESHOLD_KMH = 55.0


def _max_non_null(values: Any) -> float:
    if not isinstance(values, list):
        return 0.0
    nums = [float(v) for v in values if isinstance(v, (int, float))]
    return max(nums) if nums else 0.0


def parse_open_meteo_hub(
    hub: HubGeoSpec,
    marine_payload: dict[str, Any],
    forecast_payload: dict[str, Any],
    *,
    now: datetime | None = None,
) -> LiveWorldSignal | None:
    """Evaluate Open-Meteo marine wave & wind-gust forecasts at a hub's offshore anchorage."""
    current = now or datetime.now(UTC)
    marine_daily = marine_payload.get("daily") or {}
    forecast_daily = forecast_payload.get("daily") or {}

    # Inspect next 48 hours (first 2 forecast days) for immediate operational risk
    wave_max = _max_non_null((marine_daily.get("wave_height_max") or [])[:2])
    swell_max = _max_non_null((marine_daily.get("swell_wave_height_max") or [])[:2])
    wind_max = _max_non_null((forecast_daily.get("wind_gusts_10m_max") or [])[:2])

    if wave_max <= WAVE_STORM_THRESHOLD_M and wind_max <= WIND_STORM_THRESHOLD_KMH:
        return None

    wave_score = max(0.0, (wave_max - WAVE_STORM_THRESHOLD_M) / 5.0)
    wind_score = max(0.0, (wind_max - WIND_STORM_THRESHOLD_KMH) / 65.0)
    severity = round(min(1.0, max(0.35, 0.45 + 0.55 * max(wave_score, wind_score))), 3)

    source_url = (
        f"{OPEN_METEO_MARINE_URL}?latitude={hub.anchorage_lat}&longitude={hub.anchorage_lon}"
        "&daily=wave_height_max,swell_wave_height_max"
    )
    title = (
        f"Offshore Marine Storm — {hub.name} "
        f"(waves {wave_max:.1f}m, gusts {wind_max:.0f} km/h)"
    )

    return LiveWorldSignal(
        signal_id=make_signal_id("open_meteo", f"{hub.warehouse_id}-marine"),
        source="open_meteo",
        hazard_type="marine_storm",
        title=title,
        severity=severity,
        lat=hub.anchorage_lat,
        lon=hub.anchorage_lon,
        blast_radius_km=320.0,
        affected_chokepoint_id=None,
        observed_at=current,
        expires_at=current + timedelta(hours=24),
        source_url=source_url,
        raw_metrics={
            "warehouse_id": hub.warehouse_id,
            "wave_height_m": round(wave_max, 2),
            "swell_height_m": round(swell_max, 2),
            "wind_gust_kmh": round(wind_max, 1),
        },
    )


async def fetch_open_meteo_signals(
    client: httpx.AsyncClient,
    *,
    now: datetime | None = None,
) -> list[LiveWorldSignal]:
    """Fetch offshore wave heights & wind gusts for all 6 hubs via Open-Meteo."""
    signals: list[LiveWorldSignal] = []
    for hub in HUB_GEO.values():
        marine_params = {
            "latitude": hub.anchorage_lat,
            "longitude": hub.anchorage_lon,
            "daily": "wave_height_max,swell_wave_height_max",
            "forecast_days": 3,
            "timezone": "UTC",
        }
        wind_params = {
            "latitude": hub.anchorage_lat,
            "longitude": hub.anchorage_lon,
            "daily": "wind_gusts_10m_max",
            "forecast_days": 3,
            "timezone": "UTC",
        }
        marine_json = await fetch_json_with_retry(
            client, OPEN_METEO_MARINE_URL, params=marine_params
        )
        wind_json = await fetch_json_with_retry(
            client, OPEN_METEO_FORECAST_URL, params=wind_params
        )
        if isinstance(marine_json, dict) and isinstance(wind_json, dict):
            sig = parse_open_meteo_hub(hub, marine_json, wind_json, now=now)
            if sig is not None:
                signals.append(sig)
    return signals
