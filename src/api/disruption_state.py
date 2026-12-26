"""Non-destructive in-memory disruption scenario presets and Live World overlay state."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from src.signals.overlay import LiveWorldOverlay
from src.signals.schemas import LiveWorldSignal

LIVE_WORLD_PRESET_ID = "live_world"
DisruptionMode = Literal["baseline", "preset", "live_world"]


@dataclass(frozen=True)
class DisruptionPreset:
    """Declarative shock specification applied non-destructively over live telemetry."""

    preset_id: str
    name: str
    severity: str
    description: str
    port_congestion_delta: float = 0.0
    weather_risk_delta: float = 0.0
    warehouse_util_delta: float = 0.0
    target_countries: tuple[str, ...] = ()
    target_warehouses: tuple[str, ...] = ()
    target_modes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "preset_id": self.preset_id,
            "name": self.name,
            "severity": self.severity,
            "description": self.description,
            "port_congestion_delta": self.port_congestion_delta,
            "weather_risk_delta": self.weather_risk_delta,
            "warehouse_util_delta": self.warehouse_util_delta,
            "target_countries": list(self.target_countries),
            "target_warehouses": list(self.target_warehouses),
            "target_modes": list(self.target_modes),
        }


DISRUPTION_PRESETS: dict[str, DisruptionPreset] = {
    "east_asia_typhoon": DisruptionPreset(
        preset_id="east_asia_typhoon",
        name="East Asia Typhoon Surge",
        severity="high",
        description=(
            "Severe Pacific storm cell elevating weather risk (+0.32) and port congestion (+0.22) "
            "across East Asia origin corridors and APAC hubs."
        ),
        port_congestion_delta=0.22,
        weather_risk_delta=0.32,
        warehouse_util_delta=6.0,
        target_countries=("China", "Japan", "South Korea", "Taiwan", "Vietnam"),
        target_warehouses=("WH-005", "WH-006"),
    ),
    "us_west_port_strike": DisruptionPreset(
        preset_id="us_west_port_strike",
        name="US-West Port Labor Disruption",
        severity="critical",
        description=(
            "Terminal slowdown at Los Angeles Gateway DC (WH-003) adding +0.38 port congestion "
            "and +10% hub utilization across inbound lanes."
        ),
        port_congestion_delta=0.38,
        weather_risk_delta=0.0,
        warehouse_util_delta=10.0,
        target_warehouses=("WH-003",),
    ),
    "red_sea_reroute": DisruptionPreset(
        preset_id="red_sea_reroute",
        name="Maritime Corridor Chokepoint",
        severity="high",
        description=(
            "Vessel diversions affecting Sea freight lanes (+0.26 port congestion, +0.10 weather) "
            "and Europe/Singapore gateway hubs."
        ),
        port_congestion_delta=0.26,
        weather_risk_delta=0.10,
        warehouse_util_delta=5.0,
        target_modes=("Sea",),
        target_warehouses=("WH-001", "WH-002", "WH-005"),
    ),
    "peak_season_surge": DisruptionPreset(
        preset_id="peak_season_surge",
        name="Q4 Peak Capacity Crunch",
        severity="critical",
        description=(
            "Network-wide volume spike raising port congestion (+0.18), weather exposure (+0.10), "
            "and warehouse utilization (+11%) across all corridors."
        ),
        port_congestion_delta=0.18,
        weather_risk_delta=0.10,
        warehouse_util_delta=11.0,
    ),
}


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class DisruptionManager:
    """Tracks the active scenario overlay (static preset or Live World) without mutating the DB."""

    def __init__(self) -> None:
        self._mode: DisruptionMode = "baseline"
        self._active_id: str | None = None
        self._activated_at_utc: str | None = None
        self._live_overlay = LiveWorldOverlay()
        self._live_freshness: str = "EMPTY"

    @property
    def mode(self) -> DisruptionMode:
        return self._mode

    @property
    def live_signals(self) -> list[LiveWorldSignal]:
        return self._live_overlay.signals

    @property
    def active_preset(self) -> DisruptionPreset | None:
        if self._mode == "live_world":
            count = len(self._live_overlay.signals)
            return DisruptionPreset(
                preset_id=LIVE_WORLD_PRESET_ID,
                name="Live World Mode",
                severity="high" if count > 0 else "low",
                description=(
                    f"Real-world GDACS, Open-Meteo Marine, GDELT & IMF PortWatch telemetry "
                    f"({count} active signals · {self._live_freshness})."
                ),
            )
        if self._active_id is None:
            return None
        return DISRUPTION_PRESETS.get(self._active_id)

    def apply_preset(self, preset_id: str) -> dict[str, Any]:
        if preset_id not in DISRUPTION_PRESETS:
            raise KeyError(f"Unknown disruption preset '{preset_id}'.")
        self._mode = "preset"
        self._active_id = preset_id
        self._activated_at_utc = datetime.now(UTC).isoformat()
        self._live_overlay.update([])
        self._live_freshness = "EMPTY"
        return self.snapshot()

    def apply_live_world(
        self,
        signals: list[LiveWorldSignal],
        *,
        freshness: str = "CACHED",
    ) -> dict[str, Any]:
        """Activate Live World Mode projecting real-world global signals onto telemetry."""
        self._mode = "live_world"
        self._active_id = LIVE_WORLD_PRESET_ID
        self._activated_at_utc = datetime.now(UTC).isoformat()
        self._live_overlay.update(signals)
        self._live_freshness = freshness
        return self.snapshot()

    def reset(self) -> dict[str, Any]:
        self._mode = "baseline"
        self._active_id = None
        self._activated_at_utc = None
        self._live_overlay.update([])
        self._live_freshness = "EMPTY"
        return self.snapshot()

    def snapshot(self) -> dict[str, Any]:
        preset = self.active_preset
        return {
            "mode": self._mode,
            "active_preset_id": self._active_id,
            "active_preset": preset.to_dict() if preset else None,
            "activated_at_utc": self._activated_at_utc,
            "live_signal_count": len(self._live_overlay.signals),
            "live_freshness": self._live_freshness,
            "presets": [p.to_dict() for p in DISRUPTION_PRESETS.values()],
        }

    def shipment_matches(self, row: dict[str, Any], preset: DisruptionPreset) -> bool:
        has_scope = bool(preset.target_countries or preset.target_warehouses or preset.target_modes)
        if not has_scope:
            return True
        country = str(row.get("supplier_country", ""))
        warehouse_id = str(row.get("warehouse_id", ""))
        mode = str(row.get("carrier_mode", ""))
        return (
            (bool(preset.target_countries) and country in preset.target_countries)
            or (bool(preset.target_warehouses) and warehouse_id in preset.target_warehouses)
            or (bool(preset.target_modes) and mode in preset.target_modes)
        )

    def apply_to_shipment(self, row: dict[str, Any]) -> dict[str, Any]:
        if self._mode == "live_world":
            return self._live_overlay.apply_to_shipment(row)
        preset = self.active_preset
        if preset is None or not self.shipment_matches(row, preset):
            return row
        out = dict(row)
        out["port_congestion_index"] = round(
            _clamp(float(out["port_congestion_index"]) + preset.port_congestion_delta, 0.0, 1.0),
            3,
        )
        out["weather_risk_index"] = round(
            _clamp(float(out["weather_risk_index"]) + preset.weather_risk_delta, 0.0, 1.0),
            3,
        )
        if "warehouse_capacity_utilization_pct" in out:
            out["warehouse_capacity_utilization_pct"] = round(
                _clamp(
                    float(out["warehouse_capacity_utilization_pct"]) + preset.warehouse_util_delta,
                    0.0,
                    100.0,
                ),
                1,
            )
        return out

    def apply_to_warehouse(self, row: dict[str, Any]) -> dict[str, Any]:
        if self._mode == "live_world":
            return self._live_overlay.apply_to_warehouse(row)
        preset = self.active_preset
        if preset is None:
            return row
        wh_id = str(row.get("warehouse_id", ""))
        if preset.target_warehouses and wh_id not in preset.target_warehouses:
            return row
        out = dict(row)
        out["capacity_utilization_pct"] = round(
            _clamp(
                float(out["capacity_utilization_pct"]) + preset.warehouse_util_delta,
                0.0,
                100.0,
            ),
            1,
        )
        out["avg_port_congestion"] = round(
            _clamp(
                float(out["avg_port_congestion"]) + preset.port_congestion_delta * 0.75,
                0.0,
                1.0,
            ),
            3,
        )
        return out


_default_manager = DisruptionManager()


def get_disruption_manager() -> DisruptionManager:
    """Return the singleton disruption overlay manager."""
    return _default_manager
