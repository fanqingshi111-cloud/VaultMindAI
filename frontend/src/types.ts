export type RiskProfile = 'LOW' | 'MEDIUM' | 'HIGH'

export interface McpReadiness {
  required_tools: string[]
  ready: boolean
  missing_tools: string[]
  error: string | null
}

export type RestSimulationEndpoint = `/api/${'execute'}/transfer`
export const REST_SIMULATION_ENDPOINT: RestSimulationEndpoint = `/api/${'execute'}/transfer`

export interface SimulationReadiness {
  transport: 'keeperhub_rest'
  configured: boolean
  endpoint: RestSimulationEndpoint
}

export interface Health {
  status: 'ok'
  simulation: SimulationReadiness
  mcp: McpReadiness
  live_enabled: boolean
  decision_provider: string
  decision_model: string | null
}

export interface Portfolio {
  vault_id: string
  owner_label: string | null
  base_asset: string
  total_balance: string
  available_balance: string
  reserved_balance: string
  risk_profile: RiskProfile
}

export interface MarketOpportunity {
  name: string
  summary: string
  confidence: number
}

export interface Market {
  timestamp: string
  opportunities: MarketOpportunity[]
}

export interface Decision {
  id: string
  action: 'HOLD' | 'TRANSFER' | 'SUPPLY_TO_PROTOCOL' | 'WITHDRAW_FROM_PROTOCOL'
  amount: string
  token: string
  target: string
  target_address: string | null
  chain_id: number
  reason: string
  confidence: number
  requires_execution: boolean
}

export interface RiskCheck {
  name: string
  passed: boolean
  detail: string
}

export interface RiskEvaluation {
  decision_id: string
  allowed: boolean
  checks: RiskCheck[]
  blocked_reason: string | null
}

export interface CandidateAnalysis {
  candidate_id: 'conservative' | 'growth'
  label: string
  thesis: string
  recommended: boolean
  decision: Decision
  risk_preview: RiskEvaluation
}

export interface AnalyzeResult {
  decision: Decision
  risk_preview: RiskEvaluation
  candidates: CandidateAnalysis[]
}

export interface ExecutionReceipt {
  execution_id: string | null
  status: 'simulated' | 'pending' | 'running' | 'completed' | 'failed' | 'unknown'
  transaction_hash: string | null
  transaction_link: string | null
  gas_used_wei: string | null
  gas_estimate: string | null
  sender_address: string | null
  error: string | null
  retryable: boolean
  raw: {
    invocation?: {
      tool_name?: string
      arguments?: Record<string, unknown>
    }
  }
}

export interface ExecuteResult {
  outcome: 'blocked' | 'held' | 'simulated_only' | 'pending' | 'running' | 'completed' | 'failed' | 'unknown'
  decision: Decision
  risk_evaluation: RiskEvaluation
  execution_receipt: ExecutionReceipt | null
}

export interface ExecutionRecord {
  id: number
  decision_id: string
  transport: string
  tool_name: string
  tool_schema_hash: string
  execution_id: string | null
  transaction_hash: string | null
  transaction_link: string | null
  gas_used_wei: string | null
  gas_estimate: string | null
  sender_address: string | null
  status: string
  error: string | null
  retryable: boolean
  created_at: string
}

export interface AuditEvent {
  id: number
  event_type: string
  message: string
  decision_id: string | null
  correlation_id: string | null
  created_at: string
}

export interface VaultMindApi {
  health(): Promise<Health>
  portfolio(): Promise<Portfolio>
  market(): Promise<Market>
  analyze(body: { risk_profile: RiskProfile; objective: string }): Promise<AnalyzeResult>
  execute(body: {
    mode: 'simulate' | 'live'
    confirm_live_execution: boolean
    confirmed_decision_id?: string
  }): Promise<ExecuteResult>
  executions(): Promise<ExecutionRecord[]>
  audit(): Promise<AuditEvent[]>
}
