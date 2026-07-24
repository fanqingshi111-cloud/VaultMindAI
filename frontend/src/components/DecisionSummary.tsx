import type { AnalyzeResult } from '../types'

export function DecisionSummary({
  analysis,
  onInspect,
}: {
  analysis: AnalyzeResult
  onInspect(): void
}) {
  const { decision, risk_preview: risk } = analysis
  return (
    <button type="button" className="decision-summary" onClick={onInspect}>
      <span className={`status-dot ${risk.allowed ? 'success' : 'blocked'}`} />
      <span><small>Agent decision</small><strong>{decision.action}</strong></span>
      <span><small>Amount</small><strong>{decision.amount} {decision.token}</strong></span>
      <span><small>Network</small><strong>Sepolia</strong></span>
      <span><small>Confidence</small><strong>{Math.round(decision.confidence * 100)}%</strong></span>
      <span className="summary-result">{risk.allowed ? 'Risk passed' : 'Blocked'}</span>
    </button>
  )
}
