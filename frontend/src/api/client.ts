import type {
  Carrier,
  ChatRequest,
  ChatResponse,
  CreateProposalInput,
  DecideProposalInput,
  DelayPrediction,
  DisruptionState,
  HealthResponse,
  LiveSignalsSnapshot,
  ModelHealthResponse,
  ModelInfoResponse,
  ProposalStatus,
  RerouteProposal,
  ShipmentFeatures,
  ShipmentSummary,
  SignalSource,
  SimulateScenarioInput,
  SimulationResult,
  ToolTraceItem,
  WarehouseSummary,
} from './types';

export interface ChatStreamHandlers {
  onStatus?: (data: { stage: string; message?: string; tools?: string[] }) => void;
  onToolResult?: (data: {
    tool: ToolTraceItem;
    sql_executed: string | null;
    citations: string[];
  }) => void;
  onToken?: (text: string) => void;
  onDone?: (response: ChatResponse) => void;
  onError?: (detail: string) => void;
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '');

export class APIError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'APIError';
    this.status = status;
  }
}

function formatErrorDetail(detail: unknown): string | null {
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const msgs = detail
      .map((item) => {
        if (typeof item === 'string') return item;
        if (item && typeof item === 'object' && 'msg' in item) {
          return String((item as { msg: unknown }).msg);
        }
        return null;
      })
      .filter((m): m is string => Boolean(m));
    if (msgs.length > 0) return msgs.join('; ');
  }
  return null;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const { headers, ...rest } = init ?? {};
  const mergedHeaders: HeadersInit = {
    ...(rest.body !== undefined ? { 'Content-Type': 'application/json' } : {}),
    ...(headers ?? {}),
  };

  const res = await fetch(`${API_BASE}${path}`, {
    ...rest,
    headers: mergedHeaders,
  });

  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: unknown };
      const parsed = formatErrorDetail(body?.detail);
      if (parsed) detail = parsed;
    } catch {
      // Fallback to status text when response is not JSON.
    }
    throw new APIError(`${res.status} ${detail}`, res.status);
  }

  return (await res.json()) as T;
}

export const apiClient = {
  health(checkDb = true): Promise<HealthResponse> {
    return request<HealthResponse>(`/health?check_db=${String(checkDb)}`);
  },
  modelInfo(): Promise<ModelInfoResponse> {
    return request<ModelInfoResponse>('/api/v1/model/info');
  },
  listShipments(limit = 60): Promise<ShipmentSummary[]> {
    return request<ShipmentSummary[]>(`/api/v1/shipments?limit=${limit}`);
  },
  listCarriers(): Promise<Carrier[]> {
    return request<Carrier[]>('/api/v1/carriers');
  },
  listWarehouses(): Promise<WarehouseSummary[]> {
    return request<WarehouseSummary[]>('/api/v1/warehouses');
  },
  predict(features: ShipmentFeatures): Promise<DelayPrediction> {
    return request<DelayPrediction>('/api/v1/predict', {
      method: 'POST',
      body: JSON.stringify(features),
    });
  },
  simulate(payload: SimulateScenarioInput): Promise<SimulationResult> {
    return request<SimulationResult>('/api/v1/simulate', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  chat(payload: ChatRequest): Promise<ChatResponse> {
    return request<ChatResponse>('/api/v1/chat', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  async chatStream(
    payload: ChatRequest,
    handlers: ChatStreamHandlers,
    signal?: AbortSignal
  ): Promise<ChatResponse | null> {
    const res = await fetch(`${API_BASE}/api/v1/chat/stream`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal,
    });

    if (!res.ok) {
      let detail = res.statusText;
      try {
        const body = (await res.json()) as { detail?: unknown };
        const parsed = formatErrorDetail(body?.detail);
        if (parsed) detail = parsed;
      } catch {
        // Fallback to status text
      }
      throw new APIError(`${res.status} ${detail}`, res.status);
    }

    if (!res.body) {
      const fallback = await this.chat(payload);
      handlers.onDone?.(fallback);
      return fallback;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let finalResponse: ChatResponse | null = null;

    const processBlock = (block: string) => {
      let eventName = '';
      const dataLines: string[] = [];
      for (const rawLine of block.split(/\r?\n/)) {
        if (rawLine.startsWith('event:')) {
          eventName = rawLine.slice(6).trim();
        } else if (rawLine.startsWith('data:')) {
          dataLines.push(rawLine.slice(5).trim());
        }
      }
      if (!eventName || dataLines.length === 0) return;
      const parsed = JSON.parse(dataLines.join('\n')) as Record<string, unknown>;
      if (eventName === 'status') {
        handlers.onStatus?.(
          parsed as { stage: string; message?: string; tools?: string[] }
        );
      } else if (eventName === 'tool_result') {
        handlers.onToolResult?.(
          parsed as {
            tool: ToolTraceItem;
            sql_executed: string | null;
            citations: string[];
          }
        );
      } else if (eventName === 'token') {
        handlers.onToken?.(String(parsed.text ?? ''));
      } else if (eventName === 'done') {
        finalResponse = parsed as unknown as ChatResponse;
        handlers.onDone?.(finalResponse);
      } else if (eventName === 'error') {
        handlers.onError?.(String(parsed.detail ?? 'Streaming error'));
      }
    };

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split(/\r?\n\r?\n/);
      buffer = parts.pop() ?? '';
      for (const part of parts) {
        if (part.trim()) processBlock(part);
      }
    }
    if (buffer.trim()) {
      processBlock(buffer);
    }

    return finalResponse;
  },
  listProposals(status?: ProposalStatus, limit = 50): Promise<RerouteProposal[]> {
    const params = new URLSearchParams({ limit: String(limit) });
    if (status) params.set('status', status);
    return request<RerouteProposal[]>(`/api/v1/proposals?${params.toString()}`);
  },
  createProposal(payload: CreateProposalInput): Promise<RerouteProposal> {
    return request<RerouteProposal>('/api/v1/proposals', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  decideProposal(
    proposalId: string,
    payload: DecideProposalInput
  ): Promise<RerouteProposal> {
    return request<RerouteProposal>(
      `/api/v1/proposals/${encodeURIComponent(proposalId)}`,
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      }
    );
  },
  modelHealth(): Promise<ModelHealthResponse> {
    return request<ModelHealthResponse>('/api/v1/model/health');
  },
  getDisruptions(): Promise<DisruptionState> {
    return request<DisruptionState>('/api/v1/disruptions');
  },
  applyDisruption(presetId: string): Promise<DisruptionState> {
    return request<DisruptionState>('/api/v1/disruptions/apply', {
      method: 'POST',
      body: JSON.stringify({ preset_id: presetId }),
    });
  },
  resetDisruption(): Promise<DisruptionState> {
    return request<DisruptionState>('/api/v1/disruptions/reset', {
      method: 'POST',
    });
  },
  getLiveSignals(source?: SignalSource): Promise<LiveSignalsSnapshot> {
    const query = source ? `?source=${encodeURIComponent(source)}` : '';
    return request<LiveSignalsSnapshot>(`/api/v1/signals/live${query}`);
  },
};
