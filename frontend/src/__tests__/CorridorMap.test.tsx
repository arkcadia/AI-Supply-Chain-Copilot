import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import type { ShipmentSummary, WarehouseSummary } from '../api/types';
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
});
