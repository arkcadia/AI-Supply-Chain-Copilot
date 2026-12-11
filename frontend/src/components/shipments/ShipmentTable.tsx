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
    { id: 'port_congestion_index', desc: true },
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
        header: 'Object ID',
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
          <div className="flex items-center gap-1.5 max-w-[195px]">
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
            className="block truncate max-w-[165px] text-muted"
            title={String(info.getValue())}
          >
            {String(info.getValue())}
          </span>
        ),
      },
      {
        accessorKey: 'port_congestion_index',
        header: 'Port Index',
        cell: (info) => {
          const val = Number(info.getValue());
          const pct = Math.min(100, Math.max(4, Math.round(val * 100)));
          const barCls =
            val >= 0.72 ? 'bg-risk' : val >= 0.45 ? 'bg-warn' : 'bg-ok';
          const textCls =
            val >= 0.72 ? 'text-risk font-semibold' : val >= 0.45 ? 'text-warn' : 'text-muted';
          return (
            <div className="flex items-center gap-2">
              <div className="w-10 h-1.5 rounded-[1px] bg-well overflow-hidden border border-line-subtle shrink-0">
                <div className={`h-full ${barCls}`} style={{ width: `${pct}%` }} />
              </div>
              <span className={`font-mono tabular-nums ${textCls}`}>
                {val.toFixed(2)}
              </span>
            </div>
          );
        },
      },
      {
        accessorKey: 'weather_risk_index',
        header: 'Weather',
        cell: (info) => (
          <span className="font-mono tabular-nums text-muted">
            {Number(info.getValue()).toFixed(2)}
          </span>
        ),
      },
      {
        id: 'signal',
        header: 'Status',
        accessorFn: (row) => (row.is_delayed ? 1 : 0),
        cell: ({ row }) => {
          const delayed = row.original.is_delayed;
          return (
            <span
              className={`inline-flex items-center gap-1.5 px-1.5 py-0.5 rounded-[2px] font-mono text-[10px] font-medium uppercase border ${
                delayed
                  ? 'bg-risk/12 text-risk border-risk/35'
                  : 'bg-ok/10 text-ok border-ok/30'
              }`}
            >
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  delayed ? 'bg-risk' : 'bg-ok'
                }`}
              />
              {delayed ? 'Delayed' : 'Nominal'}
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
            {filtered.length}
          </span>
        </div>

        <div className="relative w-full sm:w-56">
          <Search className="w-3.5 h-3.5 text-muted absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter object ID, supplier, hub..."
            aria-label="Filter shipments"
            className="text-xs pl-8 pr-2.5 h-7 rounded-[3px] bg-well border border-line text-ink placeholder:text-muted focus:outline-none focus:border-brand w-full"
          />
        </div>
      </div>

      <div className="overflow-auto flex-1 min-h-[240px]">
        {isLoading ? (
          <div className="p-8 text-xs font-mono text-muted text-center">
            Loading shipment objects...
          </div>
        ) : filtered.length === 0 ? (
          <div className="p-8 text-xs text-muted text-center">
            No shipment objects match this filter.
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
