import type { ExecutionReceipt } from '../types'

export function TransactionReceipt({ receipt }: { receipt: ExecutionReceipt }) {
  const unresolved = receipt.status === 'pending' || receipt.status === 'running'
  return (
    <article className="transaction-receipt">
      <div>
        <small>Transaction receipt</small>
        <strong>{unresolved ? 'Status pending' : receipt.status}</strong>
      </div>
      {receipt.execution_id && <code>{receipt.execution_id}</code>}
      {receipt.transaction_hash && <code className="break-all">{receipt.transaction_hash}</code>}
      {receipt.transaction_link && (
        <a href={receipt.transaction_link} target="_blank" rel="noreferrer">
          Open Sepolia transaction
        </a>
      )}
      {receipt.error && <p className="error-copy">{receipt.error}</p>}
    </article>
  )
}
