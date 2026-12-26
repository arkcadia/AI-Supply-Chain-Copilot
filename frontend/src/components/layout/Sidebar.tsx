import {
  ClipboardCheck,
  Globe2,
  Moon,
  Radio,
  Sparkles,
  Sun,
  Warehouse,
} from 'lucide-react';
import type { HealthResponse, ModelInfoResponse } from '../../api/types';
import { BrandLogo } from './BrandLogo';

export type NavTab = 'overview' | 'events' | 'warehouses' | 'approvals' | 'copilot';
export type RiskFilter = 'all' | 'high' | 'medium' | 'low';

interface SidebarProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  alertWarehouseCount: number;
  liveSignalCount?: number;
  pendingProposalCount?: number;
  health?: HealthResponse;
  healthError: boolean;
  modelInfo?: ModelInfoResponse;
  dark: boolean;
  onToggleTheme: () => void;
}

export function Sidebar({
  activeTab,
  onSelectTab,
  alertWarehouseCount,
  liveSignalCount = 0,
  pendingProposalCount = 0,
  health,
  healthError,
  modelInfo,
  dark,
  onToggleTheme,
}: SidebarProps) {
  const navItems: Array<{
    id: NavTab;
    label: string;
    shortLabel: string;
    icon: typeof Globe2;
    badge?: number;
    accent?: 'warn' | 'risk' | 'aip';
  }> = [
    {
      id: 'overview',
      label: 'Control Tower (Overview)',
      shortLabel: 'Map',
      icon: Globe2,
    },
    {
      id: 'events',
      label: 'Global Events (Live World)',
      shortLabel: 'Events',
      icon: Radio,
      badge: liveSignalCount > 0 ? liveSignalCount : undefined,
      accent: liveSignalCount > 0 ? 'risk' : undefined,
    },
    {
      id: 'warehouses',
      label: 'Warehouse Hub Network',
      shortLabel: 'Hubs',
      icon: Warehouse,
      badge: alertWarehouseCount > 0 ? alertWarehouseCount : undefined,
      accent: alertWarehouseCount > 0 ? 'warn' : undefined,
    },
    {
      id: 'approvals',
      label: 'Approval Ledger',
      shortLabel: 'Actions',
      icon: ClipboardCheck,
      badge: pendingProposalCount > 0 ? pendingProposalCount : undefined,
      accent: pendingProposalCount > 0 ? 'warn' : undefined,
    },
    {
      id: 'copilot',
      label: 'AIP Assist & Logic Audit',
      shortLabel: 'AIP',
      icon: Sparkles,
      accent: 'aip',
    },
  ];

  const isHealthy = !healthError && health?.status === 'ok';
  const statusTooltip = healthError
    ? 'Ontology Gateway Offline'
    : `Gateway ${health?.status ?? 'connecting'} · DB ${health?.database_connected ? 'connected' : 'disconnected'} · Model ${modelInfo?.model_version ?? '—'}`;

  return (
    <aside
      aria-label="Workspace rail"
      className="w-12 shrink-0 bg-sidebar border-r border-line flex flex-col items-center justify-between py-2 select-none"
    >
      <div className="flex flex-col items-center gap-2 w-full">
        {/* Reroute Switch Brand Mark */}
        <button
          type="button"
          onClick={() => onSelectTab('overview')}
          title="AI Supply Chain Copilot — Control Tower"
          aria-label="Supply Chain Control Tower"
          className="w-9 h-9 rounded-[4px] flex items-center justify-center text-ink hover:bg-elevated cursor-pointer"
        >
          <BrandLogo className="w-[20px] h-[20px]" />
        </button>

        <div className="w-6 h-px bg-line my-0.5" />

        {/* Module Icon Navigation */}
        <nav className="flex flex-col items-center gap-1 w-full" aria-label="Primary navigation">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onSelectTab(item.id)}
                title={item.label}
                aria-label={item.label}
                aria-current={active ? 'page' : undefined}
                className={`ui-btn relative w-full h-10 flex items-center justify-center cursor-pointer ${
                  active
                    ? 'bg-elevated/90 text-brand-text'
                    : 'text-muted hover:text-ink hover:bg-elevated/50'
                }`}
              >
                {active && (
                  <span
                    className={`absolute left-0 top-1.5 bottom-1.5 w-[2px] ${
                      item.accent === 'aip' ? 'bg-aip' : 'bg-brand'
                    }`}
                  />
                )}
                <Icon
                  className={`w-[17px] h-[17px] ${
                    active && item.accent === 'aip' ? 'text-aip' : ''
                  }`}
                />
                {item.badge !== undefined && (
                  <span
                    className={`absolute top-1.5 right-1.5 min-w-[14px] h-[14px] px-1 rounded-[2px] border font-mono text-[9px] font-semibold flex items-center justify-center tabular-nums ${
                      item.accent === 'risk'
                        ? 'bg-risk/20 border-risk/50 text-risk'
                        : 'bg-warn/20 border-warn/50 text-warn'
                    }`}
                  >
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </nav>
      </div>

      {/* Bottom Health & Theme Controls */}
      <div className="flex flex-col items-center gap-2">
        <div
          title={statusTooltip}
          aria-label={statusTooltip}
          className="w-8 h-8 rounded-[3px] flex items-center justify-center"
        >
          <span
            className={`w-2 h-2 rounded-full ${
              healthError
                ? 'bg-risk'
                : isHealthy
                  ? 'bg-ok'
                  : 'bg-warn animate-pulse'
            }`}
          />
        </div>
        <button
          type="button"
          onClick={onToggleTheme}
          title={dark ? 'Switch to Blueprint Light' : 'Switch to Blueprint Dark'}
          aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'}
          className="ui-btn w-8 h-8 rounded-[3px] flex items-center justify-center text-muted hover:text-ink hover:bg-elevated cursor-pointer"
        >
          {dark ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
        </button>
      </div>
    </aside>
  );
}
