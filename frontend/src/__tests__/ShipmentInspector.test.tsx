import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '../api/client';
import type { Carrier, ShipmentSummary } from '../api/types';
import {
  ShipmentInspector,
  buildShipmentCopilotPrompt,
} from '../components/inspector/ShipmentInspector';

const SHIPMENT: ShipmentSummary = {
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
};

const CARRIERS: Carrier[] = [
  {
    carrier_id: 'CAR-001',
    name: 'SkyBridge Air Cargo',
    mode: 'Air',
    base_cost_per_kg: 6.4,
    on_time_rate: 0.94,
  },
];

function renderWithQuery(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

describe('ShipmentInspector upgrades', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('invokes onAskCopilot with contextual shipment prompt', async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, 'predict').mockResolvedValue({
      delay_probability: 0.84,
      predicted_delayed: true,
      risk_tier: 'high',
      base_value: 0.1,
      top_shap_factors: [
        {
          feature: 'port_congestion_index',
          feature_value: 0.85,
          shap_value: 1.12,
          direction: 'increases_risk',
        },
      ],
      model_version: 'f1a2c2b8',
    });
    vi.spyOn(apiClient, 'simulate').mockResolvedValue({
      shipment_id: 'SHP-00055',
      supplier_name: 'Shenzhen Volta Components',
      warehouse_name: 'Los Angeles Gateway DC',
      weight_kg: 1800,
      distance_km: 11200,
      baseline: {
        carrier_id: 'CAR-003',
        carrier_name: 'MaerskLine Ocean Freight',
        mode: 'Sea',
        shipping_cost_usd: 2950,
        delay_probability: 0.84,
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
      delay_probability_delta: -0.6,
      approval_level: 'vp_supply_chain',
      recommendation: 'Route via Air with VP approval.',
    });

    const onAskCopilot = vi.fn();
    renderWithQuery(
      <ShipmentInspector
        shipment={SHIPMENT}
        carriers={CARRIERS}
        onAskCopilot={onAskCopilot}
      />
    );

    await waitFor(() => {
      expect(screen.getByText('84.0%')).toBeInTheDocument();
    });

    await user.click(
      screen.getByRole('button', { name: /Ask Copilot about SHP-00055/i })
    );
    expect(onAskCopilot).toHaveBeenCalledWith(buildShipmentCopilotPrompt(SHIPMENT));
    expect(onAskCopilot.mock.calls[0][0]).toContain('Shenzhen Volta Components');
    expect(onAskCopilot.mock.calls[0][0]).toContain('Los Angeles Gateway DC');
  });

  it('toggles Custom Stress-Test sliders and calls POST /api/v1/predict with updated values', async () => {
    const user = userEvent.setup();
    const predictSpy = vi.spyOn(apiClient, 'predict').mockImplementation(async (features) => ({
      delay_probability: features.port_congestion_index < 0.3 ? 0.21 : 0.84,
      predicted_delayed: features.port_congestion_index >= 0.3,
      risk_tier: features.port_congestion_index < 0.3 ? 'low' : 'high',
      base_value: 0.1,
      top_shap_factors: [
        {
          feature: 'port_congestion_index',
          feature_value: features.port_congestion_index,
          shap_value: features.port_congestion_index < 0.3 ? -0.7 : 1.12,
          direction:
            features.port_congestion_index < 0.3 ? 'decreases_risk' : 'increases_risk',
        },
      ],
      model_version: 'f1a2c2b8',
    }));
    vi.spyOn(apiClient, 'simulate').mockResolvedValue({
      shipment_id: 'SHP-00055',
      supplier_name: 'Shenzhen Volta Components',
      warehouse_name: 'Los Angeles Gateway DC',
      weight_kg: 1800,
      distance_km: 11200,
      baseline: {
        carrier_id: 'CAR-003',
        carrier_name: 'MaerskLine Ocean Freight',
        mode: 'Sea',
        shipping_cost_usd: 2950,
        delay_probability: 0.84,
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
      delay_probability_delta: -0.6,
      approval_level: 'vp_supply_chain',
      recommendation: 'Route via Air with VP approval.',
    });

    renderWithQuery(<ShipmentInspector shipment={SHIPMENT} carriers={CARRIERS} />);

    await user.click(screen.getByRole('tab', { name: /Custom Stress-Test/i }));
    const portSlider = screen.getByLabelText('Port Congestion');
    fireEvent.change(portSlider, { target: { value: '0.15' } });

    await waitFor(
      () => {
        expect(screen.getByText('21.0%')).toBeInTheDocument();
      },
      { timeout: 1500 }
    );

    expect(
      predictSpy.mock.calls.some(([arg]) => arg.port_congestion_index === 0.15)
    ).toBe(true);
  });

  it('renders clickable Live World signal provenance links inside TreeSHAP attribution', async () => {
    vi.spyOn(apiClient, 'predict').mockResolvedValue({
      delay_probability: 0.91,
      predicted_delayed: true,
      risk_tier: 'high',
      base_value: 0.1,
      top_shap_factors: [
        {
          feature: 'weather_risk_index',
          feature_value: 0.95,
          shap_value: 1.42,
          direction: 'increases_risk',
        },
      ],
      model_version: 'f1a2c2b8',
    });
    vi.spyOn(apiClient, 'simulate').mockResolvedValue({
      shipment_id: 'SHP-00055',
      supplier_name: 'Shenzhen Volta Components',
      warehouse_name: 'Los Angeles Gateway DC',
      weight_kg: 1800,
      distance_km: 11200,
      baseline: {
        carrier_id: 'CAR-003',
        carrier_name: 'MaerskLine Ocean Freight',
        mode: 'Sea',
        shipping_cost_usd: 2950,
        delay_probability: 0.91,
        risk_tier: 'high',
        top_shap_factors: [],
      },
      alternative: {
        carrier_id: 'CAR-001',
        carrier_name: 'SkyBridge Air Cargo',
        mode: 'Air',
        shipping_cost_usd: 11520,
        delay_probability: 0.25,
        risk_tier: 'low',
        top_shap_factors: [],
      },
      cost_delta_usd: 8570,
      delay_probability_delta: -0.66,
      approval_level: 'vp_supply_chain',
      recommendation: 'Route via Air with VP approval.',
    });

    const shipmentWithProvenance: ShipmentSummary = {
      ...SHIPMENT,
      live_signal_provenance: [
        {
          signal_id: 'gdacs-abc123',
          source: 'gdacs',
          hazard_type: 'cyclone',
          title: 'Tropical Cyclone Krathon (East China Sea Approach)',
          severity: 0.95,
          source_url: 'https://www.gdacs.org/report.aspx?eventtype=TC&eventid=1001124',
          feature_target: 'weather_risk_index',
          delta: 0.34,
          distance_km: 195.2,
        },
      ],
    };

    renderWithQuery(
      <ShipmentInspector shipment={shipmentWithProvenance} carriers={CARRIERS} />
    );

    expect(screen.getByText(/Live World Signal Provenance/i)).toBeInTheDocument();
    const link = screen.getByRole('link', {
      name: /Tropical Cyclone Krathon/i,
    });
    expect(link).toHaveAttribute(
      'href',
      'https://www.gdacs.org/report.aspx?eventtype=TC&eventid=1001124'
    );
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });
});
