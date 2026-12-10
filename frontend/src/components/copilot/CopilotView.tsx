import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Database, FileText, Loader2, Send, ShieldCheck, Terminal } from 'lucide-react';
import type { ChatResponse } from '../../api/types';
import { useCopilotChat } from '../../api/queries';

interface ChatTurn {
  id: string;
  prompt: string;
  response?: ChatResponse;
  error?: string;
}

interface CopilotViewProps {
  initialPrompt?: string | null;
  onConsumeInitialPrompt?: () => void;
}

const SAMPLE_PROMPTS = [
  'Which top 3 suppliers have the most delayed shipments?',
  "What is the late delivery penalty clause in Shenzhen Volta Components' SLA?",
  'Simulate switching shipment SHP-00055 from Sea to Air freight.',
  'What actions apply when Los Angeles Gateway DC hits port congestion Red Alert?',
];

type DrawerTab = 'trace' | 'sql' | 'citations';

export function CopilotView({
  initialPrompt,
  onConsumeInitialPrompt,
}: CopilotViewProps = {}) {
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [selectedTurnId, setSelectedTurnId] = useState<string | null>(null);
  const [drawerTab, setDrawerTab] = useState<DrawerTab>('trace');
  const [input, setInput] = useState('');
  const [prefilledNotice, setPrefilledNotice] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const chatMutation = useCopilotChat();

  useEffect(() => {
    if (!initialPrompt) return;
    setInput(initialPrompt);
    setPrefilledNotice(true);
    onConsumeInitialPrompt?.();
    inputRef.current?.focus();
  }, [initialPrompt, onConsumeInitialPrompt]);

  async function submitPrompt(promptText: string) {
    const trimmed = promptText.trim();
    if (trimmed.length < 2 || chatMutation.isPending) return;

    const id = `turn-${Date.now()}`;
    setTurns((prev) => [...prev, { id, prompt: trimmed }]);
    setSelectedTurnId(id);
    setInput('');
    setPrefilledNotice(false);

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

  return (
    <div className="flex-1 grid grid-cols-1 xl:grid-cols-12 min-h-[640px]">
      {/* Left: Chat Stream */}
      <div className="xl:col-span-8 flex flex-col border-r border-line">
        <div className="px-5 py-3 border-b border-line bg-panel space-y-2">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-xs font-semibold text-ink">
                LangGraph + FastMCP Supply Chain Copilot
              </h2>
              <p className="text-[11px] text-muted">
                Ask read-only SQL analytics, pgvector SLA/SOP questions, XGBoost delay risk, or What-If rerouting
              </p>
            </div>
            <span className="text-[11px] font-mono text-muted">POST /api/v1/chat</span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-1.5">
            {SAMPLE_PROMPTS.map((sample) => (
              <button
                key={sample}
                type="button"
                disabled={chatMutation.isPending}
                onClick={() => void submitPrompt(sample)}
                className="text-left text-[11px] px-2.5 py-2 rounded-md bg-surface border border-line hover:border-brand text-ink transition-colors truncate cursor-pointer disabled:opacity-50"
                title={sample}
              >
                {sample}
              </button>
            ))}
          </div>
        </div>

        {/* Feed */}
        <div className="flex-1 p-5 space-y-4 overflow-y-auto">
          {turns.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center text-center py-12 space-y-2">
              <div className="text-xs font-semibold text-ink">
                Ready for a supply chain investigation
              </div>
              <p className="text-xs text-muted max-w-md">
                Click any sample prompt above or ask your own question. Every tool call, sanitized read-only SQL query, and RAG document citation appears live in the right audit drawer.
              </p>
            </div>
          ) : (
            turns.map((turn) => {
              const selected = turn.id === activeTurn?.id;
              return (
                <div key={turn.id} className="space-y-2.5">
                  <div className="flex justify-end">
                    <div className="max-w-[85%] px-3.5 py-2.5 rounded-lg bg-brand text-brand-ink text-xs leading-relaxed">
                      {turn.prompt}
                    </div>
                  </div>

                  <div
                    onClick={() => setSelectedTurnId(turn.id)}
                    className={`p-3.5 rounded-lg bg-panel border transition-colors cursor-pointer space-y-2 ${
                      selected ? 'border-brand' : 'border-line hover:border-line'
                    }`}
                  >
                    {!turn.response && !turn.error ? (
                      <div className="flex items-center gap-2 text-xs text-muted">
                        <Loader2 className="w-3.5 h-3.5 animate-spin text-brand" />
                        Running LangGraph + FastMCP tools...
                      </div>
                    ) : turn.error ? (
                      <div className="text-xs text-risk">
                        Error: {turn.error}
                      </div>
                    ) : turn.response ? (
                      <>
                        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                          <span className="font-semibold text-ink">Copilot</span>
                          {turn.response.tools_invoked.map((tool, i) => (
                            <span
                              key={`${tool}-${i}`}
                              className="px-1.5 py-0.5 rounded bg-surface border border-line font-mono text-muted"
                            >
                              {tool}
                            </span>
                          ))}
                          <span className="ml-auto font-mono text-muted tabular-nums">
                            {turn.response.latency_ms.toFixed(0)} ms
                          </span>
                        </div>
                        <div className="text-xs text-ink whitespace-pre-wrap leading-relaxed">
                          {turn.response.answer}
                        </div>
                        <div className="pt-1 flex items-center justify-between text-[11px] text-muted border-t border-line-subtle">
                          <span>
                            {selected
                              ? 'Inspecting audit trace on the right ->'
                              : 'Click to inspect MCP trace & SQL'}
                          </span>
                          <span>{turn.response.citations.length} citation(s)</span>
                        </div>
                      </>
                    ) : null}
                  </div>
                </div>
              );
            })
          )}
        </div>

        {/* Composer */}
        <div className="p-3.5 border-t border-line bg-panel space-y-2">
          {prefilledNotice && (
            <div className="flex items-center justify-between text-[11px] px-2.5 py-1 rounded bg-brand/10 border border-brand/30 text-brand">
              <span>Pre-filled from Control Tower — review or press Send to query the Copilot.</span>
              <button
                type="button"
                onClick={() => setPrefilledNotice(false)}
                className="underline cursor-pointer"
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
              disabled={chatMutation.isPending}
              className="flex-1 text-xs px-3 py-2.5 rounded-md bg-surface border border-line text-ink placeholder:text-muted focus:outline-none focus:border-brand"
            />
            <button
              type="submit"
              disabled={chatMutation.isPending || input.trim().length < 2}
              className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-md bg-brand text-brand-ink text-xs font-medium hover:opacity-90 disabled:opacity-40 cursor-pointer"
            >
              <Send className="w-3.5 h-3.5" />
              Send
            </button>
          </form>
        </div>
      </div>

      {/* Right: MCP Evidence & Audit Drawer */}
      <aside className="xl:col-span-4 bg-sidebar flex flex-col">
        <div className="px-4 pt-3 border-b border-line">
          <div className="flex items-center justify-between mb-2">
            <h3 className="text-xs font-semibold text-ink">MCP Evidence &amp; Audit Drawer</h3>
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
                  className={`pb-2 inline-flex items-center gap-1.5 border-b-2 transition-colors cursor-pointer ${
                    active
                      ? 'border-brand text-ink font-semibold'
                      : 'border-transparent text-muted hover:text-ink'
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  {t.label}
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex-1 p-4 space-y-3 overflow-y-auto text-xs">
          {!activeTurn?.response ? (
            <div className="p-3 rounded-md bg-panel border border-line text-muted">
              Send a message to inspect its MCP tool trace, sqlglot-verified SQL, and pgvector RAG citations.
            </div>
          ) : drawerTab === 'trace' ? (
            activeTurn.response.tool_trace.length === 0 ? (
              <div className="p-3 rounded-md bg-panel border border-line text-muted">
                No MCP tools were invoked for this turn.
              </div>
            ) : (
              activeTurn.response.tool_trace.map((item, idx) => (
                <div
                  key={`${item.tool_name}-${idx}`}
                  className="p-3 rounded-md bg-panel border border-line space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-semibold text-ink">
                      {idx + 1}. {item.tool_name}
                    </span>
                    <span
                      className={`px-1.5 py-0.5 rounded font-mono text-[11px] ${
                        item.status === 'ok'
                          ? 'text-ok bg-ok/15'
                          : 'text-risk bg-risk/15'
                      }`}
                    >
                      {item.status.toUpperCase()}
                    </span>
                  </div>
                  <p className="text-[11px] text-muted leading-relaxed">
                    {item.summary}
                  </p>
                </div>
              ))
            )
          ) : drawerTab === 'sql' ? (
            activeTurn.response.sql_executed ? (
              <div className="space-y-2.5">
                <div className="p-2.5 rounded-md bg-panel border border-line flex items-center gap-2 text-ok text-[11px]">
                  <ShieldCheck className="w-4 h-4 shrink-0" />
                  <span>Two-Layer Read-Only Guardrail verified (sqlglot AST + readonly_user)</span>
                </div>
                <pre className="p-3 rounded-md bg-surface border border-line font-mono text-[11px] text-ink overflow-x-auto leading-relaxed">
                  {activeTurn.response.sql_executed}
                </pre>
              </div>
            ) : (
              <div className="p-3 rounded-md bg-panel border border-line text-muted">
                No SQL query executed during this turn.
              </div>
            )
          ) : activeTurn.response.citations.length > 0 ? (
            activeTurn.response.citations.map((doc) => (
              <div
                key={doc}
                className="p-3 rounded-md bg-panel border border-line flex items-center justify-between gap-2"
              >
                <span className="font-mono text-brand truncate">{doc}</span>
                <span className="text-[11px] text-muted">pgvector RAG</span>
              </div>
            ))
          ) : (
            <div className="p-3 rounded-md bg-panel border border-line text-muted">
              No SLA/SOP documents cited during this turn.
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
