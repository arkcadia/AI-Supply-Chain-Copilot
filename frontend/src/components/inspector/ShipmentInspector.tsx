import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRightLeft,
  MessageSquare,
  RotateCcw,
  ShieldCheck,
  SlidersHorizontal,
} from 'lucide-react';
import type {
  Carrier,
  ShipmentFeatures,
  ShipmentSummary,
  TransportMode,
} from '../../api/types';
import {
  shipmentToFeatures,
  useCustomDelayPrediction,
  useDelayPrediction,
  useScenarioSimulation,
} from '../../api/queries';
import { formatApprovalLevel } from '../../lib/geo';

interface ShipmentInspectorProps {
  shipment: ShipmentSummary | null;
  carriers: Carrier[];
  onAskCopilot?: (prompt: string) => void;
}

const MODES: TransportMode[] = ['Sea', 'Air', 'Rail', 'Road'];

const BASE_RATE_BY_MODE: Record<TransportMode, number> = {
  Air: 6.4,
  Sea: 0.85,
  Road: 1.95,
  Rail: 1.35,
};

const FEATURE_LABELS: Record<string, string> = {
  port_congestion_index: 'Port Congestion',
  weather_risk_index: 'Weather Risk',
  warehouse_capacity_utilization_pct: 'Warehouse Util. %',
  supplier_reliability_score: 'Supplier Reliability',
  supplier_avg_lead_time_days: 'Supplier Lead Time',
  carrier_on_time_rate: 'Carrier On-Time Rate',
  carrier_base_cost_per_kg: 'Carrier Base Rate',
  sea_x_port_congestion: 'Sea × Port Congestion',
  combined_partner_risk: 'Combined Partner Risk',
  cost_per_kg: 'Cost per kg',
  shipping_cost_usd: 'Shipping Cost',
  distance_km: 'Route Distance',
  weight_kg: 'Shipment Weight',
  order_month: 'Order Month',
  mode_Sea: 'Mode: Sea',
  mode_Air: 'Mode: Air',
  mode_Rail: 'Mode: Rail',
  mode_Road: 'Mode: Road',
  tier_Tier_1: 'Supplier: Tier-1',
  tier_Tier_2: 'Supplier: Tier-2',
  tier_Tier_3: 'Supplier: Tier-3',
};

function formatFeatureLabel(raw: string): string {
  return FEATURE_LABELS[raw] ?? raw.replace(/_/g, ' ');
}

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
  onAskCopilot,
}: ShipmentInspectorProps) {
  const [targetMode, setTargetMode] = useState<TransportMode>(() =>
    shipment?.carrier_mode === 'Air' ? 'Sea' : 'Air'
  );
  const [targetCarrierId, setTargetCarrierId] = useState<string>('');
  const [stressMode, setStressMode] = useState<boolean>(false);
  const [customFeatures, setCustomFeatures] = useState<ShipmentFeatures | null>(() =>
    shipment ? shipmentToFeatures(shipment) : null
  );
  const [debouncedFeatures, setDebouncedFeatures] = useState<ShipmentFeatures | null>(() =>
    shipment ? shipmentToFeatures(shipment) : null
  );

  // Sync defaults whenever the selected shipment changes
  useEffect(() => {
    if (!shipment) {
      setCustomFeatures(null);
      setDebouncedFeatures(null);
      return;
    }
    setTargetCarrierId('');
    setTargetMode(shipment.carrier_mode === 'Air' ? 'Sea' : 'Air');
    const base = shipmentToFeatures(shipment);
    setCustomFeatures(base);
    setDebouncedFeatures(base);
  }, [shipment?.shipment_id, shipment?.carrier_mode]);

  // Debounce live slider edits before calling POST /api/v1/predict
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
    return factors.map((f) => ({
      raw: f.feature,
      label: formatFeatureLabel(f.feature),
      value: f.feature_value,
      shap: f.shap_value,
      barPct: Math.min(48, Math.max(4, Math.round((Math.abs(f.shap_value) / maxAbs) * 48))),
    }));
  }, [pred]);

  if (!shipment) {
    return (
      <div className="bg-panel border border-line rounded-lg p-6 text-xs text-muted text-center">
        Select a shipment from the corridor map or queue to inspect live XGBoost + TreeSHAP risk drivers and run What-If rerouting.
      </div>
    );
  }

  const tierTone =
    pred?.risk_tier === 'high'
      ? 'text-risk bg-risk/15 border-risk/30'
      : pred?.risk_tier === 'medium'
        ? 'text-warn bg-warn/15 border-warn/30'
        : 'text-ok bg-ok/15 border-ok/30';

  const approvalBadge = sim ? formatApprovalLevel(sim.approval_level) : null;
  const stressDeltaPP =
    stressMode && pred && basePred
      ? (pred.delay_probability - basePred.delay_probability) * 100
      : null;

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
    <div className="space-y-4">
      {/* Delay Risk + TreeSHAP Card */}
      <div className="bg-panel border border-line rounded-lg p-4 space-y-4">
        <div className="flex items-start justify-between gap-3 pb-3 border-b border-line-subtle">
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-sm font-semibold text-ink">
                {shipment.shipment_id}
              </span>
              {pred && (
                <span
                  className={`text-[11px] px-2 py-0.5 rounded border font-semibold uppercase ${tierTone}`}
                >
                  {pred.risk_tier} risk
                </span>
              )}
              {stressMode && (
                <span className="text-[11px] px-2 py-0.5 rounded border border-brand/40 bg-brand/10 text-brand font-medium">
                  Stress-Test
                </span>
              )}
            </div>
            <p
              className="text-xs text-muted truncate"
              title={`${shipment.supplier_name} -> ${shipment.warehouse_name}`}
            >
              {shipment.supplier_name} ({shipment.carrier_mode}) &rarr;{' '}
              {shipment.warehouse_name}
            </p>
            <p className="text-[11px] font-mono text-muted">
              {shipment.weight_kg.toLocaleString()} kg ·{' '}
              {shipment.distance_km.toLocaleString()} km · Base $
              {shipment.shipping_cost_usd.toLocaleString()}
            </p>
          </div>

          <div className="text-right shrink-0">
            <div
              className={`text-2xl font-bold font-mono tabular-nums leading-none ${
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
            <div className="text-[11px] text-muted mt-1">
              {stressDeltaPP !== null ? (
                <span
                  className={`font-mono ${
                    stressDeltaPP <= 0 ? 'text-ok' : 'text-risk'
                  }`}
                >
                  {stressDeltaPP >= 0 ? '+' : ''}
                  {stressDeltaPP.toFixed(1)} pp vs base
                </span>
              ) : (
                'XGBoost Prob.'
              )}
            </div>
          </div>
        </div>

        {/* Action Row: Mode Toggle + Ask Copilot */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div
            className="inline-flex rounded-md border border-line bg-surface p-0.5 text-[11px]"
            role="tablist"
            aria-label="Prediction input mode"
          >
            <button
              type="button"
              role="tab"
              aria-selected={!stressMode}
              onClick={() => setStressMode(false)}
              className={`px-2.5 py-1 rounded font-medium transition-colors cursor-pointer ${
                !stressMode
                  ? 'bg-panel text-ink shadow-xs'
                  : 'text-muted hover:text-ink'
              }`}
            >
              Shipment
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={stressMode}
              onClick={() => setStressMode(true)}
              className={`inline-flex items-center gap-1 px-2.5 py-1 rounded font-medium transition-colors cursor-pointer ${
                stressMode
                  ? 'bg-panel text-brand shadow-xs'
                  : 'text-muted hover:text-ink'
              }`}
            >
              <SlidersHorizontal className="w-3 h-3" />
              Custom Stress-Test
            </button>
          </div>

          {onAskCopilot && (
            <button
              type="button"
              onClick={() => onAskCopilot(buildShipmentCopilotPrompt(shipment))}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md bg-brand/15 hover:bg-brand/25 border border-brand/30 text-brand text-[11px] font-medium transition-colors cursor-pointer"
            >
              <MessageSquare className="w-3.5 h-3.5" />
              Ask Copilot about {shipment.shipment_id}
            </button>
          )}
        </div>

        {/* Custom Stress-Test Sliders */}
        {stressMode && customFeatures && (
          <div className="p-3 rounded-md bg-surface border border-line-subtle space-y-2.5 text-[11px]">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-ink">
                Hypothetical Feature Overrides
              </span>
              <button
                type="button"
                onClick={() => {
                  const base = shipmentToFeatures(shipment);
                  setCustomFeatures(base);
                  setDebouncedFeatures(base);
                }}
                className="inline-flex items-center gap-1 text-muted hover:text-ink cursor-pointer"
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
                  className={`py-1 rounded border font-medium cursor-pointer transition-colors ${
                    customFeatures.carrier_mode === m
                      ? 'bg-brand text-brand-ink border-brand'
                      : 'bg-panel text-ink border-line hover:bg-elevated'
                  }`}
                >
                  {m}
                </button>
              ))}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-2">
              <label className="space-y-1 block">
                <div className="flex justify-between">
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
                  className="w-full accent-brand"
                />
              </label>

              <label className="space-y-1 block">
                <div className="flex justify-between">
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
                  className="w-full accent-brand"
                />
              </label>

              <label className="space-y-1 block">
                <div className="flex justify-between">
                  <span className="text-muted">Warehouse Util.</span>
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
                  className="w-full accent-brand"
                />
              </label>

              <label className="space-y-1 block">
                <div className="flex justify-between">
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
                  className="w-full accent-brand"
                />
              </label>
            </div>
          </div>
        )}

        {/* Clean Zero-Overlap Diverging TreeSHAP Waterfall */}
        <div className="space-y-2.5">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-xs font-semibold text-ink">Top-5 TreeSHAP Drivers</h3>
            <div className="flex items-center gap-2.5 text-[11px] text-muted">
              <span className="flex items-center gap-1">
                <span className="w-2 h-2 rounded-xs bg-ok" />
                Reduces
              </span>
              <span className="flex items-center gap-1">
                <span className="w-2 h-2 rounded-xs bg-risk" />
                Increases
              </span>
            </div>
          </div>

          {activePredQuery.isError ? (
            <div className="p-3 rounded-md bg-risk/10 border border-risk/30 text-xs text-risk flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>Prediction unavailable: {activePredQuery.error.message}</span>
            </div>
          ) : activePredQuery.isLoading && !pred ? (
            <div className="space-y-2">
              {Array.from({ length: 5 }).map((_, i) => (
                <div key={i} className="h-6 rounded bg-surface animate-pulse" />
              ))}
            </div>
          ) : (
            <div className="space-y-2">
              {shapItems.map((item) => {
                const increases = item.shap >= 0;
                return (
                  <div
                    key={item.raw}
                    className="grid grid-cols-12 items-center gap-2 text-[11px]"
                    title={`${item.raw} = ${item.value} (SHAP ${item.shap >= 0 ? '+' : ''}${item.shap.toFixed(3)})`}
                  >
                    <div className="col-span-5 text-ink truncate font-medium">
                      {item.label}
                    </div>
                    <div className="col-span-5 relative h-4 rounded bg-surface border border-line-subtle overflow-hidden">
                      <div className="absolute top-0 bottom-0 left-1/2 w-px bg-line" />
                      <div
                        className={`absolute top-0.5 bottom-0.5 rounded-xs transition-all duration-200 ${
                          increases ? 'bg-risk' : 'bg-ok'
                        }`}
                        style={
                          increases
                            ? { left: '50%', width: `${item.barPct}%` }
                            : { right: '50%', width: `${item.barPct}%` }
                        }
                      />
                    </div>
                    <div
                      className={`col-span-2 text-right font-mono tabular-nums font-medium ${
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
        </div>
      </div>

      {/* Inline What-If Rerouting Simulator */}
      <div className="bg-panel border border-line rounded-lg p-4 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-xs font-semibold text-ink flex items-center gap-1.5">
            <ArrowRightLeft className="w-3.5 h-3.5 text-brand shrink-0" />
            What-If Mode &amp; Carrier Simulator
          </h3>
          <span className="text-[11px] font-mono text-muted shrink-0">/api/v1/simulate</span>
        </div>

        {/* Mode Buttons */}
        <div className="grid grid-cols-4 gap-1.5" role="group" aria-label="Target transport mode">
          {MODES.map((mode) => {
            const active = !targetCarrierId && targetMode === mode;
            const isBaseline = shipment.carrier_mode === mode;
            return (
              <button
                key={mode}
                type="button"
                onClick={() => {
                  setTargetCarrierId('');
                  setTargetMode(mode);
                }}
                className={`py-1.5 rounded-md text-xs font-medium border transition-colors cursor-pointer ${
                  active
                    ? 'bg-brand text-brand-ink border-brand'
                    : 'bg-surface text-ink border-line hover:bg-elevated'
                }`}
              >
                {mode}
                {isBaseline ? ' •' : ''}
              </button>
            );
          })}
        </div>

        {/* Optional Specific Carrier Override */}
        {carriers.length > 0 && (
          <select
            value={targetCarrierId}
            onChange={(e) => setTargetCarrierId(e.target.value)}
            aria-label="Override specific carrier"
            className="w-full text-xs px-2.5 py-1.5 rounded-md bg-surface border border-line text-ink focus:outline-none focus:border-brand"
          >
            <option value="">Auto-select best carrier for {targetMode} mode</option>
            {carriers.map((c) => (
              <option key={c.carrier_id} value={c.carrier_id}>
                {c.carrier_id} — {c.name} ({c.mode}, {(c.on_time_rate * 100).toFixed(0)}% OT, $
                {c.base_cost_per_kg.toFixed(2)}/kg)
              </option>
            ))}
          </select>
        )}

        {/* Live Simulation Output */}
        {simQuery.isError ? (
          <div className="p-2.5 rounded-md bg-risk/10 border border-risk/30 text-xs text-risk">
            Simulation error: {simQuery.error.message}
          </div>
        ) : simQuery.isLoading ? (
          <div className="h-24 rounded-md bg-surface animate-pulse" />
        ) : sim ? (
          <div className="space-y-2.5">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-xs">
              <div className="p-2.5 rounded-md bg-surface border border-line-subtle min-w-0">
                <div className="text-[11px] text-muted">Alt. Risk</div>
                <div className="mt-1 text-base font-mono font-semibold tabular-nums text-ink">
                  {(sim.alternative.delay_probability * 100).toFixed(1)}%
                </div>
                <div
                  className={`text-[11px] font-mono tabular-nums ${
                    sim.delay_probability_delta <= 0 ? 'text-ok' : 'text-risk'
                  }`}
                >
                  {sim.delay_probability_delta >= 0 ? '+' : ''}
                  {(sim.delay_probability_delta * 100).toFixed(1)} pp
                </div>
              </div>

              <div className="p-2.5 rounded-md bg-surface border border-line-subtle min-w-0">
                <div className="text-[11px] text-muted">Cost Delta</div>
                <div className="mt-1 text-base font-mono font-semibold tabular-nums text-ink truncate">
                  {sim.cost_delta_usd >= 0 ? '+$' : '-$'}
                  {Math.abs(Math.round(sim.cost_delta_usd)).toLocaleString()}
                </div>
                <div className="text-[11px] font-mono text-muted truncate">
                  New ${Math.round(sim.alternative.shipping_cost_usd).toLocaleString()}
                </div>
              </div>

              <div className="p-2.5 rounded-md bg-surface border border-line-subtle min-w-0">
                <div className="text-[11px] text-muted">Alt. Carrier</div>
                <div
                  className="mt-1 text-xs font-medium text-ink truncate"
                  title={sim.alternative.carrier_name}
                >
                  {sim.alternative.carrier_name}
                </div>
                <div className="text-[11px] font-mono text-muted">
                  {sim.alternative.mode}
                </div>
              </div>
            </div>

            {approvalBadge && (
              <div className="p-3 rounded-md bg-surface border border-line-subtle space-y-1.5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="flex items-center gap-1.5 text-muted">
                    <ShieldCheck className="w-3.5 h-3.5 text-brand shrink-0" />
                    Expedite SOP Gate
                  </span>
                  <span
                    className={`px-2 py-0.5 rounded text-[11px] font-medium border ${
                      approvalBadge.tone === 'ok'
                        ? 'text-ok bg-ok/10 border-ok/30'
                        : approvalBadge.tone === 'warn'
                          ? 'text-warn bg-warn/10 border-warn/30'
                          : approvalBadge.tone === 'risk'
                            ? 'text-risk bg-risk/10 border-risk/30'
                            : 'text-muted bg-panel border-line'
                    }`}
                  >
                    {approvalBadge.label}
                  </span>
                </div>
                <p className="text-[11px] text-muted leading-relaxed">
                  {sim.recommendation}
                </p>
              </div>
            )}
          </div>
        ) : null}
      </div>
    </div>
  );
}
