import { useEffect, useRef, useState, type FormEvent } from 'react';
import {
  Database,
  FileText,
  Loader2,
  Send,
  ShieldCheck,
  Sparkles,
  Terminal,
} from 'lucide-react';
import type { ChatResponse, ToolTraceItem } from '../../api/types';
import { apiClient } from '../../api/client';
import { useCopilotChat } from '../../api/queries';

interface ChatTurn {
  id: string;
  prompt: string;
  response?: ChatResponse;
  streamingAnswer?: string;
  streamingStatus?: string;
  streamingTrace?: ToolTraceItem[];
  streamingSql?: string | null;
  streamingCitations?: string[];
  isStreaming?: boolean;
  error?: string;
}

interface CopilotViewProps {
  initialPrompt?: string | null;
  onConsumeInitialPrompt?: () => void;
  enableStreaming?: boolean;
  compact?: boolean;
  llmModel?: string;
}

const SAMPLE_PROMPTS: Array<{ tag: string; text: string }> = [
  {
    tag: 'SQL ANALYTICS',
    text: 'Which top 3 suppliers have the most delayed shipments?',
  },
  {
    tag: 'SLA CONTRACT',
    text: "What is the late delivery penalty clause in Shenzhen Volta Components' SLA?",
  },
  {
    tag: 'WHAT-IF SIM',
    text: 'Simulate switching shipment SHP-00055 from Sea to Air freight.',
  },
  {
    tag: 'SOP PLAYBOOK',
    text: 'What actions apply when Los Angeles Gateway DC hits port congestion Red Alert?',
  },
];

type DrawerTab = 'trace' | 'sql' | 'citations';

export function CopilotView({
  initialPrompt,
  onConsumeInitialPrompt,
  enableStreaming = false,
  compact = false,
  llmModel,
}: CopilotViewProps = {}) {
  const isDemoRouter = llmModel === 'deterministic-demo';
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [selectedTurnId, setSelectedTurnId] = useState<string | null>(null);
  const [drawerTab, setDrawerTab] = useState<DrawerTab>('trace');
  const [input, setInput] = useState('');
  const [prefilledNotice, setPrefilledNotice] = useState(false);
  const [streamingBusy, setStreamingBusy] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const chatMutation = useCopilotChat();

  const isBusy = chatMutation.isPending || streamingBusy;

  useEffect(() => {
    if (!initialPrompt) return;
    setInput(initialPrompt);
    setPrefilledNotice(true);
    onConsumeInitialPrompt?.();
    inputRef.current?.focus();
  }, [initialPrompt, onConsumeInitialPrompt]);

  async function submitPrompt(promptText: string) {
    const trimmed = promptText.trim();
    if (trimmed.length < 2 || isBusy) return;

    const id = `turn-${Date.now()}`;
    setSelectedTurnId(id);
    setInput('');
    setPrefilledNotice(false);

    if (enableStreaming) {
      setStreamingBusy(true);
      setTurns((prev) => [
        ...prev,
        {
          id,
          prompt: trimmed,
          streamingAnswer: '',
          streamingStatus: 'Routing query to supply chain tools...',
          streamingTrace: [],
          streamingSql: null,
          streamingCitations: [],
          isStreaming: true,
        },
      ]);

      try {
        await apiClient.chatStream(
          { message: trimmed },
          {
            onStatus: (data) => {
              setTurns((prev) =>
                prev.map((t) =>
                  t.id === id
                    ? { ...t, streamingStatus: data.message ?? `Stage: ${data.stage}` }
                    : t
                )
              );
            },
            onToolResult: ({ tool, sql_executed, citations }) => {
              setTurns((prev) =>
                prev.map((t) =>
                  t.id === id
                    ? {
                        ...t,
                        streamingTrace: [...(t.streamingTrace ?? []), tool],
                        streamingSql: sql_executed ?? t.streamingSql ?? null,
                        streamingCitations: citations,
                      }
                    : t
                )
              );
            },
            onToken: (chunk) => {
              setTurns((prev) =>
                prev.map((t) =>
                  t.id === id
                    ? {
                        ...t,
                        streamingStatus: 'Streaming response...',
                        streamingAnswer: `${t.streamingAnswer ?? ''}${chunk}`,
                      }
                    : t
                )
              );
            },
            onDone: (response) => {
              setTurns((prev) =>
                prev.map((t) =>
                  t.id === id
                    ? { ...t, response, isStreaming: false, streamingStatus: undefined }
                    : t
                )
              );
            },
            onError: (detail) => {
              setTurns((prev) =>
                prev.map((t) =>
                  t.id === id ? { ...t, error: detail, isStreaming: false } : t
                )
              );
            },
          }
        );
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Copilot streaming failed';
        setTurns((prev) =>
          prev.map((t) =>
            t.id === id ? { ...t, error: msg, isStreaming: false } : t
          )
        );
      } finally {
        setStreamingBusy(false);
      }
      return;
    }

    setTurns((prev) => [...prev, { id, prompt: trimmed }]);
    try {
      const response = await chatMutation.mutateAsync({ message: trimmed });
      setTurns((prev) =>
        prev.map((t) => (t.id === id ? { ...t, response } : t))
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Copilot request failed';
      setTurns((prev) =>
        prev.map((t) => (t.id === id ? { ...t, error: msg } : t))
      );
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void submitPrompt(input);
  }

  const activeTurn =
    turns.find((t) => t.id === selectedTurnId) ?? turns[turns.length - 1] ?? null;

  const activeTrace =
    activeTurn?.response?.tool_trace ?? activeTurn?.streamingTrace ?? [];
  const activeSql =
    activeTurn?.response?.sql_executed ?? activeTurn?.streamingSql ?? null;
  const activeCitations =
    activeTurn?.response?.citations ?? activeTurn?.streamingCitations ?? [];
  const hasAuditData = Boolean(
    activeTurn?.response ||
      activeTrace.length > 0 ||
      activeSql ||
      activeCitations.length > 0
  );

  return (
    <div
      className={
        compact
          ? 'flex-1 flex flex-col min-h-0 overflow-hidden'
          : 'flex-1 grid grid-cols-1 xl:grid-cols-12 min-h-[640px]'
      }
    >
      {/* AIP Conversation Console */}
      <div
        className={
          compact
            ? 'flex-1 flex flex-col min-h-0 bg-panel'
            : 'xl:col-span-8 flex flex-col border-r border-line bg-panel'
        }
      >
        {isDemoRouter && (
          <div
            role="status"
            className="px-3.5 py-1.5 bg-warn/10 border-b border-warn/30 flex flex-wrap items-center justify-between gap-2 text-[11px] shrink-0"
          >
            <span className="font-mono text-[10px] font-semibold uppercase tracking-wider text-warn">
              Deterministic Tool Router (Demo Mode)
            </span>
            <span className="text-muted">
              Live SQL, Hybrid RAG &amp; XGBoost · Connect Ollama or API key for freeform LLM
            </span>
          </div>
        )}
        <div className={`flex-1 ${compact ? 'p-4' : 'p-5'} space-y-4 overflow-y-auto`}>
          {turns.length === 0 ? (
            <div className={`${compact ? 'py-4' : 'max-w-2xl mx-auto py-10'} space-y-4`}>
              <div className="space-y-1.5">
                <div className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-[2px] bg-aip/12 border border-aip/35 text-aip font-mono text-[10px] font-semibold uppercase tracking-wider">
                  <Sparkles className="w-3 h-3" />
                  AIP Logic Console
                </div>
                <h2 className="text-sm font-semibold tracking-tight text-ink">
                  Query ontology shipments, SLA terms, or reroute scenarios
                </h2>
                <p className="text-xs text-muted">
                  Every answer executes read-only SQL, policy document retrieval, and XGBoost risk scoring with full tool provenance.
                </p>
              </div>

              <div className={`grid grid-cols-1 ${compact ? '' : 'sm:grid-cols-2'} gap-2`}>
                {SAMPLE_PROMPTS.map((sample) => (
                  <button
                    key={sample.text}
                    type="button"
                    disabled={isBusy}
                    onClick={() => void submitPrompt(sample.text)}
                    className="ui-btn text-left p-2.5 rounded-[3px] bg-well border border-line hover:border-brand text-ink space-y-1 cursor-pointer disabled:opacity-50"
                  >
                    <div className="font-mono text-[9px] font-semibold uppercase tracking-wider text-brand-text">
                      {sample.tag}
                    </div>
                    <div className="text-xs leading-snug text-ink">{sample.text}</div>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className={`${compact ? '' : 'max-w-3xl mx-auto'} space-y-4`}>
              {turns.map((turn) => {
                const selected = turn.id === activeTurn?.id;
                const displayAnswer = turn.response?.answer ?? turn.streamingAnswer ?? '';
                const toolsList =
                  turn.response?.tools_invoked ??
                  (turn.streamingTrace?.map((item) => item.tool_name) ?? []);

                return (
                  <div key={turn.id} className="space-y-2">
                    <div className="flex justify-end">
                      <div className="max-w-[88%] px-3 py-2 rounded-[3px] bg-brand text-brand-ink text-xs leading-relaxed">
                        {turn.prompt}
                      </div>
                    </div>

                    <div
                      onClick={() => setSelectedTurnId(turn.id)}
                      className={`p-3.5 rounded-[3px] border cursor-pointer space-y-2.5 ${
                        selected
                          ? 'bg-well border-brand shadow-[inset_2px_0_0_var(--accent-brand)]'
                          : 'bg-panel border-line hover:bg-well/60'
                      }`}
                    >
                      {turn.error ? (
                        <div className="text-xs font-mono text-risk">
                          Error: {turn.error}
                        </div>
                      ) : !turn.response && !displayAnswer ? (
                        <div className="flex items-center gap-2 text-xs font-mono text-muted">
                          <Loader2 className="w-3.5 h-3.5 animate-spin text-aip shrink-0" />
                          <span>{turn.streamingStatus ?? 'Executing ontology tools...'}</span>
                        </div>
                      ) : (
                        <>
                          <div className="text-[13px] text-ink whitespace-pre-wrap leading-relaxed">
                            {displayAnswer}
                            {turn.isStreaming && (
                              <span className="inline-block w-1.5 h-3.5 ml-0.5 bg-aip align-middle animate-pulse" />
                            )}
                          </div>
                          {(toolsList.length > 0 || turn.response) && (
                            <div className="pt-2 flex flex-wrap items-center gap-1.5 text-[10px] font-mono text-muted border-t border-line-subtle">
                              {toolsList.map((tool, i) => (
                                <span
                                  key={`${tool}-${i}`}
                                  className="px-1.5 py-0.5 rounded-[2px] bg-sidebar border border-line text-brand-text"
                                >
                                  {tool}
                                </span>
                              ))}
                              {turn.response && (
                                <span className="ml-auto tabular-nums">
                                  {turn.response.latency_ms.toFixed(0)} ms
                                </span>
                              )}
                            </div>
                          )}
                        </>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Composer */}
        <div className="p-3 border-t border-line bg-sidebar shrink-0">
          <div className={`${compact ? '' : 'max-w-3xl mx-auto'} space-y-2`}>
            {prefilledNotice && (
              <div className="flex items-center justify-between text-xs px-2.5 py-1.5 rounded-[3px] bg-aip/12 border border-aip/35 text-ink">
                <span>Pre-filled from Control Tower — review or press Send.</span>
                <button
                  type="button"
                  onClick={() => setPrefilledNotice(false)}
                  className="font-mono text-[11px] text-brand-text underline cursor-pointer"
                >
                  Dismiss
                </button>
              </div>
            )}
            <form onSubmit={handleSubmit} className="flex items-center gap-2">
              <input
                ref={inputRef}
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Ask SQL analytics, SLA terms, SHAP risk, or What-If rerouting..."
                disabled={isBusy}
                className="flex-1 text-xs px-3 h-9 rounded-[3px] bg-well border border-line text-ink placeholder:text-muted focus:outline-none focus:border-brand"
              />
              <button
                type="submit"
                disabled={isBusy || input.trim().length < 2}
                className="ui-btn inline-flex items-center gap-1.5 px-3.5 h-9 rounded-[3px] bg-brand text-brand-ink text-xs font-medium hover:opacity-95 disabled:opacity-40 cursor-pointer"
              >
                <Send className="w-3.5 h-3.5" />
                Send
              </button>
            </form>
          </div>
        </div>
      </div>

      {/* Logic & Provenance Inspector */}
      <aside
        className={
          compact
            ? 'h-56 shrink-0 border-t border-line bg-sidebar flex flex-col'
            : 'xl:col-span-4 bg-sidebar flex flex-col'
        }
      >
        <div className="px-4 pt-2.5 border-b border-line shrink-0">
          <div className="flex items-center justify-between mb-1.5">
            <h3 className="text-[10px] font-semibold uppercase tracking-wider text-muted">
              Logic Provenance & Audit
            </h3>
            {activeTurn?.response && (
              <span className="text-[11px] font-mono text-muted tabular-nums">
                {activeTurn.response.latency_ms.toFixed(0)} ms
              </span>
            )}
          </div>
          <div className="flex gap-4 text-xs">
            {(
              [
                { id: 'trace', label: 'Tool Trace', icon: Terminal },
                { id: 'sql', label: 'Read-Only SQL', icon: Database },
                { id: 'citations', label: 'RAG Citations', icon: FileText },
              ] as const
            ).map((t) => {
              const Icon = t.icon;
              const active = drawerTab === t.id;
              return (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setDrawerTab(t.id)}
                  className={`ui-btn pb-2 inline-flex items-center gap-1.5 border-b-2 text-[11px] cursor-pointer ${
                    active
                      ? 'border-brand text-ink font-medium'
                      : 'border-transparent text-muted hover:text-ink'
                  }`}
                >
                  <Icon className="w-3 h-3" />
                  {t.label}
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex-1 p-3.5 space-y-2.5 overflow-y-auto text-xs">
          {!hasAuditData ? (
            <p className="text-muted leading-relaxed">
              Tool calls, read-only SQL queries, and cited policy documents appear here as they execute.
            </p>
          ) : drawerTab === 'trace' ? (
            activeTrace.length === 0 ? (
              <p className="text-muted">No tools were invoked for this turn.</p>
            ) : (
              <div className="divide-y divide-line border border-line rounded-[3px] bg-well">
                {activeTrace.map((item, idx) => (
                  <div key={`${item.tool_name}-${idx}`} className="p-2.5 space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] font-medium text-brand-text">
                        {idx + 1}. {item.tool_name}
                      </span>
                      <span
                        className={`font-mono text-[10px] px-1.5 py-0.5 rounded-[2px] border ${
                          item.status === 'ok'
                            ? 'bg-ok/12 text-ok border-ok/35'
                            : 'bg-risk/12 text-risk border-risk/35'
                        }`}
                      >
                        {item.status.toUpperCase()}
                      </span>
                    </div>
                    <p className="text-[11px] text-muted leading-relaxed">
                      {item.summary}
                    </p>
                  </div>
                ))}
              </div>
            )
          ) : drawerTab === 'sql' ? (
            activeSql ? (
              <div className="space-y-2">
                <div className="inline-flex items-center gap-1.5 px-2 py-1 rounded-[2px] bg-ok/12 border border-ok/35 text-ok text-[11px] font-mono">
                  <ShieldCheck className="w-3.5 h-3.5 shrink-0" />
                  <span>READ-ONLY SELECT VERIFIED</span>
                </div>
                <pre className="p-3 rounded-[3px] bg-well border border-line font-mono text-[11px] text-ink overflow-x-auto leading-relaxed">
                  {activeSql}
                </pre>
              </div>
            ) : (
              <p className="text-muted">No SQL query executed during this turn.</p>
            )
          ) : activeCitations.length > 0 ? (
            <div className="divide-y divide-line border border-line rounded-[3px] bg-well">
              {activeCitations.map((doc) => (
                <div
                  key={doc}
                  className="px-3 py-2 flex items-center justify-between gap-2"
                >
                  <span className="font-mono text-[11px] text-ink truncate">{doc}</span>
                  <span className="font-mono text-[10px] uppercase text-muted shrink-0">
                    DOC
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-muted">No policy documents cited during this turn.</p>
          )}
        </div>
      </aside>
    </div>
  );
}
