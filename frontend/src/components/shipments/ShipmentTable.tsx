import { useMemo, useState } from 'react';
import {
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
} from '@tanstack/react-table';
import { ArrowUpDown, Search } from 'lucide-react';
import type { ShipmentSummary } from '../../api/types';
import { riskFromCongestion } from '../../lib/geo';

interface ShipmentTableProps {
  shipments: ShipmentSummary[];
  selectedShipmentId: string | null;
  onSelectShipment: (shipmentId: string) => void;
  isLoading: boolean;
}

export function ShipmentTable({
  shipments,
  selectedShipmentId,
  onSelectShipment,
  isLoading,
}: ShipmentTableProps) {
  const [search, setSearch] = useState('');
  const [sorting, setSorting] = useState<SortingState>([
    { id: 'delay_probability', desc: true },
  ]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return shipments;
    return shipments.filter(
      (s) =>
        s.shipment_id.toLowerCase().includes(q) ||
        s.supplier_name.toLowerCase().includes(q) ||
        s.warehouse_name.toLowerCase().includes(q) ||
        s.carrier_mode.toLowerCase().includes(q)
    );
  }, [shipments, search]);

  const columns = useMemo<ColumnDef<ShipmentSummary>[]>(
    () => [
      {
        accessorKey: 'shipment_id',
        header: 'Shipment ID',
        cell: (info) => (
          <span className="font-mono font-semibold text-brand-text">
            {String(info.getValue())}
          </span>
        ),
      },
      {
        accessorKey: 'supplier_name',
        header: 'Supplier',
        cell: ({ row }) => (
          <div className="flex items-center gap-1.5 max-w-[180px]">
            <span className="truncate text-ink" title={row.original.supplier_name}>
              {row.original.supplier_name}
            </span>
          </div>
        ),
      },
      {
        accessorKey: 'carrier_mode',
        header: 'Mode',
        cell: (info) => (
          <span className="font-mono text-[10px] uppercase px-1.5 py-0.5 rounded-[2px] bg-well border border-line text-muted">
            {String(info.getValue())}
          </span>
        ),
      },
      {
        accessorKey: 'warehouse_name',
        header: 'Destination Hub',
        cell: (info) => (
          <span
            className="block truncate max-w-[155px] text-muted"
            title={String(info.getValue())}
          >
            {String(info.getValue())}
          </span>
        ),
      },
      {
        id: 'delay_probability',
        header: 'Delay Prob',
        accessorFn: (row) =>
          typeof row.delay_probability === 'number'
            ? row.delay_probability
            : row.port_congestion_index,
        cell: ({ row }) => {
          const hasProb = typeof row.original.delay_probability === 'number';
          const prob = hasProb ? row.original.delay_probability! : null;
          const tier = riskFromCongestion(row.original);
          const colorCls =
            tier === 'high'
              ? 'text-risk font-semibold'
              : tier === 'medium'
                ? 'text-warn font-medium'
                : 'text-ok';
          return (
            <span className={`font-mono tabular-nums ${colorCls}`}>
              {prob !== null ? `${(prob * 100).toFixed(1)}%` : '—'}
            </span>
          );
        },
      },
      {
        accessorKey: 'port_congestion_index',
        header: 'Port Index',
        cell: ({ row }) => {
          const val = Number(row.original.port_congestion_index);
          const delta = Number(row.original.port_congestion_delta ?? 0);
          const pct = Math.min(100, Math.max(4, Math.round(val * 100)));
          const barCls =
            val >= 0.72 ? 'bg-risk' : val >= 0.45 ? 'bg-warn' : 'bg-ok';
          const textCls =
            val >= 0.72 ? 'text-risk font-semibold' : val >= 0.45 ? 'text-warn' : 'text-muted';
          return (
            <div className="flex items-center gap-1.5">
              <div className="w-8 h-1.5 rounded-[1px] bg-well overflow-hidden border border-line-subtle shrink-0">
                <div className={`h-full ${barCls}`} style={{ width: `${pct}%` }} />
              </div>
              <span className={`font-mono tabular-nums ${textCls}`}>
                {val.toFixed(2)}
              </span>
              {delta > 0.005 && (
                <span className="font-mono text-[9px] font-semibold text-risk tabular-nums">
                  +{delta.toFixed(2)}
                </span>
              )}
            </div>
          );
        },
      },
      {
        accessorKey: 'weather_risk_index',
        header: 'Weather',
        cell: ({ row }) => {
          const val = Number(row.original.weather_risk_index);
          const delta = Number(row.original.weather_risk_delta ?? 0);
          return (
            <div className="flex items-center gap-1 font-mono tabular-nums">
              <span className={delta > 0.005 ? 'text-warn font-medium' : 'text-muted'}>
                {val.toFixed(2)}
              </span>
              {delta > 0.005 && (
                <span className="text-[9px] font-semibold text-warn">
                  +{delta.toFixed(2)}
                </span>
              )}
            </div>
          );
        },
      },
      {
        id: 'risk_tier',
        header: 'Risk Tier',
        accessorFn: (row) => {
          const t = riskFromCongestion(row);
          return t === 'high' ? 2 : t === 'medium' ? 1 : 0;
        },
        cell: ({ row }) => {
          const tier = riskFromCongestion(row.original);
          const badgeCls =
            tier === 'high'
              ? 'bg-risk/12 text-risk border-risk/35'
              : tier === 'medium'
                ? 'bg-warn/12 text-warn border-warn/35'
                : 'bg-ok/10 text-ok border-ok/30';
          const dotCls =
            tier === 'high' ? 'bg-risk' : tier === 'medium' ? 'bg-warn' : 'bg-ok';
          const label =
            tier === 'high' ? 'Critical' : tier === 'medium' ? 'Elevated' : 'Nominal';
          return (
            <span
              className={`inline-flex items-center gap-1.5 px-1.5 py-0.5 rounded-[2px] font-mono text-[10px] font-medium uppercase border ${badgeCls}`}
            >
              <span className={`w-1.5 h-1.5 rounded-full ${dotCls}`} />
              {label}
            </span>
          );
        },
      },
    ],
    []
  );

  const table = useReactTable({
    data: filtered,
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });

  return (
    <section className="bg-panel flex-1 flex flex-col min-h-0">
      <div className="px-4 py-2 bg-sidebar border-b border-line flex flex-wrap items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2">
          <h2 className="text-[11px] font-semibold uppercase tracking-wider text-ink">
            Shipment Exception Queue
          </h2>
          <span className="font-mono text-[10px] px-1.5 py-0.5 rounded-[2px] bg-well border border-line text-muted tabular-nums">
            {filtered.length} ACTIVE
          </span>
        </div>

        <div className="relative w-full sm:w-56">
          <Search className="w-3.5 h-3.5 text-muted absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter shipment ID, supplier, hub..."
            aria-label="Filter shipments"
            className="text-xs pl-8 pr-2.5 h-7 rounded-[3px] bg-well border border-line text-ink placeholder:text-muted focus:outline-none focus:border-brand w-full"
          />
        </div>
      </div>

      <div className="overflow-auto flex-1 min-h-[240px]">
        {isLoading ? (
          <div className="p-8 text-xs font-mono text-muted text-center">
            Loading active shipments...
          </div>
        ) : filtered.length === 0 ? (
          <div className="p-8 text-xs text-muted text-center">
            No shipments match this filter.
          </div>
        ) : (
          <table className="w-full text-xs text-left border-collapse">
            <thead className="sticky top-0 bg-sidebar border-b border-line text-muted z-10">
              {table.getHeaderGroups().map((hg) => (
                <tr key={hg.id}>
                  {hg.headers.map((header) => (
                    <th
                      key={header.id}
                      onClick={header.column.getToggleSortingHandler()}
                      className="py-2 px-3 first:pl-4 last:pr-4 text-[10px] font-semibold uppercase tracking-wider cursor-pointer hover:text-ink select-none whitespace-nowrap"
                    >
                      <span className="inline-flex items-center gap-1">
                        {flexRender(
                          header.column.columnDef.header,
                          header.getContext()
                        )}
                        <ArrowUpDown className="w-2.5 h-2.5 opacity-45" />
                      </span>
                    </th>
                  ))}
                </tr>
              ))}
            </thead>
            <tbody className="divide-y divide-line-subtle">
              {table.getRowModel().rows.map((row) => {
                const isSelected = row.original.shipment_id === selectedShipmentId;
                return (
                  <tr
                    key={row.id}
                    onClick={() => onSelectShipment(row.original.shipment_id)}
                    className={`cursor-pointer ${
                      isSelected
                        ? 'bg-brand-soft shadow-[inset_2px_0_0_var(--accent-brand)]'
                        : 'hover:bg-elevated/55'
                    }`}
                  >
                    {row.getVisibleCells().map((cell) => (
                      <td
                        key={cell.id}
                        className="py-2 px-3 first:pl-4 last:pr-4 whitespace-nowrap"
                      >
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}
