import { useRef, type KeyboardEvent } from 'react'

import type {
  AnalyzeResult,
  AuditEvent,
  ExecuteResult,
  ExecutionRecord,
  Health,
  Market,
  Portfolio,
} from '../types'
import { TransactionReceipt } from './TransactionReceipt'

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

function evidenceLabel(row: ExecutionRecord) {
  if (
    row.transport === 'keeperhub_rest'
    && row.tool_name === 'execute_transfer_simulation'
  ) {
    return 'KeeperHub REST simulation'
  }
  if (row.transport === 'mcp' && row.tool_name === 'execute_transfer') {
    return 'KeeperHub MCP submission'
  }
  if (row.transport === 'mcp' && row.tool_name === 'get_direct_execution_status') {
    return 'KeeperHub MCP status'
  }
  return 'Unknown execution evidence'
}

export function ContextInspector(props: ContextInspectorProps) {
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([])
  const relevantAnalysis = props.analysis && (
    !props.selectedDecisionId || props.analysis.decision.id === props.selectedDecisionId
  ) ? props.analysis : null
  const relevantResult = props.result && (
    !props.selectedDecisionId || props.result.decision.id === props.selectedDecisionId
  ) ? props.result : null
  const relevantReceipt = relevantResult?.execution_receipt ?? null
  const relevantExecutions = props.executions.filter(
    (row) => row.decision_id === props.selectedDecisionId,
  )
  const relevantEvents = props.events.filter(
    (event) => !props.selectedDecisionId || event.decision_id === props.selectedDecisionId,
  )

  function handleTabKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    let nextIndex: number | undefined
    if (event.key === 'ArrowRight') nextIndex = (index + 1) % tabs.length
    if (event.key === 'ArrowLeft') nextIndex = (index - 1 + tabs.length) % tabs.length
    if (event.key === 'Home') nextIndex = 0
    if (event.key === 'End') nextIndex = tabs.length - 1
    if (nextIndex === undefined) return

    event.preventDefault()
    tabRefs.current[nextIndex]?.focus()
    props.onTabChange(tabs[nextIndex].id)
  }

  return (
    <section className="context-inspector">
      <div className="inspector-tabs" role="tablist" aria-label="Task inspector">
        {tabs.map((tab, index) => (
          <button
            key={tab.id}
            id={`inspector-tab-${tab.id}`}
            type="button"
            role="tab"
            aria-selected={props.activeTab === tab.id}
            aria-controls={`inspector-panel-${tab.id}`}
            tabIndex={props.activeTab === tab.id ? 0 : -1}
            ref={(element) => {
              tabRefs.current[index] = element
            }}
            onClick={() => props.onTabChange(tab.id)}
            onKeyDown={(event) => handleTabKeyDown(event, index)}
          >
            {tab.label}
          </button>
        ))}
      </div>
      <div
        className="inspector-content"
        id="inspector-panel-context"
        role="tabpanel"
        aria-labelledby="inspector-tab-context"
        hidden={props.activeTab !== 'context'}
      >
        <dl className="detail-list">
          <div><dt>Available</dt><dd>{props.portfolio ? `${props.portfolio.available_balance} ${props.portfolio.base_asset}` : '—'}</dd></div>
          <div><dt>Reserved</dt><dd>{props.portfolio ? `${props.portfolio.reserved_balance} ${props.portfolio.base_asset}` : '—'}</dd></div>
          <div><dt>Risk profile</dt><dd>{props.portfolio?.risk_profile ?? '—'}</dd></div>
          <div><dt>REST simulation</dt><dd>{props.health?.simulation.configured ? 'Ready' : 'Unavailable'}</dd></div>
          <div><dt>KeeperHub MCP</dt><dd>{props.health?.mcp.ready ? 'Ready' : 'Unavailable'}</dd></div>
          <div><dt>Market signals</dt><dd>{props.market?.opportunities.length ?? 0}</dd></div>
        </dl>
      </div>
      <div
        className="inspector-content"
        id="inspector-panel-decision"
        role="tabpanel"
        aria-labelledby="inspector-tab-decision"
        hidden={props.activeTab !== 'decision'}
      >
        {relevantAnalysis ? (
          <>
            <dl className="detail-list">
              <div><dt>Decision ID</dt><dd className="mono">{relevantAnalysis.decision.id}</dd></div>
              <div><dt>Action</dt><dd>{relevantAnalysis.decision.action}</dd></div>
              <div><dt>Recipient</dt><dd className="mono break-all">{relevantAnalysis.decision.target_address ?? 'None'}</dd></div>
              <div><dt>Reason</dt><dd>{relevantAnalysis.decision.reason}</dd></div>
            </dl>
            <ul className="risk-list">
              {relevantAnalysis.risk_preview.checks.map((check) => (
                <li key={check.name}><strong>{check.passed ? 'Pass' : 'Fail'}</strong><span>{check.name}</span><small>{check.detail}</small></li>
              ))}
            </ul>
          </>
        ) : <p className="empty">{props.selectedDecisionId ? 'No decision evidence for selected task' : 'No analyzed decision'}</p>}
      </div>
      <div
        className="inspector-content"
        id="inspector-panel-execution"
        role="tabpanel"
        aria-labelledby="inspector-tab-execution"
        hidden={props.activeTab !== 'execution'}
      >
        {relevantExecutions.map((row) => (
          <article className="evidence-row" key={row.id}>
            <strong>{evidenceLabel(row)}</strong>
            <span>{row.status}</span>
            {row.gas_estimate && <small>Gas estimate: {row.gas_estimate}</small>}
            {row.transaction_link && <a href={row.transaction_link} target="_blank" rel="noreferrer">Open Sepolia transaction</a>}
          </article>
        ))}
        {relevantReceipt && <TransactionReceipt receipt={relevantReceipt} />}
        {!relevantExecutions.length && !relevantReceipt && (
          <p className="empty">No execution evidence</p>
        )}
      </div>
      <div
        className="inspector-content"
        id="inspector-panel-audit"
        role="tabpanel"
        aria-labelledby="inspector-tab-audit"
        hidden={props.activeTab !== 'audit'}
      >
        {relevantEvents.length ? <ol className="audit-list">{relevantEvents.map((event) => (
          <li key={event.id}><time dateTime={event.created_at}>{new Date(event.created_at).toLocaleTimeString()}</time><strong>{event.event_type}</strong><p>{event.message}</p></li>
        ))}</ol> : <p className="empty">No audit events</p>}
      </div>
    </section>
  )
}
