# Disruption Playbook — Severe Weather & Seasonal Corridors

## Risk Thresholds (`weather_risk_index`)
- **Moderate Risk (0.50 – 0.64):** Add 48-hour transit buffer to customer delivery commitments; enable moisture-barrier packaging on electronics from **Apex Precision Electronics** and **Osaka MicroSensors Corp**.
- **Severe Risk (>= 0.65):** High probability of port closures, typhoon diversions (July–August APAC), or North Atlantic/European winter storms (November–February).

## Mitigation Actions
1. Re-score all active shipments with `weather_risk_index >= 0.65` using the XGBoost delay risk model and review SHAP top contributors.
2. Shift temperature- or moisture-sensitive freight off **Pacific Horizon Maritime** (`CAR-004`) onto enclosed **NordRail Intermodal** (`CAR-008`) or **AeroSwift Express Freight** (`CAR-002`).
3. Notify downstream warehouse managers at **Hamburg Port Distribution** and **Savannah Atlantic Hub** 72 hours ahead of storm landfall to reserve staging bays.
