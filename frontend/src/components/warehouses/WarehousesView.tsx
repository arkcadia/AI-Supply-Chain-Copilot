import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ArrowUpRight, ShieldCheck } from 'lucide-react';
import type { WarehouseSummary } from '../../api/types';
import { formatInt } from '../../lib/format';
import { WAREHOUSE_COORDS, selectSafeDivertTarget } from '../../lib/geo';

interface WarehousesViewProps {
  warehouses: WarehouseSummary[];
  isLoading: boolean;
}

export function WarehousesView({ warehouses, isLoading }: WarehousesViewProps) {
  if (isLoading) {
    return (
      <div className="p-4 grid grid-cols-1 md:grid-cols-3 gap-3">
        {Array.from({ length: 6 }).map((_, i) => (
          <div key={i} className="h-36 rounded-[3px] bg-panel border border-line animate-pulse" />
        ))}
      </div>
    );
  }

  const overflowCount = warehouses.filter((w) => w.capacity_utilization_pct >= 90).length;
  const alertCount = warehouses.filter(
    (w) => w.capacity_utilization_pct >= 85 && w.capacity_utilization_pct < 90
  ).length;
  const avgUtil =
    warehouses.length > 0
      ? warehouses.reduce((acc, w) => acc + w.capacity_utilization_pct, 0) / warehouses.length
      : 0;
  const totalNetworkShipments = warehouses.reduce((acc, w) => acc + w.total_shipments, 0);

  const chartData = warehouses.map((w) => {
    const delayRatePct =
      w.total_shipments > 0
        ? Number(((w.delayed_shipments / w.total_shipments) * 100).toFixed(1))
        : 0;
    return {
      id: w.warehouse_id,
      shortName: WAREHOUSE_COORDS[w.warehouse_id]?.label ?? w.warehouse_id,
      name: w.name,
      util: Number(w.capacity_utilization_pct.toFixed(1)),
      delayRate: delayRatePct,
    };
  });

  return (
    <div className="divide-y divide-line">
      {/* Telemetry Strip */}
      <section className="grid grid-cols-2 lg:grid-cols-4 bg-panel divide-y lg:divide-y-0 divide-x divide-line">
        <div className="px-4 py-2.5">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-muted">
            Distribution Hubs
          </div>
          <div className="mt-0.5 flex items-baseline gap-2">
            <span className="text-lg font-mono font-semibold tabular-nums text-ink">
              {warehouses.length}
            </span>
            <span className="text-[10px] font-mono text-muted">
              {formatInt(totalNetworkShipments)} all-time shipments
            </span>
          </div>
        </div>
        <div className="px-4 py-2.5">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-muted">
            Overflow (&ge;90%)
          </div>
          <div className="mt-0.5 text-lg font-mono font-semibold tabular-nums text-risk">
            {overflowCount}
          </div>
        </div>
        <div className="px-4 py-2.5">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-muted">
            Alert (85–89.9%)
          </div>
          <div className="mt-0.5 text-lg font-mono font-semibold tabular-nums text-warn">
            {alertCount}
          </div>
        </div>
        <div className="px-4 py-2.5">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-muted">
            Network Avg Load
          </div>
          <div className="mt-0.5 text-lg font-mono font-semibold tabular-nums text-ink">
            {avgUtil.toFixed(1)}%
          </div>
        </div>
      </section>

      {/* Multi-Dimensional Telemetry Chart: Capacity Load vs. Historical Delay Rate */}
      <section className="bg-panel">
        <div className="px-4 py-2 bg-sidebar border-b border-line-subtle flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-ink">
              Hub Capacity Utilization Telemetry
            </h2>
            <span className="font-mono text-[9px] uppercase px-1.5 py-0.5 rounded-[2px] bg-well border border-line text-muted">
              ALL-TIME DATASET · {formatInt(totalNetworkShipments)} SHIPMENTS
            </span>
          </div>
          <div className="flex items-center gap-4 text-[11px] font-mono text-muted">
            <span className="flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-[1px] bg-warn" />
              ALERT &ge;85%
            </span>
            <span className="flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-[1px] bg-risk" />
              OVERFLOW &ge;90%
            </span>
          </div>
        </div>

        <div className="p-4 h-60 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartData} margin={{ top: 10, right: 16, left: 0, bottom: 4 }}>
              <CartesianGrid stroke="var(--border-subtle)" vertical={false} />
              <XAxis
                dataKey="shortName"
                tick={{
                  fontSize: 11,
                  fill: 'var(--text-ink)',
                  fontFamily: 'JetBrains Mono, monospace',
                }}
                axisLine={{ stroke: 'var(--border-line)' }}
                tickLine={false}
              />
              <YAxis
                domain={[0, 100]}
                tick={{
                  fontSize: 10,
                  fill: 'var(--text-muted)',
                  fontFamily: 'JetBrains Mono, monospace',
                }}
                axisLine={false}
                tickLine={false}
                unit="%"
              />
              <ReferenceLine y={85} stroke="var(--status-warn)" strokeDasharray="3 3" />
              <ReferenceLine y={90} stroke="var(--status-risk)" strokeDasharray="3 3" />
              <Tooltip
                cursor={{ fill: 'var(--bg-elevated)', opacity: 0.45 }}
                contentStyle={{
                  background: 'var(--bg-panel)',
                  border: '1px solid var(--border-line)',
                  borderRadius: '3px',
                  fontSize: '12px',
                  color: 'var(--text-ink)',
                }}
                formatter={(value: number, name: string) => [
                  `${value.toFixed(1)}%`,
                  name === 'util' ? 'Capacity Load' : 'Historical Delay Rate',
                ]}
              />
              <Legend
                wrapperStyle={{ fontSize: '11px', fontFamily: 'JetBrains Mono, monospace' }}
                formatter={(val) =>
                  val === 'util' ? 'Capacity Load (%)' : 'Historical Delay Rate (%)'
                }
              />
              <Bar
                dataKey="util"
                name="util"
                fill="var(--accent-brand)"
                radius={[2, 2, 0, 0]}
                barSize={24}
              />
              <Bar
                dataKey="delayRate"
                name="delayRate"
                fill="var(--status-warn)"
                radius={[2, 2, 0, 0]}
                barSize={24}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>

      {/* Hub Cards */}
      <section className="p-4 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
        {warehouses.map((w) => {
          const isOverflow = w.capacity_utilization_pct >= 90;
          const isAmber = w.capacity_utilization_pct >= 85 && !isOverflow;
          const statusLabel = isOverflow ? 'Overflow' : isAmber ? 'Alert' : 'Nominal';
          const badgeClass = isOverflow
            ? 'bg-risk/12 text-risk border-risk/35'
            : isAmber
              ? 'bg-warn/12 text-warn border-warn/35'
              : 'bg-ok/12 text-ok border-ok/35';
          const barColor = isOverflow ? 'bg-risk' : isAmber ? 'bg-warn' : 'bg-brand';
          const delayRate =
            w.total_shipments > 0
              ? ((w.delayed_shipments / w.total_shipments) * 100).toFixed(1)
              : '0.0';
          const maxSlots =
            w.max_capacity_slots ??
            Math.max(
              w.total_shipments,
              Math.round(w.total_shipments / Math.max(w.capacity_utilization_pct / 100, 0.05))
            );
          const { target: safeTarget } = selectSafeDivertTarget(w, warehouses);
          const needsDivert = isOverflow || isAmber;

          return (
            <article
              key={w.warehouse_id}
              className="bg-panel border border-line rounded-[3px] p-3.5 space-y-3 text-xs"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span className="font-mono text-[9px] font-semibold uppercase px-1.5 py-0.5 rounded-[2px] bg-brand-soft text-brand-text border border-brand/30">
                      {w.warehouse_id}
                    </span>
                    <span className="font-mono text-[10px] text-muted">{w.region}</span>
                  </div>
                  <div className="font-semibold text-[13px] text-ink mt-1 truncate">
                    {w.name}
                  </div>
                </div>
                <span
                  className={`font-mono text-[10px] font-semibold uppercase px-1.5 py-0.5 rounded-[2px] border shrink-0 ${badgeClass}`}
                >
                  {statusLabel}
                </span>
              </div>

              <div className="space-y-1">
                <div className="flex justify-between text-[11px]">
                  <span className="text-muted">Capacity Load</span>
                  <span className="font-mono font-semibold tabular-nums text-ink">
                    {w.capacity_utilization_pct.toFixed(1)}%
                  </span>
                </div>
                <div className="h-1.5 rounded-[1px] bg-well border border-line-subtle overflow-hidden">
                  <div
                    className={`h-full ${barColor}`}
                    style={{ width: `${Math.min(100, w.capacity_utilization_pct)}%` }}
                  />
                </div>
              </div>

              <div className="grid grid-cols-3 divide-x divide-line border border-line rounded-[2px] bg-well py-2">
                <div className="px-2.5">
                  <div className="text-[10px] uppercase text-muted">Slots Used</div>
                  <div className="font-mono font-semibold mt-0.5 tabular-nums text-ink">
                    {formatInt(w.total_shipments)}{' '}
                    <span className="text-[10px] font-normal text-muted">
                      / {formatInt(maxSlots)}
                    </span>
                  </div>
                </div>
                <div className="px-2.5">
                  <div className="text-[10px] uppercase text-muted">Delay Rate</div>
                  <div className="font-mono font-semibold mt-0.5 tabular-nums text-risk">
                    {delayRate}%
                  </div>
                </div>
                <div className="px-2.5">
                  <div className="text-[10px] uppercase text-muted">Port Cong.</div>
                  <div className="font-mono font-semibold mt-0.5 tabular-nums text-ink">
                    {w.avg_port_congestion.toFixed(2)}
                  </div>
                </div>
              </div>

              <div className="flex items-center justify-between gap-2 text-[11px] text-muted pt-0.5">
                {needsDivert ? (
                  safeTarget ? (
                    <>
                      <span className="truncate">
                        Safe Divert:{' '}
                        <span className="text-ink font-medium">
                          {safeTarget.warehouse_id} {safeTarget.name} (
                          {safeTarget.capacity_utilization_pct.toFixed(0)}%)
                        </span>
                      </span>
                      <ArrowUpRight className="w-3.5 h-3.5 text-warn shrink-0" />
                    </>
                  ) : (
                    <span className="text-risk truncate">
                      No nominal (&lt;85%) divert hub available — engage overflow pool
                    </span>
                  )
                ) : (
                  <>
                    <span className="truncate text-ok inline-flex items-center gap-1">
                      <ShieldCheck className="w-3.5 h-3.5 shrink-0" />
                      Nominal headroom ({(85 - w.capacity_utilization_pct).toFixed(1)} pp below
                      alert)
                    </span>
                  </>
                )}
              </div>
            </article>
          );
        })}
      </section>
    </div>
  );
}
