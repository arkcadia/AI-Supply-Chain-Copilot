import { useState } from 'react';
import {
  ClipboardCheck,
  Globe2,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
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
  const [expanded, setExpanded] = useState(false);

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
      shortLabel: 'Overview',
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
      shortLabel: 'Ledger',
      icon: ClipboardCheck,
      badge: pendingProposalCount > 0 ? pendingProposalCount : undefined,
      accent: pendingProposalCount > 0 ? 'warn' : undefined,
    },
    {
      id: 'copilot',
      label: 'Copilot & Logic Audit',
      shortLabel: 'Copilot',
      icon: Sparkles,
      accent: 'aip',
    },
  ];

  const isHealthy = !healthError && health?.status === 'ok';
  const statusLabel = healthError
    ? 'API Offline'
    : isHealthy
      ? 'API Online'
      : 'Connecting';
  const statusTooltip = healthError
    ? 'API Gateway Offline'
    : `Gateway ${health?.status ?? 'connecting'} · DB ${health?.database_connected ? 'connected' : 'disconnected'} · Model ${modelInfo?.model_version ?? '—'}`;

  return (
    <aside
      aria-label="Workspace rail"
      className={`${
        expanded ? 'w-44' : 'w-14'
      } shrink-0 bg-sidebar border-r border-line flex flex-col justify-between py-2 select-none transition-[width] duration-150`}
    >
      <div className="flex flex-col items-center gap-2 w-full">
        {/* Reroute Switch Brand Mark */}
        <div
          className={`w-full flex items-center ${
            expanded ? 'justify-between px-2.5' : 'justify-center'
          }`}
        >
          <button
            type="button"
            onClick={() => onSelectTab('overview')}
            title="AI Supply Chain Copilot — Control Tower"
            aria-label="Supply Chain Control Tower"
            className="h-9 px-1.5 rounded-[4px] flex items-center gap-2 text-ink hover:bg-elevated cursor-pointer min-w-0"
          >
            <BrandLogo className="w-[20px] h-[20px] shrink-0" />
            {expanded && (
              <span className="text-[11px] font-mono font-semibold tracking-tight truncate">
                SC-OPS
              </span>
            )}
          </button>
          {expanded && (
            <button
              type="button"
              onClick={() => setExpanded(false)}
              title="Collapse sidebar"
              aria-label="Collapse navigation rail"
              className="ui-btn w-6 h-6 rounded-[3px] flex items-center justify-center text-muted hover:text-ink hover:bg-elevated cursor-pointer"
            >
              <PanelLeftClose className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        <div className="w-8 h-px bg-line my-0.5" />

        {/* Module Navigation */}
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
                className={`ui-btn relative w-full ${
                  expanded
                    ? 'h-9 px-3 flex items-center justify-between gap-2'
                    : 'py-1.5 flex flex-col items-center justify-center gap-0.5'
                } cursor-pointer ${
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
                <span
                  className={`flex items-center ${
                    expanded ? 'gap-2.5 min-w-0' : 'flex-col gap-0.5'
                  }`}
                >
                  <Icon
                    className={`w-[16px] h-[16px] shrink-0 ${
                      active && item.accent === 'aip' ? 'text-aip' : ''
                    }`}
                  />
                  <span
                    className={
                      expanded
                        ? 'text-xs font-medium truncate'
                        : 'text-[9px] font-medium leading-none tracking-tight'
                    }
                  >
                    {item.shortLabel}
                  </span>
                </span>
                {item.badge !== undefined && (
                  <span
                    className={`${
                      expanded
                        ? 'min-w-[18px] h-4 px-1'
                        : 'absolute top-1 right-1.5 min-w-[14px] h-[14px] px-1'
                    } rounded-[2px] border font-mono text-[9px] font-semibold flex items-center justify-center tabular-nums ${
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

      {/* Bottom Health, Expand & Theme Controls */}
      <div
        className={`flex flex-col gap-1.5 w-full ${
          expanded ? 'px-2.5' : 'items-center'
        }`}
      >
        {!expanded && (
          <button
            type="button"
            onClick={() => setExpanded(true)}
            title="Expand navigation rail"
            aria-label="Expand navigation rail"
            className="ui-btn w-8 h-7 rounded-[3px] flex items-center justify-center text-muted hover:text-ink hover:bg-elevated cursor-pointer"
          >
            <PanelLeftOpen className="w-3.5 h-3.5" />
          </button>
        )}
        <div
          title={statusTooltip}
          aria-label={statusTooltip}
          className={`h-7 rounded-[3px] flex items-center ${
            expanded ? 'gap-2 px-1.5' : 'justify-center w-8'
          }`}
        >
          <span
            className={`w-2 h-2 rounded-full shrink-0 ${
              healthError
                ? 'bg-risk'
                : isHealthy
                  ? 'bg-ok'
                  : 'bg-warn animate-pulse'
            }`}
          />
          {expanded && (
            <span className="font-mono text-[10px] text-muted truncate">
              {statusLabel}
            </span>
          )}
        </div>
        <button
          type="button"
          onClick={onToggleTheme}
          title={dark ? 'Switch to light mode' : 'Switch to dark mode'}
          aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'}
          className={`ui-btn h-7 rounded-[3px] flex items-center text-muted hover:text-ink hover:bg-elevated cursor-pointer ${
            expanded ? 'gap-2 px-1.5 w-full' : 'justify-center w-8'
          }`}
        >
          {dark ? <Sun className="w-3.5 h-3.5 shrink-0" /> : <Moon className="w-3.5 h-3.5 shrink-0" />}
          {expanded && (
            <span className="text-[11px] truncate">
              {dark ? 'Light Mode' : 'Dark Mode'}
            </span>
          )}
        </button>
      </div>
    </aside>
  );
}
