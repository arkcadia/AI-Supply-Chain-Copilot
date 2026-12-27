import { memo, useCallback, useEffect, useMemo, useRef, useState, type PointerEvent } from 'react';
import {
  ExternalLink,
  Eye,
  EyeOff,
  LocateFixed,
  Maximize2,
  Minimize2,
  Minus,
  Plus,
  X,
} from 'lucide-react';
import type {
  LiveWorldSignal,
  ShipmentSummary,
  WarehouseSummary,
} from '../../api/types';
import {
  WAREHOUSE_COORDS,
  resolveOriginCoords,
  resolveWarehouseId,
  riskFromCongestion,
} from '../../lib/geo';
import {
  DEFAULT_MAP_TRANSFORM,
  MAP_HEIGHT,
  MAP_WIDTH,
  STATIC_WORLD_GEO,
  type MapTransform,
} from '../../lib/worldMap';

interface CorridorMapProps {
  shipments: ShipmentSummary[];
  warehouses: WarehouseSummary[];
  selectedShipmentId: string | null;
  onSelectShipment: (shipmentId: string) => void;
  selectedWarehouseId?: string | null;
  onSelectWarehouse?: (warehouseId: string | null) => void;
  liveSignals?: LiveWorldSignal[];
  liveWorldActive?: boolean;
  onInspectEventInTab?: (signalId: string) => void;
  onOpenEventsTab?: () => void;
  mapHeightPx?: number;
  mapTransform?: MapTransform;
  onMapTransformChange?: (
    next: MapTransform | ((prev: MapTransform) => MapTransform)
  ) => void;
  showHazards?: boolean;
  onToggleHazards?: () => void;
  onEnableLiveWorld?: () => void;
}

interface CorridorArc {
  shipment: ShipmentSummary;
  originPt: [number, number];
  destPt: [number, number];
  pathD: string;
  risk: 'high' | 'medium' | 'low';
}

const WIDTH = MAP_WIDTH;
const HEIGHT = MAP_HEIGHT;
const MIN_ZOOM = 1;
const MAX_ZOOM = 3.6;

const WorldBaseLayer = memo(function WorldBaseLayer() {
  return (
    <g>
      {STATIC_WORLD_GEO.graticuleD && (
        <path
          d={STATIC_WORLD_GEO.graticuleD}
          fill="none"
          stroke="var(--map-grid)"
          strokeWidth={0.7}
          vectorEffect="non-scaling-stroke"
        />
      )}
      {STATIC_WORLD_GEO.countryPaths.map((c) => (
        <path
          key={c.key}
          d={c.d}
          fill="var(--map-land)"
          stroke="var(--map-land-stroke)"
          strokeWidth={0.7}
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
  const lift = Math.min(58, Math.max(18, dist * 0.2));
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
  selectedWarehouseId = null,
  onSelectWarehouse,
  liveSignals = [],
  liveWorldActive = false,
  onInspectEventInTab,
  onOpenEventsTab,
  mapHeightPx = 268,
  mapTransform,
  onMapTransformChange,
  showHazards: controlledShowHazards,
  onToggleHazards,
  onEnableLiveWorld,
}: CorridorMapProps) {
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [hoveredSignalId, setHoveredSignalId] = useState<string | null>(null);
  const [selectedSignalId, setSelectedSignalId] = useState<string | null>(null);
  const [internalShowHazards, setInternalShowHazards] = useState<boolean>(true);
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false);
  const [internalTransform, setInternalTransform] = useState<MapTransform>(
    DEFAULT_MAP_TRANSFORM
  );
  const [dragging, setDragging] = useState(false);
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const dragStart = useRef<{ x: number; y: number; tx: number; ty: number } | null>(null);

  const transform = mapTransform ?? internalTransform;
  const setTransform = onMapTransformChange ?? setInternalTransform;
  const showHazards = controlledShowHazards ?? internalShowHazards;
  const hazardsVisible = liveWorldActive && showHazards;

  const handleToggleHazards = () => {
    if (!liveWorldActive) {
      if (onEnableLiveWorld) {
        onEnableLiveWorld();
        return;
      }
    }
    if (onToggleHazards) {
      onToggleHazards();
    } else {
      setInternalShowHazards((v) => !v);
    }
  };

  useEffect(() => {
    if (!liveWorldActive) {
      setSelectedSignalId(null);
      setHoveredSignalId(null);
    } else if (controlledShowHazards === undefined) {
      setInternalShowHazards(true);
    }
  }, [liveWorldActive, controlledShowHazards]);

  useEffect(() => {
    if (!showHazards) {
      setSelectedSignalId(null);
      setHoveredSignalId(null);
    }
  }, [showHazards]);

  useEffect(() => {
    if (!isFullscreen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setIsFullscreen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isFullscreen]);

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

      const p1 = STATIC_WORLD_GEO.projection(originGeo);
      const p2 = STATIC_WORLD_GEO.projection(destGeo);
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

  const projectedSignals = useMemo(() => {
    if (!liveWorldActive || !showHazards || liveSignals.length === 0) return [];
    return liveSignals
      .map((sig) => {
        const pt = STATIC_WORLD_GEO.projection([sig.lon, sig.lat]);
        if (!pt) return null;
        return { signal: sig, pt: [pt[0], pt[1]] as [number, number] };
      })
      .filter(
        (item): item is { signal: LiveWorldSignal; pt: [number, number] } =>
          item !== null
      );
  }, [liveWorldActive, showHazards, liveSignals]);

  const selectedSignal =
    projectedSignals.find((s) => s.signal.signal_id === selectedSignalId)?.signal ??
    null;
  const hoveredSignal =
    projectedSignals.find((s) => s.signal.signal_id === hoveredSignalId)?.signal ??
    null;
  // Pinned click selection stays locked while moving the cursor to the footer Source link
  const activeSignal = selectedSignal ?? hoveredSignal;

  const clampPan = useCallback((scale: number, x: number, y: number): MapTransform => {
    if (scale <= 1) return DEFAULT_MAP_TRANSFORM;
    const maxX = ((scale - 1) * WIDTH) / 2 + 40;
    const maxY = ((scale - 1) * HEIGHT) / 2 + 30;
    return {
      scale,
      x: Math.max(-maxX, Math.min(maxX, x)),
      y: Math.max(-maxY, Math.min(maxY, y)),
    };
  }, []);

  const zoomBy = useCallback(
    (delta: number) => {
      setTransform((prev) => {
        const nextScale = Math.max(
          MIN_ZOOM,
          Math.min(MAX_ZOOM, Number((prev.scale + delta).toFixed(2)))
        );
        return clampPan(nextScale, prev.x, prev.y);
      });
    },
    [setTransform, clampPan]
  );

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
  }, [zoomBy]);

  function handlePointerDown(e: PointerEvent<SVGSVGElement>) {
    if (transform.scale <= 1) return;
    if (
      (e.target as Element)?.closest(
        '[data-corridor-hit="true"], [data-hub-hit="true"], [data-signal-hit="true"]'
      )
    )
      return;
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
    <section
      data-map-fullscreen={isFullscreen ? 'true' : undefined}
      role={isFullscreen ? 'dialog' : undefined}
      aria-label={isFullscreen ? 'Fullscreen corridor map' : undefined}
      className={
        isFullscreen
          ? 'fixed inset-0 z-50 bg-panel flex flex-col'
          : 'bg-panel flex flex-col shrink-0'
      }
    >
      {/* Corridor Section Bar */}
      <div className="px-4 py-2 bg-sidebar border-b border-line-subtle flex flex-wrap items-center justify-between gap-3 shrink-0">
        <div className="flex items-center gap-2 flex-wrap">
          <h2 className="text-[11px] font-semibold uppercase tracking-wider text-ink">
            Network Corridors
          </h2>
          <span className="font-mono text-[10px] px-1.5 py-0.5 rounded-[2px] bg-well border border-line text-muted tabular-nums">
            {arcs.length} LANES
          </span>
          {projectedSignals.length > 0 && (
            <button
              type="button"
              onClick={() => onOpenEventsTab?.()}
              title="Open Global Events tab"
              className="ui-btn font-mono text-[10px] px-1.5 py-0.5 rounded-[2px] bg-hazard/12 border border-hazard/40 text-hazard hover:bg-hazard/20 tabular-nums cursor-pointer"
            >
              {projectedSignals.length} LIVE HAZARDS
            </button>
          )}
        </div>

        <div className="flex items-center gap-3 text-[11px] text-muted">
          <span className="flex items-center gap-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-risk" />
            Critical
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-warn" />
            Elevated
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-ok" />
            Nominal
          </span>
          {projectedSignals.length > 0 && (
            <span className="flex items-center gap-1.5">
              <span className="w-2 h-2 rounded-full border border-dashed border-hazard bg-hazard/30" />
              Hazards
            </span>
          )}
          {isFullscreen && (
            <button
              type="button"
              onClick={() => setIsFullscreen(false)}
              className="ui-btn inline-flex items-center gap-1 px-2 h-6 rounded-[2px] bg-panel border border-line text-[10px] font-mono text-ink hover:bg-elevated cursor-pointer"
            >
              <Minimize2 className="w-3 h-3" />
              Exit Fullscreen
            </button>
          )}
        </div>
      </div>

      {/* Geospatial Map Viewport */}
      <div
        ref={viewportRef}
        style={
          isFullscreen
            ? { backgroundColor: 'var(--map-ocean)' }
            : { backgroundColor: 'var(--map-ocean)', height: `${mapHeightPx}px` }
        }
        className={`relative w-full border-b border-line-subtle overflow-hidden select-none flex items-center justify-center ${
          isFullscreen ? 'flex-1 min-h-0' : ''
        }`}
      >
        {/* Top-Right Blueprint Zoom & Fullscreen Controls */}
        <div className="absolute top-2.5 right-2.5 z-10 flex items-center bg-panel/95 border border-line rounded-[3px] divide-x divide-line">
          <button
            type="button"
            onClick={() => zoomBy(0.4)}
            title="Zoom in"
            aria-label="Zoom in"
            className="ui-btn w-6 h-6 flex items-center justify-center text-muted hover:text-ink hover:bg-elevated cursor-pointer"
          >
            <Plus className="w-3 h-3" />
          </button>
          <button
            type="button"
            onClick={() => zoomBy(-0.4)}
            title="Zoom out"
            aria-label="Zoom out"
            className="ui-btn w-6 h-6 flex items-center justify-center text-muted hover:text-ink hover:bg-elevated cursor-pointer"
          >
            <Minus className="w-3 h-3" />
          </button>
          <button
            type="button"
            onClick={() => setTransform({ scale: 1, x: 0, y: 0 })}
            title="Reset view"
            aria-label="Reset view"
            className="ui-btn w-6 h-6 flex items-center justify-center text-muted hover:text-ink hover:bg-elevated cursor-pointer"
          >
            <LocateFixed className="w-3 h-3" />
          </button>
          <button
            type="button"
            onClick={() => setIsFullscreen((v) => !v)}
            title={isFullscreen ? 'Exit fullscreen (Esc)' : 'Fullscreen map'}
            aria-label={isFullscreen ? 'Exit fullscreen map' : 'Enter fullscreen map'}
            aria-pressed={isFullscreen}
            className="ui-btn w-6 h-6 flex items-center justify-center text-muted hover:text-ink hover:bg-elevated cursor-pointer"
          >
            {isFullscreen ? (
              <Minimize2 className="w-3 h-3" />
            ) : (
              <Maximize2 className="w-3 h-3" />
            )}
          </button>
        </div>

        {/* Bottom-Left Subtle Projection Coordinate Stamp */}
        <div className="absolute bottom-2 left-2.5 z-10 pointer-events-none font-mono text-[9px] uppercase tracking-wider text-muted/70">
          NATURAL EARTH · {transform.scale.toFixed(1)}X
        </div>

        <svg
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          className={`w-full h-full block ${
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

            {/* Active Live World Hazard Rings (GDACS / Open-Meteo / GDELT / IMF PortWatch) */}
            {projectedSignals.length > 0 && (
              <g data-live-signals-layer="true">
                {projectedSignals.map(({ signal, pt }) => {
                  const isSevere = signal.severity >= 0.75;
                  const strokeCol = isSevere ? 'var(--status-hazard)' : '#c084fc';
                  const ringRadius =
                    Math.max(11, Math.min(34, signal.blast_radius_km / 24)) * invScale;
                  const isSignalSelected = selectedSignalId === signal.signal_id;
                  const isSignalHovered = hoveredSignalId === signal.signal_id;
                  const metricHint =
                    signal.raw_metrics.wave_height_m !== undefined
                      ? `waves ${signal.raw_metrics.wave_height_m}m · gusts ${signal.raw_metrics.wind_gust_kmh ?? '—'} km/h`
                      : signal.raw_metrics.transit_drop_pct !== undefined
                        ? `-${signal.raw_metrics.transit_drop_pct}% 7d transits`
                        : signal.raw_metrics.alert_level !== undefined
                          ? `GDACS ${signal.raw_metrics.alert_level}`
                          : signal.hazard_type.replace('_', ' ');

                  const handleSignalToggle = () => {
                    setSelectedSignalId((prev) =>
                      prev === signal.signal_id ? null : signal.signal_id
                    );
                  };

                  return (
                    <g
                      key={signal.signal_id}
                      data-signal-hit="true"
                      data-signal-source={signal.source}
                      role="button"
                      tabIndex={0}
                      aria-label={`Inspect event: ${signal.title}`}
                      aria-pressed={isSignalSelected}
                      transform={`translate(${pt[0]}, ${pt[1]})`}
                      onMouseEnter={() => setHoveredSignalId(signal.signal_id)}
                      onMouseLeave={() => setHoveredSignalId(null)}
                      onClick={handleSignalToggle}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          handleSignalToggle();
                        }
                      }}
                      className="cursor-pointer focus:outline-none"
                    >
                      <title>
                        [{signal.source.toUpperCase()}] {signal.title} ({metricHint} · severity{' '}
                        {Math.round(signal.severity * 100)}%) — click to pin
                      </title>
                      <circle r={Math.max(ringRadius, 13 * invScale)} fill="transparent" />
                      <circle
                        r={ringRadius}
                        fill={strokeCol}
                        fillOpacity={isSignalSelected ? 0.25 : isSignalHovered ? 0.2 : 0.09}
                        stroke={isSignalSelected ? 'var(--accent-route)' : strokeCol}
                        strokeWidth={
                          (isSignalSelected ? 1.9 : isSignalHovered ? 1.5 : 1.0) * invScale
                        }
                        strokeDasharray={
                          isSignalSelected
                            ? undefined
                            : `${3 * invScale} ${2.5 * invScale}`
                        }
                      />
                      {isSignalSelected && (
                        <circle
                          r={ringRadius + 4 * invScale}
                          fill="none"
                          stroke="var(--accent-route)"
                          strokeWidth={1.1 * invScale}
                          opacity={0.75}
                        />
                      )}
                      <circle
                        r={(isSignalSelected ? 5.4 : isSignalHovered ? 5.0 : 4.0) * invScale}
                        fill={strokeCol}
                        stroke={isSignalSelected ? 'var(--accent-route)' : 'var(--map-ocean)'}
                        strokeWidth={1.4 * invScale}
                      />
                    </g>
                  );
                })}
              </g>
            )}

            {/* Active Freight Corridors */}
            <g>
              {arcs.map((arc) => {
                const isSelected = arc.shipment.shipment_id === selectedShipmentId;
                const isHovered = arc.shipment.shipment_id === hoveredId;
                const emphasized = isSelected || isHovered;
                return (
                  <g key={arc.shipment.shipment_id}>
                    <path
                      data-corridor-hit="true"
                      d={arc.pathD}
                      fill="none"
                      stroke="transparent"
                      strokeWidth={14 * invScale}
                      className="cursor-pointer"
                      onMouseEnter={() => setHoveredId(arc.shipment.shipment_id)}
                      onMouseLeave={() => setHoveredId(null)}
                      onClick={() => {
                        setSelectedSignalId(null);
                        onSelectShipment(arc.shipment.shipment_id);
                      }}
                    />
                    <path
                      d={arc.pathD}
                      fill="none"
                      stroke={isSelected ? 'var(--accent-route)' : riskStroke(arc.risk)}
                      strokeWidth={(isSelected ? 2.2 : isHovered ? 1.9 : 1.1) * invScale}
                      opacity={isSelected ? 0.98 : isHovered ? 0.92 : 0.32}
                      className={`pointer-events-none ${isSelected ? 'corridor-flow-active' : ''}`}
                      style={{ transition: 'opacity 140ms ease-out' }}
                    />
                    {emphasized && (
                      <g className="pointer-events-none">
                        <circle
                          cx={arc.originPt[0]}
                          cy={arc.originPt[1]}
                          r={6.2 * invScale}
                          fill="none"
                          stroke="var(--accent-route)"
                          strokeWidth={1 * invScale}
                          opacity={0.55}
                        />
                        <circle
                          cx={arc.originPt[0]}
                          cy={arc.originPt[1]}
                          r={2.8 * invScale}
                          fill="var(--accent-route)"
                          stroke="var(--map-ocean)"
                          strokeWidth={1.2 * invScale}
                        />
                      </g>
                    )}
                  </g>
                );
              })}
            </g>

            {/* Interactive Ontology Hub Nodes */}
            <g>
              {Object.values(WAREHOUSE_COORDS).map((hub) => {
                const pos = STATIC_WORLD_GEO.projection(hub.coords);
                if (!pos) return null;
                const wh = warehouseMap.get(hub.id);
                const util = wh?.capacity_utilization_pct ?? 75;
                const isSelectedHub = selectedWarehouseId === hub.id;
                const isDimmed = Boolean(selectedWarehouseId && !isSelectedHub);
                const fill =
                  util >= 90
                    ? 'var(--status-risk)'
                    : util >= 85
                      ? 'var(--status-warn)'
                      : 'var(--status-ok)';

                const lx = hub.labelDx * invScale;
                const ly = hub.labelDy * invScale;
                const r = (isSelectedHub ? 5.2 : util >= 90 ? 4.4 : 3.6) * invScale;

                const handleHubClick = () => {
                  if (!onSelectWarehouse) return;
                  onSelectWarehouse(isSelectedHub ? null : hub.id);
                };

                return (
                  <g
                    key={hub.id}
                    data-hub-hit="true"
                    role="button"
                    tabIndex={0}
                    aria-label={`Filter by ${hub.label} (${hub.id})`}
                    aria-pressed={isSelectedHub}
                    transform={`translate(${pos[0]}, ${pos[1]})`}
                    opacity={isDimmed ? 0.42 : 1}
                    onClick={handleHubClick}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        handleHubClick();
                      }
                    }}
                    className={onSelectWarehouse ? 'cursor-pointer focus:outline-none' : 'pointer-events-none'}
                  >
                    <title>
                      {hub.label} ({hub.id}){wh ? ` · ${util.toFixed(1)}% capacity` : ''} — click to filter inbound lanes
                    </title>
                    <circle
                      r={12 * invScale}
                      fill="transparent"
                    />
                    {isSelectedHub && (
                      <circle
                        r={9 * invScale}
                        fill="none"
                        stroke="var(--accent-route)"
                        strokeWidth={1.5 * invScale}
                      />
                    )}
                    <line
                      x1={0}
                      y1={0}
                      x2={lx * 0.72}
                      y2={ly * 0.72}
                      stroke={isSelectedHub ? 'var(--accent-route)' : 'var(--border-line)'}
                      strokeWidth={0.85 * invScale}
                    />
                    <circle
                      r={r}
                      fill={fill}
                      stroke={isSelectedHub ? 'var(--accent-route)' : 'var(--map-ocean)'}
                      strokeWidth={1.5 * invScale}
                    />
                    <text
                      x={lx}
                      y={ly}
                      textAnchor={hub.textAnchor}
                      fontSize={9.5 * invScale}
                      fontWeight={isSelectedHub ? 700 : 600}
                      fontFamily="JetBrains Mono, ui-monospace, monospace"
                      fill={isSelectedHub ? 'var(--accent-brand-text)' : 'var(--text-ink)'}
                      stroke="var(--map-ocean)"
                      strokeWidth={3.6 * invScale}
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

      {/* Telemetry Readout Footer */}
      <div
        data-map-telemetry-footer="true"
        className="px-4 py-2 bg-well flex flex-wrap items-center justify-between gap-2 text-[11px] min-h-[34px] shrink-0"
      >
        <div className="flex items-center gap-2 min-w-0 flex-1">
          {activeSignal ? (
            <>
              <span className="font-mono text-[10px] font-semibold uppercase px-1.5 py-0.5 rounded-[2px] bg-risk/12 text-risk border border-risk/35 shrink-0">
                {activeSignal.source.replace('_', '-')}
              </span>
              {selectedSignal && (
                <span className="font-mono text-[9px] font-semibold uppercase px-1 py-0.5 rounded-[2px] bg-brand-soft text-brand-text border border-brand/35 shrink-0">
                  PINNED
                </span>
              )}
              <span className="text-ink font-medium truncate">{activeSignal.title}</span>
            </>
          ) : activeArc ? (
            <>
              <span className="font-mono text-[10px] font-semibold px-1.5 py-0.5 rounded-[2px] bg-brand-soft text-brand-text border border-brand/30 shrink-0">
                {activeArc.shipment.shipment_id}
              </span>
              <span className="text-ink font-medium truncate">
                {activeArc.shipment.supplier_name}
              </span>
              <span className="text-muted shrink-0">&rarr;</span>
              <span className="text-muted truncate">
                {activeArc.shipment.warehouse_name}
              </span>
            </>
          ) : (
            <span className="text-muted">Select a corridor to inspect object telemetry</span>
          )}
        </div>

        <div className="flex items-center gap-2.5 font-mono tabular-nums text-[10px] text-muted shrink-0">
          {activeSignal ? (
            <>
              <span>SEV {Math.round(activeSignal.severity * 100)}%</span>
              {activeSignal.raw_metrics.wave_height_m !== undefined && (
                <span>WAVE {activeSignal.raw_metrics.wave_height_m}m</span>
              )}
              {activeSignal.raw_metrics.wind_gust_kmh !== undefined && (
                <span>GUST {activeSignal.raw_metrics.wind_gust_kmh}km/h</span>
              )}
              {activeSignal.raw_metrics.transit_drop_pct !== undefined && (
                <span>DROP -{activeSignal.raw_metrics.transit_drop_pct}%</span>
              )}
              <a
                href={activeSignal.source_url}
                target="_blank"
                rel="noopener noreferrer"
                data-pinned-signal-source="true"
                className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[2px] bg-brand-soft border border-brand/35 text-brand-text hover:underline font-semibold"
              >
                Source
                <ExternalLink className="w-2.5 h-2.5" />
              </a>
              {selectedSignal && onInspectEventInTab && (
                <button
                  type="button"
                  onClick={() => onInspectEventInTab(selectedSignal.signal_id)}
                  className="ui-btn px-1.5 py-0.5 rounded-[2px] bg-panel border border-line text-ink hover:bg-elevated cursor-pointer"
                >
                  Details
                </button>
              )}
              {selectedSignal && (
                <button
                  type="button"
                  onClick={() => setSelectedSignalId(null)}
                  title="Unpin event"
                  aria-label="Clear selected event"
                  className="ui-btn w-5 h-5 rounded-[2px] flex items-center justify-center bg-panel border border-line text-muted hover:text-ink cursor-pointer"
                >
                  <X className="w-3 h-3" />
                </button>
              )}
            </>
          ) : activeArc ? (
            <>
              <span className="uppercase">{activeArc.shipment.carrier_mode}</span>
              <span>PORT {activeArc.shipment.port_congestion_index.toFixed(2)}</span>
              <span>WX {activeArc.shipment.weather_risk_index.toFixed(2)}</span>
            </>
          ) : null}

          {liveSignals.length > 0 && (
            <>
              {(activeSignal || activeArc) && <span className="text-line">|</span>}
              <button
                type="button"
                onClick={handleToggleHazards}
                aria-label="Toggle live hazard markers"
                aria-pressed={hazardsVisible}
                title={
                  !liveWorldActive
                    ? 'Enable Live World Mode and show global hazard rings on map'
                    : showHazards
                      ? 'Hide hazard rings on map'
                      : 'Show hazard rings on map'
                }
                className={`ui-btn inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[2px] border cursor-pointer ${
                  hazardsVisible
                    ? 'bg-risk/12 border-risk/35 text-risk hover:bg-risk/20'
                    : 'bg-panel border-line text-muted hover:text-ink hover:bg-elevated'
                }`}
              >
                {hazardsVisible ? (
                  <Eye className="w-3 h-3 shrink-0" />
                ) : (
                  <EyeOff className="w-3 h-3 shrink-0" />
                )}
                <span>
                  {!liveWorldActive
                    ? `EVENTS (${liveSignals.length})`
                    : showHazards
                      ? `EVENTS ON (${liveSignals.length})`
                      : `HAZARDS HIDDEN (${liveSignals.length})`}
                </span>
              </button>
            </>
          )}
        </div>
      </div>
    </section>
  );
}
