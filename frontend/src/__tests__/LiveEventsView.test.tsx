import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import type { LiveSignalsSnapshot, WarehouseSummary } from '../api/types';
import { LiveEventsView } from '../components/events/LiveEventsView';

const SNAPSHOT: LiveSignalsSnapshot = {
  overall_freshness: 'FRESH',
  active_count: 2,
  as_of_utc: '2026-12-26T21:16:00Z',
  signals: [
    {
      signal_id: 'gdacs-eq-1',
      source: 'gdacs',
      hazard_type: 'earthquake',
      title: 'Earthquake in Japan',
      severity: 0.95,
      lat: 35.5,
      lon: 139.6,
      blast_radius_km: 450,
      affected_chokepoint_id: null,
      observed_at: '2026-12-26T18:00:00Z',
      expires_at: '2026-12-29T18:00:00Z',
      source_url: 'https://www.gdacs.org/report.aspx?eventtype=EQ&eventid=1',
      raw_metrics: { alert_level: 'RED', country: 'Japan' },
    },
    {
      signal_id: 'om-wh1-storm',
      source: 'open_meteo',
      hazard_type: 'marine_storm',
      title: 'Offshore Marine Storm — Rotterdam EuroHub (waves 4.2m, gusts 83 km/h)',
      severity: 0.72,
      lat: 52.05,
      lon: 3.85,
      blast_radius_km: 320,
      affected_chokepoint_id: null,
      observed_at: '2026-12-26T21:00:00Z',
      expires_at: '2026-12-27T21:00:00Z',
      source_url: 'https://marine-api.open-meteo.com/v1/marine?latitude=52.05&longitude=3.85',
      raw_metrics: { wave_height_m: 4.2, wind_gust_kmh: 83 },
    },
  ],
  sources: [
    {
      source: 'gdacs',
      freshness: 'FRESH',
      last_status: 'ok',
      last_success_at: '2026-12-26T21:16:00Z',
      last_attempt_at: '2026-12-26T21:16:00Z',
      records_ingested: 1,
      active_signals: 1,
      error_message: null,
    },
    {
      source: 'open_meteo',
      freshness: 'FRESH',
      last_status: 'ok',
      last_success_at: '2026-12-26T21:16:00Z',
      last_attempt_at: '2026-12-26T21:16:00Z',
      records_ingested: 1,
      active_signals: 1,
      error_message: null,
    },
  ],
};

const WAREHOUSES: WarehouseSummary[] = [
  {
    warehouse_id: 'WH-006',
    name: 'Tokyo Bay Fulfillment',
    region: 'APAC-East',
    capacity_utilization_pct: 82.0,
    total_shipments: 380,
    delayed_shipments: 120,
    avg_port_congestion: 0.44,
  },
];

describe('LiveEventsView (Global Events tab)', () => {
  it('renders an uncluttered events-only map, selects events on click, and filters by hazard type', async () => {
    const user = userEvent.setup();
    const onToggleLiveWorld = vi.fn();

    const { container } = render(
      <LiveEventsView
        snapshot={SNAPSHOT}
        warehouses={WAREHOUSES}
        isLoading={false}
        liveWorldActive={false}
        isDisruptionBusy={false}
        onToggleLiveWorld={onToggleLiveWorld}
      />
    );

    // Events-only map has zero shipment corridors
    expect(container.querySelector('[data-events-only-layer="true"]')).not.toBeNull();
    expect(container.querySelector('[data-corridor-hit="true"]')).toBeNull();
    expect(container.querySelectorAll('[data-event-marker="true"]')).toHaveLength(2);

    // First event selected by default with clickable Official Source button
    const officialLink = container.querySelector('[data-event-inspector-source="true"]');
    expect(officialLink).toHaveAttribute(
      'href',
      'https://www.gdacs.org/report.aspx?eventtype=EQ&eventid=1'
    );

    // Clicking second event marker updates inspector & Official Source URL
    await user.click(
      screen.getByRole('button', { name: /Select event: Offshore Marine Storm/i })
    );
    expect(container.querySelector('[data-event-inspector-source="true"]')).toHaveAttribute(
      'href',
      'https://marine-api.open-meteo.com/v1/marine?latitude=52.05&longitude=3.85'
    );

    // Filter by Earthquake reduces markers to 1
    await user.click(screen.getByRole('button', { name: /^Earthquake$/i }));
    expect(container.querySelectorAll('[data-event-marker="true"]')).toHaveLength(1);

    // Toggle Live World Overlay CTA
    await user.click(screen.getByRole('button', { name: /Project onto Shipments/i }));
    expect(onToggleLiveWorld).toHaveBeenCalledWith(true);
  });
});
