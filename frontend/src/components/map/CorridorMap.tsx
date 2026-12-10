import { memo, useEffect, useMemo, useRef, useState, type PointerEvent } from 'react';
import { geoNaturalEarth1, geoPath } from 'd3-geo';
import { feature } from 'topojson-client';
import type { Topology, GeometryCollection } from 'topojson-specification';
import { LocateFixed, Minus, Plus } from 'lucide-react';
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
  originPt: [number, number];
  destPt: [number, number];
  pathD: string;
  risk: 'high' | 'medium' | 'low';
}

const WIDTH = 820;
const HEIGHT = 340;
const MIN_ZOOM = 1;
const MAX_ZOOM = 3.6;

// Compute Natural Earth projection & static country SVG paths once at module load
const STATIC_GEO = (() => {
  const topo = worldData as unknown as Topology<{
    countries: GeometryCollection;
  }>;
  const fc = feature(topo, topo.objects.countries);
  const projection = geoNaturalEarth1().fitExtent(
    [
      [22, 18],
      [WIDTH - 22, HEIGHT - 18],
    ],
    fc
  );
  const pathGen = geoPath(projection);
  const countryPaths = fc.features
    .map((feat, idx) => ({
      key: String(feat.id ?? idx),
      d: pathGen(feat) ?? '',
    }))
    .filter((item) => item.d.length > 0);
  return { projection, countryPaths };
})();

/** Static base map memoized so hovering/panning/zooming never re-renders 177 country paths. */
const WorldBaseLayer = memo(function WorldBaseLayer() {
  return (
    <g>
      {STATIC_GEO.countryPaths.map((c) => (
        <path
          key={c.key}
          d={c.d}
          fill="var(--bg-elevated)"
          stroke="var(--border-line)"
          strokeWidth={0.55}
          vectorEffect="non-scaling-stroke"
        />
      ))}
    </g>
  );
});

function buildCurvedPath(p1: [number, number], p2: [number, number]): string {
  const dx = p2[0] - p1[0];
  const dy = p2[1] - p1[1];
  const dist = Math.hypot(dx, dy);
  const lift = Math.min(62, Math.max(18, dist * 0.2));
  const mx = (p1[0] + p2[0]) / 2;
  const my = (p1[1] + p2[1]) / 2 - lift;
  return `M ${p1[0].toFixed(1)} ${p1[1].toFixed(1)} Q ${mx.toFixed(1)} ${my.toFixed(1)} ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`;
}

function riskStroke(risk: 'high' | 'medium' | 'low'): string {
  if (risk === 'high') return 'var(--status-risk)';
  if (risk === 'medium') return 'var(--status-warn)';
  return 'var(--status-ok)';
}

export function CorridorMap({
  shipments,
  warehouses,
  selectedShipmentId,
  onSelectShipment,
}: CorridorMapProps) {
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [transform, setTransform] = useState({ scale: 1, x: 0, y: 0 });
  const [dragging, setDragging] = useState(false);
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const dragStart = useRef<{ x: number; y: number; tx: number; ty: number } | null>(null);

  // Deduplicate by origin->destination corridor (max 12 lanes) so arcs stay readable & never turn to spaghetti
  const arcs = useMemo<CorridorArc[]>(() => {
    const seenLanes = new Set<string>();
    const result: CorridorArc[] = [];

    const ordered = [...shipments].sort((a, b) => {
      if (a.shipment_id === selectedShipmentId) return -1;
      if (b.shipment_id === selectedShipmentId) return 1;
      return b.port_congestion_index - a.port_congestion_index;
    });

    for (const s of ordered) {
      const originGeo = resolveOriginCoords(s);
      const whId = resolveWarehouseId(s);
      if (!originGeo || !whId) continue;
      const destGeo = WAREHOUSE_COORDS[whId]?.coords;
      if (!destGeo) continue;

      const laneKey = `${originGeo[0]},${originGeo[1]}->${whId}`;
      if (s.shipment_id !== selectedShipmentId && seenLanes.has(laneKey)) {
        continue;
      }
      seenLanes.add(laneKey);

      const p1 = STATIC_GEO.projection(originGeo);
      const p2 = STATIC_GEO.projection(destGeo);
      if (!p1 || !p2) continue;

      result.push({
        shipment: s,
        originPt: [p1[0], p1[1]],
        destPt: [p2[0], p2[1]],
        pathD: buildCurvedPath([p1[0], p1[1]], [p2[0], p2[1]]),
        risk: riskFromCongestion(s),
      });
      if (result.length >= 12) break;
    }

    // Draw selected corridor last so it renders cleanly on top
    return result.sort((a, b) => {
      if (a.shipment.shipment_id === selectedShipmentId) return 1;
      if (b.shipment.shipment_id === selectedShipmentId) return -1;
      return 0;
    });
  }, [shipments, selectedShipmentId]);

  const warehouseMap = useMemo(() => {
    const m = new Map<string, WarehouseSummary>();
    for (const w of warehouses) m.set(w.warehouse_id, w);
    return m;
  }, [warehouses]);

  const hoveredArc = arcs.find((a) => a.shipment.shipment_id === hoveredId) ?? null;
  const activeArc =
    hoveredArc ??
    arcs.find((a) => a.shipment.shipment_id === selectedShipmentId) ??
    null;

  function clampPan(scale: number, x: number, y: number) {
    if (scale <= 1) return { scale: 1, x: 0, y: 0 };
    const maxX = ((scale - 1) * WIDTH) / 2 + 40;
    const maxY = ((scale - 1) * HEIGHT) / 2 + 30;
    return {
      scale,
      x: Math.max(-maxX, Math.min(maxX, x)),
      y: Math.max(-maxY, Math.min(maxY, y)),
    };
  }

  function zoomBy(delta: number) {
    setTransform((prev) => {
      const nextScale = Math.max(
        MIN_ZOOM,
        Math.min(MAX_ZOOM, Number((prev.scale + delta).toFixed(2)))
      );
      return clampPan(nextScale, prev.x, prev.y);
    });
  }

  // Non-passive pinch/ctrl-wheel zoom so normal page scroll is never hijacked
  useEffect(() => {
    const el = viewportRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      zoomBy(e.deltaY < 0 ? 0.3 : -0.3);
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, []);

  function handlePointerDown(e: PointerEvent<SVGSVGElement>) {
    if (transform.scale <= 1) return;
    if ((e.target as Element)?.closest('[data-corridor-hit="true"]')) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    setDragging(true);
    dragStart.current = { x: e.clientX, y: e.clientY, tx: transform.x, ty: transform.y };
  }

  function handlePointerMove(e: PointerEvent<SVGSVGElement>) {
    if (!dragging || !dragStart.current) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const scaleX = rect.width > 0 ? WIDTH / rect.width : 1;
    const scaleY = rect.height > 0 ? HEIGHT / rect.height : 1;
    const nextX = dragStart.current.tx + (e.clientX - dragStart.current.x) * scaleX;
    const nextY = dragStart.current.ty + (e.clientY - dragStart.current.y) * scaleY;
    setTransform((prev) => clampPan(prev.scale, nextX, nextY));
  }

  function handlePointerUp() {
    setDragging(false);
    dragStart.current = null;
  }

  const invScale = 1 / transform.scale;

  return (
    <div className="bg-panel border border-line rounded-lg overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 border-b border-line-subtle flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <h2 className="text-xs font-semibold text-ink">
            Global Trade Corridors &amp; Hub Congestion
          </h2>
          <p className="text-[11px] text-muted">
            Top {arcs.length} distinct lanes · Drag to pan, zoom in, or click any route to inspect
          </p>
        </div>
        <div className="flex items-center gap-3 text-[11px] text-muted shrink-0">
          <span className="flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-risk" />
            High
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-warn" />
            Amber
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-ok" />
            Normal
          </span>
        </div>
      </div>

      {/* Interactive SVG Map Viewport */}
      <div
        ref={viewportRef}
        className="relative w-full bg-surface overflow-hidden select-none"
      >
        {/* Floating Zoom Controls */}
        <div className="absolute top-2.5 right-2.5 z-10 flex items-center gap-1 bg-panel/90 backdrop-blur border border-line rounded-md p-1 shadow-sm">
          <button
            type="button"
            onClick={() => zoomBy(0.4)}
            title="Zoom in"
            aria-label="Zoom in"
            className="p-1 rounded hover:bg-elevated text-muted hover:text-ink cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => zoomBy(-0.4)}
            title="Zoom out"
            aria-label="Zoom out"
            className="p-1 rounded hover:bg-elevated text-muted hover:text-ink cursor-pointer"
          >
            <Minus className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setTransform({ scale: 1, x: 0, y: 0 })}
            title="Reset map view"
            aria-label="Reset map view"
            className="p-1 rounded hover:bg-elevated text-muted hover:text-ink cursor-pointer"
          >
            <LocateFixed className="w-3.5 h-3.5" />
          </button>
        </div>

        <svg
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          className={`w-full h-auto block ${
            transform.scale > 1
              ? dragging
                ? 'cursor-grabbing'
                : 'cursor-grab'
              : 'cursor-default'
          }`}
          role="img"
          aria-label="Global supply chain corridors and warehouse hubs map"
          onDoubleClick={() => zoomBy(transform.scale >= 2.2 ? -(transform.scale - 1) : 0.7)}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerCancel={handlePointerUp}
        >
          <g
            style={{
              transform: `translate(${transform.x}px, ${transform.y}px) scale(${transform.scale})`,
              transformOrigin: `${WIDTH / 2}px ${HEIGHT / 2}px`,
              transition: dragging ? 'none' : 'transform 160ms cubic-bezier(0.22, 1, 0.36, 1)',
            }}
          >
            <WorldBaseLayer />

            {/* Background Corridor Arcs */}
            <g>
              {arcs.map((arc) => {
                const isSelected = arc.shipment.shipment_id === selectedShipmentId;
                const isHovered = arc.shipment.shipment_id === hoveredId;
                const emphasized = isSelected || isHovered;
                return (
                  <g key={arc.shipment.shipment_id}>
                    {/* Generous invisible hit target for smooth hover/click */}
                    <path
                      data-corridor-hit="true"
                      d={arc.pathD}
                      fill="none"
                      stroke="transparent"
                      strokeWidth={14 * invScale}
                      className="cursor-pointer"
                      onMouseEnter={() => setHoveredId(arc.shipment.shipment_id)}
                      onMouseLeave={() => setHoveredId(null)}
                      onClick={() => onSelectShipment(arc.shipment.shipment_id)}
                    />
                    {/* Visible path */}
                    <path
                      d={arc.pathD}
                      fill="none"
                      stroke={isSelected ? 'var(--accent-brand)' : riskStroke(arc.risk)}
                      strokeWidth={(isSelected ? 2.6 : isHovered ? 2.2 : 1.2) * invScale}
                      opacity={isSelected ? 1 : isHovered ? 0.95 : 0.28}
                      className={`pointer-events-none transition-opacity duration-150 ${
                        isSelected ? 'corridor-flow-active' : ''
                      }`}
                    />
                    {/* Origin dot for active/hovered route */}
                    {emphasized && (
                      <circle
                        cx={arc.originPt[0]}
                        cy={arc.originPt[1]}
                        r={3.8 * invScale}
                        fill="var(--accent-brand)"
                        stroke="var(--bg-panel)"
                        strokeWidth={1.5 * invScale}
                        className="pointer-events-none"
                      />
                    )}
                  </g>
                );
              })}
            </g>

            {/* Warehouse Hub Markers with non-overlapping anchored callouts */}
            <g>
              {Object.values(WAREHOUSE_COORDS).map((hub) => {
                const pos = STATIC_GEO.projection(hub.coords);
                if (!pos) return null;
                const wh = warehouseMap.get(hub.id);
                const util = wh?.capacity_utilization_pct ?? 75;
                const fill =
                  util >= 90
                    ? 'var(--status-risk)'
                    : util >= 85
                      ? 'var(--status-warn)'
                      : 'var(--status-ok)';

                const lx = hub.labelDx * invScale;
                const ly = hub.labelDy * invScale;
                const r = (util >= 90 ? 5.2 : 4.2) * invScale;

                return (
                  <g
                    key={hub.id}
                    transform={`translate(${pos[0]}, ${pos[1]})`}
                    className="pointer-events-none"
                  >
                    {/* Subtle leader line separating dot from label */}
                    <line
                      x1={0}
                      y1={0}
                      x2={lx * 0.72}
                      y2={ly * 0.72}
                      stroke="var(--border-line)"
                      strokeWidth={0.9 * invScale}
                    />
                    <circle
                      r={r}
                      fill={fill}
                      stroke="var(--bg-panel)"
                      strokeWidth={1.6 * invScale}
                    />
                    <text
                      x={lx}
                      y={ly}
                      textAnchor={hub.textAnchor}
                      fontSize={10 * invScale}
                      fontWeight={600}
                      fill="var(--text-ink)"
                      stroke="var(--bg-surface)"
                      strokeWidth={3.5 * invScale}
                      paintOrder="stroke"
                    >
                      {hub.label}
                      {wh ? ` ${util.toFixed(0)}%` : ''}
                    </text>
                  </g>
                );
              })}
            </g>
          </g>
        </svg>
      </div>

      {/* Dedicated Non-Overlapping Corridor Readout Footer */}
      <div className="px-4 py-2 border-t border-line-subtle bg-sidebar/60 flex flex-wrap items-center justify-between gap-2 text-[11px] min-h-[34px]">
        {activeArc ? (
          <>
            <div className="flex items-center gap-2 min-w-0">
              <span className="px-1.5 py-0.5 rounded bg-panel border border-line font-mono font-semibold text-brand shrink-0">
                {activeArc.shipment.shipment_id}
              </span>
              <span className="text-ink truncate">
                {activeArc.shipment.supplier_name} ({activeArc.shipment.carrier_mode}) &rarr;{' '}
                {activeArc.shipment.warehouse_name}
              </span>
            </div>
            <div className="flex items-center gap-3 font-mono text-muted shrink-0">
              <span>Port {activeArc.shipment.port_congestion_index.toFixed(2)}</span>
              <span>Weather {activeArc.shipment.weather_risk_index.toFixed(2)}</span>
              <span>{hoveredArc ? 'Hovering' : 'Selected'}</span>
            </div>
          </>
        ) : (
          <span className="text-muted">Hover or click any corridor arc to inspect live risk</span>
        )}
      </div>
    </div>
  );
}
