import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { APIError, apiClient } from '../api/client';

describe('apiClient HTTP contracts', () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    fetchMock.mockReset();
  });

  function mockJsonResponse(body: unknown, status = 200, statusText = 'OK') {
    fetchMock.mockResolvedValueOnce({
      ok: status >= 200 && status < 300,
      status,
      statusText,
      json: async () => body,
    });
  }

  it('calls GET endpoints without Content-Type header and with expected paths', async () => {
    mockJsonResponse({ status: 'ok', database_connected: true });
    await expect(apiClient.health(true)).resolves.toMatchObject({ status: 'ok' });
    expect(fetchMock).toHaveBeenLastCalledWith(
      '/health?check_db=true',
      expect.objectContaining({ headers: {} })
    );

    mockJsonResponse({ model_version: 'v1' });
    await apiClient.modelInfo();
    expect(fetchMock).toHaveBeenLastCalledWith('/api/v1/model/info', expect.any(Object));

    mockJsonResponse([]);
    await apiClient.listShipments(25);
    expect(fetchMock).toHaveBeenLastCalledWith('/api/v1/shipments?limit=25', expect.any(Object));

    mockJsonResponse([]);
    await apiClient.listCarriers();
    expect(fetchMock).toHaveBeenLastCalledWith('/api/v1/carriers', expect.any(Object));

    mockJsonResponse([]);
    await apiClient.listWarehouses();
    expect(fetchMock).toHaveBeenLastCalledWith('/api/v1/warehouses', expect.any(Object));
  });

  it('calls POST endpoints with JSON bodies for predict, simulate, and chat', async () => {
    mockJsonResponse({ delay_probability: 0.78, risk_tier: 'high', top_shap_factors: [] });
    await apiClient.predict({
      weight_kg: 1200,
      shipping_cost_usd: 2500,
      distance_km: 9800,
      weather_risk_index: 0.65,
      port_congestion_index: 0.85,
      supplier_reliability_score: 0.74,
      supplier_avg_lead_time_days: 14,
      supplier_tier: 'Tier-1',
      carrier_mode: 'Sea',
      carrier_base_cost_per_kg: 0.85,
      carrier_on_time_rate: 0.74,
      warehouse_capacity_utilization_pct: 91.6,
      order_month: 11,
    });
    expect(fetchMock).toHaveBeenLastCalledWith(
      '/api/v1/predict',
      expect.objectContaining({ method: 'POST' })
    );

    mockJsonResponse({ shipment_id: 'SHP-00055', cost_delta_usd: 4200 });
    await apiClient.simulate({ shipment_id: 'SHP-00055', new_mode: 'Air' });
    expect(fetchMock).toHaveBeenLastCalledWith(
      '/api/v1/simulate',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ shipment_id: 'SHP-00055', new_mode: 'Air' }),
      })
    );

    mockJsonResponse({ answer: 'Grounded reply', tools_invoked: [] });
    await apiClient.chat({ message: 'Top delayed suppliers?' });
    expect(fetchMock).toHaveBeenLastCalledWith(
      '/api/v1/chat',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ message: 'Top delayed suppliers?' }),
      })
    );
  });

  it('throws APIError with JSON detail on HTTP failure', async () => {
    mockJsonResponse({ detail: 'Shipment not found' }, 404, 'Not Found');
    await expect(
      apiClient.simulate({ shipment_id: 'SHP-99999', new_mode: 'Air' })
    ).rejects.toMatchObject({
      name: 'APIError',
      status: 404,
      message: '404 Shipment not found',
    });
  });

  it('formats FastAPI 422 array validation details cleanly', async () => {
    mockJsonResponse(
      { detail: [{ loc: ['body', 'message'], msg: 'String should have at least 2 characters' }] },
      422,
      'Unprocessable Entity'
    );
    await expect(apiClient.chat({ message: 'a' })).rejects.toMatchObject({
      name: 'APIError',
      status: 422,
      message: '422 String should have at least 2 characters',
    });
  });

  it('falls back to statusText when error response is not JSON', async () => {
    fetchMock.mockResolvedValueOnce({
      ok: false,
      status: 502,
      statusText: 'Bad Gateway',
      json: async () => {
        throw new Error('invalid json');
      },
    });
    await expect(apiClient.health()).rejects.toBeInstanceOf(APIError);
  });
});
