import type {
  AnalyzeResult,
  AuditEvent,
  ExecuteResult,
  ExecutionRecord,
  Health,
  Market,
  Portfolio,
  RiskProfile,
  VaultMindApi,
} from './types'

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: init?.body ? { 'Content-Type': 'application/json' } : undefined,
  })
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as { detail?: string; correlation_id?: string } | null
    const suffix = payload?.correlation_id ? ` (${payload.correlation_id})` : ''
    throw new ApiError(response.status, `${payload?.detail ?? `Request failed: ${response.status}`}${suffix}`)
  }
  return response.json() as Promise<T>
}

export function createApiClient(): VaultMindApi {
  return {
    health: () => request<Health>('/health'),
    portfolio: () => request<Portfolio>('/portfolio'),
    market: () => request<Market>('/market'),
    analyze: (body: { risk_profile: RiskProfile; objective: string }) =>
      request<AnalyzeResult>('/agent/analyze', { method: 'POST', body: JSON.stringify(body) }),
    execute: (body: {
      mode: 'simulate' | 'live'
      confirm_live_execution: boolean
      confirmed_decision_id?: string
    }) =>
      request<ExecuteResult>('/agent/execute', { method: 'POST', body: JSON.stringify(body) }),
    executions: () => request<ExecutionRecord[]>('/executions'),
    audit: () => request<AuditEvent[]>('/audit'),
  }
}

export const apiClient = createApiClient()
