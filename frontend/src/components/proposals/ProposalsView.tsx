import { useMemo, useState } from 'react';
import {
  ArrowRight,
  CheckCircle2,
  Clock,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import type { ProposalStatus, RerouteProposal } from '../../api/types';
import { useDecideProposal } from '../../api/queries';
import { formatApprovalLevel } from '../../lib/geo';

interface ProposalsViewProps {
  proposals: RerouteProposal[];
  isLoading: boolean;
  onSelectShipment?: (shipmentId: string) => void;
}

type StatusFilter = 'all' | ProposalStatus;

function formatTimestamp(iso: string | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function ProposalsView({
  proposals,
  isLoading,
  onSelectShipment,
}: ProposalsViewProps) {
  const [filter, setFilter] = useState<StatusFilter>('all');
  const [reviewerName, setReviewerName] = useState('VP Supply Chain');
  const [notesById, setNotesById] = useState<Record<string, string>>({});
  const [actionError, setActionError] = useState<string | null>(null);
  const decideMutation = useDecideProposal();

  const counts = useMemo(() => {
    let pending = 0;
    let approved = 0;
    let rejected = 0;
    for (const p of proposals) {
      if (p.status === 'pending') pending += 1;
      else if (p.status === 'approved') approved += 1;
      else rejected += 1;
    }
    return { all: proposals.length, pending, approved, rejected };
  }, [proposals]);

  const filtered = useMemo(() => {
    if (filter === 'all') return proposals;
    return proposals.filter((p) => p.status === filter);
  }, [proposals, filter]);

  async function handleDecision(
    proposalId: string,
    status: 'approved' | 'rejected'
  ) {
    setActionError(null);
    try {
      await decideMutation.mutateAsync({
        proposalId,
        payload: {
          status,
          decided_by: reviewerName.trim() || 'Operations Approver',
          decision_note: notesById[proposalId]?.trim() || null,
        },
      });
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : 'Unable to record approval decision'
      );
    }
  }

  const filterTabs: Array<{ id: StatusFilter; label: string; count: number }> = [
    { id: 'all', label: 'All Proposals', count: counts.all },
    { id: 'pending', label: 'Pending', count: counts.pending },
    { id: 'approved', label: 'Approved', count: counts.approved },
    { id: 'rejected', label: 'Rejected', count: counts.rejected },
  ];

  return (
    <div className="divide-y divide-line">
      {/* KPI Telemetry Strip */}
      <section className="grid grid-cols-2 lg:grid-cols-4 bg-panel divide-y lg:divide-y-0 divide-x divide-line">
        <div className="px-4 py-2.5">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-muted">
            Staged Actions
          </div>
          <div className="mt-0.5 text-lg font-mono font-semibold tabular-nums text-ink">
            {counts.all}
          </div>
        </div>
        <div className="px-4 py-2.5">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-muted">
            Pending Sign-Off
          </div>
          <div className="mt-0.5 text-lg font-mono font-semibold tabular-nums text-warn">
            {counts.pending}
          </div>
        </div>
        <div className="px-4 py-2.5">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-muted">
            Approved
          </div>
          <div className="mt-0.5 text-lg font-mono font-semibold tabular-nums text-ok">
            {counts.approved}
          </div>
        </div>
        <div className="px-4 py-2.5">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-muted">
            Rejected
          </div>
          <div className="mt-0.5 text-lg font-mono font-semibold tabular-nums text-risk">
            {counts.rejected}
          </div>
        </div>
      </section>

      {/* Filter & Reviewer Identity Bar */}
      <section className="px-4 py-2.5 bg-sidebar flex flex-wrap items-center justify-between gap-3">
        <div
          className="inline-flex items-center gap-0.5 bg-well border border-line rounded-[3px] p-0.5"
          role="tablist"
          aria-label="Filter proposals by status"
        >
          {filterTabs.map((t) => {
            const active = filter === t.id;
            return (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setFilter(t.id)}
                className={`ui-btn inline-flex items-center gap-1.5 px-2.5 h-6 rounded-[2px] text-[11px] cursor-pointer ${
                  active
                    ? 'bg-elevated text-ink font-medium border border-line'
                    : 'text-muted hover:text-ink border border-transparent'
                }`}
              >
                <span>{t.label}</span>
                <span className="font-mono text-[10px] text-muted tabular-nums">
                  {t.count}
                </span>
              </button>
            );
          })}
        </div>

        <label className="inline-flex items-center gap-2 text-[11px] text-muted">
          <span className="uppercase font-mono text-[10px]">Reviewer</span>
          <input
            type="text"
            value={reviewerName}
            onChange={(e) => setReviewerName(e.target.value)}
            aria-label="Reviewer identity"
            className="h-7 px-2.5 rounded-[3px] bg-well border border-line text-xs text-ink focus:outline-none focus:border-brand w-44"
          />
        </label>
      </section>

      {actionError && (
        <div className="px-4 py-2 bg-risk/12 text-xs text-risk">
          {actionError}
        </div>
      )}

      {/* Ledger List */}
      <section className="p-4">
        {isLoading ? (
          <div className="space-y-2.5">
            {Array.from({ length: 3 }).map((_, i) => (
              <div
                key={i}
                className="h-28 rounded-[3px] bg-panel border border-line animate-pulse"
              />
            ))}
          </div>
        ) : filtered.length === 0 ? (
          <div className="p-10 rounded-[3px] bg-panel border border-line text-center space-y-1.5">
            <div className="text-xs font-medium text-ink">
              No reroute proposals in this queue
            </div>
            <p className="text-xs text-muted">
              Select a shipment in Control Tower and click &ldquo;Stage Reroute&rdquo; to create an auditable action proposal.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {filtered.map((p) => {
              const badge = formatApprovalLevel(p.approval_level);
              const isPending = p.status === 'pending';
              const statusBadge =
                p.status === 'approved'
                  ? 'bg-ok/12 text-ok border-ok/35'
                  : p.status === 'rejected'
                    ? 'bg-risk/12 text-risk border-risk/35'
                    : 'bg-warn/12 text-warn border-warn/35';

              return (
                <article
                  key={p.proposal_id}
                  className="bg-panel border border-line rounded-[3px] p-4 space-y-3 text-xs"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-[11px] font-semibold text-brand-text">
                          {p.proposal_id}
                        </span>
                        <button
                          type="button"
                          onClick={() => onSelectShipment?.(p.shipment_id)}
                          className="font-mono text-[10px] px-1.5 py-0.5 rounded-[2px] bg-brand-soft text-brand-text border border-brand/30 hover:opacity-85 cursor-pointer"
                        >
                          {p.shipment_id}
                        </button>
                        <span
                          className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[2px] font-mono text-[10px] font-semibold uppercase border ${statusBadge}`}
                        >
                          {p.status === 'approved' ? (
                            <CheckCircle2 className="w-3 h-3" />
                          ) : p.status === 'rejected' ? (
                            <XCircle className="w-3 h-3" />
                          ) : (
                            <Clock className="w-3 h-3" />
                          )}
                          {p.status}
                        </span>
                        <span className="inline-flex items-center gap-1 font-mono text-[10px] uppercase px-1.5 py-0.5 rounded-[2px] bg-well border border-line text-muted">
                          <ShieldCheck className="w-3 h-3" />
                          {badge.label}
                        </span>
                      </div>

                      <div className="flex flex-wrap items-center gap-1.5 text-ink">
                        <span className="font-medium">{p.supplier_name}</span>
                        <ArrowRight className="w-3 h-3 text-muted" />
                        <span className="text-muted">{p.warehouse_name}</span>
                      </div>
                    </div>

                    <div className="text-right font-mono text-[10px] text-muted space-y-0.5 shrink-0">
                      <div>Staged {formatTimestamp(p.created_at)}</div>
                      <div>By {p.requested_by}</div>
                    </div>
                  </div>

                  {/* Trade-off Summary Row */}
                  <div className="grid grid-cols-1 sm:grid-cols-3 divide-y sm:divide-y-0 sm:divide-x divide-line border border-line rounded-[2px] bg-well">
                    <div className="p-2.5">
                      <div className="text-[10px] uppercase tracking-wider text-muted">
                        Carrier Switch
                      </div>
                      <div className="mt-1 font-medium text-ink">
                        {p.baseline_mode} &rarr; {p.target_mode} ({p.target_carrier_name})
                      </div>
                    </div>
                    <div className="p-2.5">
                      <div className="text-[10px] uppercase tracking-wider text-muted">
                        Delay Risk Delta
                      </div>
                      <div className="mt-1 font-mono tabular-nums">
                        <span className="text-muted">
                          {(p.baseline_delay_probability * 100).toFixed(1)}%
                        </span>{' '}
                        &rarr;{' '}
                        <span className="font-semibold text-ink">
                          {(p.projected_delay_probability * 100).toFixed(1)}%
                        </span>{' '}
                        <span
                          className={
                            p.delay_probability_delta <= 0 ? 'text-ok' : 'text-risk'
                          }
                        >
                          ({p.delay_probability_delta >= 0 ? '+' : ''}
                          {(p.delay_probability_delta * 100).toFixed(1)} pp)
                        </span>
                      </div>
                    </div>
                    <div className="p-2.5">
                      <div className="text-[10px] uppercase tracking-wider text-muted">
                        Cost Delta
                      </div>
                      <div className="mt-1 font-mono tabular-nums text-ink">
                        <span className="font-semibold">
                          {p.cost_delta_usd >= 0 ? '+$' : '-$'}
                          {Math.abs(Math.round(p.cost_delta_usd)).toLocaleString()}
                        </span>{' '}
                        <span className="text-muted">
                          (${Math.round(p.projected_cost_usd).toLocaleString()} total)
                        </span>
                      </div>
                    </div>
                  </div>

                  <p className="text-[11px] text-muted leading-relaxed">
                    {p.recommendation}
                  </p>

                  {/* Decision Controls or Audit Trail */}
                  {isPending ? (
                    <div className="pt-1 flex flex-wrap items-center gap-2">
                      <input
                        type="text"
                        value={notesById[p.proposal_id] ?? ''}
                        onChange={(e) =>
                          setNotesById((prev) => ({
                            ...prev,
                            [p.proposal_id]: e.target.value,
                          }))
                        }
                        placeholder="Optional approval or rejection note..."
                        aria-label={`Decision note for ${p.proposal_id}`}
                        className="flex-1 min-w-[200px] h-8 px-2.5 rounded-[3px] bg-well border border-line text-xs text-ink placeholder:text-muted focus:outline-none focus:border-brand"
                      />
                      <button
                        type="button"
                        disabled={decideMutation.isPending}
                        onClick={() => void handleDecision(p.proposal_id, 'approved')}
                        className="ui-btn inline-flex items-center gap-1.5 px-3 h-8 rounded-[3px] bg-ok text-white text-xs font-medium hover:opacity-90 disabled:opacity-40 cursor-pointer"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        Approve
                      </button>
                      <button
                        type="button"
                        disabled={decideMutation.isPending}
                        onClick={() => void handleDecision(p.proposal_id, 'rejected')}
                        className="ui-btn inline-flex items-center gap-1.5 px-3 h-8 rounded-[3px] border border-risk/50 bg-risk/12 text-risk text-xs font-medium hover:bg-risk/20 disabled:opacity-40 cursor-pointer"
                      >
                        <XCircle className="w-3.5 h-3.5" />
                        Reject
                      </button>
                    </div>
                  ) : (
                    <div className="pt-2 border-t border-line-subtle flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted">
                      <span>
                        {p.status === 'approved' ? 'Approved' : 'Rejected'} by{' '}
                        <span className="text-ink font-medium">{p.decided_by}</span>
                        {p.decision_note ? ` — "${p.decision_note}"` : ''}
                      </span>
                      <span className="font-mono text-[10px]">
                        {formatTimestamp(p.decided_at)}
                      </span>
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
