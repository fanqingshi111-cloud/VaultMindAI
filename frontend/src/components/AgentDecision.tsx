import type { AnalyzeResult } from '../types'

interface Props {
  analysis: AnalyzeResult | null
}

export function AgentDecision({ analysis }: Props) {
  const decision = analysis?.decision
  const risk = analysis?.risk_preview
  return (
    <section className="panel decision-panel" aria-labelledby="decision-title">
      <div className="panel-heading">
        <div>
          <p className="eyebrow">Policy output</p>
          <h2 id="decision-title">Agent decision</h2>
        </div>
        {risk && <span className={`status ${risk.allowed ? 'ok' : 'blocked'}`}>{risk.allowed ? 'Risk allowed' : 'Blocked'}</span>}
      </div>
      {!decision ? (
        <p className="empty">Run analysis to produce an auditable decision.</p>
      ) : (
        <>
          <div className="decision-action">{decision.action}</div>
          <dl className="detail-grid">
            <div className="wide"><dt>Decision ID</dt><dd className="mono break-all">{decision.id}</dd></div>
            <div><dt>Amount</dt><dd>{decision.amount} {decision.token}</dd></div>
            <div><dt>Chain</dt><dd>{decision.chain_id === 11155111 ? 'Sepolia · 11155111' : decision.chain_id}</dd></div>
            <div className="wide"><dt>Recipient</dt><dd className="mono break-all">{decision.target_address ?? 'None'}</dd></div>
            <div className="wide"><dt>Reason</dt><dd>{decision.reason}</dd></div>
          </dl>
          {risk?.blocked_reason && <p className="alert">{risk.blocked_reason}</p>}
          <ul className="checks">
            {risk?.checks.map((check) => (
              <li key={check.name}><span>{check.passed ? 'PASS' : 'FAIL'}</span>{check.name}: {check.detail}</li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}
