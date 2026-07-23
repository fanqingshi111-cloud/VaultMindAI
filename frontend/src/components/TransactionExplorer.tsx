import type { ExecuteResult, ExecutionRecord } from '../types'

interface Props {
  result: ExecuteResult | null
  executions: ExecutionRecord[]
  decisionId?: string
}

const value = (input: string | null | undefined) => input || '—'
const operationLabel: Record<string, string> = {
  execute_transfer_simulation: 'KeeperHub REST Dry-Run',
  execute_transfer: 'KeeperHub MCP Live Submission',
  get_direct_execution_status: 'KeeperHub MCP Status',
}

export function TransactionExplorer({ result, executions, decisionId }: Props) {
  const relevantDecisionId = result?.decision.id ?? decisionId ?? executions[0]?.decision_id
  const persisted = executions
    .filter(
      (execution) =>
        execution.decision_id === relevantDecisionId
        && operationLabel[execution.tool_name] !== undefined,
    )
    .sort((left, right) => right.created_at.localeCompare(left.created_at) || right.id - left.id)
  const simulationPassed =
    result?.outcome === 'simulated_only'
    || result?.outcome === 'pending'
    || result?.outcome === 'running'
    || result?.outcome === 'completed'
    || result?.execution_receipt?.status === 'simulated'
    || persisted.some(
      (execution) =>
        execution.status === 'simulated',
    )
  return (
    <section className="panel explorer" aria-labelledby="explorer-title">
      <div className="panel-heading">
        <div>
          <p className="eyebrow">KeeperHub evidence</p>
          <h2 id="explorer-title">Transaction explorer</h2>
        </div>
        <span className="status neutral">{result?.outcome ?? persisted[0]?.status ?? 'No execution'}</span>
      </div>
      {persisted.length === 0 ? (
        <p className="empty">No relevant execution evidence.</p>
      ) : persisted.map((execution) => (
        <dl className="evidence-grid" key={execution.id}>
          <div><dt>Transport</dt><dd>{execution.transport}</dd></div>
          <div><dt>Operation</dt><dd>{operationLabel[execution.tool_name]}</dd></div>
          {execution.transport === 'keeperhub_rest' ? (
            <>
              <div><dt>Simulation</dt><dd>{execution.status === 'simulated' && simulationPassed ? 'Passed' : execution.status}</dd></div>
              <div><dt>Gas estimate (wei)</dt><dd>{value(execution.gas_estimate)}</dd></div>
              <div className="wide"><dt>Sender address</dt><dd className="mono break-all">{value(execution.sender_address)}</dd></div>
            </>
          ) : (
            <>
              <div><dt>Execution ID</dt><dd className="mono">{value(execution.execution_id)}</dd></div>
              <div className="wide"><dt>Transaction hash</dt><dd className="mono break-all">{value(execution.transaction_hash)}</dd></div>
              <div className="wide"><dt>Transaction link</dt><dd>{execution.transaction_link ? <a href={execution.transaction_link} target="_blank" rel="noreferrer">Open explorer record</a> : '—'}</dd></div>
            </>
          )}
          <div><dt>Status</dt><dd>{execution.status}</dd></div>
          <div><dt>Retry eligible</dt><dd>{execution.retryable ? 'Yes' : 'No'}</dd></div>
          <div className="wide"><dt>Error</dt><dd>{value(execution.error)}</dd></div>
        </dl>
      ))}
    </section>
  )
}
