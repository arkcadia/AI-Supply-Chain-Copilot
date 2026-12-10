import { useMemo, useState } from 'react';
import { geoNaturalEarth1, geoPath } from 'd3-geo';
import { feature } from 'topojson-client';
import type { Topology, GeometryCollection } from 'topojson-specification';
import worldData from 'world-atlas/countries-110m.json';
import type { ShipmentSummary, WarehouseSummary } from '../../api/types';
import {
  WAREHOUSE_COORDS,
  resolveOriginCoords,
  resolveWarehouseId,
  riskFromCongestion,
} from '../../lib/geo';

interface CorridorMapProps {
  shipments: ShipmentSummary[];
  warehouses: WarehouseSummary[];
  selectedShipmentId: string | null;
  onSelectShipment: (shipmentId: string) => void;
}

interface CorridorArc {
  shipment: ShipmentSummary;
  origin: [number, number];
  dest: [number, number];
  risk: 'high' | 'medium' | 'low';
}

const WIDTH = 760;
const HEIGHT = 300;

export function CorridorMap({
  shipments,
  warehouses,
  selectedShipmentId,
  onSelectShipment,
}: CorridorMapProps) {
  const [hoveredId, setHoveredId] = useState<string | null>(null);

  const { landFeatures, projection, pathGen } = useMemo(() => {
    const topo = worldData as unknown as Topology<{
      countries: GeometryCollection;
    }>;
    const fc = feature(topo, topo.objects.countries);
    const proj = geoNaturalEarth1().fitExtent(
      [
        [14, 14],
        [WIDTH - 14, HEIGHT - 14],
      ],
      fc
    );
    return {
      landFeatures: fc.features,
      projection: proj,
      pathGen: geoPath(proj),
    };
  }, []);

  // Show up to 24 representative corridors (always keeping the selected shipment)
  const arcs = useMemo<CorridorArc[]>(() => {
    const seen = new Set<string>();
    const list: CorridorArc[] = [];

    const ordered = [...shipments].sort((a, b) => {
      if (a.shipment_id === selectedShipmentId) return -1;
      if (b.shipment_id === selectedShipmentId) return 1;
      return b.port_congestion_index - a.port_congestion_index;
    });

    for (const s of ordered) {
      const origin = resolveOriginCoords(s);
      const whId = resolveWarehouseId(s);
      if (!origin || !whId) continue;
      const dest = WAREHOUSE_COORDS[whId]?.coords;
      if (!dest) continue;

      const laneKey = `${origin[0]},${origin[1]}->${whId}`;
      if (s.shipment_id !== selectedShipmentId && seen.has(laneKey) && list.length >= 16) {
        continue;
      }
      seen.add(laneKey);
      list.push({
        shipment: s,
        origin,
        dest,
        risk: riskFromCongestion(s),
      });
      if (list.length >= 24) break;
    }
    return list;
  }, [shipments, selectedShipmentId]);

  const warehouseMap = useMemo(() => {
    const m = new Map<string, WarehouseSummary>();
    for (const w of warehouses) m.set(w.warehouse_id, w);
    return m;
  }, [warehouses]);

  const hoveredArc = arcs.find((a) => a.shipment.shipment_id === hoveredId);

  function riskStroke(risk: 'high' | 'medium' | 'low'): string {
    if (risk === 'high') return 'var(--status-risk)';
    if (risk === 'medium') return 'var(--status-warn)';
    return 'var(--status-ok)';
  }

  function buildArcPath(origin: [number, number], dest: [number, number]): string | null {
    const p1 = projection(origin);
    const p2 = projection(dest);
    if (!p1 || !p2) return null;
    const dx = p2[0] - p1[0];
    const dy = p2[1] - p1[1];
    const dist = Math.hypot(dx, dy);
    const mx = (p1[0] + p2[0]) / 2;
    const my = (p1[1] + p2[1]) / 2 - Math.min(55, dist * 0.22);
    return `M ${p1[0].toFixed(1)} ${p1[1].toFixed(1)} Q ${mx.toFixed(1)} ${my.toFixed(1)} ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`;
  }

  return (
    <div className="bg-panel border border-line rounded-lg p-3.5 space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-xs font-semibold text-ink">
            Global Trade Corridors &amp; Hub Congestion
          </h2>
          <p className="text-[11px] text-muted">
            Offline Natural Earth projection · Click any corridor arc to inspect TreeSHAP &amp; simulate rerouting
          </p>
        </div>
        <div className="flex items-center gap-3 text-[11px] text-muted">
          <span className="flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-risk" />
            High (&ge;0.72)
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-warn" />
            Amber (&ge;0.45)
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-ok" />
            Normal
          </span>
        </div>
      </div>

      <div className="relative w-full overflow-hidden rounded-md border border-line-subtle bg-surface">
        <svg
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          className="w-full h-auto block"
          role="img"
          aria-label="Global supply chain corridors and warehouse hubs map"
        >
          {/* Countries */}
          <g>
            {landFeatures.map((feat, idx) => (
              <path
                key={feat.id ?? idx}
                d={pathGen(feat) ?? undefined}
                fill="var(--bg-elevated)"
                stroke="var(--border-line)"
                strokeWidth={0.5}
              />
            ))}
          </g>

          {/* Corridor Arcs */}
          <g>
            {arcs.map((arc) => {
              const d = buildArcPath(arc.origin, arc.dest);
              if (!d) return null;
              const isSelected = arc.shipment.shipment_id === selectedShipmentId;
              const isHovered = arc.shipment.shipment_id === hoveredId;
              return (
                <path
                  key={arc.shipment.shipment_id}
                  d={d}
                  fill="none"
                  stroke={isSelected ? 'var(--accent-brand)' : riskStroke(arc.risk)}
                  strokeWidth={isSelected ? 3 : isHovered ? 2.4 : 1.35}
                  strokeDasharray={isSelected ? undefined : '4 3'}
                  opacity={isSelected ? 1 : isHovered ? 0.95 : 0.45}
                  className="cursor-pointer transition-opacity"
                  onMouseEnter={() => setHoveredId(arc.shipment.shipment_id)}
                  onMouseLeave={() => setHoveredId(null)}
                  onClick={() => onSelectShipment(arc.shipment.shipment_id)}
                />
              );
            })}
          </g>

          {/* Warehouse Hub Markers */}
          <g>
            {Object.values(WAREHOUSE_COORDS).map((hub) => {
              const pos = projection(hub.coords);
              if (!pos) return null;
              const wh = warehouseMap.get(hub.id);
              const util = wh?.capacity_utilization_pct ?? 75;
              const fill =
                util >= 90
                  ? 'var(--status-risk)'
                  : util >= 85
                    ? 'var(--status-warn)'
                    : 'var(--status-ok)';
              return (
                <g key={hub.id} transform={`translate(${pos[0]}, ${pos[1]})`}>
                  <circle
                    r={util >= 90 ? 6 : 4.5}
                    fill={fill}
                    stroke="var(--bg-panel)"
                    strokeWidth={1.5}
                  />
                  <text
                    x={8}
                    y={3}
                    fontSize={10}
                    fontWeight={600}
                    fill="var(--text-ink)"
                    className="pointer-events-none"
                  >
                    {hub.id} {hub.label}
                  </text>
                  {wh && (
                    <text
                      x={8}
                      y={14}
                      fontSize={9}
                      fill="var(--text-muted)"
                      className="pointer-events-none font-mono"
                    >
                      {util.toFixed(1)}%
                    </text>
                  )}
                </g>
              );
            })}
          </g>
        </svg>

        {/* Hover Corridor Readout */}
        {hoveredArc && (
          <div className="pointer-events-none absolute bottom-2.5 left-2.5 px-2.5 py-1.5 rounded-md bg-panel/95 border border-line text-[11px] shadow-sm flex items-center gap-2">
            <span className="font-mono font-semibold text-ink">
              {hoveredArc.shipment.shipment_id}
            </span>
            <span className="text-muted">
              {hoveredArc.shipment.supplier_name} ({hoveredArc.shipment.carrier_mode}) &rarr;{' '}
              {hoveredArc.shipment.warehouse_name}
            </span>
            <span className="font-mono text-brand">
              port {hoveredArc.shipment.port_congestion_index.toFixed(2)}
            </span>
          </div>
        )}
      </div>
    </div>
  );
}
