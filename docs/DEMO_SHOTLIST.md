# Control Tower Demo Capture Shot-List (30–45s)

Use this shot-list to record `docs/images/demo-walkthrough.gif` (or MP4/WebM) for the top of `README.md`.

## Recommended Setup
- Start locally with `make dev` (`http://localhost:5173`) or open the live deployment (`https://ai-supply-chain-copilot.vercel.app`).
- Record at `1440×900` (2× retina, 15–20 fps for GIF or 30 fps for MP4).

## Shot-List (~38s total)
1. **0:00–0:08 — Control Tower Overview & Hub Cross-Filter:**
   - Show the KPI ribbon, offline `d3-geo` corridor map, and exception queue.
   - Click a congested hub (e.g., `WH-003 Los Angeles Gateway DC`) to cross-filter inbound arcs and table rows.
2. **0:08–0:16 — Entity Inspector, TreeSHAP & Stress-Test:**
   - Click a critical shipment row to open the right-hand Entity Inspector.
   - Hover the top-5 TreeSHAP drivers, nudge a Stress-Test slider, and show the live `/api/v1/predict` risk update.
3. **0:16–0:24 — Reroute Simulation & Persistent Approval Ledger:**
   - Click **Stage Reroute** in the 3-column trade-off matrix (`POST /api/v1/proposals`).
   - Switch to the **Approvals** tab and approve the pending proposal with a reviewer note (`PATCH /api/v1/proposals/{id}`).
4. **0:24–0:32 — Disruption Replay & Live PSI Drift:**
   - Open the **Disruption Replay** selector, apply `US-West Port Strike` (`POST /api/v1/disruptions/apply`).
   - Open the **Model Health & PSI Drift** popover to show live PSI drift crossing `0.25`.
5. **0:32–0:40 — Streaming Copilot & Audit Provenance:**
   - Open the slide-over Copilot drawer and run a multi-tool question (*"Which supplier has the highest delay rate and what is our SLA escalation policy?"*).
   - Show the live SSE `Tool Trace`, verified read-only SQL, and SLA document citations.
