import { useEffect, useRef, useState } from 'react';
import {
  Activity,
  Database,
  Globe,
  RotateCcw,
  Zap,
} from 'lucide-react';
import type {
  DisruptionState,
  FreshnessState,
  LiveSignalsSnapshot,
  ModelHealthResponse,
  ModelInfoResponse,
  SignalSource,
} from '../../api/types';

const SOURCE_LABELS: Record<SignalSource, string> = {
  gdacs: 'GDACS',
  open_meteo: 'Open-Meteo',
  gdelt: 'GDELT',
  portwatch: 'PortWatch',
};

function freshnessTone(state?: FreshnessState | string): string {
  if (state === 'FRESH') return 'bg-ok/12 text-ok border-ok/35';
  if (state === 'CACHED') return 'bg-brand-soft text-brand-text border-brand/35';
  if (state === 'STALE') return 'bg-warn/12 text-warn border-warn/35';
  return 'bg-well text-muted border-line';
}

interface DisruptionControlProps {
  disruptions?: DisruptionState;
  liveSignals?: LiveSignalsSnapshot;
  isBusy: boolean;
  onApply: (presetId: string) => void;
  onReset: () => void;
}

export function DisruptionControl({
  disruptions,
  liveSignals,
  isBusy,
  onApply,
  onReset,
}: DisruptionControlProps) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [open]);

  const active = disruptions?.active_preset ?? null;
  const presets = disruptions?.presets ?? [];
  const isLiveWorldActive =
    disruptions?.mode === 'live_world' || active?.preset_id === 'live_world';
  const liveCount = liveSignals?.active_count ?? disruptions?.live_signal_count ?? 0;
  const liveFreshness = liveSignals?.overall_freshness ?? disruptions?.live_freshness ?? 'CACHED';

  return (
    <div ref={rootRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-label="Disruption scenario injector"
        className={`ui-btn inline-flex items-center gap-1.5 px-2.5 h-7 rounded-[3px] border text-[11px] font-medium cursor-pointer ${
          isLiveWorldActive
            ? 'border-brand/60 bg-brand-soft text-brand-text'
            : active
              ? 'border-warn/60 bg-warn/15 text-warn'
              : 'border-line bg-panel hover:bg-elevated text-muted hover:text-ink'
        }`}
      >
        {isLiveWorldActive ? (
          <Globe className="w-3 h-3 shrink-0" />
        ) : (
          <Zap className="w-3 h-3 shrink-0" />
        )}
        <span className="hidden lg:inline">
          {isLiveWorldActive
            ? `Live World (${liveCount})`
            : active
              ? `Shock: ${active.name}`
              : 'Disruption Replay'}
        </span>
        <span className="lg:hidden">
          {isLiveWorldActive ? 'Live' : active ? 'Shock' : 'Replay'}
        </span>
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="Disruption scenario presets"
          className="absolute right-0 mt-1.5 w-80 sm:w-96 rounded-[3px] bg-panel border border-line shadow-2xl z-50 divide-y divide-line text-xs"
        >
          <div className="px-3.5 py-2.5 bg-sidebar flex items-center justify-between gap-2">
            <div>
              <div className="text-[10px] font-semibold uppercase tracking-wider text-ink">
                Disruption Scenario Injector
              </div>
              <div className="text-[11px] text-muted">
                Live World global feeds or synthetic shock presets
              </div>
            </div>
            {active && (
              <button
                type="button"
                disabled={isBusy}
                onClick={() => {
                  onReset();
                  setOpen(false);
                }}
                className="ui-btn inline-flex items-center gap-1 px-2 h-6 rounded-[2px] bg-well border border-line text-[10px] font-mono text-ink hover:bg-elevated cursor-pointer"
              >
                <RotateCcw className="w-2.5 h-2.5" />
                Reset
              </button>
            )}
          </div>

          <div className="p-2.5 space-y-2 max-h-96 overflow-y-auto">
            {/* Live World Mode Real-World Global Feeds Toggle */}
            <button
              type="button"
              disabled={isBusy}
              onClick={() => {
                if (isLiveWorldActive) {
                  onReset();
                } else {
                  onApply('live_world');
                }
                setOpen(false);
              }}
              className={`ui-btn w-full text-left p-2.5 rounded-[3px] border space-y-1.5 cursor-pointer disabled:opacity-50 ${
                isLiveWorldActive
                  ? 'bg-brand-soft border-brand/60'
                  : 'bg-well border-line hover:border-brand'
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 font-medium text-ink">
                  <Globe className="w-3.5 h-3.5 text-brand-text shrink-0" />
                  Live World Mode
                </span>
                <div className="flex items-center gap-1">
                  <span
                    className={`font-mono text-[9px] font-semibold uppercase px-1.5 py-0.5 rounded-[2px] border ${freshnessTone(
                      liveFreshness
                    )}`}
                  >
                    {liveFreshness}
                  </span>
                  {isLiveWorldActive && (
                    <span className="font-mono text-[9px] font-semibold uppercase px-1.5 py-0.5 rounded-[2px] border bg-ok/12 text-ok border-ok/35">
                      ACTIVE
                    </span>
                  )}
                </div>
              </div>
              <p className="text-[11px] text-muted leading-snug">
                Project real-world GDACS disasters, Open-Meteo marine storms, GDELT port strikes,
                and IMF PortWatch chokepoint drops ({liveCount} active signals).
              </p>
              {liveSignals && liveSignals.sources.length > 0 && (
                <div className="flex flex-wrap items-center gap-1 pt-0.5">
                  {liveSignals.sources.map((src) => (
                    <span
                      key={src.source}
                      className="font-mono text-[9px] px-1.5 py-0.5 rounded-[2px] bg-panel border border-line text-muted tabular-nums"
                    >
                      {SOURCE_LABELS[src.source]} {src.active_signals}
                    </span>
                  ))}
                </div>
              )}
            </button>

            <div className="pt-1 text-[9px] font-mono font-semibold uppercase tracking-wider text-muted px-0.5">
              Synthetic Scenario Presets
            </div>

            {presets.map((preset) => {
              const isSelected = active?.preset_id === preset.preset_id;
              return (
                <button
                  key={preset.preset_id}
                  type="button"
                  disabled={isBusy}
                  onClick={() => {
                    onApply(preset.preset_id);
                    setOpen(false);
                  }}
                  className={`ui-btn w-full text-left p-2.5 rounded-[3px] border space-y-1 cursor-pointer disabled:opacity-50 ${
                    isSelected
                      ? 'bg-warn/12 border-warn/50'
                      : 'bg-well border-line hover:border-brand'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-ink">{preset.name}</span>
                    <span
                      className={`font-mono text-[9px] font-semibold uppercase px-1.5 py-0.5 rounded-[2px] border ${
                        preset.severity === 'critical'
                          ? 'bg-risk/12 text-risk border-risk/35'
                          : 'bg-warn/12 text-warn border-warn/35'
                      }`}
                    >
                      {isSelected ? 'ACTIVE' : preset.severity}
                    </span>
                  </div>
                  <p className="text-[11px] text-muted leading-snug">
                    {preset.description}
                  </p>
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}

interface ModelHealthControlProps {
  isHealthy: boolean;
  isConnecting?: boolean;
  modelInfo?: ModelInfoResponse;
  modelHealth?: ModelHealthResponse;
}

export function ModelHealthControl({
  isHealthy,
  isConnecting = false,
  modelInfo,
  modelHealth,
}: ModelHealthControlProps) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [open]);

  const auc =
    typeof modelHealth?.metrics?.roc_auc === 'number'
      ? modelHealth.metrics.roc_auc
      : typeof modelInfo?.metrics?.roc_auc === 'number'
        ? modelInfo.metrics.roc_auc
        : null;

  const driftStatus = modelHealth?.overall_status ?? 'nominal';
  const statusColor =
    driftStatus === 'drift_detected'
      ? 'text-risk'
      : driftStatus === 'watch'
        ? 'text-warn'
        : 'text-ok';

  return (
    <div ref={rootRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-label="Model health and drift monitor"
        className="ui-btn hidden lg:flex items-center gap-1.5 px-2 h-7 rounded-[3px] bg-well border border-line hover:border-brand text-[11px] font-mono text-muted cursor-pointer"
      >
        <Database className="w-3 h-3 text-muted" />
        <span
          className={
            isHealthy ? 'text-ok' : isConnecting ? 'text-warn' : 'text-risk'
          }
        >
          {isHealthy ? 'API ONLINE' : isConnecting ? 'CONNECTING' : 'API OFFLINE'}
        </span>
        {auc !== null && (
          <>
            <span className="text-line">|</span>
            <span className="tabular-nums text-ink">AUC {auc.toFixed(2)}</span>
          </>
        )}
        {modelHealth && (
          <>
            <span className="text-line">|</span>
            <span className={`uppercase text-[10px] font-semibold ${statusColor}`}>
              {driftStatus === 'drift_detected'
                ? 'DRIFT'
                : driftStatus === 'watch'
                  ? 'WATCH'
                  : 'PSI OK'}
            </span>
          </>
        )}
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="Model health and feature drift telemetry"
          className="absolute right-0 mt-1.5 w-80 sm:w-96 rounded-[3px] bg-panel border border-line shadow-2xl z-50 divide-y divide-line text-xs"
        >
          <div className="px-3.5 py-2.5 bg-sidebar flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5">
              <Activity className="w-3.5 h-3.5 text-brand-text" />
              <span className="text-[10px] font-semibold uppercase tracking-wider text-ink">
                Model Health & PSI Drift
              </span>
            </div>
            <span
              className={`font-mono text-[10px] font-semibold uppercase px-1.5 py-0.5 rounded-[2px] border ${
                driftStatus === 'drift_detected'
                  ? 'bg-risk/12 text-risk border-risk/35'
                  : driftStatus === 'watch'
                    ? 'bg-warn/12 text-warn border-warn/35'
                    : 'bg-ok/12 text-ok border-ok/35'
              }`}
            >
              {driftStatus.replace('_', ' ')}
            </span>
          </div>

          <div className="p-3.5 space-y-3">
            <div className="grid grid-cols-3 divide-x divide-line border border-line rounded-[2px] bg-well text-center py-2">
              <div className="px-2">
                <div className="text-[9px] uppercase text-muted">ROC-AUC</div>
                <div className="font-mono font-semibold text-ink tabular-nums mt-0.5">
                  {auc !== null ? auc.toFixed(3) : '—'}
                </div>
              </div>
              <div className="px-2">
                <div className="text-[9px] uppercase text-muted">Brier</div>
                <div className="font-mono font-semibold text-ink tabular-nums mt-0.5">
                  {typeof modelHealth?.metrics?.brier_score === 'number'
                    ? modelHealth.metrics.brier_score.toFixed(3)
                    : '—'}
                </div>
              </div>
              <div className="px-2">
                <div className="text-[9px] uppercase text-muted">Max PSI</div>
                <div className={`font-mono font-semibold tabular-nums mt-0.5 ${statusColor}`}>
                  {modelHealth ? modelHealth.max_psi.toFixed(3) : '—'}
                </div>
              </div>
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between text-[10px] font-mono uppercase text-muted">
                <span>Feature Distribution Shift</span>
                <span>PSI (&lt;0.10 OK · &ge;0.25 DRIFT)</span>
              </div>
              {(modelHealth?.features ?? []).map((f) => {
                const widthPct = Math.min(100, Math.max(4, Math.round((f.psi / 0.35) * 100)));
                const barCls =
                  f.status === 'drift_detected'
                    ? 'bg-risk'
                    : f.status === 'watch'
                      ? 'bg-warn'
                      : 'bg-ok';
                return (
                  <div key={f.feature} className="space-y-1">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="text-ink">{f.label}</span>
                      <span className="font-mono text-[10px] text-muted tabular-nums">
                        {f.baseline_mean.toFixed(2)} &rarr; {f.live_mean.toFixed(2)} · PSI{' '}
                        <span className="text-ink font-semibold">{f.psi.toFixed(3)}</span>
                      </span>
                    </div>
                    <div className="h-1.5 rounded-[1px] bg-well border border-line-subtle overflow-hidden">
                      <div className={`h-full ${barCls}`} style={{ width: `${widthPct}%` }} />
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="pt-2 border-t border-line-subtle flex items-center justify-between font-mono text-[10px] text-muted">
              <span>Model {modelHealth?.model_version ?? modelInfo?.model_version ?? '—'}</span>
              <span>n={modelHealth?.sample_size ?? '—'}</span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
