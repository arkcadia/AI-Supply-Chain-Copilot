"""Canonical Pydantic v2 schemas for real-world global signals and freshness telemetry."""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl

SignalSource = Literal["gdacs", "open_meteo", "gdelt", "portwatch"]
HazardType = Literal[
    "cyclone",
    "flood",
    "earthquake",
    "marine_storm",
    "port_strike",
    "chokepoint_drop",
]
FreshnessState = Literal["FRESH", "STALE", "CACHED", "EMPTY"]


def make_signal_id(source: SignalSource, external_id: str) -> str:
    """Return a deterministic 16-char signal identifier from (source, external_id)."""
    digest = hashlib.sha256(f"{source}:{external_id}".encode()).hexdigest()[:14]
    return f"SIG-{source[:2].upper()}-{digest.upper()}"


class LiveWorldSignal(BaseModel):
    """Canonical real-world signal contract shared by all four upstream feed fetchers."""

    signal_id: str = Field(..., min_length=4, max_length=64)
    source: SignalSource
    hazard_type: HazardType
    title: str = Field(..., min_length=2, max_length=240)
    severity: float = Field(..., ge=0.0, le=1.0)
    lat: float = Field(..., ge=-90.0, le=90.0)
    lon: float = Field(..., ge=-180.0, le=180.0)
    blast_radius_km: float = Field(..., gt=0.0, le=2500.0)
    affected_chokepoint_id: str | None = Field(default=None, max_length=64)
    observed_at: datetime
    expires_at: datetime
    source_url: HttpUrl
    raw_metrics: dict[str, float | str] = Field(default_factory=dict)


class SignalProvenance(BaseModel):
    """Per-shipment attribution link connecting a feature delta back to its live signal source."""

    signal_id: str
    source: SignalSource
    hazard_type: HazardType
    title: str
    severity: float = Field(..., ge=0.0, le=1.0)
    source_url: str
    feature_target: Literal[
        "weather_risk_index",
        "port_congestion_index",
        "warehouse_capacity_utilization_pct",
    ]
    delta: float
    distance_km: float | None = None


class SourceFreshness(BaseModel):
    """Per-feed ingestion watermark and degradation status."""

    source: SignalSource
    freshness: FreshnessState
    last_status: Literal["ok", "degraded", "error", "never"] = "never"
    last_success_at: str | None = None
    last_attempt_at: str | None = None
    records_ingested: int = 0
    active_signals: int = 0
    error_message: str | None = None


class LiveSignalsSnapshot(BaseModel):
    """Read-only API payload returned by GET /api/v1/signals/live."""

    overall_freshness: FreshnessState
    active_count: int = Field(ge=0)
    as_of_utc: str
    signals: list[LiveWorldSignal] = Field(default_factory=list)
    sources: list[SourceFreshness] = Field(default_factory=list)
