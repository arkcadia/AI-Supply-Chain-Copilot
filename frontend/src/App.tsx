import { useCallback, useEffect, useMemo, useState } from 'react';
import { AlertCircle, RefreshCw } from 'lucide-react';
import {
  useCarriers,
  useHealth,
  useModelInfo,
  useShipments,
  useWarehouses,
} from './api/queries';
import { Sidebar, type NavTab, type RiskFilter } from './components/layout/Sidebar';
import { CorridorMap } from './components/map/CorridorMap';
import { ShipmentTable } from './components/shipments/ShipmentTable';
import { ShipmentInspector } from './components/inspector/ShipmentInspector';
import { WarehousesView } from './components/warehouses/WarehousesView';
import { CopilotView } from './components/copilot/CopilotView';
import { riskFromCongestion } from './lib/geo';

export function App() {
  const [activeTab, setActiveTab] = useState<NavTab>('overview');
  const [riskFilter, setRiskFilter] = useState<RiskFilter>('all');
  const [selectedShipmentId, setSelectedShipmentId] = useState<string | null>(null);
  const [pendingCopilotPrompt, setPendingCopilotPrompt] = useState<string | null>(null);
  const [dark, setDark] = useState<boolean>(true);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark);
  }, [dark]);

  const healthQuery = useHealth();
  const modelQuery = useModelInfo();
  const shipmentsQuery = useShipments(80);
  const carriersQuery = useCarriers();
  const warehousesQuery = useWarehouses();

  const shipments = shipmentsQuery.data ?? [];
  const carriers = carriersQuery.data ?? [];
  const warehouses = warehousesQuery.data ?? [];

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
    if (riskFilter === 'all') return shipments;
    return shipments.filter((s) => riskFromCongestion(s) === riskFilter);
  }, [shipments, riskFilter]);

  // Auto-select top shipment once loaded
  useEffect(() => {
    if (!selectedShipmentId && shipments.length > 0) {
      setSelectedShipmentId(shipments[0].shipment_id);
    }
  }, [selectedShipmentId, shipments]);

  const selectedShipment = useMemo(
    () => shipments.find((s) => s.shipment_id === selectedShipmentId) ?? shipments[0] ?? null,
    [shipments, selectedShipmentId]
  );

  const alertWarehouses = useMemo(
    () => warehouses.filter((w) => w.capacity_utilization_pct >= 85),
    [warehouses]
  );

  const peakWarehouse = warehouses[0];
  const delayedInSample = useMemo(
    () => shipments.filter((s) => s.is_delayed).length,
    [shipments]
  );
  const redAlertShipments = useMemo(
    () => shipments.filter((s) => s.port_congestion_index >= 0.8).length,
    [shipments]
  );

  const handleConsumePrompt = useCallback(() => {
    setPendingCopilotPrompt(null);
  }, []);

  const rocAuc =
    modelQuery.data?.metrics && typeof modelQuery.data.metrics.roc_auc === 'number'
      ? modelQuery.data.metrics.roc_auc.toFixed(3)
      : null;

  const isRefreshing =
    shipmentsQuery.isFetching ||
    warehousesQuery.isFetching ||
    carriersQuery.isFetching ||
    modelQuery.isFetching;

  const activeError =
    activeTab === 'warehouses'
      ? warehousesQuery.error
      : shipmentsQuery.error ?? warehousesQuery.error;

  return (
    <div className="min-h-screen flex bg-surface text-ink">
      <Sidebar
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        riskFilter={riskFilter}
        onSelectRiskFilter={setRiskFilter}
        counts={counts}
        alertWarehouseCount={alertWarehouses.length}
        health={healthQuery.data}
        healthError={healthQuery.isError}
        modelInfo={modelQuery.data}
        dark={dark}
        onToggleTheme={() => setDark((d) => !d)}
      />

      <main className="flex-1 min-w-0 flex flex-col">
        {/* Top Bar */}
        <header className="px-5 py-3 border-b border-line bg-panel flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-sm font-semibold text-ink">
              {activeTab === 'overview'
                ? 'Global Supply Chain Control Tower'
                : activeTab === 'warehouses'
                  ? 'Warehouse Capacity & Overflow Monitor'
                  : 'Agentic Copilot & MCP Audit'}
            </h1>
            <p className="text-[11px] text-muted">
              Thin HTTP client over FastAPI gateway · Zero direct DB, ML, or LLM coupling
            </p>
          </div>

          <div className="flex items-center gap-2 text-[11px]">
            {rocAuc && (
              <span className="px-2.5 py-1 rounded-md bg-surface border border-line text-muted">
                XGBoost ROC-AUC:{' '}
                <strong className="font-mono text-ink">{rocAuc}</strong>
              </span>
            )}
            <button
              type="button"
              onClick={() => {
                void healthQuery.refetch();
                void modelQuery.refetch();
                void shipmentsQuery.refetch();
                void carriersQuery.refetch();
                void warehousesQuery.refetch();
              }}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-surface border border-line text-ink hover:bg-elevated transition-colors cursor-pointer"
            >
              <RefreshCw className={`w-3 h-3 ${isRefreshing ? 'animate-spin' : ''}`} />
              Refresh
            </button>
          </div>
        </header>

        {/* Backend Unreachable Banner */}
        {activeError && (
          <div className="mx-5 mt-4 p-3 rounded-lg bg-risk/10 border border-risk/30 text-xs text-risk flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>
              Could not reach FastAPI gateway ({activeError.message}). Start the API with{' '}
              <code className="font-mono px-1 py-0.5 rounded bg-panel border border-line">
                make run-api
              </code>{' '}
              or{' '}
              <code className="font-mono px-1 py-0.5 rounded bg-panel border border-line">
                docker compose up
              </code>
              .
            </span>
          </div>
        )}

        {/* KPI Strip (shown on Control Tower overview) */}
        {activeTab === 'overview' && (
          <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 px-5 pt-4">
            <div className="bg-panel border border-line rounded-lg p-3 min-w-0">
              <div className="text-[11px] text-muted truncate">High-Congestion Queue</div>
              <div className="mt-1 flex items-baseline justify-between gap-2">
                <span className="text-xl font-semibold font-mono tabular-nums">
                  {counts.high}
                </span>
                <span className="text-[11px] font-medium text-risk truncate">
                  {redAlertShipments} Red (&ge;0.80)
                </span>
              </div>
            </div>

            <div className="bg-panel border border-line rounded-lg p-3 min-w-0">
              <div className="text-[11px] text-muted truncate">Observed Delayed (Top {shipments.length})</div>
              <div className="mt-1 flex items-baseline justify-between gap-2">
                <span className="text-xl font-semibold font-mono tabular-nums">
                  {delayedInSample}
                </span>
                <span className="text-[11px] font-mono text-muted truncate">
                  {shipments.length > 0
                    ? `${((delayedInSample / shipments.length) * 100).toFixed(0)}% rate`
                    : '—'}
                </span>
              </div>
            </div>

            <div className="bg-panel border border-line rounded-lg p-3 min-w-0">
              <div className="text-[11px] text-muted truncate">Peak Warehouse Util.</div>
              <div className="mt-1 flex items-baseline justify-between gap-2">
                <span className="text-xl font-semibold font-mono tabular-nums">
                  {peakWarehouse
                    ? `${peakWarehouse.capacity_utilization_pct.toFixed(1)}%`
                    : '—'}
                </span>
                <span className="text-[11px] font-medium text-warn truncate">
                  {peakWarehouse ? peakWarehouse.warehouse_id : '—'}
                </span>
              </div>
            </div>

            <div className="bg-panel border border-line rounded-lg p-3 min-w-0">
              <div className="text-[11px] text-muted truncate">Active Carrier Catalog</div>
              <div className="mt-1 flex items-baseline justify-between gap-2">
                <span className="text-xl font-semibold font-mono tabular-nums">
                  {carriers.length}
                </span>
                <span className="text-[11px] text-ok truncate">Air · Sea · Rail · Road</span>
              </div>
            </div>
          </section>
        )}

        {/* Active View */}
        {activeTab === 'overview' && (
          <div className="flex-1 grid grid-cols-1 xl:grid-cols-12 gap-4 p-5 items-start">
            <div className="xl:col-span-7 space-y-4 min-w-0">
              <CorridorMap
                shipments={filteredShipments}
                warehouses={warehouses}
                selectedShipmentId={selectedShipment?.shipment_id ?? null}
                onSelectShipment={setSelectedShipmentId}
              />
              <ShipmentTable
                shipments={filteredShipments}
                selectedShipmentId={selectedShipment?.shipment_id ?? null}
                onSelectShipment={setSelectedShipmentId}
                isLoading={shipmentsQuery.isLoading}
              />
            </div>

            <div className="xl:col-span-5 min-w-0">
              <ShipmentInspector
                key={selectedShipment?.shipment_id ?? 'empty'}
                shipment={selectedShipment}
                carriers={carriers}
                onAskCopilot={(prompt) => {
                  setPendingCopilotPrompt(prompt);
                  setActiveTab('copilot');
                }}
              />
            </div>
          </div>
        )}

        {activeTab === 'warehouses' && (
          <WarehousesView
            warehouses={warehouses}
            isLoading={warehousesQuery.isLoading}
          />
        )}

        {/* Keep CopilotView mounted so chat history & in-flight tool turns survive tab switches */}
        <div className={activeTab === 'copilot' ? 'flex-1 flex flex-col' : 'hidden'}>
          <CopilotView
            initialPrompt={pendingCopilotPrompt}
            onConsumeInitialPrompt={handleConsumePrompt}
          />
        </div>
      </main>
    </div>
  );
}

export default App;
