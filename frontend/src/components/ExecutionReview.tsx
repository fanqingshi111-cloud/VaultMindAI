import { useEffect, useRef, useState } from 'react'

import type { AnalyzeResult, ExecutionRecord } from '../types'

export interface ExecutionReviewProps {
  analysis: AnalyzeResult
  simulation: ExecutionRecord
  liveBlockReason: string | null
  pending: boolean
  onCancel(): void
  onConfirm(decisionId: string): void
}

export function ExecutionReview(props: ExecutionReviewProps) {
  const reviewIdentity = JSON.stringify([
    props.analysis.decision.id,
    props.simulation.id,
    props.simulation.decision_id,
    props.simulation.created_at,
  ])
  const [acknowledgedIdentity, setAcknowledgedIdentity] = useState<string | null>(null)
  const acknowledged = acknowledgedIdentity === reviewIdentity
  const dialogRef = useRef<HTMLElement>(null)
  const cancelRef = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    cancelRef.current?.focus()
    return () => previous?.focus()
  }, [])
  function handleKeyDown(event: React.KeyboardEvent<HTMLElement>) {
    if (event.key === 'Escape' && !props.pending) {
      event.preventDefault()
      props.onCancel()
      return
    }
    if (event.key !== 'Tab') return
    const focusable = Array.from(
      dialogRef.current?.querySelectorAll<HTMLElement>('*') ?? [],
    ).filter((element) => element.matches('button:not(:disabled), input:not(:disabled)'))
    if (focusable.length === 0) {
      event.preventDefault()
      dialogRef.current?.focus()
      return
    }
    const first = focusable[0]
    const last = focusable[focusable.length - 1]
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault()
      last.focus()
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault()
      first.focus()
    }
  }
  const decision = props.analysis.decision
  return (
    <div className="dialog-backdrop" role="presentation">
      <section
        ref={dialogRef}
        className="execution-review"
        role="dialog"
        aria-modal="true"
        aria-labelledby="review-title"
        tabIndex={-1}
        onKeyDown={handleKeyDown}
      >
        <p className="eyebrow warning">Human authorization required</p>
        <h2 id="review-title">Review Sepolia execution</h2>
        <dl className="detail-list">
          <div><dt>Amount</dt><dd>{decision.amount} {decision.token}</dd></div>
          <div><dt>Network</dt><dd>Ethereum Sepolia · {decision.chain_id}</dd></div>
          <div><dt>Recipient</dt><dd className="mono break-all">{decision.target_address}</dd></div>
          <div><dt>Sender</dt><dd className="mono break-all">{props.simulation.sender_address}</dd></div>
          <div><dt>REST simulation</dt><dd>Passed · No funds moved</dd></div>
          <div><dt>Gas estimate</dt><dd>{props.simulation.gas_estimate ?? 'Unavailable'}</dd></div>
        </dl>
        {props.liveBlockReason && <p className="status-banner error">{props.liveBlockReason}</p>}
        <label className="acknowledgement">
          <input
            type="checkbox"
            checked={acknowledged}
            onChange={(event) => setAcknowledgedIdentity(event.target.checked ? reviewIdentity : null)}
            disabled={props.pending}
          />
          I reviewed the full recipient, amount, network, and simulation result.
        </label>
        <div className="dialog-actions">
          <button ref={cancelRef} type="button" onClick={props.onCancel} disabled={props.pending}>Cancel</button>
          <button
            type="button"
            className="danger-action"
            disabled={!acknowledged || Boolean(props.liveBlockReason) || props.pending}
            onClick={() => props.onConfirm(decision.id)}
          >
            {props.pending ? 'Submitting…' : 'Execute via KeeperHub MCP'}
          </button>
        </div>
      </section>
    </div>
  )
}
