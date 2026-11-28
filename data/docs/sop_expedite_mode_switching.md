# Expedite & Intermodal Mode-Switching SOP

## Carrier Comparison & Use Cases
- **Air:** **SkyBridge Air Cargo** (`CAR-001`), **AeroSwift Express Freight** (`CAR-002`) — critical stockout prevention, high-value electronics, delay risk >= 0.70.
- **Rail:** **TransEurasia Rail Cargo** (`CAR-007`), **NordRail Intermodal** (`CAR-008`) — cost-balanced Sea-to-Rail shift on APAC-EU and intra-EU lanes.
- **Road:** **EuroTrans Road Logistics** (`CAR-005`), **Continental Freightways** (`CAR-006`) — regional distribution under 3,500 km (EU and North America).

## Cost-Delta Approval Thresholds
When running a What-If Scenario simulation (`simulate_scenario`) to switch carriers or modes:
1. **Incremental cost <= $5,000:** Auto-approved by Supply Chain Operations if delay probability drops by at least **20 percentage points**.
2. **Incremental cost $5,001 – $15,000:** Requires **Regional Operations Manager** approval and documented customer SLA exposure.
3. **Incremental cost > $15,000:** Requires **VP of Supply Chain** approval; consider partial Air split-shipment instead of full load conversion.
