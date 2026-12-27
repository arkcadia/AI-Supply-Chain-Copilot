export type TransportMode = 'Air' | 'Sea' | 'Road' | 'Rail';
export type SupplierTier = 'Tier-1' | 'Tier-2' | 'Tier-3';
export type RiskTier = 'low' | 'medium' | 'high';
export type ApprovalLevel =
  | 'auto_approved'
  | 'regional_ops_manager'
  | 'vp_supply_chain'
  | 'not_recommended';

export interface HealthResponse {
  status: 'ok' | 'degraded';
  service: string;
  version: string;
  environment: string;
  llm_provider: 'ollama' | 'openai';
  llm_model: string;
  database_connected: boolean;
}

export interface ModelInfoResponse {
  model_version: string;
  feature_columns: string[];
  metrics?: Record<string, number>;
  [key: string]: unknown;
}

export interface ShipmentSummary {
  shipment_id: string;
  order_date: string;
  weight_kg: number;
  shipping_cost_usd: number;
  distance_km: number;
  weather_risk_index: number;
  port_congestion_index: number;
  is_delayed: boolean;
  supplier_id?: string;
  supplier_name: string;
  supplier_country?: string;
  supplier_reliability_score: number;
  supplier_avg_lead_time_days: number;
  supplier_tier: SupplierTier;
  carrier_id: string;
  carrier_name: string;
  carrier_mode: TransportMode;
  carrier_base_cost_per_kg: number;
  carrier_on_time_rate: number;
  warehouse_id?: string;
  warehouse_name: string;
  warehouse_region?: string;
  warehouse_capacity_utilization_pct: number;
  baseline_weather_risk_index?: number;
  baseline_port_congestion_index?: number;
  weather_risk_delta?: number;
  port_congestion_delta?: number;
  delay_probability?: number;
  risk_tier?: RiskTier;
  live_signal_provenance?: SignalProvenance[];
}

export type SignalSource = 'gdacs' | 'open_meteo' | 'gdelt' | 'portwatch';
export type HazardType =
  | 'cyclone'
  | 'flood'
  | 'earthquake'
  | 'marine_storm'
  | 'port_strike'
  | 'chokepoint_drop';
export type FreshnessState = 'FRESH' | 'STALE' | 'CACHED' | 'EMPTY';

export interface LiveWorldSignal {
  signal_id: string;
  source: SignalSource;
  hazard_type: HazardType;
  title: string;
  severity: number;
  lat: number;
  lon: number;
  blast_radius_km: number;
  affected_chokepoint_id: string | null;
  observed_at: string;
  expires_at: string;
  source_url: string;
  raw_metrics: Record<string, number | string>;
}

export interface SignalProvenance {
  signal_id: string;
  source: SignalSource;
  hazard_type: HazardType;
  title: string;
  severity: number;
  source_url: string;
  feature_target: 'weather_risk_index' | 'port_congestion_index' | 'warehouse_capacity_utilization_pct';
  delta: number;
  distance_km: number | null;
}

export interface SourceFreshness {
  source: SignalSource;
  freshness: FreshnessState;
  last_status: 'ok' | 'error' | 'degraded' | 'never';
  last_success_at: string | null;
  last_attempt_at: string | null;
  records_ingested: number;
  active_signals: number;
  error_message: string | null;
}

export interface LiveSignalsSnapshot {
  overall_freshness: FreshnessState;
  active_count: number;
  as_of_utc: string;
  signals: LiveWorldSignal[];
  sources: SourceFreshness[];
}

export interface Carrier {
  carrier_id: string;
  name: string;
  mode: TransportMode;
  base_cost_per_kg: number;
  on_time_rate: number;
}

export interface WarehouseSummary {
  warehouse_id: string;
  name: string;
  region: string;
  capacity_utilization_pct: number;
  baseline_capacity_utilization_pct?: number;
  max_capacity_slots?: number;
  total_shipments: number;
  delayed_shipments: number;
  avg_port_congestion: number;
}

export interface ShipmentFeatures {
  weight_kg: number;
  shipping_cost_usd: number;
  distance_km: number;
  weather_risk_index: number;
  port_congestion_index: number;
  supplier_reliability_score: number;
  supplier_avg_lead_time_days: number;
  supplier_tier: SupplierTier;
  carrier_mode: TransportMode;
  carrier_base_cost_per_kg: number;
  carrier_on_time_rate: number;
  warehouse_capacity_utilization_pct: number;
  order_month: number;
}

export interface ShapContribution {
  feature: string;
  feature_value: number;
  shap_value: number;
  direction: 'increases_risk' | 'decreases_risk';
}

export interface DelayPrediction {
  delay_probability: number;
  predicted_delayed: boolean;
  risk_tier: RiskTier;
  base_value: number;
  top_shap_factors: ShapContribution[];
  model_version: string;
}

export interface SimulateScenarioInput {
  shipment_id: string;
  new_carrier_id?: string | null;
  new_mode?: TransportMode | null;
}

export interface ScenarioSnapshot {
  carrier_id: string;
  carrier_name: string;
  mode: TransportMode;
  shipping_cost_usd: number;
  delay_probability: number;
  risk_tier: RiskTier;
  top_shap_factors: ShapContribution[];
}

export interface SimulationResult {
  shipment_id: string;
  supplier_name: string;
  warehouse_name: string;
  weight_kg: number;
  distance_km: number;
  baseline: ScenarioSnapshot;
  alternative: ScenarioSnapshot;
  cost_delta_usd: number;
  delay_probability_delta: number;
  approval_level: ApprovalLevel;
  recommendation: string;
}

export interface ChatRequest {
  message: string;
  thread_id?: string | null;
}

export interface ToolTraceItem {
  tool_name: string;
  arguments: Record<string, unknown>;
  status: 'ok' | 'error';
  summary: string;
}

export interface ChatResponse {
  answer: string;
  tools_invoked: string[];
  tool_trace: ToolTraceItem[];
  sql_executed: string | null;
  citations: string[];
  latency_ms: number;
}

export type ProposalStatus = 'pending' | 'approved' | 'rejected';

export interface CreateProposalInput {
  shipment_id: string;
  new_carrier_id?: string | null;
  new_mode?: TransportMode | null;
  requested_by?: string;
}

export interface DecideProposalInput {
  status: 'approved' | 'rejected';
  decided_by?: string;
  decision_note?: string | null;
}

export interface RerouteProposal {
  proposal_id: string;
  shipment_id: string;
  supplier_name: string;
  warehouse_name: string;
  baseline_carrier_id: string;
  baseline_carrier_name: string;
  baseline_mode: TransportMode;
  target_carrier_id: string;
  target_carrier_name: string;
  target_mode: TransportMode;
  baseline_delay_probability: number;
  projected_delay_probability: number;
  delay_probability_delta: number;
  baseline_cost_usd: number;
  projected_cost_usd: number;
  cost_delta_usd: number;
  approval_level: ApprovalLevel;
  recommendation: string;
  status: ProposalStatus;
  requested_by: string;
  decided_by: string | null;
  decision_note: string | null;
  created_at: string;
  decided_at: string | null;
}

export interface DisruptionPreset {
  preset_id: string;
  name: string;
  severity: 'high' | 'critical' | string;
  description: string;
  port_congestion_delta: number;
  weather_risk_delta: number;
  warehouse_util_delta: number;
  target_countries: string[];
  target_warehouses: string[];
  target_modes: string[];
}

export interface DisruptionState {
  mode?: 'baseline' | 'preset' | 'live_world';
  active_preset_id: string | null;
  active_preset: DisruptionPreset | null;
  activated_at_utc: string | null;
  live_signal_count?: number;
  live_freshness?: FreshnessState | string;
  presets: DisruptionPreset[];
}

export type DriftStatus = 'nominal' | 'watch' | 'drift_detected';

export interface FeatureDriftMetric {
  feature: string;
  label: string;
  psi: number;
  status: DriftStatus;
  baseline_mean: number;
  live_mean: number;
}

export interface ModelHealthResponse {
  model_version: string;
  trained_at_utc?: string | null;
  sample_size: number;
  active_disruption_id: string | null;
  overall_status: DriftStatus;
  max_psi: number;
  metrics: Record<string, number>;
  features: FeatureDriftMetric[];
}
