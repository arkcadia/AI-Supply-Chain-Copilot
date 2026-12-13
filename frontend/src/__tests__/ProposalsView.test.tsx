import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '../api/client';
import type { RerouteProposal } from '../api/types';
import { ProposalsView } from '../components/proposals/ProposalsView';

const SAMPLE_PROPOSALS: RerouteProposal[] = [
  {
    proposal_id: 'PRP-AA11BB22',
    shipment_id: 'SHP-00055',
    supplier_name: 'Shenzhen Volta Components',
    warehouse_name: 'Los Angeles Gateway DC',
    baseline_carrier_id: 'CAR-003',
    baseline_carrier_name: 'MaerskLine Ocean Freight',
    baseline_mode: 'Sea',
    target_carrier_id: 'CAR-001',
    target_carrier_name: 'SkyBridge Air Cargo',
    target_mode: 'Air',
    baseline_delay_probability: 0.84,
    projected_delay_probability: 0.24,
    delay_probability_delta: -0.6,
    baseline_cost_usd: 2950,
    projected_cost_usd: 11520,
    cost_delta_usd: 8570,
    approval_level: 'vp_supply_chain',
    recommendation: 'Route via Air with VP approval.',
    status: 'pending',
    requested_by: 'Control Tower Operator',
    decided_by: null,
    decision_note: null,
    created_at: '2026-12-13T10:00:00+00:00',
    decided_at: null,
  },
  {
    proposal_id: 'PRP-CC33DD44',
    shipment_id: 'SHP-00064',
    supplier_name: 'Santos BioMaterials Ltda',
    warehouse_name: 'Rotterdam EuroHub',
    baseline_carrier_id: 'CAR-003',
    baseline_carrier_name: 'MaerskLine Ocean Freight',
    baseline_mode: 'Sea',
    target_carrier_id: 'CAR-004',
    target_carrier_name: 'EuroRail Cargo',
    target_mode: 'Rail',
    baseline_delay_probability: 0.78,
    projected_delay_probability: 0.42,
    delay_probability_delta: -0.36,
    baseline_cost_usd: 1500,
    projected_cost_usd: 2100,
    cost_delta_usd: 600,
    approval_level: 'auto_approved',
    recommendation: 'Switch to Rail.',
    status: 'approved',
    requested_by: 'Control Tower Operator',
    decided_by: 'Ops Manager',
    decision_note: 'Cleared for immediate dispatch.',
    created_at: '2026-12-13T09:00:00+00:00',
    decided_at: '2026-12-13T09:15:00+00:00',
  },
];

function renderWithQuery(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

describe('ProposalsView Approval Ledger', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('filters by status and submits approval decisions via PATCH /api/v1/proposals/{id}', async () => {
    const user = userEvent.setup();
    const decideSpy = vi.spyOn(apiClient, 'decideProposal').mockResolvedValueOnce({
      ...SAMPLE_PROPOSALS[0],
      status: 'approved',
      decided_by: 'VP Supply Chain',
      decision_note: 'Approved for SLA protection',
      decided_at: '2026-12-13T10:05:00+00:00',
    });

    renderWithQuery(
      <ProposalsView proposals={SAMPLE_PROPOSALS} isLoading={false} />
    );

    expect(screen.getByText('PRP-AA11BB22')).toBeInTheDocument();
    expect(screen.getByText('PRP-CC33DD44')).toBeInTheDocument();

    // Filter to Pending only
    await user.click(screen.getByRole('tab', { name: /Pending/i }));
    expect(screen.getByText('PRP-AA11BB22')).toBeInTheDocument();
    expect(screen.queryByText('PRP-CC33DD44')).not.toBeInTheDocument();

    // Add note and click Approve
    await user.type(
      screen.getByLabelText('Decision note for PRP-AA11BB22'),
      'Approved for SLA protection'
    );
    await user.click(screen.getByRole('button', { name: /^Approve$/i }));

    await waitFor(() => {
      expect(decideSpy).toHaveBeenCalledWith('PRP-AA11BB22', {
        status: 'approved',
        decided_by: 'VP Supply Chain',
        decision_note: 'Approved for SLA protection',
      });
    });
  });
});
