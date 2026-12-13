import type {
  Carrier,
  ChatRequest,
  ChatResponse,
  CreateProposalInput,
  DecideProposalInput,
  DelayPrediction,
  HealthResponse,
  ModelInfoResponse,
  ProposalStatus,
  RerouteProposal,
  ShipmentFeatures,
  ShipmentSummary,
  SimulateScenarioInput,
  SimulationResult,
  WarehouseSummary,
} from './types';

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
};
