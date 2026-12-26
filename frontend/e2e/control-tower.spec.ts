import { expect, test, type Page } from '@playwright/test';

const MOCK_SHIPMENTS = [
  {
    shipment_id: 'SHP-00055',
    order_date: '2026-11-18',
    weight_kg: 1800,
    shipping_cost_usd: 2950,
    distance_km: 11200,
    weather_risk_index: 0.72,
    port_congestion_index: 0.88,
    is_delayed: true,
    supplier_id: 'SUP-002',
    supplier_name: 'Shenzhen Volta Components',
    supplier_country: 'China',
    supplier_reliability_score: 0.74,
    supplier_avg_lead_time_days: 14,
    supplier_tier: 'Tier-1',
    carrier_id: 'CAR-003',
    carrier_name: 'MaerskLine Ocean Freight',
    carrier_mode: 'Sea',
    carrier_base_cost_per_kg: 0.85,
    carrier_on_time_rate: 0.74,
    warehouse_id: 'WH-003',
    warehouse_name: 'Los Angeles Gateway DC',
    warehouse_region: 'US-West',
    warehouse_capacity_utilization_pct: 91.6,
  },
  {
    shipment_id: 'SHP-00064',
    order_date: '2026-11-20',
    weight_kg: 1400,
    shipping_cost_usd: 1820,
    distance_km: 9800,
    weather_risk_index: 0.44,
    port_congestion_index: 0.62,
    is_delayed: false,
    supplier_id: 'SUP-004',
    supplier_name: 'Santos BioMaterials Ltda',
    supplier_country: 'Brazil',
    supplier_reliability_score: 0.85,
    supplier_avg_lead_time_days: 11,
    supplier_tier: 'Tier-2',
    carrier_id: 'CAR-003',
    carrier_name: 'MaerskLine Ocean Freight',
    carrier_mode: 'Sea',
    carrier_base_cost_per_kg: 0.85,
    carrier_on_time_rate: 0.74,
    warehouse_id: 'WH-001',
    warehouse_name: 'Rotterdam EuroHub',
    warehouse_region: 'EU-West',
    warehouse_capacity_utilization_pct: 85.4,
  },
];

const MOCK_CARRIERS = [
  {
    carrier_id: 'CAR-001',
    name: 'SkyBridge Air Cargo',
    mode: 'Air',
    base_cost_per_kg: 6.4,
    on_time_rate: 0.94,
  },
  {
    carrier_id: 'CAR-003',
    name: 'MaerskLine Ocean Freight',
    mode: 'Sea',
    base_cost_per_kg: 0.85,
    on_time_rate: 0.74,
  },
];

const MOCK_WAREHOUSES = [
  {
    warehouse_id: 'WH-003',
    name: 'Los Angeles Gateway DC',
    region: 'US-West',
    capacity_utilization_pct: 91.6,
    total_shipments: 427,
    delayed_shipments: 222,
    avg_port_congestion: 0.53,
  },
  {
    warehouse_id: 'WH-001',
    name: 'Rotterdam EuroHub',
    region: 'EU-West',
    capacity_utilization_pct: 85.4,
    total_shipments: 414,
    delayed_shipments: 180,
    avg_port_congestion: 0.48,
  },
];

async function mockControlTowerApi(page: Page) {
  const proposals: Array<Record<string, unknown>> = [];
  let activeDisruptionId: string | null = null;
  const presets = [
    {
      preset_id: 'peak_season_surge',
      name: 'Q4 Peak Capacity Crunch',
      severity: 'critical',
      description: 'Network-wide volume spike raising port congestion (+0.18) and hub utilization (+11%).',
      port_congestion_delta: 0.18,
      weather_risk_delta: 0.1,
      warehouse_util_delta: 11,
      target_countries: [],
      target_warehouses: [],
      target_modes: [],
    },
  ];

  const MOCK_LIVE_SIGNALS = {
    overall_freshness: 'CACHED',
    active_count: 2,
    as_of_utc: '2026-04-12T12:00:00+00:00',
    signals: [
      {
        signal_id: 'gdacs-tc-1001124',
        source: 'gdacs',
        hazard_type: 'cyclone',
        title: 'Tropical Cyclone Krathon (East China Sea Approach)',
        severity: 0.95,
        lat: 24.6,
        lon: 122.4,
        blast_radius_km: 850,
        affected_chokepoint_id: null,
        observed_at: '2026-04-12T06:00:00+00:00',
        expires_at: '2026-05-12T06:00:00+00:00',
        source_url: 'https://www.gdacs.org/report.aspx?eventtype=TC&eventid=1001124',
        raw_metrics: { alert_level: 'RED' },
      },
      {
        signal_id: 'gdelt-wh003-strike',
        source: 'gdelt',
        hazard_type: 'port_strike',
        title: 'Los Angeles Gateway DC: Port of Los Angeles terminal labor slowdown',
        severity: 0.92,
        lat: 33.7701,
        lon: -118.2437,
        blast_radius_km: 200,
        affected_chokepoint_id: null,
        observed_at: '2026-04-12T09:45:00+00:00',
        expires_at: '2026-05-12T09:45:00+00:00',
        source_url: 'https://www.reuters.com/world/us/port-los-angeles-terminal-slowdown/',
        raw_metrics: { timeline_zscore: 12.4 },
      },
    ],
    sources: [
      {
        source: 'gdacs',
        freshness: 'CACHED',
        last_status: 'degraded',
        last_success_at: '2026-04-12T12:00:00+00:00',
        last_attempt_at: '2026-04-12T12:00:00+00:00',
        records_ingested: 1,
        active_signals: 1,
        error_message: null,
      },
      {
        source: 'gdelt',
        freshness: 'CACHED',
        last_status: 'degraded',
        last_success_at: '2026-04-12T12:00:00+00:00',
        last_attempt_at: '2026-04-12T12:00:00+00:00',
        records_ingested: 1,
        active_signals: 1,
        error_message: null,
      },
    ],
  };

  await page.route('**/api/v1/signals/live**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_LIVE_SIGNALS),
    });
  });

  await page.route('**/api/v1/disruptions**', async (route) => {
    const url = route.request().url();
    if (url.endsWith('/apply')) {
      const body = route.request().postDataJSON() as { preset_id: string };
      activeDisruptionId = body.preset_id;
    } else if (url.endsWith('/reset')) {
      activeDisruptionId = null;
    }
    const isLiveWorld = activeDisruptionId === 'live_world';
    const active = isLiveWorld
      ? {
          preset_id: 'live_world',
          name: 'Live World Mode',
          severity: 'high',
          description:
            'Real-world GDACS, Open-Meteo Marine, GDELT & IMF PortWatch telemetry (2 active signals · CACHED).',
          port_congestion_delta: 0,
          weather_risk_delta: 0,
          warehouse_util_delta: 0,
          target_countries: [],
          target_warehouses: [],
          target_modes: [],
        }
      : presets.find((p) => p.preset_id === activeDisruptionId) ?? null;
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        mode: isLiveWorld ? 'live_world' : active ? 'preset' : 'baseline',
        active_preset_id: activeDisruptionId,
        active_preset: active,
        activated_at_utc: active ? '2026-12-13T12:00:00+00:00' : null,
        live_signal_count: isLiveWorld ? 2 : 0,
        live_freshness: isLiveWorld ? 'CACHED' : 'EMPTY',
        presets,
      }),
    });
  });

  await page.route('**/api/v1/model/health', async (route) => {
    const shocked = activeDisruptionId !== null;
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        model_version: 'e2e-v1',
        trained_at_utc: '2026-12-13T00:00:00+00:00',
        sample_size: 2500,
        active_disruption_id: activeDisruptionId,
        overall_status: shocked ? 'drift_detected' : 'nominal',
        max_psi: shocked ? 0.312 : 0.0,
        metrics: { roc_auc: 0.908, brier_score: 0.115 },
        features: [
          {
            feature: 'port_congestion_index',
            label: 'Port Congestion',
            psi: shocked ? 0.312 : 0.0,
            status: shocked ? 'drift_detected' : 'nominal',
            baseline_mean: 0.48,
            live_mean: shocked ? 0.66 : 0.48,
          },
        ],
      }),
    });
  });

  await page.route('**/health?*', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        status: 'ok',
        service: 'AI Supply Chain Copilot',
        version: '0.1.0',
        environment: 'e2e',
        llm_provider: 'ollama',
        llm_model: 'llama3.1:8b',
        database_connected: true,
      }),
    });
  });

  await page.route('**/api/v1/model/info', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        model_version: 'e2e-v1',
        feature_columns: ['port_congestion_index', 'weather_risk_index'],
        metrics: { roc_auc: 0.91, brier_score: 0.115 },
      }),
    });
  });

  await page.route('**/api/v1/shipments**', async (route) => {
    const payload =
      activeDisruptionId === 'live_world'
        ? MOCK_SHIPMENTS.map((s) =>
            s.shipment_id === 'SHP-00055'
              ? {
                  ...s,
                  weather_risk_index: 0.96,
                  live_signal_provenance: [
                    {
                      signal_id: 'gdacs-tc-1001124',
                      source: 'gdacs',
                      hazard_type: 'cyclone',
                      title: 'Tropical Cyclone Krathon (East China Sea Approach)',
                      severity: 0.95,
                      source_url: 'https://www.gdacs.org/report.aspx?eventtype=TC&eventid=1001124',
                      feature_target: 'weather_risk_index',
                      delta: 0.24,
                      distance_km: 195.2,
                    },
                  ],
                }
              : s
          )
        : MOCK_SHIPMENTS;
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(payload),
    });
  });

  await page.route('**/api/v1/carriers', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_CARRIERS),
    });
  });

  await page.route('**/api/v1/warehouses', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_WAREHOUSES),
    });
  });

  await page.route('**/api/v1/predict', async (route) => {
    const body = route.request().postDataJSON() as { port_congestion_index?: number };
    const lowCongestion = (body?.port_congestion_index ?? 0.88) < 0.3;
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        delay_probability: lowCongestion ? 0.22 : 0.86,
        predicted_delayed: !lowCongestion,
        risk_tier: lowCongestion ? 'low' : 'high',
        base_value: 0.12,
        top_shap_factors: [
          {
            feature: 'port_congestion_index',
            feature_value: body?.port_congestion_index ?? 0.88,
            shap_value: lowCongestion ? -0.65 : 1.18,
            direction: lowCongestion ? 'decreases_risk' : 'increases_risk',
          },
        ],
        model_version: 'e2e-v1',
      }),
    });
  });

  await page.route('**/api/v1/simulate', async (route) => {
    const body = route.request().postDataJSON() as { shipment_id: string };
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        shipment_id: body.shipment_id,
        supplier_name: 'Shenzhen Volta Components',
        warehouse_name: 'Los Angeles Gateway DC',
        weight_kg: 1800,
        distance_km: 11200,
        baseline: {
          carrier_id: 'CAR-003',
          carrier_name: 'MaerskLine Ocean Freight',
          mode: 'Sea',
          shipping_cost_usd: 2950,
          delay_probability: 0.86,
          risk_tier: 'high',
          top_shap_factors: [],
        },
        alternative: {
          carrier_id: 'CAR-001',
          carrier_name: 'SkyBridge Air Cargo',
          mode: 'Air',
          shipping_cost_usd: 11520,
          delay_probability: 0.24,
          risk_tier: 'low',
          top_shap_factors: [],
        },
        cost_delta_usd: 8570,
        delay_probability_delta: -0.62,
        approval_level: 'vp_supply_chain',
        recommendation: 'Expedite via SkyBridge Air Cargo with VP Supply Chain sign-off.',
      }),
    });
  });

  await page.route('**/api/v1/proposals**', async (route) => {
    const method = route.request().method();
    if (method === 'GET') {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(proposals),
      });
      return;
    }
    if (method === 'POST') {
      const created = {
        proposal_id: 'PRP-E2E00001',
        shipment_id: 'SHP-00055',
        supplier_name: 'Shenzhen Volta Components',
        warehouse_name: 'Los Angeles Gateway DC',
        baseline_carrier_id: 'CAR-003',
        baseline_carrier_name: 'MaerskLine Ocean Freight',
        baseline_mode: 'Sea',
        target_carrier_id: 'CAR-001',
        target_carrier_name: 'SkyBridge Air Cargo',
        target_mode: 'Air',
        baseline_delay_probability: 0.86,
        projected_delay_probability: 0.24,
        delay_probability_delta: -0.62,
        baseline_cost_usd: 2950,
        projected_cost_usd: 11520,
        cost_delta_usd: 8570,
        approval_level: 'vp_supply_chain',
        recommendation: 'Expedite via SkyBridge Air Cargo with VP Supply Chain sign-off.',
        status: 'pending',
        requested_by: 'Control Tower Operator',
        decided_by: null,
        decision_note: null,
        created_at: '2026-12-13T12:00:00+00:00',
        decided_at: null,
      };
      proposals.unshift(created);
      await route.fulfill({
        status: 201,
        contentType: 'application/json',
        body: JSON.stringify(created),
      });
      return;
    }
    if (method === 'PATCH') {
      const patch = route.request().postDataJSON() as {
        status: string;
        decided_by: string;
        decision_note?: string | null;
      };
      proposals[0] = {
        ...proposals[0],
        status: patch.status,
        decided_by: patch.decided_by,
        decision_note: patch.decision_note ?? null,
        decided_at: '2026-12-13T12:05:00+00:00',
      };
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(proposals[0]),
      });
    }
  });

  await page.route('**/api/v1/chat/stream', async (route) => {
    const sseBody = [
      'event: status\ndata: {"stage":"calling_tools","message":"Executing query_supply_chain_sql..."}\n\n',
      'event: tool_result\ndata: {"tool":{"tool_name":"query_supply_chain_sql","arguments":{},"status":"ok","summary":"Returned 1 row(s)."},"sql_executed":"SELECT shipment_id FROM shipments WHERE is_delayed = TRUE LIMIT 1;","citations":["sla_shenzhen_volta.md"]}\n\n',
      'event: token\ndata: {"text":"Shenzhen Volta SLA carries a 2.0% daily late penalty."}\n\n',
      'event: done\ndata: {"answer":"Shenzhen Volta SLA carries a 2.0% daily late penalty.","tools_invoked":["query_supply_chain_sql"],"tool_trace":[{"tool_name":"query_supply_chain_sql","arguments":{},"status":"ok","summary":"Returned 1 row(s)."}],"sql_executed":"SELECT shipment_id FROM shipments WHERE is_delayed = TRUE LIMIT 1;","citations":["sla_shenzhen_volta.md"],"latency_ms":142}\n\n',
    ].join('');
    await route.fulfill({
      status: 200,
      contentType: 'text/event-stream',
      body: sseBody,
    });
  });
}

test.describe('Control Tower E2E Workflows', () => {
  test.beforeEach(async ({ page }) => {
    await mockControlTowerApi(page);
    await page.goto('/');
    await expect(page.getByText('86.0%')).toBeVisible();
  });

  test('cross-filters shipments when clicking a warehouse hub pin on the corridor map', async ({
    page,
  }) => {
    await expect(page.locator('table').getByText('SHP-00055')).toBeVisible();
    await expect(page.locator('table').getByText('SHP-00064')).toBeVisible();

    await page.getByRole('button', { name: /Filter by Los Angeles \(WH-003\)/i }).click();
    await expect(page.getByRole('button', { name: /HUB: WH-003/i })).toBeVisible();
    await expect(page.locator('table').getByText('SHP-00055')).toBeVisible();
    await expect(page.locator('table').getByText('SHP-00064')).toHaveCount(0);

    await page.getByRole('button', { name: /HUB: WH-003/i }).click();
    await expect(page.locator('table').getByText('SHP-00064')).toBeVisible();
  });

  test('recomputes delay probability in Custom Stress-Test mode', async ({ page }) => {
    await page.getByRole('tab', { name: /Custom Stress-Test/i }).click();
    const portSlider = page.getByLabel('Port Congestion');
    await portSlider.fill('0.15');
    await expect(page.getByText('22.0%')).toBeVisible();
  });

  test('stages a reroute proposal and approves it in the Approval Ledger', async ({ page }) => {
    await page.getByRole('button', { name: /Stage Reroute to Air/i }).click();
    await expect(page.getByText('PRP-E2E00001')).toBeVisible();

    await page.getByRole('button', { name: /Open Ledger/i }).click();
    await expect(page.getByRole('heading', { name: 'Approval Ledger' })).toBeVisible();
    await expect(page.getByText('PRP-E2E00001')).toBeVisible();

    await page.getByRole('button', { name: /^Approve$/i }).click();
    await expect(page.getByText(/Approved by/i)).toBeVisible();
  });

  test('opens AIP Assist drawer via shipment escalation and streams SSE tool audit', async ({
    page,
  }) => {
    await page.getByRole('button', { name: /Ask Copilot about SHP-00055/i }).click();
    const drawer = page.getByRole('dialog', { name: 'AIP Assist drawer' });
    await expect(drawer).toBeVisible();
    await expect(drawer.getByText(/Pre-filled from Control Tower/i)).toBeVisible();

    await drawer.getByRole('button', { name: /^Send$/i }).click();
    await expect(
      drawer.getByText(/Shenzhen Volta SLA carries a 2\.0% daily late penalty\./i)
    ).toBeVisible();
    await expect(drawer.getByText(/1\. query_supply_chain_sql/i)).toBeVisible();

    await drawer.getByRole('button', { name: /Read-Only SQL/i }).click();
    await expect(
      drawer.getByText(/SELECT shipment_id FROM shipments WHERE is_delayed = TRUE LIMIT 1;/i)
    ).toBeVisible();
  });

  test('switches to Warehouse Hub Network and toggles dark/light theme', async ({ page }) => {
    await page.getByRole('button', { name: 'Warehouse Hub Network' }).click();
    await expect(page.getByText('Hub Capacity Utilization Telemetry')).toBeVisible();
    await expect(page.getByText('Los Angeles Gateway DC', { exact: true })).toBeVisible();

    await expect(page.locator('html')).toHaveClass(/dark/);
    await page.getByRole('button', { name: /Switch to light mode/i }).click();
    await expect(page.locator('html')).not.toHaveClass(/dark/);
  });

  test('injects a disruption scenario, surfaces PSI drift in Model Health, and resets baseline', async ({
    page,
  }) => {
    await page.getByRole('button', { name: 'Disruption scenario injector' }).click();
    await page.getByRole('button', { name: /Q4 Peak Capacity Crunch/i }).click();

    await expect(page.getByText('Disruption Replay Active')).toBeVisible();
    await expect(page.getByText('DRIFT')).toBeVisible();

    await page.getByRole('button', { name: 'Model health and drift monitor' }).click();
    const healthDialog = page.getByRole('dialog', {
      name: 'Model health and feature drift telemetry',
    });
    await expect(healthDialog).toBeVisible();
    await expect(healthDialog.getByText('0.312').first()).toBeVisible();

    await page.getByRole('button', { name: /Reset Baseline/i }).click();
    await expect(page.getByText('Disruption Replay Active')).toHaveCount(0);
    await expect(page.getByText('PSI OK')).toBeVisible();
  });

  test('activates Live World Mode, renders map hazard rings and clickable TreeSHAP provenance', async ({
    page,
  }) => {
    // Bottom footer Events toggle is visible right from baseline and can activate Live World Mode
    const mapFooter = page.locator('[data-map-telemetry-footer="true"]');
    const footerHazardToggle = mapFooter.getByRole('button', {
      name: /Toggle live hazard markers/i,
    });
    await expect(footerHazardToggle).toBeVisible();
    await expect(mapFooter.getByText(/EVENTS \(2\)/i)).toBeVisible();

    await page.getByRole('button', { name: 'Disruption scenario injector' }).click();
    await page.getByRole('button', { name: /Live World Mode/i }).click();

    await expect(page.getByText('Live World Mode Active')).toBeVisible();
    await expect(page.getByText('2 LIVE HAZARDS')).toBeVisible();
    await expect(page.locator('[data-signal-hit="true"]')).toHaveCount(2);

    const provLink = page.locator('[data-signal-provenance="true"]').first();
    await expect(provLink).toBeVisible();
    await expect(provLink).toHaveAttribute(
      'href',
      'https://www.gdacs.org/report.aspx?eventtype=TC&eventid=1001124'
    );

    // Click hazard ring to pin it, move mouse away, verify Source link stays visible & clickable
    await page.locator('[data-signal-hit="true"]').first().click();
    await page.mouse.move(10, 10);
    await expect(page.getByText('PINNED')).toBeVisible();
    const pinnedSource = page.locator('[data-pinned-signal-source="true"]');
    await expect(pinnedSource).toBeVisible();
    await expect(pinnedSource).toHaveAttribute(
      'href',
      'https://www.gdacs.org/report.aspx?eventtype=TC&eventid=1001124'
    );

    // Jump straight to the Global Events tab via Details button
    await page.getByRole('button', { name: /^Details$/i }).click();
    await expect(
      page.getByRole('heading', { name: 'Global Events', exact: true })
    ).toBeVisible();
    await expect(page.locator('[data-events-only-layer="true"]')).toBeVisible();
    await expect(page.locator('[data-corridor-hit="true"]')).toHaveCount(0);
    await expect(page.locator('[data-event-marker="true"]')).toHaveCount(2);
    await expect(page.locator('[data-event-inspector-source="true"]')).toHaveAttribute(
      'href',
      'https://www.gdacs.org/report.aspx?eventtype=TC&eventid=1001124'
    );

    // Return to Overview and test bottom-footer hazard toggle + fullscreen + reset baseline
    await page.getByRole('button', { name: 'Control Tower (Overview)' }).click();
    await expect(footerHazardToggle).toBeVisible();
    await footerHazardToggle.click();
    await expect(page.locator('[data-signal-hit="true"]')).toHaveCount(0);
    await expect(mapFooter.getByText(/HAZARDS HIDDEN \(2\)/i)).toBeVisible();
    await footerHazardToggle.click();
    await expect(page.locator('[data-signal-hit="true"]')).toHaveCount(2);

    await page.getByRole('button', { name: /Enter fullscreen map/i }).click();
    await expect(page.locator('[data-map-fullscreen="true"]')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.locator('[data-map-fullscreen="true"]')).toHaveCount(0);

    await page.getByRole('button', { name: /Reset Baseline/i }).click();
    await expect(page.getByText('Live World Mode Active')).toHaveCount(0);
    await expect(page.locator('[data-signal-hit="true"]')).toHaveCount(0);
  });

  test('persists shared map zoom state across tab switches without resetting', async ({
    page,
  }) => {
    await expect(page.getByText(/NATURAL EARTH · 1\.0X/i)).toBeVisible();
    await page.getByRole('button', { name: 'Zoom in' }).click();
    await page.getByRole('button', { name: 'Zoom in' }).click();
    await expect(page.getByText(/NATURAL EARTH · 1\.8X/i)).toBeVisible();

    // Switch to Global Events tab -> shared zoom level stays 1.8X
    await page.getByRole('button', { name: 'Global Events (Live World)' }).click();
    await expect(page.getByText(/1\.8X/i)).toBeVisible();

    // Switch to Warehouses and back to Overview -> zoom still 1.8X
    await page.getByRole('button', { name: 'Warehouse Hub Network' }).click();
    await page.getByRole('button', { name: 'Control Tower (Overview)' }).click();
    await expect(page.getByText(/NATURAL EARTH · 1\.8X/i)).toBeVisible();
  });

  test('resizes workspace panels via drag handles and resets layout', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    const inspector = page.locator('aside.workspace-split-side');
    const initialBox = await inspector.boundingBox();
    expect(initialBox).not.toBeNull();

    // Drag vertical separator right to make the right inspector narrower and map wider
    const vSep = page.getByRole('separator', { name: 'Resize entity inspector width' });
    const sepBox = await vSep.boundingBox();
    expect(sepBox).not.toBeNull();
    await page.mouse.move(sepBox!.x + sepBox!.width / 2, sepBox!.y + 80);
    await page.mouse.down();
    await page.mouse.move(sepBox!.x + 140, sepBox!.y + 80, { steps: 5 });
    await page.mouse.up();

    const resizedBox = await inspector.boundingBox();
    expect(resizedBox!.width).toBeLessThan(initialBox!.width - 80);

    // Reset Layout button appears and restores default panel widths
    await page.getByRole('button', { name: 'Reset panel layout' }).click();
    const restoredBox = await inspector.boundingBox();
    expect(Math.abs(restoredBox!.width - initialBox!.width)).toBeLessThan(8);
  });
});
