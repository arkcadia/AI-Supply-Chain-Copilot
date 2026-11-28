# Warehouse Capacity Management & Overflow Policy

## Capacity Utilization Thresholds (`capacity_utilization_pct`)
- **Normal (< 75%):** Standard inbound receiving dock allocation (**Savannah Atlantic Hub** 72.5%, **Tokyo Bay Fulfillment** 66.4%).
- **Elevated (75% – 84.9%):** Prioritize Tier-1 supplier unloading slots (**Hamburg Port Distribution** 76.8%).
- **Critical (>= 85%):** Trigger automatic overflow balancing (**Los Angeles Gateway DC** 91.6%, **Singapore Strait Logistics** 88.2%, **Rotterdam EuroHub** 85.4%).

## Overflow Routing Pairs
- **US Corridor:** Divert excess inbound volume from **Los Angeles Gateway DC** (`WH-003`) to **Savannah Atlantic Hub** (`WH-004`).
- **EU Corridor:** Balance overflow from **Rotterdam EuroHub** (`WH-001`) to **Hamburg Port Distribution** (`WH-002`) via **EuroTrans Road Logistics** or **NordRail Intermodal**.
- **APAC Corridor:** Shift staging inventory from **Singapore Strait Logistics** (`WH-005`) to **Tokyo Bay Fulfillment** (`WH-006`).
