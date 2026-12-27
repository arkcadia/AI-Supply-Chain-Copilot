import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ExternalLink,
  Globe,
  Loader2,
  RotateCcw,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import type {
  Carrier,
  RerouteProposal,
  ShipmentFeatures,
  ShipmentSummary,
  TransportMode,
} from '../../api/types';
import {
  shipmentToFeatures,
  useCreateProposal,
  useCustomDelayPrediction,
  useDelayPrediction,
  useScenarioSimulation,
} from '../../api/queries';
import { formatKg, formatKm, formatSignedUsd, formatUsd } from '../../lib/format';
import { formatApprovalLevel, getFeasibleModes } from '../../lib/geo';

interface ShipmentInspectorProps {
  shipment: ShipmentSummary | null;
  carriers: Carrier[];
  proposals?: RerouteProposal[];
  onAskCopilot?: (prompt: string) => void;
  onOpenApprovals?: () => void;
}

const MODES: TransportMode[] = ['Sea', 'Air', 'Rail', 'Road'];

const BASE_RATE_BY_MODE: Record<TransportMode, number> = {
  Air: 6.4,
  Sea: 0.85,
  Road: 1.95,
  Rail: 1.35,
};

const FEATURE_LABELS: Record<string, string> = {
  port_congestion_index: 'Port congestion',
  weather_risk_index: 'Weather risk',
  warehouse_capacity_utilization_pct: 'Hub utilization',
  supplier_reliability_score: 'Supplier reliability',
  supplier_avg_lead_time_days: 'Supplier lead time',
  carrier_on_time_rate: 'Carrier on-time rate',
  carrier_base_cost_per_kg: 'Carrier base rate',
  sea_x_port_congestion: 'Sea lane congestion',
  combined_partner_risk: 'Partner reliability gap',
  cost_per_kg: 'Cost per kg',
  shipping_cost_usd: 'Freight cost',
  distance_km: 'Route distance',
  weight_kg: 'Shipment weight',
  order_month: 'Order month',
  mode_Sea: 'Sea freight',
  mode_Air: 'Air freight',
  mode_Rail: 'Rail freight',
  mode_Road: 'Road freight',
  tier_Tier_1: 'Tier-1 supplier',
  tier_Tier_2: 'Tier-2 supplier',
  tier_Tier_3: 'Tier-3 supplier',
};

function formatFeatureLabel(raw: string): string {
  return FEATURE_LABELS[raw] ?? raw.replace(/_/g, ' ');
}

function formatFeatureValue(raw: string, value: number): string {
  if (raw === 'warehouse_capacity_utilization_pct') return `${value.toFixed(0)}%`;
  if (raw === 'shipping_cost_usd') return formatUsd(value);
  if (raw === 'distance_km') return formatKm(value);
  if (raw === 'weight_kg') return formatKg(value);
  if (raw.startsWith('mode_') || raw.startsWith('tier_')) return value >= 0.5 ? 'yes' : 'no';
  if (raw === 'supplier_avg_lead_time_days') return `${value.toFixed(1)}d`;
  if (raw === 'order_month') return `M${Math.round(value)}`;
  return value.toFixed(2);
}

const DEFAULT_SLA_PENALTY_USD = 4500;

export function buildShipmentCopilotPrompt(shipment: ShipmentSummary): string {
  return (
    `Analyze shipment ${shipment.shipment_id} from ${shipment.supplier_name} ` +
    `(${shipment.carrier_mode} freight to ${shipment.warehouse_name}, ` +
    `port congestion ${shipment.port_congestion_index.toFixed(2)}): ` +
    `what SLA late-delivery penalties apply, and what port congestion or expedite actions are recommended?`
  );
}

export function ShipmentInspector({
  shipment,
  carriers,
  proposals = [],
  onAskCopilot,
  onOpenApprovals,
}: ShipmentInspectorProps) {
  const [targetMode, setTargetMode] = useState<TransportMode>(() =>
    shipment?.carrier_mode === 'Air' ? 'Sea' : 'Air'
  );
  const [targetCarrierId, setTargetCarrierId] = useState<string>('');
  const [stressMode, setStressMode] = useState<boolean>(false);
  const [createdProposal, setCreatedProposal] = useState<RerouteProposal | null>(null);
  const [proposalError, setProposalError] = useState<string | null>(null);
  const createProposalMutation = useCreateProposal();
  const [customFeatures, setCustomFeatures] = useState<ShipmentFeatures | null>(() =>
    shipment ? shipmentToFeatures(shipment) : null
  );
  const [debouncedFeatures, setDebouncedFeatures] = useState<ShipmentFeatures | null>(() =>
    shipment ? shipmentToFeatures(shipment) : null
  );

  useEffect(() => {
    if (!shipment) {
      setCustomFeatures(null);
      setDebouncedFeatures(null);
      setCreatedProposal(null);
      setProposalError(null);
      return;
    }
    setTargetCarrierId('');
    setTargetMode(shipment.carrier_mode === 'Air' ? 'Sea' : 'Air');
    setCreatedProposal(null);
    setProposalError(null);
    const base = shipmentToFeatures(shipment);
    setCustomFeatures(base);
    setDebouncedFeatures(base);
  }, [shipment?.shipment_id, shipment?.carrier_mode]);

  useEffect(() => {
    if (!stressMode || !customFeatures) return;
    const timer = window.setTimeout(() => {
      setDebouncedFeatures(customFeatures);
    }, 220);
    return () => window.clearTimeout(timer);
  }, [stressMode, customFeatures]);

  const basePredQuery = useDelayPrediction(shipment);
  const customPredQuery = useCustomDelayPrediction(debouncedFeatures, stressMode);
  const activePredQuery = stressMode ? customPredQuery : basePredQuery;

  const simInput = useMemo(() => {
    if (!shipment) return null;
    if (targetCarrierId) {
      return {
        shipment_id: shipment.shipment_id,
        new_carrier_id: targetCarrierId,
        new_mode: null,
      };
    }
    return {
      shipment_id: shipment.shipment_id,
      new_mode: targetMode,
      new_carrier_id: null,
    };
  }, [shipment, targetCarrierId, targetMode]);

  const simQuery = useScenarioSimulation(simInput);

  const pred = activePredQuery.data;
  const basePred = basePredQuery.data;
  const sim = simQuery.data;

  const shapItems = useMemo(() => {
    const factors = pred?.top_shap_factors ?? [];
    const maxAbs = Math.max(...factors.map((f) => Math.abs(f.shap_value)), 0.35);
    const hasPos = factors.some((f) => f.shap_value > 0);
    const hasNeg = factors.some((f) => f.shap_value < 0);
    const bipolar = hasPos && hasNeg;
    return {
      bipolar,
      items: factors.map((f) => ({
        raw: f.feature,
        label: formatFeatureLabel(f.feature),
        formattedVal: formatFeatureValue(f.feature, f.feature_value),
        value: f.feature_value,
        shap: f.shap_value,
        barPct: bipolar
          ? Math.min(48, Math.max(4, Math.round((Math.abs(f.shap_value) / maxAbs) * 48)))
          : Math.min(96, Math.max(6, Math.round((Math.abs(f.shap_value) / maxAbs) * 96))),
      })),
    };
  }, [pred]);

  const feasibleModes = useMemo(
    () =>
      shipment
        ? getFeasibleModes(
            shipment.supplier_country,
            shipment.warehouse_region,
            shipment.carrier_mode
          )
        : MODES,
    [shipment]
  );

  const matchedProposal = useMemo(() => {
    if (!shipment || !sim) return null;
    if (
      createdProposal &&
      createdProposal.shipment_id === shipment.shipment_id &&
      createdProposal.target_carrier_id === sim.alternative.carrier_id &&
      createdProposal.target_mode === sim.alternative.mode
    ) {
      return createdProposal;
    }
    return (
      proposals.find(
        (p) =>
          p.shipment_id === shipment.shipment_id &&
          p.target_carrier_id === sim.alternative.carrier_id &&
          p.target_mode === sim.alternative.mode
      ) ?? null
    );
  }, [shipment, sim, createdProposal, proposals]);

  if (!shipment) {
    return (
      <div className="p-8 text-xs font-mono text-muted text-center">
        Select a shipment object to inspect model attribution and action proposals.
      </div>
    );
  }

  const approvalBadge = sim ? formatApprovalLevel(sim.approval_level) : null;
  const stressDeltaPP =
    stressMode && pred && basePred
      ? (pred.delay_probability - basePred.delay_probability) * 100
      : null;

  async function handleStageProposal() {
    if (!shipment || !sim || createProposalMutation.isPending) return;
    setProposalError(null);
    try {
      const saved = await createProposalMutation.mutateAsync({
        shipment_id: shipment.shipment_id,
        new_carrier_id: targetCarrierId || null,
        new_mode: targetCarrierId ? null : targetMode,
        requested_by: 'Control Tower Operator',
      });
      setCreatedProposal(saved);
    } catch (err) {
      setProposalError(
        err instanceof Error ? err.message : 'Failed to stage reroute proposal'
      );
    }
  }

  function updateCustomField<K extends keyof ShipmentFeatures>(
    key: K,
    value: ShipmentFeatures[K]
  ) {
    setCustomFeatures((prev) => {
      const base = prev ?? shipmentToFeatures(shipment!);
      if (key === 'carrier_mode') {
        const mode = value as TransportMode;
        return {
          ...base,
          carrier_mode: mode,
          carrier_base_cost_per_kg: BASE_RATE_BY_MODE[mode],
        };
      }
      return { ...base, [key]: value };
    });
  }

  return (
    <div className="divide-y divide-line">
      {/* Ontology Object View Header */}
      <div className="p-4 bg-sidebar space-y-3">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 space-y-1.5">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-mono text-[9px] font-semibold uppercase tracking-wider px-1.5 py-0.5 rounded-[2px] bg-brand-soft text-brand-text border border-brand/30">
                Shipment
              </span>
              <span className="font-mono text-sm font-semibold text-ink">
                {shipment.shipment_id}
              </span>
              {pred && (
                <span
                  className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[2px] font-mono text-[10px] font-semibold uppercase border ${
                    pred.risk_tier === 'high'
                      ? 'bg-risk/12 text-risk border-risk/35'
                      : pred.risk_tier === 'medium'
                        ? 'bg-warn/12 text-warn border-warn/35'
                        : 'bg-ok/12 text-ok border-ok/35'
                  }`}
                >
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${
                      pred.risk_tier === 'high'
                        ? 'bg-risk'
                        : pred.risk_tier === 'medium'
                          ? 'bg-warn'
                          : 'bg-ok'
                    }`}
                  />
                  {pred.risk_tier} risk
                </span>
              )}
            </div>

            {/* Linked Ontology Entities */}
            <div
              className="flex items-center gap-1.5 text-xs text-ink min-w-0"
              title={`${shipment.supplier_name} -> ${shipment.warehouse_name}`}
            >
              <span className="truncate font-medium">{shipment.supplier_name}</span>
              <ArrowRight className="w-3 h-3 text-muted shrink-0" />
              <span className="truncate text-muted">{shipment.warehouse_name}</span>
            </div>

            <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono tabular-nums text-muted">
              <span>{shipment.carrier_mode.toUpperCase()}</span>
              <span className="text-line">|</span>
              <span>{formatKg(shipment.weight_kg)}</span>
              <span className="text-line">|</span>
              <span>{formatUsd(shipment.shipping_cost_usd)}</span>
              <span className="text-line">|</span>
              <span>{formatKm(shipment.distance_km)}</span>
            </div>
          </div>

          <div className="text-right shrink-0 pl-2">
            <div
              className={`text-2xl font-semibold tracking-tight font-mono tabular-nums leading-none ${
                pred?.risk_tier === 'high'
                  ? 'text-risk'
                  : pred?.risk_tier === 'medium'
                    ? 'text-warn'
                    : 'text-ok'
              }`}
            >
              {activePredQuery.isLoading && !pred
                ? '...'
                : pred
                  ? `${(pred.delay_probability * 100).toFixed(1)}%`
                  : '—'}
            </div>
            <div className="text-[10px] font-mono uppercase tracking-wider text-muted mt-1.5 tabular-nums">
              {stressDeltaPP !== null ? (
                <span className={stressDeltaPP <= 0 ? 'text-ok' : 'text-risk'}>
                  {stressDeltaPP >= 0 ? '+' : ''}
                  {stressDeltaPP.toFixed(1)} pp vs base
                </span>
              ) : (
                'Delay prob'
              )}
            </div>
          </div>
        </div>

        {/* Mode Switcher + AIP Escalation */}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
          <div
            className="inline-flex rounded-[3px] bg-well border border-line p-0.5 text-[11px]"
            role="tablist"
            aria-label="Prediction input mode"
          >
            <button
              type="button"
              role="tab"
              aria-selected={!stressMode}
              onClick={() => setStressMode(false)}
              className={`ui-btn px-2.5 h-6 rounded-[2px] font-medium cursor-pointer ${
                !stressMode
                  ? 'bg-elevated text-ink border border-line'
                  : 'text-muted hover:text-ink border border-transparent'
              }`}
            >
              Shipment
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={stressMode}
              onClick={() => setStressMode(true)}
              className={`ui-btn px-2.5 h-6 rounded-[2px] font-medium cursor-pointer ${
                stressMode
                  ? 'bg-elevated text-ink border border-line'
                  : 'text-muted hover:text-ink border border-transparent'
              }`}
            >
              Custom Stress-Test
            </button>
          </div>

          {onAskCopilot && (
            <button
              type="button"
              onClick={() => onAskCopilot(buildShipmentCopilotPrompt(shipment))}
              className="ui-btn inline-flex items-center gap-1.5 px-2.5 h-7 rounded-[3px] border border-aip/45 bg-aip/12 hover:bg-aip/20 text-ink text-[11px] font-medium cursor-pointer"
            >
              <Sparkles className="w-3 h-3 text-aip shrink-0" />
              Ask Copilot about {shipment.shipment_id}
            </button>
          )}
        </div>

        {/* What-If Stress-Test Sandbox */}
        {stressMode && customFeatures && (
          <div className="p-3 rounded-[3px] bg-well border border-line space-y-3 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-[10px] font-semibold uppercase tracking-wider text-ink">
                Scenario Sandbox Parameters
              </span>
              <button
                type="button"
                onClick={() => {
                  const base = shipmentToFeatures(shipment);
                  setCustomFeatures(base);
                  setDebouncedFeatures(base);
                }}
                className="ui-btn inline-flex items-center gap-1 text-[11px] text-muted hover:text-ink cursor-pointer"
              >
                <RotateCcw className="w-3 h-3" />
                Reset
              </button>
            </div>

            <div className="grid grid-cols-4 gap-1" role="group" aria-label="Stress test carrier mode">
              {MODES.map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => updateCustomField('carrier_mode', m)}
                  className={`ui-btn h-7 rounded-[2px] border text-[11px] font-mono font-medium cursor-pointer ${
                    customFeatures.carrier_mode === m
                      ? 'bg-brand text-brand-ink border-brand'
                      : 'bg-panel text-ink border-line hover:bg-elevated'
                  }`}
                >
                  {m}
                </button>
              ))}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-2.5">
              <label className="space-y-1 block">
                <div className="flex justify-between text-[11px]">
                  <span className="text-muted">Port Congestion</span>
                  <span className="font-mono tabular-nums text-ink">
                    {customFeatures.port_congestion_index.toFixed(2)}
                  </span>
                </div>
                <input
                  type="range"
                  aria-label="Port Congestion"
                  min={0}
                  max={1}
                  step={0.01}
                  value={customFeatures.port_congestion_index}
                  onChange={(e) =>
                    updateCustomField('port_congestion_index', Number(e.target.value))
                  }
                  className="clean-range w-full"
                />
              </label>

              <label className="space-y-1 block">
                <div className="flex justify-between text-[11px]">
                  <span className="text-muted">Weather Risk</span>
                  <span className="font-mono tabular-nums text-ink">
                    {customFeatures.weather_risk_index.toFixed(2)}
                  </span>
                </div>
                <input
                  type="range"
                  aria-label="Weather Risk"
                  min={0}
                  max={1}
                  step={0.01}
                  value={customFeatures.weather_risk_index}
                  onChange={(e) =>
                    updateCustomField('weather_risk_index', Number(e.target.value))
                  }
                  className="clean-range w-full"
                />
              </label>

              <label className="space-y-1 block">
                <div className="flex justify-between text-[11px]">
                  <span className="text-muted">Hub Utilization</span>
                  <span className="font-mono tabular-nums text-ink">
                    {Math.round(customFeatures.warehouse_capacity_utilization_pct)}%
                  </span>
                </div>
                <input
                  type="range"
                  aria-label="Warehouse Utilization"
                  min={30}
                  max={100}
                  step={1}
                  value={customFeatures.warehouse_capacity_utilization_pct}
                  onChange={(e) =>
                    updateCustomField(
                      'warehouse_capacity_utilization_pct',
                      Number(e.target.value)
                    )
                  }
                  className="clean-range w-full"
                />
              </label>

              <label className="space-y-1 block">
                <div className="flex justify-between text-[11px]">
                  <span className="text-muted">Supplier Reliability</span>
                  <span className="font-mono tabular-nums text-ink">
                    {customFeatures.supplier_reliability_score.toFixed(2)}
                  </span>
                </div>
                <input
                  type="range"
                  aria-label="Supplier Reliability"
                  min={0.45}
                  max={0.99}
                  step={0.01}
                  value={customFeatures.supplier_reliability_score}
                  onChange={(e) =>
                    updateCustomField(
                      'supplier_reliability_score',
                      Number(e.target.value)
                    )
                  }
                  className="clean-range w-full"
                />
              </label>
            </div>
          </div>
        )}
      </div>

      {/* Model Attribution (TreeSHAP) */}
      <div className="p-4 space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <div className="min-w-0">
            <h3 className="text-[10px] font-semibold uppercase tracking-wider text-muted">
              Model Attribution · TreeSHAP
            </h3>
            <div className="text-[9px] font-mono text-muted/80 tabular-nums">
              log-odds impact{pred ? ` · base ${pred.base_value >= 0 ? '+' : ''}${pred.base_value.toFixed(2)}` : ''}
            </div>
          </div>
          <div className="flex items-center gap-3 text-[10px] font-mono text-muted shrink-0">
            <span className="flex items-center gap-1">
              <span className="w-1.5 h-1.5 rounded-[1px] bg-ok" />
              LOWER
            </span>
            <span className="flex items-center gap-1">
              <span className="w-1.5 h-1.5 rounded-[1px] bg-risk" />
              HIGHER
            </span>
          </div>
        </div>

        {activePredQuery.isError ? (
          <div className="text-xs text-risk flex items-center gap-2">
            <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
            <span>Prediction unavailable: {activePredQuery.error.message}</span>
          </div>
        ) : activePredQuery.isLoading && !pred ? (
          <div className="space-y-2">
            {Array.from({ length: 5 }).map((_, i) => (
              <div key={i} className="h-4 rounded-[2px] bg-well animate-pulse" />
            ))}
          </div>
        ) : (
          <div className="space-y-2">
            {shapItems.items.map((item) => {
              const increases = item.shap >= 0;
              return (
                <div
                  key={item.raw}
                  className="grid grid-cols-12 items-center gap-2 text-xs"
                  title={`${item.label} = ${item.formattedVal} (${item.shap >= 0 ? '+' : ''}${item.shap.toFixed(3)} log-odds)`}
                >
                  <div className="col-span-6 text-ink truncate text-[11px]">
                    <span>{item.label}</span>{' '}
                    <span className="font-mono text-[10px] text-muted">
                      ({item.formattedVal})
                    </span>
                  </div>
                  <div className="col-span-4 relative h-3 rounded-[2px] bg-well border border-line-subtle overflow-hidden">
                    {shapItems.bipolar && (
                      <div className="absolute top-0 bottom-0 left-1/2 w-px bg-line" />
                    )}
                    <div
                      className={`absolute top-[2px] bottom-[2px] rounded-[1px] ${
                        increases ? 'bg-risk' : 'bg-ok'
                      }`}
                      style={{
                        ...(shapItems.bipolar
                          ? increases
                            ? { left: '50%', width: `${item.barPct}%` }
                            : { right: '50%', width: `${item.barPct}%` }
                          : { left: '2%', width: `${item.barPct}%` }),
                        transition: 'width 180ms cubic-bezier(0.22, 1, 0.36, 1)',
                      }}
                    />
                  </div>
                  <div
                    className={`col-span-2 text-right font-mono text-[11px] tabular-nums ${
                      increases ? 'text-risk' : 'text-ok'
                    }`}
                  >
                    {increases ? '+' : ''}
                    {item.shap.toFixed(2)}
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {/* Live World Mode External Provenance Links */}
        {shipment.live_signal_provenance && shipment.live_signal_provenance.length > 0 && (
          <div className="pt-2.5 mt-2.5 border-t border-line-subtle space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-brand-text">
                <Globe className="w-3 h-3 shrink-0" />
                Live World Signal Provenance
              </span>
              <span className="font-mono text-[9px] text-muted uppercase">
                Verified sources
              </span>
            </div>
            <div className="space-y-1">
              {shipment.live_signal_provenance.map((prov) => (
                <a
                  key={`${prov.signal_id}-${prov.feature_target}`}
                  href={prov.source_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  data-signal-provenance="true"
                  className="ui-btn flex items-center justify-between gap-2 px-2 py-1.5 rounded-[2px] bg-well border border-line hover:border-brand text-[11px]"
                >
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span className="font-mono text-[9px] font-semibold uppercase px-1 py-0.5 rounded-[2px] bg-panel border border-line text-ink shrink-0">
                      {prov.source.replace('_', '-')}
                    </span>
                    <span className="text-ink truncate">{prov.title}</span>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0 font-mono text-[10px] tabular-nums">
                    <span className="text-risk">
                      +{prov.delta.toFixed(2)} {formatFeatureLabel(prov.feature_target)}
                    </span>
                    <ExternalLink className="w-3 h-3 text-muted" />
                  </div>
                </a>
              ))}
            </div>
            <div className="text-[9px] font-mono text-muted">
              Attribution: GDACS (UN/EU) · Open-Meteo · GDELT · IMF PortWatch
            </div>
          </div>
        )}
      </div>

      {/* Action Proposal & Reroute Trade-Off Matrix */}
      <div className="p-4 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-[10px] font-semibold uppercase tracking-wider text-muted">
            Action Proposal · Reroute
          </h3>
          <span className="font-mono text-[10px] px-1.5 py-0.5 rounded-[2px] bg-well border border-line text-muted">
            BASE: {shipment.carrier_mode.toUpperCase()}
          </span>
        </div>

        <div className="grid grid-cols-4 gap-1" role="group" aria-label="Target transport mode">
          {MODES.map((mode) => {
            const active = !targetCarrierId && targetMode === mode;
            const isBaseline = shipment.carrier_mode === mode;
            const isFeasible = feasibleModes.includes(mode);
            return (
              <button
                key={mode}
                type="button"
                disabled={!isFeasible}
                title={
                  isFeasible
                    ? `Simulate ${mode} freight`
                    : `${mode} unavailable across transoceanic lane`
                }
                onClick={() => {
                  setTargetCarrierId('');
                  setTargetMode(mode);
                  setCreatedProposal(null);
                  setProposalError(null);
                }}
                className={`ui-btn h-7 rounded-[2px] text-[11px] font-mono font-medium border ${
                  !isFeasible
                    ? 'bg-well/40 text-muted/45 border-line-subtle cursor-not-allowed line-through'
                    : active
                      ? 'bg-brand-soft text-brand-text border-brand/60 font-semibold cursor-pointer'
                      : 'bg-well text-ink border-line hover:bg-elevated cursor-pointer'
                }`}
              >
                {mode}
                {isBaseline ? ' ·' : ''}
              </button>
            );
          })}
        </div>

        {carriers.length > 0 && (
          <select
            value={targetCarrierId}
            onChange={(e) => {
              setTargetCarrierId(e.target.value);
              setCreatedProposal(null);
              setProposalError(null);
            }}
            aria-label="Override specific carrier"
            className="w-full text-xs px-2.5 h-8 rounded-[3px] bg-well border border-line text-ink focus:outline-none focus:border-brand"
          >
            <option value="">Optimal carrier for {targetMode}</option>
            {carriers
              .filter((c) => feasibleModes.includes(c.mode))
              .map((c) => (
                <option key={c.carrier_id} value={c.carrier_id}>
                  {c.name} ({c.mode} · {(c.on_time_rate * 100).toFixed(0)}% OT · $
                  {c.base_cost_per_kg.toFixed(2)}/kg)
                </option>
              ))}
          </select>
        )}

        {simQuery.isError ? (
          <div className="text-xs text-risk">
            Simulation error: {simQuery.error.message}
          </div>
        ) : simQuery.isLoading ? (
          <div className="h-24 rounded-[3px] bg-well animate-pulse" />
        ) : sim ? (
          <div className="space-y-3 pt-0.5">
            {/* Blueprint Trade-Off Matrix */}
            <div className="grid grid-cols-3 divide-x divide-line border border-line rounded-[3px] bg-well text-xs">
              <div className="p-2.5 min-w-0">
                <div className="text-[10px] uppercase tracking-wider text-muted">
                  Projected Risk
                </div>
                <div className="mt-1 text-base font-mono font-semibold tabular-nums text-ink">
                  {(sim.alternative.delay_probability * 100).toFixed(1)}%
                </div>
                <div
                  className={`font-mono text-[11px] tabular-nums ${
                    sim.delay_probability_delta <= 0 ? 'text-ok' : 'text-risk'
                  }`}
                >
                  {sim.delay_probability_delta >= 0 ? '+' : ''}
                  {(sim.delay_probability_delta * 100).toFixed(1)} pp
                </div>
              </div>

              <div className="p-2.5 min-w-0">
                <div className="text-[10px] uppercase tracking-wider text-muted">
                  Cost Delta
                </div>
                <div className="mt-1 text-base font-mono font-semibold tabular-nums text-ink truncate">
                  {formatSignedUsd(sim.cost_delta_usd)}
                </div>
                <div className="font-mono text-[11px] tabular-nums text-muted truncate">
                  {formatUsd(sim.alternative.shipping_cost_usd)} total
                </div>
              </div>

              <div className="p-2.5 min-w-0">
                <div className="text-[10px] uppercase tracking-wider text-muted">
                  Carrier
                </div>
                <div
                  className="mt-1 text-xs font-medium text-ink truncate"
                  title={sim.alternative.carrier_name}
                >
                  {sim.alternative.carrier_name}
                </div>
                <div className="font-mono text-[11px] uppercase text-muted">
                  {sim.alternative.mode}
                </div>
              </div>
            </div>

            {/* Governance Approval Gate & Action Staging */}
            {approvalBadge && (
              <div className="p-3 rounded-[3px] bg-sidebar border border-line space-y-2 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-muted">
                    <ShieldCheck className="w-3.5 h-3.5 text-muted" />
                    Approval Gate
                  </span>
                  <span
                    className={`font-mono text-[10px] font-semibold uppercase px-1.5 py-0.5 rounded-[2px] border ${
                      approvalBadge.tone === 'ok'
                        ? 'bg-ok/12 text-ok border-ok/35'
                        : approvalBadge.tone === 'warn'
                          ? 'bg-warn/12 text-warn border-warn/35'
                          : approvalBadge.tone === 'risk'
                            ? 'bg-risk/12 text-risk border-risk/35'
                            : 'bg-well text-muted border-line'
                    }`}
                  >
                    {approvalBadge.label}
                  </span>
                </div>
                <p className="text-[11px] text-muted leading-relaxed">
                  {sim.recommendation}
                </p>

                {/* Net Expected Value (Expected SLA Penalty Saved vs. Freight Cost Delta) */}
                {(() => {
                  const riskReduction = Math.max(0, -sim.delay_probability_delta);
                  const expectedSlaSaved = riskReduction * DEFAULT_SLA_PENALTY_USD;
                  const netEv = expectedSlaSaved - sim.cost_delta_usd;
                  const isPositive = netEv >= 0;
                  return (
                    <div className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-[2px] bg-well border border-line-subtle text-[11px]">
                      <span className="text-muted">
                        Est. Net Value{' '}
                        <span className="font-mono text-[10px]">
                          (${DEFAULT_SLA_PENALTY_USD.toLocaleString('en-US')} SLA)
                        </span>
                      </span>
                      <span
                        className={`font-mono font-semibold tabular-nums ${
                          isPositive ? 'text-ok' : 'text-warn'
                        }`}
                      >
                        {formatSignedUsd(netEv)}{' '}
                        <span className="text-[9px] uppercase font-normal">
                          {isPositive ? '· ROI+' : '· Cost > SLA'}
                        </span>
                      </span>
                    </div>
                  );
                })()}

                <div className="pt-1 space-y-1.5">
                  {proposalError && (
                    <div className="text-[11px] text-risk">{proposalError}</div>
                  )}
                  {matchedProposal ? (
                    <div
                      className={`w-full flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-[2px] border text-[11px] ${
                        matchedProposal.status === 'approved'
                          ? 'bg-ok/12 border-ok/35 text-ok'
                          : matchedProposal.status === 'rejected'
                            ? 'bg-risk/12 border-risk/35 text-risk'
                            : 'bg-warn/12 border-warn/35 text-warn'
                      }`}
                    >
                      <span className="inline-flex items-center gap-1.5 font-medium truncate">
                        <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
                        <span className="font-mono">{matchedProposal.proposal_id}</span>
                        <span>
                          · {matchedProposal.status.toUpperCase()} ({approvalBadge.label})
                        </span>
                      </span>
                      {onOpenApprovals && (
                        <button
                          type="button"
                          onClick={onOpenApprovals}
                          className="font-mono text-[10px] underline hover:opacity-80 shrink-0 cursor-pointer"
                        >
                          Open Ledger
                        </button>
                      )}
                    </div>
                  ) : (
                    <button
                      type="button"
                      disabled={createProposalMutation.isPending}
                      onClick={() => void handleStageProposal()}
                      className="ui-btn w-full h-8 rounded-[3px] bg-brand hover:opacity-95 disabled:opacity-50 text-brand-ink text-xs font-medium inline-flex items-center justify-center gap-1.5 cursor-pointer"
                    >
                      {createProposalMutation.isPending && (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      )}
                      Stage Reroute to {sim.alternative.mode} ({sim.alternative.carrier_name})
                    </button>
                  )}
                </div>
              </div>
            )}
          </div>
        ) : null}
      </div>
    </div>
  );
}
