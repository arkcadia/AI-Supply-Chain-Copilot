import {
  memo,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type PointerEvent,
} from 'react';
import {
  ArrowUpRight,
  ExternalLink,
  Globe,
  LocateFixed,
  MapPin,
  Maximize2,
  Minimize2,
  Minus,
  Plus,
  Radio,
  RotateCcw,
  Sparkles,
} from 'lucide-react';
import type {
  FreshnessState,
  HazardType,
  LiveSignalsSnapshot,
  LiveWorldSignal,
  ShipmentSummary,
  SignalSource,
  WarehouseSummary,
} from '../../api/types';
import { ResizeHandle } from '../layout/ResizeHandle';
import { formatInt, formatKm, formatUsd } from '../../lib/format';
import { WAREHOUSE_COORDS, resolveOriginCoords, resolveWarehouseId } from '../../lib/geo';
import {
  DEFAULT_MAP_TRANSFORM,
  MAP_HEIGHT,
  MAP_WIDTH,
  STATIC_WORLD_GEO,
  haversineKm,
  type MapTransform,
} from '../../lib/worldMap';

interface LiveEventsViewProps {
  snapshot?: LiveSignalsSnapshot;
  shipments?: ShipmentSummary[];
  warehouses: WarehouseSummary[];
  isLoading: boolean;
  liveWorldActive: boolean;
  isDisruptionBusy: boolean;
  initialSignalId?: string | null;
  onToggleLiveWorld: (enable: boolean) => void;
  onAskCopilot?: (prompt: string) => void;
  mapHeightPx?: number;
  inspectorPct?: number;
  onResizeMapHeight?: (deltaPx: number) => void;
  onResetMapHeight?: () => void;
  onResizeInspectorPct?: (deltaPct: number) => void;
  onResetInspectorPct?: () => void;
  mapTransform?: MapTransform;
  onMapTransformChange?: (
    next: MapTransform | ((prev: MapTransform) => MapTransform)
  ) => void;
}

const SOURCE_LABELS: Record<SignalSource, string> = {
  gdacs: 'GDACS',
  open_meteo: 'Open-Meteo',
  gdelt: 'GDELT',
  portwatch: 'PortWatch',
};

const HAZARD_LABELS: Record<HazardType, string> = {
  earthquake: 'Earthquake',
  cyclone: 'Cyclone',
  flood: 'Flood',
  marine_storm: 'Marine Storm',
  port_strike: 'Port Strike',
  chokepoint_drop: 'Chokepoint',
};

const METRIC_LABELS: Record<string, { label: string; unit?: string }> = {
  wave_height_m: { label: 'Max Wave Height', unit: 'm' },
  swell_height_m: { label: 'Swell Height', unit: 'm' },
  wind_gust_kmh: { label: 'Peak Wind Gust', unit: 'km/h' },
  alert_level: { label: 'GDACS Alert Level' },
  event_type: { label: 'GDACS Event Code' },
  alert_score: { label: 'Severity Score' },
  country: { label: 'Affected Region' },
  attribution: { label: 'Data Attribution' },
  timeline_zscore: { label: 'News Volume Spike', unit: 'σ' },
  baseline_ratio: { label: 'Volume vs. Baseline' },
  trusted_article_count: { label: 'Verified Reports' },
  lead_domain: { label: 'Primary News Source' },
  warehouse_id: { label: 'Nearest Hub ID' },
  chokepoint_name: { label: 'Chokepoint' },
  transit_7d_avg: { label: '7-Day Transits', unit: '/day' },
  transit_90d_avg: { label: '90-Day Baseline', unit: '/day' },
  transit_drop_pct: { label: 'Transit Drop', unit: '%' },
};

const MIN_ZOOM = 1;
const MAX_ZOOM = 4.0;

function freshnessClass(state?: FreshnessState | string): string {
  if (state === 'FRESH') return 'bg-ok/12 text-ok border-ok/35';
  if (state === 'CACHED') return 'bg-brand-soft text-brand-text border-brand/35';
  if (state === 'STALE') return 'bg-warn/12 text-warn border-warn/35';
  return 'bg-well text-muted border-line';
}

function formatShortTime(iso: string): string {
  try {
    const dt = new Date(iso);
    if (Number.isNaN(dt.getTime())) return iso;
    return dt.toISOString().replace('T', ' ').slice(0, 16) + ' UTC';
  } catch {
    return iso;
  }
}

const EventsWorldBaseLayer = memo(function EventsWorldBaseLayer() {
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

export function LiveEventsView({
  snapshot,
  shipments = [],
  warehouses,
  isLoading,
  liveWorldActive,
  isDisruptionBusy,
  initialSignalId = null,
  onToggleLiveWorld,
  onAskCopilot,
  mapHeightPx = 320,
  inspectorPct = 36,
  onResizeMapHeight,
  onResetMapHeight,
  onResizeInspectorPct,
  onResetInspectorPct,
  mapTransform,
  onMapTransformChange,
}: LiveEventsViewProps) {
  const [sourceFilter, setSourceFilter] = useState<SignalSource | 'all'>('all');
  const [hazardFilter, setHazardFilter] = useState<HazardType | 'all'>('all');
  const [selectedSignalId, setSelectedSignalId] = useState<string | null>(initialSignalId);
  const [hoveredSignalId, setHoveredSignalId] = useState<string | null>(null);
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false);
  const [internalTransform, setInternalTransform] = useState<MapTransform>(
    DEFAULT_MAP_TRANSFORM
  );
  const [dragging, setDragging] = useState(false);
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const splitRef = useRef<HTMLDivElement | null>(null);
  const dragStart = useRef<{ x: number; y: number; tx: number; ty: number } | null>(null);

  const transform = mapTransform ?? internalTransform;
  const setTransform = onMapTransformChange ?? setInternalTransform;

  useEffect(() => {
    if (!isFullscreen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setIsFullscreen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isFullscreen]);

  const allSignals = snapshot?.signals ?? [];

  useEffect(() => {
    if (initialSignalId) {
      setSelectedSignalId(initialSignalId);
    }
  }, [initialSignalId]);

  const availableHazards = useMemo(() => {
    const present = new Set<HazardType>();
    for (const s of allSignals) present.add(s.hazard_type);
    return Array.from(present);
  }, [allSignals]);

  const filteredSignals = useMemo(() => {
    return allSignals.filter((s) => {
      if (sourceFilter !== 'all' && s.source !== sourceFilter) return false;
      if (hazardFilter !== 'all' && s.hazard_type !== hazardFilter) return false;
      return true;
    });
  }, [allSignals, sourceFilter, hazardFilter]);

  useEffect(() => {
    if (filteredSignals.length === 0) {
      setSelectedSignalId(null);
      return;
    }
    if (!selectedSignalId || !filteredSignals.some((s) => s.signal_id === selectedSignalId)) {
      setSelectedSignalId(filteredSignals[0].signal_id);
    }
  }, [filteredSignals, selectedSignalId]);

  const selectedSignal = useMemo<LiveWorldSignal | null>(
    () =>
      filteredSignals.find((s) => s.signal_id === selectedSignalId) ??
      filteredSignals[0] ??
      null,
    [filteredSignals, selectedSignalId]
  );

  const projectedSignals = useMemo(() => {
    return filteredSignals
      .map((sig) => {
        const pt = STATIC_WORLD_GEO.projection([sig.lon, sig.lat]);
        if (!pt) return null;
        return { signal: sig, pt: [pt[0], pt[1]] as [number, number] };
      })
      .filter(
        (item): item is { signal: LiveWorldSignal; pt: [number, number] } =>
          item !== null
      )
      .sort((a, b) => {
        if (a.signal.signal_id === selectedSignal?.signal_id) return 1;
        if (b.signal.signal_id === selectedSignal?.signal_id) return -1;
        return a.signal.severity - b.signal.severity;
      });
  }, [filteredSignals, selectedSignal]);

  const warehouseMap = useMemo(() => {
    const map = new Map<string, WarehouseSummary>();
    for (const w of warehouses) map.set(w.warehouse_id, w);
    return map;
  }, [warehouses]);

  const nearbyHubs = useMemo(() => {
    if (!selectedSignal) return [];
    return Object.values(WAREHOUSE_COORDS)
      .map((hub) => {
        const dist = haversineKm(
          selectedSignal.lat,
          selectedSignal.lon,
          hub.coords[1],
          hub.coords[0]
        );
        const inside = dist <= selectedSignal.blast_radius_km;
        const decayWeight = inside
          ? Math.max(0, 1 - dist / selectedSignal.blast_radius_km)
          : 0;
        return {
          hub,
          warehouse: warehouseMap.get(hub.id),
          distanceKm: dist,
          inside,
          decayWeight,
        };
      })
      .sort((a, b) => a.distanceKm - b.distanceKm);
  }, [selectedSignal, warehouseMap]);

  const impactedHubIds = useMemo(
    () => new Set(nearbyHubs.filter((h) => h.inside).map((h) => h.hub.id)),
    [nearbyHubs]
  );

  const exposedStats = useMemo(() => {
    if (!selectedSignal || shipments.length === 0) {
      return { count: 0, freightUsd: 0 };
    }
    let count = 0;
    let freightUsd = 0;
    for (const s of shipments) {
      const whId = resolveWarehouseId(s);
      const hubCoord = whId ? WAREHOUSE_COORDS[whId]?.coords : null;
      const originCoord = resolveOriginCoords(s);
      const hitsHub =
        hubCoord !== null &&
        haversineKm(selectedSignal.lat, selectedSignal.lon, hubCoord[1], hubCoord[0]) <=
          selectedSignal.blast_radius_km;
      const hitsOrigin =
        originCoord !== null &&
        haversineKm(selectedSignal.lat, selectedSignal.lon, originCoord[1], originCoord[0]) <=
          selectedSignal.blast_radius_km;
      const hitsChokepoint =
        selectedSignal.hazard_type === 'chokepoint_drop' && s.carrier_mode === 'Sea';
      if (hitsHub || hitsOrigin || hitsChokepoint) {
        count += 1;
        freightUsd += Number(s.shipping_cost_usd || 0);
      }
    }
    return { count, freightUsd };
  }, [selectedSignal, shipments]);

  const isFallbackSnapshot = Boolean(
    snapshot &&
      snapshot.sources.length > 0 &&
      snapshot.sources.every((s) => s.last_status === 'degraded')
  );

  const clampPan = useCallback((scale: number, x: number, y: number): MapTransform => {
    if (scale <= 1) return DEFAULT_MAP_TRANSFORM;
    const maxX = ((scale - 1) * MAP_WIDTH) / 2 + 40;
    const maxY = ((scale - 1) * MAP_HEIGHT) / 2 + 30;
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
      zoomBy(e.deltaY < 0 ? 0.35 : -0.35);
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, [zoomBy]);

  function handlePointerDown(e: PointerEvent<SVGSVGElement>) {
    if (transform.scale <= 1) return;
    if ((e.target as Element)?.closest('[data-event-marker="true"]')) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    setDragging(true);
    dragStart.current = { x: e.clientX, y: e.clientY, tx: transform.x, ty: transform.y };
  }

  function handlePointerMove(e: PointerEvent<SVGSVGElement>) {
    if (!dragging || !dragStart.current) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const scaleX = rect.width > 0 ? MAP_WIDTH / rect.width : 1;
    const scaleY = rect.height > 0 ? MAP_HEIGHT / rect.height : 1;
    const nextX = dragStart.current.tx + (e.clientX - dragStart.current.x) * scaleX;
    const nextY = dragStart.current.ty + (e.clientY - dragStart.current.y) * scaleY;
    setTransform((prev) => clampPan(prev.scale, nextX, nextY));
  }

  function handlePointerUp() {
    setDragging(false);
    dragStart.current = null;
  }

  const invScale = 1 / transform.scale;
  const severeCount = allSignals.filter((s) => s.severity >= 0.75).length;

  return (
    <div className="flex-1 flex flex-col min-h-0 lg:overflow-hidden">
      {/* Top Filter & Feed Telemetry Strip */}
      <div className="px-4 py-2.5 bg-sidebar border-b border-line flex flex-wrap items-center justify-between gap-2.5 shrink-0">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <div className="flex items-center gap-1.5">
            <Radio className="w-3.5 h-3.5 text-brand-text shrink-0" />
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-ink">
              Global Hazard Feed
            </h2>
            <span
              className={`font-mono text-[9px] font-semibold uppercase px-1.5 py-0.5 rounded-[2px] border ${freshnessClass(
                snapshot?.overall_freshness
              )}`}
            >
              {isFallbackSnapshot
                ? 'REPLAY SNAPSHOT'
                : snapshot?.overall_freshness ?? 'LOADING'}
            </span>
          </div>

          {/* Source Filter Chips */}
          <div
            className="flex items-center gap-0.5 bg-well border border-line rounded-[3px] p-0.5"
            role="group"
            aria-label="Filter events by upstream source"
          >
            <button
              type="button"
              onClick={() => setSourceFilter('all')}
              className={`ui-btn px-2 h-6 rounded-[2px] text-[11px] cursor-pointer ${
                sourceFilter === 'all'
                  ? 'bg-elevated text-ink font-medium border border-line'
                  : 'text-muted hover:text-ink border border-transparent'
              }`}
            >
              All <span className="font-mono text-[10px] text-muted">{allSignals.length}</span>
            </button>
            {(snapshot?.sources ?? []).map((src) => {
              const active = sourceFilter === src.source;
              return (
                <button
                  key={src.source}
                  type="button"
                  onClick={() => setSourceFilter(active ? 'all' : src.source)}
                  className={`ui-btn inline-flex items-center gap-1 px-2 h-6 rounded-[2px] text-[11px] cursor-pointer ${
                    active
                      ? 'bg-elevated text-ink font-medium border border-line'
                      : 'text-muted hover:text-ink border border-transparent'
                  }`}
                >
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${
                      src.freshness === 'FRESH'
                        ? 'bg-ok'
                        : src.freshness === 'CACHED'
                          ? 'bg-brand'
                          : src.freshness === 'STALE'
                            ? 'bg-warn'
                            : 'bg-muted'
                    }`}
                  />
                  <span>{SOURCE_LABELS[src.source]}</span>
                  <span className="font-mono text-[10px] text-muted tabular-nums">
                    {src.active_signals}
                  </span>
                </button>
              );
            })}
          </div>

          {/* Hazard Type Filter Chips */}
          {availableHazards.length > 1 && (
            <div
              className="flex items-center gap-1 flex-wrap"
              role="group"
              aria-label="Filter events by hazard type"
            >
              <button
                type="button"
                onClick={() => setHazardFilter('all')}
                className={`ui-btn px-2 h-6 rounded-[2px] border text-[10px] font-mono uppercase cursor-pointer ${
                  hazardFilter === 'all'
                    ? 'bg-brand-soft text-brand-text border-brand/40'
                    : 'bg-panel text-muted border-line hover:text-ink'
                }`}
              >
                All Types
              </button>
              {availableHazards.map((hz) => {
                const active = hazardFilter === hz;
                return (
                  <button
                    key={hz}
                    type="button"
                    onClick={() => setHazardFilter(active ? 'all' : hz)}
                    className={`ui-btn px-2 h-6 rounded-[2px] border text-[10px] font-mono uppercase cursor-pointer ${
                      active
                        ? 'bg-brand-soft text-brand-text border-brand/40'
                        : 'bg-panel text-muted border-line hover:text-ink'
                    }`}
                  >
                    {HAZARD_LABELS[hz]}
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Main Two-Column Resizable Events Workspace */}
      <div
        ref={splitRef}
        style={{ '--split-side-pct': `${inspectorPct}%` } as CSSProperties}
        className="flex-1 workspace-split min-h-0"
      >
        {/* Left: Clean Events-Only World Map + Resizable Handle + Synchronized Events Table */}
        <div className="workspace-split-main flex flex-col min-w-0 min-h-0 lg:overflow-y-auto">
          <section
            data-events-map-fullscreen={isFullscreen ? 'true' : undefined}
            role={isFullscreen ? 'dialog' : undefined}
            aria-label={isFullscreen ? 'Fullscreen global events map' : undefined}
            className={
              isFullscreen
                ? 'fixed inset-0 z-50 bg-panel flex flex-col'
                : 'bg-panel flex flex-col shrink-0'
            }
          >
            <div className="px-4 py-2 bg-sidebar border-b border-line-subtle flex items-center justify-between gap-3 shrink-0">
              <div className="flex items-center gap-2">
                <h3 className="text-[11px] font-semibold uppercase tracking-wider text-ink">
                  Global Hazard Map
                </h3>
                <span className="font-mono text-[10px] px-1.5 py-0.5 rounded-[2px] bg-risk/12 border border-risk/35 text-risk tabular-nums">
                  {filteredSignals.length} EVENTS
                </span>
                {severeCount > 0 && (
                  <span className="font-mono text-[10px] px-1.5 py-0.5 rounded-[2px] bg-well border border-line text-muted tabular-nums hidden sm:inline">
                    {severeCount} SEVERE
                  </span>
                )}
              </div>

              <div className="flex items-center gap-3 text-[11px] text-muted">
                <span className="flex items-center gap-1.5">
                  <span className="w-2 h-2 rounded-full bg-risk" />
                  Severe (&ge;75%)
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="w-2 h-2 rounded-full bg-warn" />
                  Elevated
                </span>
                <span className="hidden sm:flex items-center gap-1.5">
                  <span className="w-1.5 h-1.5 rounded-full bg-muted/70" />
                  Hub Ref
                </span>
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
              <div className="absolute top-2.5 right-2.5 z-10 flex items-center bg-panel/95 border border-line rounded-[3px] divide-x divide-line">
                <button
                  type="button"
                  onClick={() => zoomBy(0.45)}
                  title="Zoom in"
                  aria-label="Zoom in events map"
                  className="ui-btn w-6 h-6 flex items-center justify-center text-muted hover:text-ink hover:bg-elevated cursor-pointer"
                >
                  <Plus className="w-3 h-3" />
                </button>
                <button
                  type="button"
                  onClick={() => zoomBy(-0.45)}
                  title="Zoom out"
                  aria-label="Zoom out events map"
                  className="ui-btn w-6 h-6 flex items-center justify-center text-muted hover:text-ink hover:bg-elevated cursor-pointer"
                >
                  <Minus className="w-3 h-3" />
                </button>
                <button
                  type="button"
                  onClick={() => setTransform({ scale: 1, x: 0, y: 0 })}
                  title="Reset view"
                  aria-label="Reset events map view"
                  className="ui-btn w-6 h-6 flex items-center justify-center text-muted hover:text-ink hover:bg-elevated cursor-pointer"
                >
                  <LocateFixed className="w-3 h-3" />
                </button>
                <button
                  type="button"
                  onClick={() => setIsFullscreen((v) => !v)}
                  title={isFullscreen ? 'Exit fullscreen (Esc)' : 'Fullscreen events map'}
                  aria-label={
                    isFullscreen ? 'Exit fullscreen events map' : 'Enter fullscreen events map'
                  }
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

              <div className="absolute bottom-2 left-2.5 z-10 pointer-events-none font-mono text-[9px] uppercase tracking-wider text-muted/75">
                EVENTS ONLY · CLICK ANY RING TO INSPECT · {transform.scale.toFixed(1)}X
              </div>

              <svg
                viewBox={`0 0 ${MAP_WIDTH} ${MAP_HEIGHT}`}
                className={`w-full h-full block ${
                  transform.scale > 1
                    ? dragging
                      ? 'cursor-grabbing'
                      : 'cursor-grab'
                    : 'cursor-default'
                }`}
                role="img"
                aria-label="Global real-world supply chain hazard events map"
                onDoubleClick={() =>
                  zoomBy(transform.scale >= 2.2 ? -(transform.scale - 1) : 0.75)
                }
                onPointerDown={handlePointerDown}
                onPointerMove={handlePointerMove}
                onPointerUp={handlePointerUp}
                onPointerCancel={handlePointerUp}
              >
                <g
                  style={{
                    transform: `translate(${transform.x}px, ${transform.y}px) scale(${transform.scale})`,
                    transformOrigin: `${MAP_WIDTH / 2}px ${MAP_HEIGHT / 2}px`,
                    transition: dragging
                      ? 'none'
                      : 'transform 160ms cubic-bezier(0.22, 1, 0.36, 1)',
                  }}
                >
                  <EventsWorldBaseLayer />

                  {/* Subtle Warehouse Hub Reference Dots (no shipping lanes) */}
                  <g className="pointer-events-none">
                    {Object.values(WAREHOUSE_COORDS).map((hub) => {
                      const pos = STATIC_WORLD_GEO.projection(hub.coords);
                      if (!pos) return null;
                      const isHit = impactedHubIds.has(hub.id);
                      return (
                        <g key={hub.id} transform={`translate(${pos[0]}, ${pos[1]})`}>
                          <circle
                            r={(isHit ? 4.2 : 2.6) * invScale}
                            fill={isHit ? 'var(--accent-route)' : 'var(--text-muted)'}
                            opacity={isHit ? 0.95 : 0.45}
                            stroke="var(--map-ocean)"
                            strokeWidth={1.1 * invScale}
                          />
                          <text
                            x={hub.labelDx * 0.8 * invScale}
                            y={hub.labelDy * 0.8 * invScale}
                            textAnchor={hub.textAnchor}
                            fontSize={8.5 * invScale}
                            fontWeight={isHit ? 700 : 500}
                            fontFamily="JetBrains Mono, ui-monospace, monospace"
                            fill={isHit ? 'var(--accent-brand-text)' : 'var(--text-muted)'}
                            opacity={isHit ? 1 : 0.65}
                            stroke="var(--map-ocean)"
                            strokeWidth={3.0 * invScale}
                            paintOrder="stroke"
                          >
                            {hub.label}
                          </text>
                        </g>
                      );
                    })}
                  </g>

                  {/* Clickable Real-World Hazard Event Rings */}
                  <g data-events-only-layer="true">
                    {projectedSignals.map(({ signal, pt }) => {
                      const isSevere = signal.severity >= 0.75;
                      const strokeCol = isSevere
                        ? 'var(--status-risk)'
                        : 'var(--status-warn)';
                      const ringRadius =
                        Math.max(12, Math.min(36, signal.blast_radius_km / 22)) * invScale;
                      const isSelected = selectedSignal?.signal_id === signal.signal_id;
                      const isHovered = hoveredSignalId === signal.signal_id;
                      const handleSelect = () => setSelectedSignalId(signal.signal_id);

                      return (
                        <g
                          key={signal.signal_id}
                          data-event-marker="true"
                          data-event-source={signal.source}
                          role="button"
                          tabIndex={0}
                          aria-label={`Select event: ${signal.title}`}
                          aria-pressed={isSelected}
                          transform={`translate(${pt[0]}, ${pt[1]})`}
                          onMouseEnter={() => setHoveredSignalId(signal.signal_id)}
                          onMouseLeave={() => setHoveredSignalId(null)}
                          onClick={handleSelect}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter' || e.key === ' ') {
                              e.preventDefault();
                              handleSelect();
                            }
                          }}
                          className="cursor-pointer focus:outline-none"
                        >
                          <title>
                            [{SOURCE_LABELS[signal.source]}] {signal.title} (
                            {Math.round(signal.severity * 100)}%) — click to inspect
                          </title>
                          {/* Generous invisible hit circle for easy clicking */}
                          <circle r={Math.max(ringRadius, 14 * invScale)} fill="transparent" />
                          {/* Outer blast radius ring */}
                          <circle
                            r={ringRadius}
                            fill={strokeCol}
                            fillOpacity={isSelected ? 0.24 : isHovered ? 0.18 : 0.1}
                            stroke={isSelected ? 'var(--accent-route)' : strokeCol}
                            strokeWidth={(isSelected ? 2.0 : isHovered ? 1.5 : 1.0) * invScale}
                            strokeDasharray={
                              isSelected
                                ? undefined
                                : `${3 * invScale} ${2.5 * invScale}`
                            }
                          />
                          {isSelected && (
                            <circle
                              r={(ringRadius + 4.5 * invScale)}
                              fill="none"
                              stroke="var(--accent-route)"
                              strokeWidth={1.2 * invScale}
                              opacity={0.75}
                            />
                          )}
                          <circle
                            r={(isSelected ? 5.6 : isHovered ? 5.0 : 4.2) * invScale}
                            fill={strokeCol}
                            stroke={isSelected ? 'var(--accent-route)' : 'var(--map-ocean)'}
                            strokeWidth={1.5 * invScale}
                          />
                        </g>
                      );
                    })}
                  </g>
                </g>
              </svg>
            </div>

            {isFullscreen && selectedSignal && (
              <div className="px-4 py-2 bg-well border-t border-line flex flex-wrap items-center justify-between gap-2 text-[11px] shrink-0">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="font-mono text-[10px] font-semibold uppercase px-1.5 py-0.5 rounded-[2px] bg-risk/12 text-risk border border-risk/35 shrink-0">
                    {SOURCE_LABELS[selectedSignal.source]}
                  </span>
                  <span className="text-ink font-medium truncate">{selectedSignal.title}</span>
                </div>
                <div className="flex items-center gap-2.5 font-mono text-[10px] text-muted shrink-0">
                  <span>SEV {Math.round(selectedSignal.severity * 100)}%</span>
                  <span>
                    {selectedSignal.lat.toFixed(2)}°, {selectedSignal.lon.toFixed(2)}°
                  </span>
                  <a
                    href={selectedSignal.source_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[2px] bg-brand-soft border border-brand/35 text-brand-text hover:underline font-semibold"
                  >
                    Open Official Source
                    <ExternalLink className="w-2.5 h-2.5" />
                  </a>
                </div>
              </div>
            )}
          </section>

          {onResizeMapHeight && (
            <ResizeHandle
              orientation="horizontal"
              label="Resize events map height"
              onDelta={onResizeMapHeight}
              onReset={onResetMapHeight}
            />
          )}

          {/* Synchronized Events Table */}
          <section className="flex-1 bg-panel flex flex-col min-h-0">
            <div className="px-4 py-2 bg-sidebar border-b border-line-subtle flex items-center justify-between gap-2">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-ink">
                Active Global Events ({filteredSignals.length})
              </span>
              <span className="font-mono text-[10px] text-muted">
                Sorted by severity · Click any row to inspect &amp; open source
              </span>
            </div>

            {isLoading && allSignals.length === 0 ? (
              <div className="p-6 text-xs font-mono text-muted text-center">
                Loading real-world signal telemetry...
              </div>
            ) : filteredSignals.length === 0 ? (
              <div className="p-8 text-xs font-mono text-muted text-center">
                No active events match the current filter.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="border-b border-line bg-well text-[10px] font-mono uppercase tracking-wider text-muted">
                      <th className="py-2 px-3">Source</th>
                      <th className="py-2 px-3">Type</th>
                      <th className="py-2 px-3">Event</th>
                      <th className="py-2 px-3 text-right">Severity</th>
                      <th className="py-2 px-3 text-right">Radius</th>
                      <th className="py-2 px-3 text-right">Source Link</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line-subtle">
                    {filteredSignals.map((sig) => {
                      const isSelected = selectedSignal?.signal_id === sig.signal_id;
                      const isSevere = sig.severity >= 0.75;
                      return (
                        <tr
                          key={sig.signal_id}
                          onClick={() => setSelectedSignalId(sig.signal_id)}
                          className={`cursor-pointer transition-colors ${
                            isSelected
                              ? 'bg-brand-soft/60'
                              : 'hover:bg-elevated/60'
                          }`}
                        >
                          <td className="py-2 px-3 whitespace-nowrap">
                            <span className="font-mono text-[10px] font-semibold uppercase px-1.5 py-0.5 rounded-[2px] bg-well border border-line text-ink">
                              {SOURCE_LABELS[sig.source]}
                            </span>
                          </td>
                          <td className="py-2 px-3 whitespace-nowrap font-mono text-[10px] uppercase text-muted">
                            {HAZARD_LABELS[sig.hazard_type]}
                          </td>
                          <td className="py-2 px-3 text-ink font-medium max-w-[280px] truncate">
                            {sig.title}
                          </td>
                          <td className="py-2 px-3 text-right font-mono tabular-nums whitespace-nowrap">
                            <span
                              className={`font-semibold ${
                                isSevere ? 'text-risk' : 'text-warn'
                              }`}
                            >
                              {Math.round(sig.severity * 100)}%
                            </span>
                          </td>
                          <td className="py-2 px-3 text-right font-mono tabular-nums text-muted whitespace-nowrap">
                            {formatKm(sig.blast_radius_km)}
                          </td>
                          <td className="py-2 px-3 text-right whitespace-nowrap">
                            <a
                              href={sig.source_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              onClick={(e) => e.stopPropagation()}
                              className="inline-flex items-center gap-1 font-mono text-[10px] text-brand-text hover:underline"
                            >
                              Open
                              <ExternalLink className="w-2.5 h-2.5" />
                            </a>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>

        {onResizeInspectorPct && (
          <ResizeHandle
            orientation="vertical"
            label="Resize event inspector width"
            className="hidden xl:flex"
            onDelta={(deltaPx) => {
              const containerW = splitRef.current?.getBoundingClientRect().width || 1280;
              onResizeInspectorPct(-(deltaPx / containerW) * 100);
            }}
            onReset={onResetInspectorPct}
          />
        )}

        {/* Right: Docked Event Detail Inspector */}
        <aside className="workspace-split-side border-t xl:border-t-0 border-line bg-panel min-w-0 lg:overflow-y-auto">
          {!selectedSignal ? (
            <div className="p-8 text-xs font-mono text-muted text-center">
              Click an event ring on the map or a row in the table to inspect telemetry and open its
              official source.
            </div>
          ) : (
            <div className="divide-y divide-line">
              {/* Event Header */}
              <div className="p-4 bg-sidebar space-y-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-mono text-[9px] font-semibold uppercase tracking-wider px-1.5 py-0.5 rounded-[2px] bg-brand-soft text-brand-text border border-brand/30">
                        {SOURCE_LABELS[selectedSignal.source]}
                      </span>
                      <span
                        className={`font-mono text-[9px] font-semibold uppercase px-1.5 py-0.5 rounded-[2px] border ${
                          selectedSignal.severity >= 0.75
                            ? 'bg-risk/12 text-risk border-risk/35'
                            : 'bg-warn/12 text-warn border-warn/35'
                        }`}
                      >
                        {HAZARD_LABELS[selectedSignal.hazard_type]}
                      </span>
                    </div>
                    <h3 className="text-sm font-semibold text-ink leading-snug">
                      {selectedSignal.title}
                    </h3>
                  </div>

                  <div className="text-right shrink-0 pl-2">
                    <div
                      className={`text-2xl font-semibold tracking-tight font-mono tabular-nums leading-none ${
                        selectedSignal.severity >= 0.75 ? 'text-risk' : 'text-warn'
                      }`}
                    >
                      {Math.round(selectedSignal.severity * 100)}%
                    </div>
                    <div className="text-[10px] font-mono uppercase tracking-wider text-muted mt-1">
                      Severity
                    </div>
                  </div>
                </div>

                {/* Primary Product Action + Secondary Official Source & Copilot */}
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <button
                    type="button"
                    disabled={isDisruptionBusy}
                    onClick={() => onToggleLiveWorld(!liveWorldActive)}
                    className={`ui-btn inline-flex items-center gap-1.5 px-3 h-8 rounded-[3px] text-xs font-medium cursor-pointer disabled:opacity-50 ${
                      liveWorldActive
                        ? 'bg-panel border border-brand/50 text-brand-text hover:bg-elevated'
                        : 'bg-brand hover:opacity-95 text-brand-ink'
                    }`}
                  >
                    {liveWorldActive ? (
                      <>
                        <RotateCcw className="w-3.5 h-3.5" />
                        <span>Clear Live Overlay</span>
                      </>
                    ) : (
                      <>
                        <Globe className="w-3.5 h-3.5" />
                        <span>Project onto Shipments</span>
                      </>
                    )}
                  </button>

                  <a
                    href={selectedSignal.source_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    data-event-inspector-source="true"
                    className="ui-btn inline-flex items-center gap-1.5 px-2.5 h-8 rounded-[3px] border border-line bg-well hover:bg-elevated text-ink text-xs font-medium"
                  >
                    <span>Open Official Source</span>
                    <ArrowUpRight className="w-3.5 h-3.5 text-muted" />
                  </a>

                  {onAskCopilot && (
                    <button
                      type="button"
                      onClick={() =>
                        onAskCopilot(
                          `Assess supply chain exposure from Live World event "${selectedSignal.title}" ` +
                            `(${SOURCE_LABELS[selectedSignal.source]}, ${HAZARD_LABELS[selectedSignal.hazard_type]}, ` +
                            `severity ${Math.round(selectedSignal.severity * 100)}%, coords ${selectedSignal.lat.toFixed(2)}, ${selectedSignal.lon.toFixed(2)}): ` +
                            `which lanes or hubs are exposed and what mitigation playbook applies?`
                        )
                      }
                      className="ui-btn inline-flex items-center gap-1.5 px-2.5 h-8 rounded-[3px] border border-aip/45 bg-aip/12 hover:bg-aip/20 text-ink text-[11px] font-medium cursor-pointer"
                    >
                      <Sparkles className="w-3 h-3 text-aip shrink-0" />
                      <span>Ask Copilot</span>
                    </button>
                  )}
                </div>
              </div>

              {/* Active Queue Exposure Summary */}
              {shipments.length > 0 && (
                <div className="p-4 space-y-2">
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-muted">
                    Estimated Active Queue Exposure
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div className="p-2.5 rounded-[3px] bg-well border border-line">
                      <div className="text-[9px] font-mono uppercase text-muted">
                        Exposed Shipments
                      </div>
                      <div
                        className={`mt-0.5 text-base font-mono font-semibold tabular-nums ${
                          exposedStats.count > 0 ? 'text-risk' : 'text-ok'
                        }`}
                      >
                        {formatInt(exposedStats.count)}{' '}
                        <span className="text-[10px] font-normal text-muted">
                          of {formatInt(shipments.length)}
                        </span>
                      </div>
                    </div>
                    <div className="p-2.5 rounded-[3px] bg-well border border-line">
                      <div className="text-[9px] font-mono uppercase text-muted">
                        Freight Value at Risk
                      </div>
                      <div className="mt-0.5 text-base font-mono font-semibold tabular-nums text-ink">
                        {formatUsd(exposedStats.freightUsd)}
                      </div>
                    </div>
                  </div>
                </div>
              )}

              {/* Geospatial & Timing Telemetry */}
              <div className="p-4 space-y-2.5">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-muted">
                  Event Telemetry
                </div>
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div className="p-2.5 rounded-[3px] bg-well border border-line">
                    <div className="text-[9px] font-mono uppercase text-muted">Coordinates</div>
                    <div className="mt-0.5 font-mono text-ink tabular-nums flex items-center gap-1">
                      <MapPin className="w-3 h-3 text-muted shrink-0" />
                      {selectedSignal.lat.toFixed(2)}°, {selectedSignal.lon.toFixed(2)}°
                    </div>
                  </div>
                  <div className="p-2.5 rounded-[3px] bg-well border border-line">
                    <div className="text-[9px] font-mono uppercase text-muted">Blast Radius</div>
                    <div className="mt-0.5 font-mono text-ink tabular-nums">
                      {formatKm(selectedSignal.blast_radius_km)}
                    </div>
                  </div>
                  <div className="p-2.5 rounded-[3px] bg-well border border-line">
                    <div className="text-[9px] font-mono uppercase text-muted">Observed</div>
                    <div className="mt-0.5 font-mono text-[11px] text-ink tabular-nums">
                      {formatShortTime(selectedSignal.observed_at)}
                    </div>
                  </div>
                  <div className="p-2.5 rounded-[3px] bg-well border border-line">
                    <div className="text-[9px] font-mono uppercase text-muted">Expires</div>
                    <div className="mt-0.5 font-mono text-[11px] text-ink tabular-nums">
                      {formatShortTime(selectedSignal.expires_at)}
                    </div>
                  </div>
                </div>
              </div>

              {/* Humanized Upstream Signal Metrics */}
              {Object.keys(selectedSignal.raw_metrics ?? {}).filter((k) => k !== 'snapshot_mode')
                .length > 0 && (
                <div className="p-4 space-y-2.5">
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-muted">
                    Upstream Signal Metrics
                  </div>
                  <div className="divide-y divide-line-subtle border border-line rounded-[3px] bg-well text-xs">
                    {Object.entries(selectedSignal.raw_metrics)
                      .filter(([key]) => key !== 'snapshot_mode')
                      .map(([key, val]) => {
                        const meta = METRIC_LABELS[key];
                        const label = meta?.label ?? key.replace(/_/g, ' ');
                        const formattedVal = meta?.unit
                          ? `${String(val)} ${meta.unit}`
                          : String(val);
                        return (
                          <div
                            key={key}
                            className="px-3 py-1.5 flex items-center justify-between gap-2"
                          >
                            <span className="text-[11px] text-muted">{label}</span>
                            <span className="font-mono text-[11px] text-ink font-medium tabular-nums truncate">
                              {formattedVal}
                            </span>
                          </div>
                        );
                      })}
                  </div>
                </div>
              )}

              {/* Hub Proximity & Blast-Radius Impact (Impacted Hubs + Compact Outside Summary) */}
              <div className="p-4 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[10px] font-semibold uppercase tracking-wider text-muted">
                    Hub Proximity Analysis
                  </span>
                  <span className="font-mono text-[10px] text-muted">
                    {impactedHubIds.size} in blast radius
                  </span>
                </div>
                {(() => {
                  const impacted = nearbyHubs.filter((h) => h.inside);
                  const outside = nearbyHubs.filter((h) => !h.inside);
                  return (
                    <div className="space-y-1.5">
                      {impacted.map(({ hub, distanceKm, decayWeight }) => (
                        <div
                          key={hub.id}
                          className="px-2.5 py-2 rounded-[3px] border text-xs flex items-center justify-between gap-2 bg-risk/10 border-risk/35"
                        >
                          <div className="min-w-0">
                            <div className="font-medium text-ink truncate">
                              {hub.label}{' '}
                              <span className="font-mono text-[10px] text-muted">({hub.id})</span>
                            </div>
                            <div className="font-mono text-[10px] text-muted tabular-nums">
                              {formatKm(distanceKm)} from epicenter
                            </div>
                          </div>
                          <span className="font-mono text-[10px] font-semibold uppercase px-1.5 py-0.5 rounded-[2px] border shrink-0 bg-risk/15 text-risk border-risk/40">
                            IMPACT {(decayWeight * 100).toFixed(0)}%
                          </span>
                        </div>
                      ))}
                      {outside.length > 0 && (
                        <div className="px-2.5 py-2 rounded-[3px] border border-line-subtle bg-well text-[11px] text-muted">
                          {outside.length} {outside.length === 1 ? 'hub' : 'hubs'} outside{' '}
                          {formatKm(selectedSignal.blast_radius_km)} radius (nearest:{' '}
                          <span className="text-ink font-medium">{outside[0].hub.label}</span>,{' '}
                          <span className="font-mono tabular-nums">
                            {formatKm(outside[0].distanceKm)}
                          </span>
                          )
                        </div>
                      )}
                    </div>
                  );
                })()}
              </div>
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
