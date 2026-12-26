"""IMF PortWatch keyless ArcGIS FeatureServer fetcher for maritime chokepoint transit drops."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from src.signals.fetchers.common import fetch_json_with_retry
from src.signals.geography import CHOKEPOINTS, ChokepointSpec
from src.signals.schemas import LiveWorldSignal, make_signal_id

PORTWATCH_ARCGIS_URL = (
    "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
    "Daily_Chokepoints_Data/FeatureServer/0/query"
)
PORTWATCH_PUBLIC_URL = "https://portwatch.imf.org/pages/chokepoints"

TRANSIT_DROP_THRESHOLD_PCT = 15.0


def _match_chokepoint(portid: str, portname: str) -> ChokepointSpec | None:
    pid_lower = portid.lower().strip()
    if pid_lower in CHOKEPOINTS:
        return CHOKEPOINTS[pid_lower]
    name_lower = portname.lower().strip()
    for spec in CHOKEPOINTS.values():
        if any(alias.lower() in name_lower for alias in spec.portwatch_names):
            return spec
    return None


def parse_portwatch_features(
    payload: dict[str, Any],
    *,
    now: datetime | None = None,
) -> list[LiveWorldSignal]:
    """Compute 7-day rolling mean vs. 90-day baseline per chokepoint and emit >15% drops."""
    current = now or datetime.now(UTC)
    features = payload.get("features")
    if not isinstance(features, list):
        return []

    by_chokepoint: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for feat in features:
        attrs = feat.get("attributes") if isinstance(feat, dict) else None
        if not isinstance(attrs, dict):
            continue
        spec = _match_chokepoint(
            str(attrs.get("portid") or ""),
            str(attrs.get("portname") or ""),
        )
        if spec is None:
            continue
        raw_total = attrs.get("n_total")
        if not isinstance(raw_total, (int, float)):
            continue
        date_key = str(attrs.get("date") or "")
        by_chokepoint[spec.chokepoint_id].append((date_key, float(raw_total)))

    signals: list[LiveWorldSignal] = []
    for cp_id, series in by_chokepoint.items():
        series.sort(key=lambda item: item[0])
        if len(series) < 14:
            continue
        baseline_slice = [val for _, val in series[-90:]]
        recent_slice = [val for _, val in series[-7:]]
        baseline_mean = sum(baseline_slice) / len(baseline_slice)
        recent_mean = sum(recent_slice) / len(recent_slice)
        if baseline_mean <= 0.0:
            continue

        drop_pct = ((baseline_mean - recent_mean) / baseline_mean) * 100.0
        if drop_pct <= TRANSIT_DROP_THRESHOLD_PCT:
            continue

        spec = CHOKEPOINTS[cp_id]
        severity = round(min(1.0, max(0.35, drop_pct / 60.0)), 3)
        signals.append(
            LiveWorldSignal(
                signal_id=make_signal_id("portwatch", f"{cp_id}-drop"),
                source="portwatch",
                hazard_type="chokepoint_drop",
                title=(
                    f"{spec.name} Transit Drop: -{drop_pct:.1f}% vs 90d baseline "
                    f"({recent_mean:.1f} vs {baseline_mean:.1f} vessels/day)"
                ),
                severity=severity,
                lat=spec.lat,
                lon=spec.lon,
                blast_radius_km=600.0,
                affected_chokepoint_id=cp_id,
                observed_at=current,
                expires_at=current + timedelta(days=9),
                source_url=PORTWATCH_PUBLIC_URL,
                raw_metrics={
                    "chokepoint_name": spec.name,
                    "transit_7d_avg": round(recent_mean, 1),
                    "transit_90d_avg": round(baseline_mean, 1),
                    "transit_drop_pct": round(drop_pct, 1),
                },
            )
        )

    return signals


async def fetch_portwatch_signals(
    client: httpx.AsyncClient,
    *,
    now: datetime | None = None,
) -> list[LiveWorldSignal]:
    """Fetch recent daily maritime transit counts for strategic chokepoints from IMF PortWatch."""
    current = now or datetime.now(UTC)
    since_str = (current - timedelta(days=105)).strftime("%Y-%m-%d")
    ids_sql = ", ".join(f"'{cp_id}'" for cp_id in CHOKEPOINTS)
    params = {
        "where": f"portid IN ({ids_sql}) AND date >= DATE '{since_str}'",
        "outFields": "portid,portname,date,n_total",
        "orderByFields": "date ASC",
        "f": "json",
        "resultRecordCount": 2000,
    }
    payload = await fetch_json_with_retry(client, PORTWATCH_ARCGIS_URL, params=params)
    if not isinstance(payload, dict):
        return []
    return parse_portwatch_features(payload, now=current)
