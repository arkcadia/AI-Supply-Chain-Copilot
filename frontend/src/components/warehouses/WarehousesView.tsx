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
import type { WarehouseSummary } from '../../api/types';
import { WAREHOUSE_COORDS } from '../../lib/geo';

interface WarehousesViewProps {
  warehouses: WarehouseSummary[];
  isLoading: boolean;
}

export function WarehousesView({ warehouses, isLoading }: WarehousesViewProps) {
  if (isLoading) {
    return (
      <div className="p-5 grid grid-cols-1 md:grid-cols-3 gap-4">
        {Array.from({ length: 6 }).map((_, i) => (
          <div key={i} className="h-40 rounded-lg bg-panel border border-line animate-pulse" />
        ))}
      </div>
    );
  }

  const chartData = warehouses.map((w) => ({
    id: w.warehouse_id,
    name: w.name,
    util: w.capacity_utilization_pct,
  }));

  return (
    <div className="p-5 space-y-5">
      {/* Utilization Comparison Bar Chart */}
      <div className="bg-panel border border-line rounded-lg p-4 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-xs font-semibold text-ink">
              Global Warehouse Capacity Utilization (%)
            </h2>
            <p className="text-[11px] text-muted">
              Policy thresholds from policy_warehouse_capacity_overflow.md: Amber &ge;85% · Overflow Divert &ge;90%
            </p>
          </div>
          <span className="text-[11px] font-mono text-muted">GET /api/v1/warehouses</span>
        </div>

        <div className="h-52 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartData} margin={{ top: 12, right: 20, left: 0, bottom: 4 }}>
              <XAxis
                dataKey="id"
                tick={{ fontSize: 11, fill: 'var(--text-ink)' }}
                axisLine={{ stroke: 'var(--border-line)' }}
                tickLine={false}
              />
              <YAxis
                domain={[0, 100]}
                tick={{ fontSize: 10, fill: 'var(--text-muted)' }}
                axisLine={false}
                tickLine={false}
                unit="%"
              />
              <ReferenceLine y={85} stroke="var(--status-warn)" strokeDasharray="3 3" />
              <ReferenceLine y={90} stroke="var(--status-risk)" strokeDasharray="3 3" />
              <Tooltip
                cursor={{ fill: 'var(--bg-elevated)', opacity: 0.4 }}
                contentStyle={{
                  background: 'var(--bg-panel)',
                  border: '1px solid var(--border-line)',
                  borderRadius: '6px',
                  fontSize: '11px',
                  color: 'var(--text-ink)',
                }}
                formatter={(value: number) => [`${value.toFixed(1)}%`, 'Utilization']}
              />
              <Bar dataKey="util" radius={[4, 4, 0, 0]} barSize={36}>
                {chartData.map((entry) => (
                  <Cell
                    key={entry.id}
                    fill={
                      entry.util >= 90
                        ? 'var(--status-risk)'
                        : entry.util >= 85
                          ? 'var(--status-warn)'
                          : 'var(--status-ok)'
                    }
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Warehouse Detail Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
        {warehouses.map((w) => {
          const isOverflow = w.capacity_utilization_pct >= 90;
          const isAmber = w.capacity_utilization_pct >= 85 && !isOverflow;
          const statusLabel = isOverflow
            ? 'Overflow (>=90%)'
            : isAmber
              ? 'Amber Alert (85-90%)'
              : 'Healthy';
          const statusClass = isOverflow
            ? 'text-risk bg-risk/15 border-risk/30'
            : isAmber
              ? 'text-warn bg-warn/15 border-warn/30'
              : 'text-ok bg-ok/15 border-ok/30';
          const barColor = isOverflow
            ? 'bg-risk'
            : isAmber
              ? 'bg-warn'
              : 'bg-ok';
          const delayRate =
            w.total_shipments > 0
              ? ((w.delayed_shipments / w.total_shipments) * 100).toFixed(1)
              : '0.0';
          const backup = WAREHOUSE_COORDS[w.warehouse_id]?.backupHub ?? 'Regional overflow pool';

          return (
            <div
              key={w.warehouse_id}
              className="bg-panel border border-line rounded-lg p-4 space-y-3 text-xs"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono font-semibold text-ink">
                  {w.warehouse_id} · {w.region}
                </span>
                <span className={`px-2 py-0.5 rounded border text-[11px] font-medium ${statusClass}`}>
                  {statusLabel}
                </span>
              </div>

              <div className="text-sm font-semibold text-ink">{w.name}</div>

              <div className="space-y-1">
                <div className="flex justify-between font-mono text-[11px]">
                  <span className="text-muted">Capacity Utilization</span>
                  <span className="font-semibold tabular-nums">
                    {w.capacity_utilization_pct.toFixed(1)}%
                  </span>
                </div>
                <div className="h-2 rounded-full bg-surface overflow-hidden">
                  <div
                    className={`h-full rounded-full ${barColor}`}
                    style={{ width: `${Math.min(100, w.capacity_utilization_pct)}%` }}
                  />
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2 pt-1 text-[11px]">
                <div className="p-2 rounded bg-surface border border-line-subtle">
                  <div className="text-muted">Shipments</div>
                  <div className="font-mono font-semibold mt-0.5 tabular-nums">
                    {w.total_shipments}
                  </div>
                </div>
                <div className="p-2 rounded bg-surface border border-line-subtle">
                  <div className="text-muted">Delayed</div>
                  <div className="font-mono font-semibold mt-0.5 tabular-nums text-risk">
                    {delayRate}%
                  </div>
                </div>
                <div className="p-2 rounded bg-surface border border-line-subtle">
                  <div className="text-muted">Avg Port</div>
                  <div className="font-mono font-semibold mt-0.5 tabular-nums">
                    {w.avg_port_congestion.toFixed(2)}
                  </div>
                </div>
              </div>

              <div className="text-[11px] text-muted pt-1 border-t border-line-subtle">
                Overflow Divert Target: <strong className="text-ink">{backup}</strong>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
