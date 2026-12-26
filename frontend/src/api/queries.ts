import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiClient } from './client';
import type {
  ChatRequest,
  CreateProposalInput,
  DecideProposalInput,
  ProposalStatus,
  ShipmentFeatures,
  ShipmentSummary,
  SimulateScenarioInput,
} from './types';

export function shipmentToFeatures(s: ShipmentSummary): ShipmentFeatures {
  const parts = String(s.order_date).split('-');
  const parsedMonth = Number(parts[1]);
  const orderMonth =
    Number.isInteger(parsedMonth) && parsedMonth >= 1 && parsedMonth <= 12
      ? parsedMonth
      : 1;
  return {
    weight_kg: Number(s.weight_kg),
    shipping_cost_usd: Number(s.shipping_cost_usd),
    distance_km: Number(s.distance_km),
    weather_risk_index: Number(s.weather_risk_index),
    port_congestion_index: Number(s.port_congestion_index),
    supplier_reliability_score: Number(s.supplier_reliability_score),
    supplier_avg_lead_time_days: Number(s.supplier_avg_lead_time_days),
    supplier_tier: s.supplier_tier,
    carrier_mode: s.carrier_mode,
    carrier_base_cost_per_kg: Number(s.carrier_base_cost_per_kg),
    carrier_on_time_rate: Number(s.carrier_on_time_rate),
    warehouse_capacity_utilization_pct: Number(s.warehouse_capacity_utilization_pct),
    order_month: orderMonth,
  };
}

export function useHealth() {
  return useQuery({
    queryKey: ['health'],
    queryFn: () => apiClient.health(true),
    refetchInterval: 30_000,
    retry: 1,
  });
}

export function useModelInfo() {
  return useQuery({
    queryKey: ['model-info'],
    queryFn: () => apiClient.modelInfo(),
    staleTime: 5 * 60_000,
    retry: 1,
  });
}

export function useShipments(limit = 60) {
  return useQuery({
    queryKey: ['shipments', limit],
    queryFn: () => apiClient.listShipments(limit),
    staleTime: 60_000,
    retry: 1,
  });
}

export function useCarriers() {
  return useQuery({
    queryKey: ['carriers'],
    queryFn: () => apiClient.listCarriers(),
    staleTime: 5 * 60_000,
    retry: 1,
  });
}

export function useWarehouses() {
  return useQuery({
    queryKey: ['warehouses'],
    queryFn: () => apiClient.listWarehouses(),
    staleTime: 60_000,
    retry: 1,
  });
}

export function useDelayPrediction(shipment: ShipmentSummary | null) {
  return useQuery({
    queryKey: [
      'predict',
      shipment?.shipment_id,
      shipment?.port_congestion_index,
      shipment?.weather_risk_index,
    ],
    queryFn: () => apiClient.predict(shipmentToFeatures(shipment!)),
    enabled: Boolean(shipment),
    staleTime: 5 * 60_000,
    retry: 1,
  });
}

export function useCustomDelayPrediction(
  features: ShipmentFeatures | null,
  enabled: boolean
) {
  return useQuery({
    queryKey: ['predict-custom', features],
    queryFn: () => apiClient.predict(features!),
    enabled: Boolean(enabled && features),
    staleTime: 60_000,
    placeholderData: (prev) => prev,
    retry: 1,
  });
}

export function useScenarioSimulation(payload: SimulateScenarioInput | null) {
  return useQuery({
    queryKey: [
      'simulate',
      payload?.shipment_id,
      payload?.new_mode ?? null,
      payload?.new_carrier_id ?? null,
    ],
    queryFn: () => apiClient.simulate(payload!),
    enabled: Boolean(payload && (payload.new_mode || payload.new_carrier_id)),
    staleTime: 2 * 60_000,
    retry: false,
  });
}

export function useCopilotChat() {
  return useMutation({
    mutationFn: (payload: ChatRequest) => apiClient.chat(payload),
  });
}

export function useProposals(status?: ProposalStatus, limit = 50) {
  return useQuery({
    queryKey: ['proposals', status ?? 'all', limit],
    queryFn: () => apiClient.listProposals(status, limit),
    staleTime: 15_000,
    retry: 1,
  });
}

export function useCreateProposal() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: CreateProposalInput) => apiClient.createProposal(payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['proposals'] });
    },
  });
}

export function useDecideProposal() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      proposalId,
      payload,
    }: {
      proposalId: string;
      payload: DecideProposalInput;
    }) => apiClient.decideProposal(proposalId, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['proposals'] });
    },
  });
}

export function useModelHealth() {
  return useQuery({
    queryKey: ['model-health'],
    queryFn: () => apiClient.modelHealth(),
    staleTime: 30_000,
    retry: 1,
  });
}

export function useDisruptions() {
  return useQuery({
    queryKey: ['disruptions'],
    queryFn: () => apiClient.getDisruptions(),
    staleTime: 30_000,
    retry: 1,
  });
}

export function useLiveSignals() {
  return useQuery({
    queryKey: ['live-signals'],
    queryFn: () => apiClient.getLiveSignals(),
    staleTime: 60_000,
    retry: 1,
  });
}

export function useApplyDisruption() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (presetId: string) => apiClient.applyDisruption(presetId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['disruptions'] });
      void queryClient.invalidateQueries({ queryKey: ['live-signals'] });
      void queryClient.invalidateQueries({ queryKey: ['shipments'] });
      void queryClient.invalidateQueries({ queryKey: ['warehouses'] });
      void queryClient.invalidateQueries({ queryKey: ['predict'] });
      void queryClient.invalidateQueries({ queryKey: ['model-health'] });
    },
  });
}

export function useResetDisruption() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => apiClient.resetDisruption(),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['disruptions'] });
      void queryClient.invalidateQueries({ queryKey: ['live-signals'] });
      void queryClient.invalidateQueries({ queryKey: ['shipments'] });
      void queryClient.invalidateQueries({ queryKey: ['warehouses'] });
      void queryClient.invalidateQueries({ queryKey: ['predict'] });
      void queryClient.invalidateQueries({ queryKey: ['model-health'] });
    },
  });
}
