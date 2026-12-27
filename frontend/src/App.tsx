import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import {
  AlertCircle,
  ChevronRight,
  Globe,
  LayoutPanelLeft,
  Maximize2,
  RefreshCw,
  RotateCcw,
  Sparkles,
  X,
  Zap,
} from 'lucide-react';
import {
  useApplyDisruption,
  useCarriers,
  useDisruptions,
  useHealth,
  useLiveSignals,
  useModelHealth,
  useModelInfo,
  useProposals,
  useResetDisruption,
  useShipments,
  useWarehouses,
} from './api/queries';
import { Sidebar, type NavTab, type RiskFilter } from './components/layout/Sidebar';
import { ResizeHandle } from './components/layout/ResizeHandle';
import {
  DisruptionControl,
  ModelHealthControl,
} from './components/layout/TelemetryControls';
import { DEFAULT_LAYOUT, usePersistentLayout } from './hooks/usePersistentLayout';
import { CorridorMap } from './components/map/CorridorMap';
import { ShipmentTable } from './components/shipments/ShipmentTable';
import { ShipmentInspector } from './components/inspector/ShipmentInspector';
import { LiveEventsView } from './components/events/LiveEventsView';
import { WarehousesView } from './components/warehouses/WarehousesView';
import { ProposalsView } from './components/proposals/ProposalsView';
import { CopilotView } from './components/copilot/CopilotView';
import { WAREHOUSE_COORDS, resolveWarehouseId, riskFromCongestion } from './lib/geo';
import { DEFAULT_MAP_TRANSFORM, type MapTransform } from './lib/worldMap';

export function App() {
  const [activeTab, setActiveTab] = useState<NavTab>('overview');
  const [riskFilter, setRiskFilter] = useState<RiskFilter>('all');
  const [selectedWarehouseId, setSelectedWarehouseId] = useState<string | null>(null);
  const [selectedShipmentId, setSelectedShipmentId] = useState<string | null>(null);
  const [focusedEventId, setFocusedEventId] = useState<string | null>(null);
  const [pendingCopilotPrompt, setPendingCopilotPrompt] = useState<string | null>(null);
  const [aipDrawerOpen, setAipDrawerOpen] = useState<boolean>(false);
  const [dark, setDark] = useState<boolean>(true);
  const [mapTransform, setMapTransform] = useState<MapTransform>(DEFAULT_MAP_TRANSFORM);
  const [showMapHazards, setShowMapHazards] = useState<boolean>(true);
  const overviewSplitRef = useRef<HTMLDivElement | null>(null);
  const { layout, updateLayout, resetLayout, isCustomized } = usePersistentLayout();

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark);
  }, [dark]);

  const healthQuery = useHealth();
  const modelQuery = useModelInfo();
  const modelHealthQuery = useModelHealth();
  const shipmentsQuery = useShipments(80);
  const carriersQuery = useCarriers();
  const warehousesQuery = useWarehouses();
  const proposalsQuery = useProposals();
  const disruptionsQuery = useDisruptions();
  const liveSignalsQuery = useLiveSignals();
  const applyDisruptionMutation = useApplyDisruption();
  const resetDisruptionMutation = useResetDisruption();

  const shipments = shipmentsQuery.data ?? [];
  const carriers = carriersQuery.data ?? [];
  const warehouses = warehousesQuery.data ?? [];
  const proposals = proposalsQuery.data ?? [];

  const pendingProposalCount = useMemo(
    () => proposals.filter((p) => p.status === 'pending').length,
    [proposals]
  );

  const counts = useMemo(() => {
    let high = 0;
    let medium = 0;
    let low = 0;
    for (const s of shipments) {
      const r = riskFromCongestion(s);
      if (r === 'high') high += 1;
      else if (r === 'medium') medium += 1;
      else low += 1;
    }
    return { all: shipments.length, high, medium, low };
  }, [shipments]);

  const filteredShipments = useMemo(() => {
    return shipments.filter((s) => {
      if (riskFilter !== 'all' && riskFromCongestion(s) !== riskFilter) return false;
      if (selectedWarehouseId && resolveWarehouseId(s) !== selectedWarehouseId) {
        return false;
      }
      return true;
    });
  }, [shipments, riskFilter, selectedWarehouseId]);

  const selectedHubLabel = selectedWarehouseId
    ? `${selectedWarehouseId} · ${WAREHOUSE_COORDS[selectedWarehouseId]?.label ?? selectedWarehouseId}`
    : null;

  useEffect(() => {
    if (filteredShipments.length === 0) return;
    if (
      !selectedShipmentId ||
      !filteredShipments.some((s) => s.shipment_id === selectedShipmentId)
    ) {
      setSelectedShipmentId(filteredShipments[0].shipment_id);
    }
  }, [selectedShipmentId, filteredShipments]);

  const selectedShipment = useMemo(
    () =>
      filteredShipments.find((s) => s.shipment_id === selectedShipmentId) ??
      shipments.find((s) => s.shipment_id === selectedShipmentId) ??
      filteredShipments[0] ??
      shipments[0] ??
      null,
    [filteredShipments, shipments, selectedShipmentId]
  );

  const alertWarehouses = useMemo(
    () => warehouses.filter((w) => w.capacity_utilization_pct >= 85),
    [warehouses]
  );

  const peakWarehouse = warehouses[0];
  const atRiskInQueue = counts.high + counts.medium;
  const hazardShiftedCount = useMemo(
    () =>
      shipments.filter(
        (s) =>
          (s.weather_risk_delta ?? 0) > 0.005 ||
          (s.port_congestion_delta ?? 0) > 0.005 ||
          (s.live_signal_provenance?.length ?? 0) > 0
      ).length,
    [shipments]
  );
  const redAlertShipments = useMemo(
    () => shipments.filter((s) => s.port_congestion_index >= 0.8).length,
    [shipments]
  );

  const handleConsumePrompt = useCallback(() => {
    setPendingCopilotPrompt(null);
  }, []);

  const isRefreshing =
    shipmentsQuery.isFetching ||
    warehousesQuery.isFetching ||
    carriersQuery.isFetching ||
    modelQuery.isFetching ||
    modelHealthQuery.isFetching ||
    proposalsQuery.isFetching ||
    disruptionsQuery.isFetching ||
    liveSignalsQuery.isFetching;

  const activeError =
    activeTab === 'events'
      ? liveSignalsQuery.error
      : activeTab === 'warehouses'
        ? warehousesQuery.error
        : activeTab === 'approvals'
          ? proposalsQuery.error
          : shipmentsQuery.error ?? warehousesQuery.error;

  const moduleLabel =
    activeTab === 'overview'
      ? 'Control Tower'
      : activeTab === 'events'
        ? 'Global Events'
        : activeTab === 'warehouses'
          ? 'Hub Network'
          : activeTab === 'approvals'
            ? 'Approval Ledger'
            : 'Copilot';

  const filterChips: Array<{
    id: RiskFilter;
    label: string;
    count: number;
    dot?: string;
  }> = [
    { id: 'all', label: 'All Shipments', count: counts.all },
    { id: 'high', label: 'Critical', count: counts.high, dot: 'bg-risk' },
    { id: 'medium', label: 'Elevated', count: counts.medium, dot: 'bg-warn' },
    { id: 'low', label: 'Nominal', count: counts.low, dot: 'bg-ok' },
  ];

  const isHealthy = !healthQuery.isError && healthQuery.data?.status === 'ok';

  return (
    <div className="min-h-screen lg:h-screen flex bg-surface text-ink lg:overflow-hidden">
      <Sidebar
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        alertWarehouseCount={alertWarehouses.length}
        liveSignalCount={liveSignalsQuery.data?.active_count ?? 0}
        pendingProposalCount={pendingProposalCount}
        health={healthQuery.data}
        healthError={healthQuery.isError}
        modelInfo={modelQuery.data}
        dark={dark}
        onToggleTheme={() => setDark((d) => !d)}
      />

      <main className="flex-1 min-w-0 flex flex-col lg:h-screen lg:overflow-hidden">
        {/* Top Workspace Bar */}
        <header className="h-10 px-3.5 border-b border-line bg-sidebar flex items-center justify-between gap-3 shrink-0">
          {/* Left: Workspace Breadcrumb */}
          <div className="flex items-center gap-1.5 min-w-0">
            <span className="font-mono text-[10px] font-semibold tracking-wider uppercase px-1.5 py-0.5 rounded-[2px] bg-brand-soft text-brand-text border border-brand/30 shrink-0">
              SC-OPS
            </span>
            <span className="text-[11px] font-medium text-muted hidden sm:inline">
              Supply Chain Ops
            </span>
            <ChevronRight className="w-3 h-3 text-muted/60 hidden sm:inline shrink-0" />
            <h1 className="text-xs font-semibold tracking-tight text-ink truncate">
              {moduleLabel}
            </h1>
          </div>

          {/* Center: Inline Queue Severity Filters + Active Hub Filter on Overview */}
          {activeTab === 'overview' && (
            <div className="hidden md:flex items-center gap-2 min-w-0">
              <div
                className="flex items-center gap-0.5 bg-well border border-line rounded-[3px] p-0.5"
                role="group"
                aria-label="Filter shipment queue by congestion severity"
              >
                {filterChips.map((chip) => {
                  const active = riskFilter === chip.id;
                  return (
                    <button
                      key={chip.id}
                      type="button"
                      onClick={() => setRiskFilter(chip.id)}
                      className={`ui-btn inline-flex items-center gap-1.5 px-2 h-6 rounded-[2px] text-[11px] cursor-pointer ${
                        active
                          ? 'bg-elevated text-ink font-medium border border-line'
                          : 'text-muted hover:text-ink border border-transparent'
                      }`}
                    >
                      {chip.dot && <span className={`w-1.5 h-1.5 rounded-full ${chip.dot}`} />}
                      <span>{chip.label}</span>
                      <span className="font-mono tabular-nums text-[10px] text-muted">
                        {chip.count}
                      </span>
                    </button>
                  );
                })}
              </div>

              {selectedHubLabel && (
                <button
                  type="button"
                  onClick={() => setSelectedWarehouseId(null)}
                  title="Clear warehouse hub filter"
                  className="ui-btn inline-flex items-center gap-1.5 px-2 h-6 rounded-[2px] bg-brand-soft border border-brand/40 text-brand-text font-mono text-[10px] font-medium cursor-pointer hover:opacity-85"
                >
                  <span>HUB: {selectedHubLabel}</span>
                  <X className="w-3 h-3" />
                </button>
              )}
            </div>
          )}

          {/* Right: Disruption Injector + Model Health Popover + AIP Drawer + Sync */}
          <div className="flex items-center gap-2 shrink-0">
            <DisruptionControl
              disruptions={disruptionsQuery.data}
              liveSignals={liveSignalsQuery.data}
              isBusy={
                applyDisruptionMutation.isPending || resetDisruptionMutation.isPending
              }
              onApply={(presetId) => {
                if (presetId === 'live_world') setShowMapHazards(true);
                applyDisruptionMutation.mutate(presetId);
              }}
              onReset={() => resetDisruptionMutation.mutate()}
            />

            <ModelHealthControl
              isHealthy={isHealthy}
              isConnecting={healthQuery.isPending}
              modelInfo={modelQuery.data}
              modelHealth={modelHealthQuery.data}
            />

            {isCustomized && (activeTab === 'overview' || activeTab === 'events') && (
              <button
                type="button"
                onClick={resetLayout}
                title="Reset custom panel sizes to default"
                aria-label="Reset panel layout"
                className="ui-btn hidden xl:inline-flex items-center gap-1 px-2 h-7 rounded-[3px] border border-line bg-panel hover:bg-elevated text-[11px] text-muted hover:text-ink cursor-pointer"
              >
                <LayoutPanelLeft className="w-3 h-3" />
                <span>Reset Layout</span>
              </button>
            )}

            {activeTab !== 'copilot' && (
              <button
                type="button"
                onClick={() => setAipDrawerOpen((open) => !open)}
                className={`ui-btn inline-flex items-center gap-1.5 px-2.5 h-7 rounded-[3px] border text-[11px] font-medium cursor-pointer ${
                  aipDrawerOpen
                    ? 'border-aip bg-aip/25 text-ink'
                    : 'border-aip/40 bg-aip/10 hover:bg-aip/20 text-ink'
                }`}
              >
                <Sparkles className="w-3 h-3 text-aip" />
                <span className="hidden sm:inline">Copilot</span>
              </button>
            )}

            <button
              type="button"
              onClick={() => {
                void healthQuery.refetch();
                void modelQuery.refetch();
                void modelHealthQuery.refetch();
                void shipmentsQuery.refetch();
                void carriersQuery.refetch();
                void warehousesQuery.refetch();
                void proposalsQuery.refetch();
                void disruptionsQuery.refetch();
                void liveSignalsQuery.refetch();
              }}
              className="ui-btn inline-flex items-center gap-1.5 px-2 h-7 rounded-[3px] border border-line bg-panel hover:bg-elevated text-[11px] text-muted hover:text-ink cursor-pointer"
            >
              <RefreshCw className={`w-3 h-3 ${isRefreshing ? 'animate-spin' : ''}`} />
              <span>Sync</span>
            </button>
          </div>
        </header>

        {/* Active Disruption Replay / Live World Banner */}
        {disruptionsQuery.data?.active_preset && (
          <div
            className={`px-4 py-1.5 border-b text-xs flex flex-wrap items-center justify-between gap-2 shrink-0 ${
              disruptionsQuery.data.mode === 'live_world'
                ? 'bg-brand-soft border-brand/40 text-brand-text'
                : 'bg-warn/12 border-warn/40 text-warn'
            }`}
          >
            <div className="flex items-center gap-2 min-w-0">
              {disruptionsQuery.data.mode === 'live_world' ? (
                <Globe className="w-3.5 h-3.5 shrink-0" />
              ) : (
                <Zap className="w-3.5 h-3.5 shrink-0" />
              )}
              <span className="font-mono text-[10px] font-semibold uppercase tracking-wider shrink-0">
                {disruptionsQuery.data.mode === 'live_world'
                  ? 'Live World Mode Active'
                  : 'Disruption Replay Active'}
              </span>
              {disruptionsQuery.data.mode === 'live_world' && (
                <span className="font-mono text-[9px] font-semibold uppercase px-1.5 py-0.5 rounded-[2px] bg-panel border border-brand/40 text-ink shrink-0">
                  {liveSignalsQuery.data?.overall_freshness ??
                    disruptionsQuery.data.live_freshness ??
                    'CACHED'}
                </span>
              )}
              <span className="text-ink font-medium truncate">
                {disruptionsQuery.data.active_preset.name}
              </span>
              <span className="text-muted hidden md:inline truncate">
                — {disruptionsQuery.data.active_preset.description}
              </span>
            </div>
            <button
              type="button"
              disabled={resetDisruptionMutation.isPending}
              onClick={() => resetDisruptionMutation.mutate()}
              className="ui-btn inline-flex items-center gap-1 px-2 h-6 rounded-[2px] bg-panel border border-line text-[11px] text-ink hover:bg-elevated shrink-0 cursor-pointer"
            >
              <RotateCcw className="w-3 h-3" />
              Reset Baseline
            </button>
          </div>
        )}

        {/* Backend Unreachable Alert Strip */}
        {activeError && (
          <div className="px-4 py-2 bg-risk/15 border-b border-risk/40 text-xs text-risk flex items-center gap-2 shrink-0">
            <AlertCircle className="w-3.5 h-3.5 shrink-0" />
            <span>
              API gateway unreachable ({activeError.message}). Run{' '}
              <code className="font-mono px-1 py-0.5 rounded-[2px] bg-well border border-line text-ink">
                make run-api
              </code>{' '}
              to reconnect.
            </span>
          </div>
        )}

        {/* Overview Workspace */}
        {activeTab === 'overview' && (
          <div className="flex-1 flex flex-col min-h-0 lg:overflow-hidden">
            {/* Compact Mobile Queue Filter Row */}
            <div className="flex md:hidden items-center gap-1 px-3 py-2 border-b border-line bg-sidebar overflow-x-auto shrink-0">
              {filterChips.map((chip) => {
                const active = riskFilter === chip.id;
                return (
                  <button
                    key={chip.id}
                    type="button"
                    onClick={() => setRiskFilter(chip.id)}
                    className={`ui-btn inline-flex items-center gap-1.5 px-2 h-6 rounded-[2px] text-[11px] shrink-0 cursor-pointer ${
                      active
                        ? 'bg-elevated text-ink font-medium border border-line'
                        : 'text-muted border border-transparent'
                    }`}
                  >
                    {chip.dot && <span className={`w-1.5 h-1.5 rounded-full ${chip.dot}`} />}
                    <span>{chip.label}</span>
                    <span className="font-mono tabular-nums text-[10px] text-muted">
                      {chip.count}
                    </span>
                  </button>
                );
              })}
            </div>

            {/* Operational KPI Telemetry Ribbon */}
            <section
              aria-label="Key metrics"
              className="grid grid-cols-2 lg:grid-cols-4 border-b border-line bg-panel divide-y lg:divide-y-0 divide-x divide-line shrink-0"
            >
              <div className="px-4 py-2.5 min-w-0 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-muted truncate">
                    High-Risk Shipments
                  </div>
                  <div className="mt-0.5 flex items-baseline gap-2">
                    <span className="text-lg font-semibold tracking-tight font-mono tabular-nums text-ink">
                      {counts.high}
                    </span>
                    <span className="text-[11px] font-mono text-risk tabular-nums truncate">
                      {redAlertShipments} red alert
                    </span>
                  </div>
                </div>
                <span className="w-1.5 h-7 rounded-[1px] bg-risk/80 shrink-0" />
              </div>

              <div className="px-4 py-2.5 min-w-0 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-muted truncate">
                    At-Risk Queue
                  </div>
                  <div className="mt-0.5 flex items-baseline gap-2">
                    <span className="text-lg font-semibold tracking-tight font-mono tabular-nums text-ink">
                      {atRiskInQueue}
                    </span>
                    <span className="text-[11px] text-muted font-mono tabular-nums truncate">
                      {hazardShiftedCount > 0 ? (
                        <span className="text-warn font-semibold">
                          +{hazardShiftedCount} hazard-shifted
                        </span>
                      ) : shipments.length > 0 ? (
                        `${((atRiskInQueue / shipments.length) * 100).toFixed(0)}% of ${shipments.length}`
                      ) : (
                        '—'
                      )}
                    </span>
                  </div>
                </div>
                <span className="w-1.5 h-7 rounded-[1px] bg-warn/75 shrink-0" />
              </div>

              <div className="px-4 py-2.5 min-w-0 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-muted truncate">
                    Peak Hub Utilization
                  </div>
                  <div className="mt-0.5 flex items-baseline gap-2">
                    <span className="text-lg font-semibold tracking-tight font-mono tabular-nums text-ink">
                      {peakWarehouse
                        ? `${peakWarehouse.capacity_utilization_pct.toFixed(1)}%`
                        : '—'}
                    </span>
                    <span className="text-[11px] text-warn font-mono truncate">
                      {peakWarehouse ? peakWarehouse.warehouse_id : '—'}
                    </span>
                  </div>
                </div>
                <span className="w-1.5 h-7 rounded-[1px] bg-brand/80 shrink-0" />
              </div>

              <div className="px-4 py-2.5 min-w-0 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-muted truncate">
                    Carrier Network
                  </div>
                  <div className="mt-0.5 flex items-baseline gap-2">
                    <span className="text-lg font-semibold tracking-tight font-mono tabular-nums text-ink">
                      {carriers.length}
                    </span>
                    <span className="text-[11px] text-muted font-mono truncate">
                      4 freight modes
                    </span>
                  </div>
                </div>
                <span className="w-1.5 h-7 rounded-[1px] bg-ok/75 shrink-0" />
              </div>
            </section>

            {/* Primary Resizable Canvas (Corridor Map ↕ Object Table) ↔ Docked Object Inspector */}
            <div
              ref={overviewSplitRef}
              style={{ '--split-side-pct': `${layout.overviewInspectorPct}%` } as CSSProperties}
              className="flex-1 workspace-split min-h-0"
            >
              <div className="workspace-split-main flex flex-col min-w-0 min-h-0 lg:overflow-y-auto">
                <CorridorMap
                  shipments={filteredShipments}
                  warehouses={warehouses}
                  selectedShipmentId={selectedShipment?.shipment_id ?? null}
                  onSelectShipment={setSelectedShipmentId}
                  selectedWarehouseId={selectedWarehouseId}
                  onSelectWarehouse={setSelectedWarehouseId}
                  liveSignals={liveSignalsQuery.data?.signals}
                  liveWorldActive={disruptionsQuery.data?.mode === 'live_world'}
                  mapHeightPx={layout.overviewMapHeightPx}
                  mapTransform={mapTransform}
                  onMapTransformChange={setMapTransform}
                  showHazards={showMapHazards}
                  onToggleHazards={() => setShowMapHazards((v) => !v)}
                  onEnableLiveWorld={() => {
                    setShowMapHazards(true);
                    applyDisruptionMutation.mutate('live_world');
                  }}
                  onInspectEventInTab={(signalId) => {
                    setFocusedEventId(signalId);
                    setActiveTab('events');
                  }}
                  onOpenEventsTab={() => setActiveTab('events')}
                />
                <ResizeHandle
                  orientation="horizontal"
                  label="Resize corridor map height"
                  onDelta={(deltaPx) =>
                    updateLayout((prev) => ({
                      overviewMapHeightPx: prev.overviewMapHeightPx + deltaPx,
                    }))
                  }
                  onReset={() =>
                    updateLayout({ overviewMapHeightPx: DEFAULT_LAYOUT.overviewMapHeightPx })
                  }
                />
                <ShipmentTable
                  shipments={filteredShipments}
                  selectedShipmentId={selectedShipment?.shipment_id ?? null}
                  onSelectShipment={setSelectedShipmentId}
                  isLoading={shipmentsQuery.isLoading}
                />
              </div>

              <ResizeHandle
                orientation="vertical"
                label="Resize entity inspector width"
                className="hidden xl:flex"
                onDelta={(deltaPx) => {
                  const containerW =
                    overviewSplitRef.current?.getBoundingClientRect().width || 1280;
                  const deltaPct = -(deltaPx / containerW) * 100;
                  updateLayout((prev) => ({
                    overviewInspectorPct: prev.overviewInspectorPct + deltaPct,
                  }));
                }}
                onReset={() =>
                  updateLayout({ overviewInspectorPct: DEFAULT_LAYOUT.overviewInspectorPct })
                }
              />

              <aside className="workspace-split-side border-t xl:border-t-0 border-line bg-panel min-w-0 lg:overflow-y-auto">
                <ShipmentInspector
                  key={selectedShipment?.shipment_id ?? 'empty'}
                  shipment={selectedShipment}
                  carriers={carriers}
                  proposals={proposals}
                  onAskCopilot={(prompt) => {
                    setPendingCopilotPrompt(prompt);
                    setAipDrawerOpen(true);
                  }}
                  onOpenApprovals={() => setActiveTab('approvals')}
                />
              </aside>
            </div>
          </div>
        )}

        {activeTab === 'events' && (
          <LiveEventsView
            snapshot={liveSignalsQuery.data}
            shipments={shipments}
            warehouses={warehouses}
            isLoading={liveSignalsQuery.isLoading}
            liveWorldActive={disruptionsQuery.data?.mode === 'live_world'}
            isDisruptionBusy={
              applyDisruptionMutation.isPending || resetDisruptionMutation.isPending
            }
            initialSignalId={focusedEventId}
            mapHeightPx={layout.eventsMapHeightPx}
            inspectorPct={layout.eventsInspectorPct}
            onResizeMapHeight={(deltaPx) =>
              updateLayout((prev) => ({
                eventsMapHeightPx: prev.eventsMapHeightPx + deltaPx,
              }))
            }
            onResetMapHeight={() =>
              updateLayout({ eventsMapHeightPx: DEFAULT_LAYOUT.eventsMapHeightPx })
            }
            onResizeInspectorPct={(deltaPct) =>
              updateLayout((prev) => ({
                eventsInspectorPct: prev.eventsInspectorPct + deltaPct,
              }))
            }
            onResetInspectorPct={() =>
              updateLayout({ eventsInspectorPct: DEFAULT_LAYOUT.eventsInspectorPct })
            }
            mapTransform={mapTransform}
            onMapTransformChange={setMapTransform}
            onToggleLiveWorld={(enable) => {
              if (enable) {
                setShowMapHazards(true);
                applyDisruptionMutation.mutate('live_world');
              } else {
                resetDisruptionMutation.mutate();
              }
            }}
            onAskCopilot={(prompt) => {
              setPendingCopilotPrompt(prompt);
              setAipDrawerOpen(true);
            }}
          />
        )}

        {activeTab === 'warehouses' && (
          <div className="flex-1 min-h-0 overflow-y-auto">
            <WarehousesView
              warehouses={warehouses}
              isLoading={warehousesQuery.isLoading}
            />
          </div>
        )}

        {activeTab === 'approvals' && (
          <div className="flex-1 min-h-0 overflow-y-auto">
            <ProposalsView
              proposals={proposals}
              isLoading={proposalsQuery.isLoading}
              onSelectShipment={(shipmentId) => {
                setSelectedShipmentId(shipmentId);
                setActiveTab('overview');
              }}
            />
          </div>
        )}

        {/* Keep a single CopilotView mounted so history survives drawer <-> full tab switches */}
        {aipDrawerOpen && activeTab !== 'copilot' && (
          <div
            className="fixed inset-0 bg-black/40 z-30"
            onClick={() => setAipDrawerOpen(false)}
            aria-hidden="true"
          />
        )}
        <div
          role={aipDrawerOpen && activeTab !== 'copilot' ? 'dialog' : undefined}
          aria-label={aipDrawerOpen && activeTab !== 'copilot' ? 'Copilot drawer' : undefined}
          style={
            aipDrawerOpen && activeTab !== 'copilot'
              ? { width: `${layout.drawerWidthPx}px`, maxWidth: '94vw' }
              : undefined
          }
          className={
            activeTab === 'copilot'
              ? 'flex-1 flex flex-col min-h-0 overflow-hidden'
              : aipDrawerOpen
                ? 'fixed top-10 right-0 bottom-0 z-40 border-l border-line bg-panel shadow-2xl flex flex-row overflow-hidden'
                : 'hidden'
          }
        >
          {aipDrawerOpen && activeTab !== 'copilot' && (
            <ResizeHandle
              orientation="vertical"
              label="Resize Copilot drawer"
              onDelta={(deltaPx) =>
                updateLayout((prev) => ({ drawerWidthPx: prev.drawerWidthPx - deltaPx }))
              }
              onReset={() => updateLayout({ drawerWidthPx: DEFAULT_LAYOUT.drawerWidthPx })}
            />
          )}
          <div className="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden">
          {aipDrawerOpen && activeTab !== 'copilot' && (
            <div className="h-10 px-3.5 bg-sidebar border-b border-line flex items-center justify-between gap-2 shrink-0">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-ink">
                <Sparkles className="w-3.5 h-3.5 text-aip" />
                <span>Copilot</span>
                <span className="font-mono text-[10px] text-muted font-normal">
                  · Live SSE
                </span>
              </div>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => {
                    setAipDrawerOpen(false);
                    setActiveTab('copilot');
                  }}
                  title="Expand to full Copilot view"
                  aria-label="Expand to full Copilot view"
                  className="ui-btn inline-flex items-center gap-1 px-2 h-6 rounded-[2px] text-[11px] text-muted hover:text-ink hover:bg-elevated cursor-pointer"
                >
                  <Maximize2 className="w-3 h-3" />
                  Expand
                </button>
                <button
                  type="button"
                  onClick={() => setAipDrawerOpen(false)}
                  title="Close Copilot drawer"
                  aria-label="Close Copilot drawer"
                  className="ui-btn w-6 h-6 rounded-[2px] flex items-center justify-center text-muted hover:text-ink hover:bg-elevated cursor-pointer"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          )}
          <CopilotView
            initialPrompt={pendingCopilotPrompt}
            onConsumeInitialPrompt={handleConsumePrompt}
            enableStreaming
            compact={aipDrawerOpen && activeTab !== 'copilot'}
            llmModel={healthQuery.data?.llm_model}
          />
          </div>
        </div>
      </main>
    </div>
  );
}

export default App;
