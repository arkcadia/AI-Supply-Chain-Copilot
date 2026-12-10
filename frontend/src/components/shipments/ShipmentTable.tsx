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
        header: 'Shipment',
        cell: (info) => (
          <span className="font-mono font-semibold text-ink">
            {String(info.getValue())}
          </span>
        ),
      },
      {
        accessorKey: 'supplier_name',
        header: 'Supplier',
        cell: (info) => (
          <span className="block truncate max-w-[160px]" title={String(info.getValue())}>
            {String(info.getValue())}
          </span>
        ),
      },
      {
        accessorKey: 'carrier_mode',
        header: 'Mode',
        cell: (info) => (
          <span className="inline-block px-1.5 py-0.5 rounded bg-surface border border-line font-mono text-[11px]">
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
        accessorKey: 'port_congestion_index',
        header: 'Port Idx',
        cell: (info) => {
          const val = Number(info.getValue());
          const cls =
            val >= 0.72 ? 'text-risk' : val >= 0.45 ? 'text-warn' : 'text-ok';
          return (
            <span className={`font-mono font-semibold tabular-nums ${cls}`}>
              {val.toFixed(2)}
            </span>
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
        accessorFn: (row) => riskFromCongestion(row),
        cell: ({ row }) => {
          const s = row.original;
          return s.is_delayed ? (
            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[11px] font-medium bg-risk/15 text-risk border border-risk/30">
              Delayed
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[11px] font-medium bg-ok/15 text-ok border border-ok/30">
              On Time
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
    <div className="bg-panel border border-line rounded-lg overflow-hidden">
      <div className="px-3.5 py-2.5 border-b border-line flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h2 className="text-xs font-semibold text-ink">Live Shipment Risk Queue</h2>
          <span className="text-[11px] font-mono text-muted">
            ({filtered.length} shown)
          </span>
        </div>
        <div className="relative w-full sm:w-56">
          <Search className="w-3.5 h-3.5 text-muted absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search ID, supplier, hub, mode..."
            aria-label="Filter shipments"
            className="text-xs pl-8 pr-2.5 py-1.5 rounded-md bg-surface border border-line text-ink placeholder:text-muted focus:outline-none focus:border-brand w-full"
          />
        </div>
      </div>

      <div className="overflow-x-auto max-h-[340px] overflow-y-auto">
        {isLoading ? (
          <div className="p-6 text-xs text-muted text-center">
            Loading shipments from /api/v1/shipments...
          </div>
        ) : filtered.length === 0 ? (
          <div className="p-6 text-xs text-muted text-center">
            No shipments match the current filter.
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
                      className="py-2 px-3 font-medium cursor-pointer hover:text-ink select-none whitespace-nowrap"
                    >
                      <span className="inline-flex items-center gap-1">
                        {flexRender(
                          header.column.columnDef.header,
                          header.getContext()
                        )}
                        <ArrowUpDown className="w-3 h-3 opacity-50" />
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
                    className={`cursor-pointer transition-colors ${
                      isSelected
                        ? 'bg-elevated'
                        : 'hover:bg-elevated/50'
                    }`}
                  >
                    {row.getVisibleCells().map((cell) => (
                      <td key={cell.id} className="py-2 px-3 whitespace-nowrap">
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
    </div>
  );
}
