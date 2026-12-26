import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import type { LiveWorldSignal, ShipmentSummary, WarehouseSummary } from '../api/types';
import { CorridorMap } from '../components/map/CorridorMap';

const SHIPMENTS: ShipmentSummary[] = [
  {
    shipment_id: 'SHP-00055',
    order_date: '2026-11-18',
    weight_kg: 1800,
    shipping_cost_usd: 2950,
    distance_km: 11200,
    weather_risk_index: 0.72,
    port_congestion_index: 0.85,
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
];

const WAREHOUSES: WarehouseSummary[] = [
  {
    warehouse_id: 'WH-003',
    name: 'Los Angeles Gateway DC',
    region: 'US-West',
    capacity_utilization_pct: 91.6,
    total_shipments: 427,
    delayed_shipments: 222,
    avg_port_congestion: 0.53,
  },
];

describe('CorridorMap hub cross-filtering', () => {
  it('calls onSelectWarehouse when a warehouse hub pin is clicked and clears on second click', async () => {
    const user = userEvent.setup();
    const onSelectWarehouse = vi.fn();

    const { rerender } = render(
      <CorridorMap
        shipments={SHIPMENTS}
        warehouses={WAREHOUSES}
        selectedShipmentId="SHP-00055"
        onSelectShipment={vi.fn()}
        selectedWarehouseId={null}
        onSelectWarehouse={onSelectWarehouse}
      />
    );

    const laHub = screen.getByRole('button', { name: /Filter by Los Angeles \(WH-003\)/i });
    await user.click(laHub);
    expect(onSelectWarehouse).toHaveBeenCalledWith('WH-003');

    rerender(
      <CorridorMap
        shipments={SHIPMENTS}
        warehouses={WAREHOUSES}
        selectedShipmentId="SHP-00055"
        onSelectShipment={vi.fn()}
        selectedWarehouseId="WH-003"
        onSelectWarehouse={onSelectWarehouse}
      />
    );

    await user.click(screen.getByRole('button', { name: /Filter by Los Angeles \(WH-003\)/i }));
    expect(onSelectWarehouse).toHaveBeenLastCalledWith(null);
  });

  it('renders Live World hazard rings only when liveWorldActive is true', () => {
    const signals: LiveWorldSignal[] = [
      {
        signal_id: 'gdacs-tc-1',
        source: 'gdacs',
        hazard_type: 'cyclone',
        title: 'Tropical Cyclone Krathon',
        severity: 0.95,
        lat: 24.6,
        lon: 122.4,
        blast_radius_km: 850,
        affected_chokepoint_id: null,
        observed_at: '2026-04-12T06:00:00Z',
        expires_at: '2026-05-12T06:00:00Z',
        source_url: 'https://www.gdacs.org/report.aspx?eventtype=TC&eventid=1001124',
        raw_metrics: { alert_level: 'RED' },
      },
    ];

    const { container, rerender } = render(
      <CorridorMap
        shipments={SHIPMENTS}
        warehouses={WAREHOUSES}
        selectedShipmentId="SHP-00055"
        onSelectShipment={vi.fn()}
        liveSignals={signals}
        liveWorldActive={false}
      />
    );
    expect(container.querySelector('[data-live-signals-layer="true"]')).toBeNull();

    rerender(
      <CorridorMap
        shipments={SHIPMENTS}
        warehouses={WAREHOUSES}
        selectedShipmentId="SHP-00055"
        onSelectShipment={vi.fn()}
        liveSignals={signals}
        liveWorldActive={true}
      />
    );
    expect(screen.getByText('1 LIVE HAZARDS')).toBeInTheDocument();
    expect(container.querySelector('[data-live-signals-layer="true"]')).not.toBeNull();
    expect(container.querySelectorAll('[data-signal-hit="true"]')).toHaveLength(1);
  });

  it('pins a Live World hazard on click so Source link stays clickable after pointer leaves', async () => {
    const user = userEvent.setup();
    const onInspectEventInTab = vi.fn();
    const signals: LiveWorldSignal[] = [
      {
        signal_id: 'gdacs-eq-99',
        source: 'gdacs',
        hazard_type: 'earthquake',
        title: 'Earthquake in Indonesia',
        severity: 0.95,
        lat: -6.2,
        lon: 106.8,
        blast_radius_km: 450,
        affected_chokepoint_id: null,
        observed_at: '2026-12-26T18:00:00Z',
        expires_at: '2026-12-29T18:00:00Z',
        source_url: 'https://www.gdacs.org/report.aspx?eventtype=EQ&eventid=99',
        raw_metrics: { alert_level: 'RED', country: 'Indonesia' },
      },
    ];

    render(
      <CorridorMap
        shipments={SHIPMENTS}
        warehouses={WAREHOUSES}
        selectedShipmentId="SHP-00055"
        onSelectShipment={vi.fn()}
        liveSignals={signals}
        liveWorldActive={true}
        onInspectEventInTab={onInspectEventInTab}
      />
    );

    const marker = screen.getByRole('button', { name: /Inspect event: Earthquake in Indonesia/i });
    await user.click(marker);
    await user.unhover(marker);

    expect(screen.getByText('PINNED')).toBeInTheDocument();
    const sourceLink = screen.getByRole('link', { name: /Source/i });
    expect(sourceLink).toHaveAttribute(
      'href',
      'https://www.gdacs.org/report.aspx?eventtype=EQ&eventid=99'
    );

    await user.click(screen.getByRole('button', { name: /^Details$/i }));
    expect(onInspectEventInTab).toHaveBeenCalledWith('gdacs-eq-99');

    await user.click(screen.getByRole('button', { name: /Clear selected event/i }));
    expect(screen.queryByText('PINNED')).not.toBeInTheDocument();
  });

  it('toggles live hazard circles off/on and enters/exits fullscreen mode', async () => {
    const user = userEvent.setup();
    const signals: LiveWorldSignal[] = [
      {
        signal_id: 'gdacs-tc-77',
        source: 'gdacs',
        hazard_type: 'cyclone',
        title: 'Typhoon Alpha',
        severity: 0.9,
        lat: 24.6,
        lon: 122.4,
        blast_radius_km: 800,
        affected_chokepoint_id: null,
        observed_at: '2026-12-26T18:00:00Z',
        expires_at: '2026-12-29T18:00:00Z',
        source_url: 'https://www.gdacs.org/report.aspx?eventtype=TC&eventid=77',
        raw_metrics: { alert_level: 'RED' },
      },
    ];

    const { container } = render(
      <CorridorMap
        shipments={SHIPMENTS}
        warehouses={WAREHOUSES}
        selectedShipmentId="SHP-00055"
        onSelectShipment={vi.fn()}
        liveSignals={signals}
        liveWorldActive={true}
      />
    );

    // Toggle hazard circles OFF then back ON
    expect(container.querySelectorAll('[data-signal-hit="true"]')).toHaveLength(1);
    const toggleBtn = screen.getByRole('button', { name: /Toggle live hazard markers/i });
    await user.click(toggleBtn);
    expect(container.querySelectorAll('[data-signal-hit="true"]')).toHaveLength(0);
    expect(screen.getByText(/HAZARDS HIDDEN \(1\)/i)).toBeInTheDocument();

    await user.click(toggleBtn);
    expect(container.querySelectorAll('[data-signal-hit="true"]')).toHaveLength(1);

    // Enter & exit fullscreen via button + Escape
    await user.click(screen.getByRole('button', { name: /Enter fullscreen map/i }));
    expect(container.querySelector('[data-map-fullscreen="true"]')).not.toBeNull();
    await user.keyboard('{Escape}');
    expect(container.querySelector('[data-map-fullscreen="true"]')).toBeNull();
  });
});
