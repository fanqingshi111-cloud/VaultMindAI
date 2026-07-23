import type { ExecuteResult, ExecutionRecord } from '../types'

interface Props {
  result: ExecuteResult | null
  executions: ExecutionRecord[]
}

const value = (input: string | null | undefined) => input || '—'

export function TransactionExplorer({ result, executions }: Props) {
  const persisted = executions[0]
  const receipt = result?.execution_receipt
  const toolName = persisted?.tool_name ?? receipt?.raw.invocation?.tool_name
  const relevantDecisionId = result?.decision.id ?? persisted?.decision_id
  const simulationPassed =
    result?.outcome === 'simulated_only'
    || result?.outcome === 'pending'
    || result?.outcome === 'running'
    || result?.outcome === 'completed'
    || receipt?.status === 'simulated'
    || executions.some(
      (execution) =>
        execution.decision_id === relevantDecisionId
        && execution.status === 'simulated',
    )
  return (
    <section className="panel explorer" aria-labelledby="explorer-title">
      <div className="panel-heading">
        <div>
          <p className="eyebrow">KeeperHub evidence</p>
          <h2 id="explorer-title">Transaction explorer</h2>
        </div>
        <span className="status neutral">{result?.outcome ?? persisted?.status ?? 'No execution'}</span>
      </div>
      <dl className="evidence-grid">
        <div><dt>Transport</dt><dd>{value(persisted?.transport)}</dd></div>
        <div><dt>Tool name</dt><dd>{value(toolName)}</dd></div>
        <div className="wide"><dt>Tool schema hash</dt><dd className="mono break-all">{value(persisted?.tool_schema_hash)}</dd></div>
        <div><dt>Simulation</dt><dd>{simulationPassed ? 'Passed' : '—'}</dd></div>
        <div><dt>Execution ID</dt><dd className="mono">{value(receipt?.execution_id ?? persisted?.execution_id)}</dd></div>
        <div className="wide"><dt>Transaction hash</dt><dd className="mono break-all">{value(receipt?.transaction_hash ?? persisted?.transaction_hash)}</dd></div>
        <div><dt>Gas used (wei)</dt><dd>{value(receipt?.gas_used_wei ?? persisted?.gas_used_wei)}</dd></div>
        <div><dt>Retry eligible</dt><dd>{receipt?.retryable ?? persisted?.retryable ? 'Yes' : 'No'}</dd></div>
        <div className="wide"><dt>Transaction link</dt><dd>{(receipt?.transaction_link ?? persisted?.transaction_link) ? <a href={(receipt?.transaction_link ?? persisted?.transaction_link)!} target="_blank" rel="noreferrer">Open explorer record</a> : '—'}</dd></div>
        <div className="wide"><dt>Error</dt><dd>{value(receipt?.error ?? persisted?.error)}</dd></div>
      </dl>
    </section>
  )
}
