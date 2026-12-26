import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '../api/client';
import { CopilotView } from '../components/copilot/CopilotView';

function renderWithQuery(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

describe('CopilotView & MCP Audit Drawer', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('executes a prompt and populates Tool Trace, Read-Only SQL, and RAG Citations tabs', async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, 'chat').mockResolvedValueOnce({
      answer: 'Shenzhen Volta Components carries a 2.0% daily late penalty after 48h.',
      tools_invoked: ['query_supply_chain_sql', 'search_supply_chain_docs'],
      tool_trace: [
        {
          tool_name: 'query_supply_chain_sql',
          arguments: { sql: 'SELECT * FROM shipments LIMIT 5' },
          status: 'ok',
          summary: 'Returned 5 delayed shipments.',
        },
        {
          tool_name: 'search_supply_chain_docs',
          arguments: { query: 'Shenzhen Volta SLA penalty' },
          status: 'ok',
          summary: 'Matched sla_shenzhen_volta.md (score 0.94).',
        },
      ],
      sql_executed: 'SELECT shipment_id FROM shipments WHERE is_delayed = TRUE LIMIT 5;',
      citations: ['sla_shenzhen_volta.md', 'playbook_port_congestion.md'],
      latency_ms: 412.4,
    });

    renderWithQuery(<CopilotView />);

    await user.click(
      screen.getByRole('button', {
        name: /What is the late delivery penalty clause/i,
      })
    );

    await waitFor(() => {
      expect(
        screen.getByText(/2\.0% daily late penalty after 48h/i)
      ).toBeInTheDocument();
    });

    // Tool Trace tab (default)
    expect(screen.getByText(/1\. query_supply_chain_sql/i)).toBeInTheDocument();
    expect(screen.getByText(/Returned 5 delayed shipments/i)).toBeInTheDocument();

    // Switch to Read-Only SQL tab
    await user.click(screen.getByRole('button', { name: /Read-Only SQL/i }));
    expect(
      screen.getByText(/SELECT shipment_id FROM shipments WHERE is_delayed = TRUE LIMIT 5;/i)
    ).toBeInTheDocument();

    // Switch to RAG Citations tab
    await user.click(screen.getByRole('button', { name: /RAG Citations/i }));
    expect(screen.getByText('sla_shenzhen_volta.md')).toBeInTheDocument();
    expect(screen.getByText('playbook_port_congestion.md')).toBeInTheDocument();
  });

  it('pre-fills the composer when initialPrompt is supplied from Control Tower', async () => {
    const onConsume = vi.fn();
    renderWithQuery(
      <CopilotView
        initialPrompt="Analyze shipment SHP-00055 SLA and port congestion actions"
        onConsumeInitialPrompt={onConsume}
      />
    );

    const input = screen.getByPlaceholderText(/Ask SQL analytics/i) as HTMLInputElement;
    expect(input.value).toBe('Analyze shipment SHP-00055 SLA and port congestion actions');
    expect(screen.getByText(/Pre-filled from Control Tower/i)).toBeInTheDocument();
    expect(onConsume).toHaveBeenCalledTimes(1);
  });

  it('ignores Enter submission for 1-character inputs (< min_length=2)', async () => {
    const user = userEvent.setup();
    const chatSpy = vi.spyOn(apiClient, 'chat');
    renderWithQuery(<CopilotView />);

    const input = screen.getByPlaceholderText(/Ask SQL analytics/i);
    await user.type(input, 'a{Enter}');
    expect(chatSpy).not.toHaveBeenCalled();
  });

  it('streams live tool_result, token, and done SSE events when enableStreaming is true', async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, 'chatStream').mockImplementationOnce(async (_payload, handlers) => {
      handlers.onStatus?.({ stage: 'calling_tools', message: 'Executing query_supply_chain_sql...' });
      handlers.onToolResult?.({
        tool: {
          tool_name: 'query_supply_chain_sql',
          arguments: { sql: 'SELECT shipment_id FROM shipments LIMIT 2' },
          status: 'ok',
          summary: 'Returned 2 row(s).',
        },
        sql_executed: 'SELECT shipment_id FROM shipments LIMIT 2;',
        citations: ['playbook_port_congestion.md'],
      });
      handlers.onToken?.('Streamed answer ');
      handlers.onToken?.('for delayed shipments.');
      const finalResp = {
        answer: 'Streamed answer for delayed shipments.',
        tools_invoked: ['query_supply_chain_sql'],
        tool_trace: [
          {
            tool_name: 'query_supply_chain_sql',
            arguments: { sql: 'SELECT shipment_id FROM shipments LIMIT 2' },
            status: 'ok' as const,
            summary: 'Returned 2 row(s).',
          },
        ],
        sql_executed: 'SELECT shipment_id FROM shipments LIMIT 2;',
        citations: ['playbook_port_congestion.md'],
        latency_ms: 195,
      };
      handlers.onDone?.(finalResp);
      return finalResp;
    });

    renderWithQuery(<CopilotView enableStreaming compact />);

    await user.click(
      screen.getByRole('button', { name: /Which top 3 suppliers/i })
    );

    await waitFor(() => {
      expect(
        screen.getByText(/Streamed answer for delayed shipments\./i)
      ).toBeInTheDocument();
    });

    expect(screen.getByText(/1\. query_supply_chain_sql/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Read-Only SQL/i }));
    expect(
      screen.getByText(/SELECT shipment_id FROM shipments LIMIT 2;/i)
    ).toBeInTheDocument();
  });

  it('displays an explicit Demo Mode banner only when llmModel is deterministic-demo', () => {
    const { rerender } = renderWithQuery(
      <CopilotView llmModel="deterministic-demo" />
    );
    expect(
      screen.getByText(/Deterministic Tool Router \(Demo Mode\)/i)
    ).toBeInTheDocument();

    rerender(
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <CopilotView llmModel="qwen2.5:7b" />
      </QueryClientProvider>
    );
    expect(
      screen.queryByText(/Deterministic Tool Router \(Demo Mode\)/i)
    ).not.toBeInTheDocument();
  });
});
