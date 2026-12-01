import type {
  DashboardStats,
  HealthStatus,
  PurchaseOrder,
  RulesConfig,
  RunDetail,
  RunSummary,
  SampleInvoice,
  Vendor,
} from '../types/invoice';

const API_BASE = '/api';

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${API_BASE}${url}`, init);
  if (!resp.ok) {
    let detail = `Request failed with status ${resp.status}`;
    try {
      const body = await resp.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  getHealth: () => requestJson<HealthStatus>('/health'),
  getDashboard: () => requestJson<DashboardStats>('/dashboard'),
  getRuns: (params?: { decision?: string; status?: string; search?: string }) => {
    const qs = new URLSearchParams();
    if (params?.decision && params.decision !== 'ALL') qs.set('decision', params.decision);
    if (params?.status && params.status !== 'ALL') qs.set('status', params.status);
    if (params?.search?.trim()) qs.set('search', params.search.trim());
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return requestJson<RunSummary[]>(`/runs${suffix}`);
  },
  getRunDetail: (runId: string) => requestJson<RunDetail>(`/runs/${runId}`),
  uploadInvoice: (file: File, llmProvider?: string) => {
    const fd = new FormData();
    fd.append('file', file);
    if (llmProvider) fd.append('llm_provider', llmProvider);
    return requestJson<RunDetail>('/runs/upload', { method: 'POST', body: fd });
  },
  runDemoInvoice: (sampleKey: string, llmProvider?: string) => {
    const qs = llmProvider ? `?llm_provider=${encodeURIComponent(llmProvider)}` : '';
    return requestJson<RunDetail>(`/runs/demo/${sampleKey}${qs}`, { method: 'POST' });
  },
  getSamples: () => requestJson<SampleInvoice[]>('/samples'),
  getVendors: () => requestJson<Vendor[]>('/vendors'),
  getPurchaseOrders: () => requestJson<PurchaseOrder[]>('/purchase-orders'),
  getRules: () => requestJson<RulesConfig>('/rules'),
  resetDemo: () => requestJson<{ status: string }>('/demo/reset', { method: 'POST' }),
  getRunPdfUrl: (runId: string) => `${API_BASE}/runs/${runId}/pdf`,
  subscribeRunEvents: (
    runId: string,
    onUpdate: (detail: RunDetail) => void,
    onError?: () => void
  ): (() => void) => {
    const source = new EventSource(`${API_BASE}/runs/${runId}/events`);
    const handle = (evt: MessageEvent) => {
      try {
        const parsed = JSON.parse(evt.data) as RunDetail;
        onUpdate(parsed);
      } catch {
        // ignore parse errors
      }
    };
    source.addEventListener('snapshot', handle);
    source.addEventListener('run_started', handle);
    source.addEventListener('stage_update', handle);
    source.addEventListener('run_completed', (evt) => {
      handle(evt as MessageEvent);
      source.close();
    });
    source.addEventListener('run_failed', (evt) => {
      handle(evt as MessageEvent);
      source.close();
    });
    source.onerror = () => {
      if (onError) onError();
      source.close();
    };
    return () => source.close();
  },
};
