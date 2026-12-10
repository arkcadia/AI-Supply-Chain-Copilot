import { useEffect, useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AlertTriangle, ArrowRightLeft, ShieldCheck } from 'lucide-react';
import type { Carrier, ShipmentSummary, TransportMode } from '../../api/types';
import { useDelayPrediction, useScenarioSimulation } from '../../api/queries';
import { formatApprovalLevel } from '../../lib/geo';

interface ShipmentInspectorProps {
  shipment: ShipmentSummary | null;
  carriers: Carrier[];
}

const MODES: TransportMode[] = ['Sea', 'Air', 'Rail', 'Road'];

export function ShipmentInspector({ shipment, carriers }: ShipmentInspectorProps) {
  const [targetMode, setTargetMode] = useState<TransportMode>('Air');
  const [targetCarrierId, setTargetCarrierId] = useState<string>('');

  // Pick a meaningful alternative mode whenever the selected shipment changes
  useEffect(() => {
    if (!shipment) return;
    setTargetCarrierId('');
    setTargetMode(shipment.carrier_mode === 'Air' ? 'Sea' : 'Air');
  }, [shipment?.shipment_id, shipment?.carrier_mode]);

  const predQuery = useDelayPrediction(shipment);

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

  if (!shipment) {
    return (
      <div className="bg-panel border border-line rounded-lg p-6 text-xs text-muted text-center">
        Select a shipment from the corridor map or queue to inspect live XGBoost + TreeSHAP risk drivers and run What-If rerouting.
      </div>
    );
  }

  const pred = predQuery.data;
  const sim = simQuery.data;
  const shapData = useMemo(
    () =>
      (pred?.top_shap_factors ?? []).map((f) => ({
        name: f.feature.replace(/_/g, ' '),
        shap: Number(f.shap_value.toFixed(3)),
        rawVal: f.feature_value,
      })),
    [pred]
  );

  const tierTone =
    pred?.risk_tier === 'high'
      ? 'text-risk bg-risk/15 border-risk/30'
      : pred?.risk_tier === 'medium'
        ? 'text-warn bg-warn/15 border-warn/30'
        : 'text-ok bg-ok/15 border-ok/30';

  const approvalBadge = sim ? formatApprovalLevel(sim.approval_level) : null;

  return (
    <div className="space-y-4">
      {/* Delay Risk + TreeSHAP Card */}
      <div className="bg-panel border border-line rounded-lg p-4 space-y-3.5">
        <div className="flex items-start justify-between gap-2 pb-3 border-b border-line-subtle">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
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
            </div>
            <p className="text-xs text-muted mt-0.5 truncate">
              {shipment.supplier_name} ({shipment.carrier_mode}) &rarr; {shipment.warehouse_name}
            </p>
            <p className="text-[11px] font-mono text-muted mt-0.5">
              {shipment.weight_kg.toLocaleString()} kg · {shipment.distance_km.toLocaleString()} km · Base ${shipment.shipping_cost_usd.toLocaleString()}
            </p>
          </div>

          <div className="text-right shrink-0">
            <div
              className={`text-2xl font-bold font-mono tabular-nums ${
                pred?.risk_tier === 'high'
                  ? 'text-risk'
                  : pred?.risk_tier === 'medium'
                    ? 'text-warn'
                    : 'text-ok'
              }`}
            >
              {predQuery.isLoading
                ? '...'
                : pred
                  ? `${(pred.delay_probability * 100).toFixed(1)}%`
                  : '—'}
            </div>
            <div className="text-[11px] text-muted">XGBoost Prob.</div>
          </div>
        </div>

        {/* SHAP Diverging Chart */}
        <div>
          <div className="flex items-center justify-between mb-1.5">
            <h3 className="text-xs font-semibold text-ink">
              Top-5 TreeSHAP Risk Drivers
            </h3>
            <span className="text-[11px] text-muted">Log-odds impact</span>
          </div>

          {predQuery.isError ? (
            <div className="p-3 rounded-md bg-risk/10 border border-risk/30 text-xs text-risk flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>Prediction unavailable: {predQuery.error.message}</span>
            </div>
          ) : predQuery.isLoading ? (
            <div className="h-44 rounded-md bg-surface animate-pulse" />
          ) : (
            <div className="h-48 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={shapData}
                  layout="vertical"
                  margin={{ top: 4, right: 16, left: 4, bottom: 4 }}
                >
                  <XAxis
                    type="number"
                    tick={{ fontSize: 10, fill: 'var(--text-muted)' }}
                    axisLine={{ stroke: 'var(--border-line)' }}
                    tickLine={false}
                  />
                  <YAxis
                    type="category"
                    dataKey="name"
                    width={142}
                    tick={{ fontSize: 10, fill: 'var(--text-ink)' }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <ReferenceLine x={0} stroke="var(--border-line)" />
                  <Tooltip
                    cursor={{ fill: 'var(--bg-elevated)', opacity: 0.4 }}
                    contentStyle={{
                      background: 'var(--bg-panel)',
                      border: '1px solid var(--border-line)',
                      borderRadius: '6px',
                      fontSize: '11px',
                      color: 'var(--text-ink)',
                    }}
                    formatter={(value: number) => [
                      `${value >= 0 ? '+' : ''}${value.toFixed(3)} log-odds`,
                      'SHAP',
                    ]}
                  />
                  <Bar dataKey="shap" radius={[3, 3, 3, 3]} barSize={14}>
                    {shapData.map((entry, idx) => (
                      <Cell
                        key={idx}
                        fill={entry.shap >= 0 ? 'var(--status-risk)' : 'var(--status-ok)'}
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>

      {/* Inline What-If Rerouting Simulator */}
      <div className="bg-panel border border-line rounded-lg p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-semibold text-ink flex items-center gap-1.5">
            <ArrowRightLeft className="w-3.5 h-3.5 text-brand" />
            What-If Mode &amp; Carrier Simulator
          </h3>
          <span className="text-[11px] font-mono text-muted">/api/v1/simulate</span>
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
            <div className="grid grid-cols-3 gap-2 text-xs">
              <div className="p-2.5 rounded-md bg-surface border border-line-subtle">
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

              <div className="p-2.5 rounded-md bg-surface border border-line-subtle">
                <div className="text-[11px] text-muted">Cost Delta</div>
                <div className="mt-1 text-base font-mono font-semibold tabular-nums text-ink">
                  {sim.cost_delta_usd >= 0 ? '+$' : '-$'}
                  {Math.abs(Math.round(sim.cost_delta_usd)).toLocaleString()}
                </div>
                <div className="text-[11px] font-mono text-muted">
                  New ${Math.round(sim.alternative.shipping_cost_usd).toLocaleString()}
                </div>
              </div>

              <div className="p-2.5 rounded-md bg-surface border border-line-subtle">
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
              <div className="p-2.5 rounded-md bg-surface border border-line-subtle space-y-1 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-1.5 text-muted">
                    <ShieldCheck className="w-3.5 h-3.5 text-brand" />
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
