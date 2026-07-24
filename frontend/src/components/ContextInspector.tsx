import type {
  AnalyzeResult,
  AuditEvent,
  ExecuteResult,
  ExecutionRecord,
  Health,
  Market,
  Portfolio,
} from '../types'

export type InspectorTab = 'context' | 'decision' | 'execution' | 'audit'

export interface ContextInspectorProps {
  activeTab: InspectorTab
  onTabChange(tab: InspectorTab): void
  health: Health | null
  portfolio: Portfolio | null
  market: Market | null
  analysis: AnalyzeResult | null
  result: ExecuteResult | null
  executions: ExecutionRecord[]
  events: AuditEvent[]
  selectedDecisionId?: string
}

const tabs: { id: InspectorTab; label: string }[] = [
  { id: 'context', label: 'Context' },
  { id: 'decision', label: 'Decision' },
  { id: 'execution', label: 'Execution' },
  { id: 'audit', label: 'Audit' },
]

export function ContextInspector(props: ContextInspectorProps) {
  const relevantExecutions = props.executions.filter(
    (row) => row.decision_id === props.selectedDecisionId,
  )
  const relevantEvents = props.events.filter(
    (event) => !props.selectedDecisionId || event.decision_id === props.selectedDecisionId,
  )
  return (
    <section className="context-inspector">
      <div className="inspector-tabs" role="tablist" aria-label="Task inspector">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={props.activeTab === tab.id}
            onClick={() => props.onTabChange(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </div>
      <div className="inspector-content" role="tabpanel">
        {props.activeTab === 'context' && (
          <dl className="detail-list">
            <div><dt>Available</dt><dd>{props.portfolio ? `${props.portfolio.available_balance} ${props.portfolio.base_asset}` : '—'}</dd></div>
            <div><dt>Reserved</dt><dd>{props.portfolio ? `${props.portfolio.reserved_balance} ${props.portfolio.base_asset}` : '—'}</dd></div>
            <div><dt>Risk profile</dt><dd>{props.portfolio?.risk_profile ?? '—'}</dd></div>
            <div><dt>REST simulation</dt><dd>{props.health?.simulation.configured ? 'Ready' : 'Unavailable'}</dd></div>
            <div><dt>KeeperHub MCP</dt><dd>{props.health?.mcp.ready ? 'Ready' : 'Unavailable'}</dd></div>
            <div><dt>Market signals</dt><dd>{props.market?.opportunities.length ?? 0}</dd></div>
          </dl>
        )}
        {props.activeTab === 'decision' && (
          props.analysis ? (
            <>
              <dl className="detail-list">
                <div><dt>Decision ID</dt><dd className="mono">{props.analysis.decision.id}</dd></div>
                <div><dt>Action</dt><dd>{props.analysis.decision.action}</dd></div>
                <div><dt>Recipient</dt><dd className="mono break-all">{props.analysis.decision.target_address ?? 'None'}</dd></div>
                <div><dt>Reason</dt><dd>{props.analysis.decision.reason}</dd></div>
              </dl>
              <ul className="risk-list">
                {props.analysis.risk_preview.checks.map((check) => (
                  <li key={check.name}><strong>{check.passed ? 'Pass' : 'Fail'}</strong><span>{check.name}</span><small>{check.detail}</small></li>
                ))}
              </ul>
            </>
          ) : <p className="empty">No analyzed decision</p>
        )}
        {props.activeTab === 'execution' && (
          relevantExecutions.length ? relevantExecutions.map((row) => (
            <article className="evidence-row" key={row.id}>
              <strong>{row.transport === 'keeperhub_rest' ? 'KeeperHub REST simulation' : row.tool_name === 'execute_transfer' ? 'KeeperHub MCP submission' : 'KeeperHub MCP status'}</strong>
              <span>{row.status}</span>
              {row.gas_estimate && <small>Gas estimate: {row.gas_estimate}</small>}
              {row.transaction_link && <a href={row.transaction_link} target="_blank" rel="noreferrer">Open Sepolia transaction</a>}
            </article>
          )) : <p className="empty">No execution evidence</p>
        )}
        {props.activeTab === 'audit' && (
          relevantEvents.length ? <ol className="audit-list">{relevantEvents.map((event) => (
            <li key={event.id}><time dateTime={event.created_at}>{new Date(event.created_at).toLocaleTimeString()}</time><strong>{event.event_type}</strong><p>{event.message}</p></li>
          ))}</ol> : <p className="empty">No audit events</p>
        )}
      </div>
    </section>
  )
}
