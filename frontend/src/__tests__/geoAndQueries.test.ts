import { describe, expect, it } from 'vitest';
import { shipmentToFeatures } from '../api/queries';
import type { ShipmentSummary, WarehouseSummary } from '../api/types';
import { formatKg, formatKm, formatSignedUsd, formatUsd } from '../lib/format';
import {
  COUNTRY_COORDS,
  WAREHOUSE_COORDS,
  formatApprovalLevel,
  getFeasibleModes,
  resolveOriginCoords,
  resolveWarehouseId,
  riskFromCongestion,
  selectSafeDivertTarget,
} from '../lib/geo';

const SAMPLE_SHIPMENT: ShipmentSummary = {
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
  supplier_avg_lead_time_days: 14.0,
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
};

describe('shipmentToFeatures', () => {
  it('maps all 13 XGBoost features including parsed order_month', () => {
    const features = shipmentToFeatures(SAMPLE_SHIPMENT);
    expect(features).toEqual({
      weight_kg: 1800,
      shipping_cost_usd: 2950,
      distance_km: 11200,
      weather_risk_index: 0.72,
      port_congestion_index: 0.85,
      supplier_reliability_score: 0.74,
      supplier_avg_lead_time_days: 14,
      supplier_tier: 'Tier-1',
      carrier_mode: 'Sea',
      carrier_base_cost_per_kg: 0.85,
      carrier_on_time_rate: 0.74,
      warehouse_capacity_utilization_pct: 91.6,
      order_month: 11,
    });
  });

  it('defaults order_month to 1 if order_date is malformed or out of range', () => {
    expect(shipmentToFeatures({ ...SAMPLE_SHIPMENT, order_date: 'invalid' }).order_month).toBe(1);
    expect(shipmentToFeatures({ ...SAMPLE_SHIPMENT, order_date: '2026-99-01' }).order_month).toBe(1);
  });
});

describe('geo & domain helpers', () => {
  it('resolves warehouse IDs directly and by warehouse name fallback', () => {
    expect(Object.keys(WAREHOUSE_COORDS)).toHaveLength(6);
    expect(resolveWarehouseId(SAMPLE_SHIPMENT)).toBe('WH-003');
    expect(
      resolveWarehouseId({ ...SAMPLE_SHIPMENT, warehouse_id: undefined, warehouse_name: 'Rotterdam EuroHub' })
    ).toBe('WH-001');
    expect(
      resolveWarehouseId({ ...SAMPLE_SHIPMENT, warehouse_id: undefined, warehouse_name: 'Unknown Hub' })
    ).toBeNull();
  });

  it('resolves supplier origin coordinates from country or supplier name', () => {
    expect(resolveOriginCoords(SAMPLE_SHIPMENT)).toEqual(COUNTRY_COORDS.China);
    expect(
      resolveOriginCoords({
        ...SAMPLE_SHIPMENT,
        supplier_country: undefined,
        supplier_name: 'Santos BioMaterials Ltda',
      })
    ).toEqual(COUNTRY_COORDS.Brazil);
    expect(
      resolveOriginCoords({
        ...SAMPLE_SHIPMENT,
        supplier_country: undefined,
        supplier_name: 'Unknown Vendor',
      })
    ).toBeNull();
  });

  it('formats all 4 Expedite SOP approval tiers', () => {
    expect(formatApprovalLevel('auto_approved')).toEqual({
      label: 'Auto-Approved (Ops Lead)',
      tone: 'ok',
    });
    expect(formatApprovalLevel('regional_ops_manager')).toEqual({
      label: 'Regional Ops Manager',
      tone: 'warn',
    });
    expect(formatApprovalLevel('vp_supply_chain')).toEqual({
      label: 'VP Supply Chain',
      tone: 'risk',
    });
    expect(formatApprovalLevel('not_recommended')).toEqual({
      label: 'Not Recommended',
      tone: 'muted',
    });
  });

  it('classifies shipment congestion risk into high, medium, and low tiers', () => {
    expect(riskFromCongestion(SAMPLE_SHIPMENT)).toBe('high');
    expect(
      riskFromCongestion({
        ...SAMPLE_SHIPMENT,
        port_congestion_index: 0.5,
        weather_risk_index: 0.4,
        is_delayed: false,
      })
    ).toBe('medium');
    expect(
      riskFromCongestion({
        ...SAMPLE_SHIPMENT,
        port_congestion_index: 0.2,
        weather_risk_index: 0.2,
        is_delayed: false,
      })
    ).toBe('low');
  });

  it('restricts impossible overland modes on transoceanic lanes and allows them overland', () => {
    expect(getFeasibleModes('Brazil', 'US-West', 'Sea')).toEqual(['Sea', 'Air']);
    expect(getFeasibleModes('China', 'US-West', 'Sea')).toEqual(['Sea', 'Air']);
    expect(getFeasibleModes('Germany', 'EU-West', 'Road')).toEqual(['Sea', 'Air', 'Rail', 'Road']);
    expect(getFeasibleModes('China', 'EU-West', 'Sea')).toEqual(['Sea', 'Air', 'Rail']);
  });

  it('selects only safe (<85% load) divert targets and never diverts into OVERFLOW or ALERT hubs', () => {
    const warehouses: WarehouseSummary[] = [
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
        warehouse_id: 'WH-004',
        name: 'Savannah Atlantic Hub',
        region: 'US-East',
        capacity_utilization_pct: 72.5,
        total_shipments: 400,
        delayed_shipments: 120,
        avg_port_congestion: 0.41,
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
      {
        warehouse_id: 'WH-002',
        name: 'Hamburg Port Distribution',
        region: 'EU-North',
        capacity_utilization_pct: 76.8,
        total_shipments: 390,
        delayed_shipments: 140,
        avg_port_congestion: 0.44,
      },
    ];
    const laDivert = selectSafeDivertTarget(warehouses[0], warehouses);
    expect(laDivert.target?.warehouse_id).toBe('WH-004');
    expect(laDivert.target!.capacity_utilization_pct).toBeLessThan(85);

    const rotterdamDivert = selectSafeDivertTarget(warehouses[2], warehouses);
    expect(rotterdamDivert.target?.warehouse_id).toBe('WH-002');
    expect(rotterdamDivert.target!.capacity_utilization_pct).toBeLessThan(85);
  });

  it('enforces en-US number, currency, and unit formatting regardless of host locale', () => {
    expect(formatUsd(12759)).toBe('$12,759');
    expect(formatSignedUsd(7914)).toBe('+$7,914');
    expect(formatSignedUsd(-1250)).toBe('-$1,250');
    expect(formatKg(1344.2)).toBe('1,344 kg');
    expect(formatKm(10200)).toBe('10,200 km');
  });
});
