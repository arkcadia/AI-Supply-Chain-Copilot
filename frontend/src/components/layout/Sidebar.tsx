import {
  Activity,
  LayoutGrid,
  MessageSquare,
  Moon,
  Sun,
  Warehouse,
} from 'lucide-react';
import type { HealthResponse, ModelInfoResponse } from '../../api/types';

export type NavTab = 'overview' | 'warehouses' | 'copilot';
export type RiskFilter = 'all' | 'high' | 'medium' | 'low';

interface SidebarProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  riskFilter: RiskFilter;
  onSelectRiskFilter: (filter: RiskFilter) => void;
  counts: { all: number; high: number; medium: number; low: number };
  alertWarehouseCount: number;
  health?: HealthResponse;
  healthError: boolean;
  modelInfo?: ModelInfoResponse;
  dark: boolean;
  onToggleTheme: () => void;
}

export function Sidebar({
  activeTab,
  onSelectTab,
  riskFilter,
  onSelectRiskFilter,
  counts,
  alertWarehouseCount,
  health,
  healthError,
  modelInfo,
  dark,
  onToggleTheme,
}: SidebarProps) {
  const navItems: Array<{
    id: NavTab;
    label: string;
    icon: typeof LayoutGrid;
    badge?: string | number;
    badgeTone?: 'warn' | 'muted';
  }> = [
    {
      id: 'overview',
      label: 'Control Tower',
      icon: LayoutGrid,
      badge: counts.all,
      badgeTone: 'muted',
    },
    {
      id: 'warehouses',
      label: 'Warehouses',
      icon: Warehouse,
      badge: alertWarehouseCount > 0 ? alertWarehouseCount : undefined,
      badgeTone: 'warn',
    },
    {
      id: 'copilot',
      label: 'Copilot & Audit',
      icon: MessageSquare,
      badge: 'MCP',
      badgeTone: 'muted',
    },
  ];

  const filterItems: Array<{
    id: RiskFilter;
    label: string;
    count: number;
    dotClass?: string;
  }> = [
    { id: 'all', label: 'All Shipments', count: counts.all },
    { id: 'high', label: 'High Congestion', count: counts.high, dotClass: 'bg-risk' },
    { id: 'medium', label: 'Medium Risk', count: counts.medium, dotClass: 'bg-warn' },
    { id: 'low', label: 'Low Risk', count: counts.low, dotClass: 'bg-ok' },
  ];

  return (
    <aside className="w-56 shrink-0 bg-sidebar border-r border-line flex flex-col justify-between p-3.5 select-none">
      <div className="space-y-5">
        {/* Brand Header */}
        <div className="flex items-center justify-between gap-2 px-1">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded-md bg-brand text-brand-ink flex items-center justify-center font-mono font-bold text-xs shrink-0">
              SC
            </div>
            <div className="min-w-0">
              <div className="text-xs font-semibold text-ink truncate">
                Supply Chain Copilot
              </div>
              <div className="text-[11px] text-muted truncate">
                Control Tower · {health?.version ?? 'v0.1'}
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={onToggleTheme}
            title={dark ? 'Switch to light mode' : 'Switch to dark mode'}
            aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'}
            className="p-1.5 rounded-md border border-line bg-panel text-muted hover:text-ink transition-colors cursor-pointer"
          >
            {dark ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
          </button>
        </div>

        {/* Navigation */}
        <nav className="space-y-1" aria-label="Primary navigation">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onSelectTab(item.id)}
                className={`w-full flex items-center justify-between px-2.5 py-2 rounded-md text-xs transition-colors cursor-pointer ${
                  active
                    ? 'bg-elevated text-ink font-semibold'
                    : 'text-muted hover:bg-elevated/60 hover:text-ink'
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <Icon className="w-4 h-4 shrink-0" />
                  {item.label}
                </span>
                {item.badge !== undefined && (
                  <span
                    className={`font-mono text-[11px] px-1.5 py-0.5 rounded border ${
                      item.badgeTone === 'warn'
                        ? 'text-warn border-warn/40 bg-warn/10'
                        : 'text-muted border-line bg-panel'
                    }`}
                  >
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        {/* Risk Tier Quick Filter (visible on Overview) */}
        {activeTab === 'overview' && (
          <div className="pt-4 border-t border-line space-y-2">
            <div className="px-1 text-[11px] font-medium uppercase tracking-wider text-muted">
              Queue Filter
            </div>
            <div className="space-y-1">
              {filterItems.map((f) => {
                const active = riskFilter === f.id;
                return (
                  <button
                    key={f.id}
                    type="button"
                    onClick={() => onSelectRiskFilter(f.id)}
                    className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded-md text-xs transition-colors cursor-pointer ${
                      active
                        ? 'bg-elevated text-ink font-medium'
                        : 'text-muted hover:bg-elevated/60 hover:text-ink'
                    }`}
                  >
                    <span className="flex items-center gap-2">
                      {f.dotClass && (
                        <span className={`w-2 h-2 rounded-full ${f.dotClass}`} />
                      )}
                      {f.label}
                    </span>
                    <span className="font-mono tabular-nums text-[11px]">{f.count}</span>
                  </button>
                );
              })}
            </div>
          </div>
        )}
      </div>

      {/* Gateway Live Status Panel */}
      <div className="p-3 rounded-lg bg-panel border border-line space-y-2 text-xs">
        <div className="flex items-center justify-between pb-1.5 border-b border-line-subtle">
          <span className="flex items-center gap-1.5 font-medium text-ink">
            <Activity className="w-3.5 h-3.5 text-brand" />
            Gateway Status
          </span>
          <span
            className={`inline-flex items-center gap-1 text-[11px] font-medium ${
              healthError
                ? 'text-risk'
                : health?.status === 'ok'
                  ? 'text-ok'
                  : 'text-warn'
            }`}
          >
            <span
              className={`w-1.5 h-1.5 rounded-full ${
                healthError
                  ? 'bg-risk'
                  : health?.status === 'ok'
                    ? 'bg-ok'
                    : 'bg-warn'
              }`}
            />
            {healthError ? 'Offline' : health?.status?.toUpperCase() ?? '...'}
          </span>
        </div>

        <div className="space-y-1 text-[11px]">
          <div className="flex items-center justify-between">
            <span className="text-muted">Database</span>
            <span
              className={`font-mono ${
                health?.database_connected ? 'text-ok' : 'text-warn'
              }`}
            >
              {health?.database_connected ? 'pgvector OK' : 'Disconnected'}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-muted">LLM</span>
            <span className="font-mono text-ink truncate max-w-[115px]">
              {health ? `${health.llm_provider}/${health.llm_model}` : '—'}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-muted">ML Model</span>
            <span className="font-mono text-ink truncate max-w-[115px]">
              {modelInfo?.model_version ?? '—'}
            </span>
          </div>
        </div>
      </div>
    </aside>
  );
}
