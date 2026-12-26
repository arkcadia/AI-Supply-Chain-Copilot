"""Deterministic LiveWorldOverlay feature-delta engine with per-shipment provenance."""

from __future__ import annotations

from typing import Any

from src.signals.geography import (
    COUNTRY_COORDS_LAT_LON,
    HUB_GEO,
    HUB_NAME_TO_ID,
    corridor_chokepoints,
    distance_decay,
    haversine_km,
)
from src.signals.schemas import LiveWorldSignal, SignalProvenance


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _resolve_hub_id(row: dict[str, Any]) -> str | None:
    wh_id = row.get("warehouse_id")
    if wh_id and str(wh_id) in HUB_GEO:
        return str(wh_id)
    wh_name = row.get("warehouse_name") or row.get("name")
    if wh_name and str(wh_name) in HUB_NAME_TO_ID:
        return HUB_NAME_TO_ID[str(wh_name)]
    return None


def apply_live_signals_to_shipment(
    row: dict[str, Any],
    signals: list[LiveWorldSignal],
) -> dict[str, Any]:
    """Project active real-world signals onto a shipment's ML features with provenance."""
    if not signals:
        return row

    wh_id = _resolve_hub_id(row)
    hub = HUB_GEO.get(wh_id) if wh_id else None
    country = str(row.get("supplier_country") or "")
    origin_coords = COUNTRY_COORDS_LAT_LON.get(country)
    mode = str(row.get("carrier_mode") or "")
    chokepoints = set(corridor_chokepoints(country, wh_id))

    wx_delta_total = 0.0
    port_delta_total = 0.0
    util_delta_total = 0.0
    provenance: list[dict[str, Any]] = []

    for sig in signals:
        if sig.source == "open_meteo" and sig.hazard_type == "marine_storm":
            if hub is None:
                continue
            dist = haversine_km(hub.anchorage_lat, hub.anchorage_lon, sig.lat, sig.lon)
            weight = distance_decay(dist, sig.blast_radius_km)
            if weight <= 0.0:
                continue
            wave_m = float(sig.raw_metrics.get("wave_height_m", 0.0) or 0.0)
            wind_kmh = float(sig.raw_metrics.get("wind_gust_kmh", 0.0) or 0.0)
            if wave_m <= 3.0 and wind_kmh <= 55.0:
                continue
            wave_factor = max(0.0, (wave_m - 3.0) / 5.0)
            wind_factor = max(0.0, (wind_kmh - 55.0) / 65.0)
            delta = round(min(0.42, (0.14 + 0.28 * max(wave_factor, wind_factor)) * weight), 3)
            if delta > 0.0:
                wx_delta_total += delta
                provenance.append(
                    SignalProvenance(
                        signal_id=sig.signal_id,
                        source=sig.source,
                        hazard_type=sig.hazard_type,
                        title=sig.title,
                        severity=sig.severity,
                        source_url=str(sig.source_url),
                        feature_target="weather_risk_index",
                        delta=delta,
                        distance_km=round(dist, 1),
                    ).model_dump()
                )

        elif sig.source == "gdacs" and sig.hazard_type in ("cyclone", "flood", "earthquake"):
            # Measure closest distance to either destination hub or supplier origin
            candidates: list[float] = []
            if hub is not None:
                candidates.append(haversine_km(hub.lat, hub.lon, sig.lat, sig.lon))
            if origin_coords is not None:
                candidates.append(
                    haversine_km(origin_coords[0], origin_coords[1], sig.lat, sig.lon)
                )
            if not candidates:
                continue
            min_dist = min(candidates)
            weight = distance_decay(min_dist, sig.blast_radius_km)
            if weight <= 0.0:
                continue
            wx_delta = round(0.36 * sig.severity * weight, 3)
            port_delta = round(0.28 * sig.severity * weight, 3)
            if wx_delta > 0.0:
                wx_delta_total += wx_delta
                provenance.append(
                    SignalProvenance(
                        signal_id=sig.signal_id,
                        source=sig.source,
                        hazard_type=sig.hazard_type,
                        title=sig.title,
                        severity=sig.severity,
                        source_url=str(sig.source_url),
                        feature_target="weather_risk_index",
                        delta=wx_delta,
                        distance_km=round(min_dist, 1),
                    ).model_dump()
                )
            if port_delta > 0.0:
                port_delta_total += port_delta
                provenance.append(
                    SignalProvenance(
                        signal_id=sig.signal_id,
                        source=sig.source,
                        hazard_type=sig.hazard_type,
                        title=sig.title,
                        severity=sig.severity,
                        source_url=str(sig.source_url),
                        feature_target="port_congestion_index",
                        delta=port_delta,
                        distance_km=round(min_dist, 1),
                    ).model_dump()
                )

        elif sig.source == "portwatch" and sig.hazard_type == "chokepoint_drop":
            if mode != "Sea" or not sig.affected_chokepoint_id:
                continue
            if sig.affected_chokepoint_id not in chokepoints:
                continue
            drop_pct = float(sig.raw_metrics.get("transit_drop_pct", 0.0) or 0.0)
            if drop_pct < 15.0 and sig.severity < 0.3:
                continue
            port_delta = round(min(0.38, 0.16 + 0.24 * sig.severity), 3)
            port_delta_total += port_delta
            provenance.append(
                SignalProvenance(
                    signal_id=sig.signal_id,
                    source=sig.source,
                    hazard_type=sig.hazard_type,
                    title=sig.title,
                    severity=sig.severity,
                    source_url=str(sig.source_url),
                    feature_target="port_congestion_index",
                    delta=port_delta,
                    distance_km=None,
                ).model_dump()
            )

        elif sig.source == "gdelt" and sig.hazard_type == "port_strike":
            if hub is None:
                continue
            dist = haversine_km(hub.lat, hub.lon, sig.lat, sig.lon)
            weight = distance_decay(dist, sig.blast_radius_km)
            if weight <= 0.0:
                continue
            port_delta = round(0.34 * sig.severity * weight, 3)
            util_delta = round(11.0 * sig.severity * weight, 1)
            if port_delta > 0.0:
                port_delta_total += port_delta
                provenance.append(
                    SignalProvenance(
                        signal_id=sig.signal_id,
                        source=sig.source,
                        hazard_type=sig.hazard_type,
                        title=sig.title,
                        severity=sig.severity,
                        source_url=str(sig.source_url),
                        feature_target="port_congestion_index",
                        delta=port_delta,
                        distance_km=round(dist, 1),
                    ).model_dump()
                )
            if util_delta > 0.0:
                util_delta_total += util_delta

    if (
        not provenance
        and wx_delta_total == 0.0
        and port_delta_total == 0.0
        and util_delta_total == 0.0
    ):
        return row

    out = dict(row)
    out["weather_risk_index"] = round(
        _clamp(float(out["weather_risk_index"]) + wx_delta_total, 0.0, 1.0),
        3,
    )
    out["port_congestion_index"] = round(
        _clamp(float(out["port_congestion_index"]) + port_delta_total, 0.0, 1.0),
        3,
    )
    if "warehouse_capacity_utilization_pct" in out and util_delta_total > 0.0:
        out["warehouse_capacity_utilization_pct"] = round(
            _clamp(float(out["warehouse_capacity_utilization_pct"]) + util_delta_total, 0.0, 100.0),
            1,
        )

    # Deduplicate by (signal_id, feature_target) and keep highest-impact links first
    provenance.sort(key=lambda item: (-abs(float(item["delta"])), str(item["signal_id"])))
    out["live_signal_provenance"] = provenance[:6]
    return out


def apply_live_signals_to_warehouse(
    row: dict[str, Any],
    signals: list[LiveWorldSignal],
) -> dict[str, Any]:
    """Project active real-world signals onto destination warehouse hub telemetry."""
    if not signals:
        return row

    wh_id = _resolve_hub_id(row)
    hub = HUB_GEO.get(wh_id) if wh_id else None
    if hub is None:
        return row

    port_delta_total = 0.0
    util_delta_total = 0.0

    for sig in signals:
        if sig.source == "gdelt" and sig.hazard_type == "port_strike":
            dist = haversine_km(hub.lat, hub.lon, sig.lat, sig.lon)
            weight = distance_decay(dist, sig.blast_radius_km)
            if weight > 0.0:
                port_delta_total += 0.30 * sig.severity * weight
                util_delta_total += 11.0 * sig.severity * weight
        elif sig.source == "gdacs":
            dist = haversine_km(hub.lat, hub.lon, sig.lat, sig.lon)
            weight = distance_decay(dist, sig.blast_radius_km)
            if weight > 0.0:
                port_delta_total += 0.22 * sig.severity * weight
                util_delta_total += 6.0 * sig.severity * weight
        elif sig.source == "open_meteo" and sig.hazard_type == "marine_storm":
            dist = haversine_km(hub.anchorage_lat, hub.anchorage_lon, sig.lat, sig.lon)
            weight = distance_decay(dist, sig.blast_radius_km)
            if weight > 0.0:
                port_delta_total += 0.14 * sig.severity * weight
                util_delta_total += 3.5 * sig.severity * weight

    if port_delta_total == 0.0 and util_delta_total == 0.0:
        return row

    out = dict(row)
    out["capacity_utilization_pct"] = round(
        _clamp(float(out["capacity_utilization_pct"]) + util_delta_total, 0.0, 100.0),
        1,
    )
    out["avg_port_congestion"] = round(
        _clamp(float(out["avg_port_congestion"]) + port_delta_total, 0.0, 1.0),
        3,
    )
    return out


class LiveWorldOverlay:
    """Stateful non-destructive wrapper applying a snapshot of LiveWorldSignals."""

    def __init__(self, signals: list[LiveWorldSignal] | None = None) -> None:
        self._signals: list[LiveWorldSignal] = list(signals or [])

    @property
    def signals(self) -> list[LiveWorldSignal]:
        return list(self._signals)

    def update(self, signals: list[LiveWorldSignal]) -> None:
        self._signals = list(signals)

    def apply_to_shipment(self, row: dict[str, Any]) -> dict[str, Any]:
        return apply_live_signals_to_shipment(row, self._signals)

    def apply_to_warehouse(self, row: dict[str, Any]) -> dict[str, Any]:
        return apply_live_signals_to_warehouse(row, self._signals)
