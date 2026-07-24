import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import type { AnalyzeResult, ExecutionRecord } from '../types'
import { ExecutionReview } from './ExecutionReview'

const analysis = {
  decision: {
    id: 'decision-1',
    action: 'TRANSFER',
    amount: '0.0001',
    token: 'ETH',
    target: 'Sepolia recipient',
    target_address: '0x1111111111111111111111111111111111111111',
    chain_id: 11155111,
    reason: 'Controlled transfer',
    confidence: 0.91,
    requires_execution: true,
  },
  risk_preview: {
    decision_id: 'decision-1',
    allowed: true,
    checks: [],
    blocked_reason: null,
  },
} satisfies AnalyzeResult

const simulation = {
  id: 1,
  decision_id: 'decision-1',
  transport: 'keeperhub_rest',
  tool_name: 'execute_transfer_simulation',
  tool_schema_hash: 'a'.repeat(64),
  execution_id: null,
  transaction_hash: null,
  transaction_link: null,
  gas_used_wei: null,
  gas_estimate: '21000',
  sender_address: '0x2222222222222222222222222222222222222222',
  status: 'simulated',
  error: null,
  retryable: false,
  created_at: '2026-07-24T12:00:00Z',
} satisfies ExecutionRecord

describe('ExecutionReview', () => {
  it('requires explicit acknowledgement before confirming the bound decision', async () => {
    const onConfirm = vi.fn()
    render(
      <ExecutionReview
        analysis={analysis}
        simulation={simulation}
        liveBlockReason={null}
        pending={false}
        onCancel={vi.fn()}
        onConfirm={onConfirm}
      />,
    )
    const confirm = screen.getByRole('button', { name: 'Execute via KeeperHub MCP' })
    expect(confirm).toBeDisabled()
    expect(screen.getByText(analysis.decision.target_address!)).toBeVisible()
    expect(screen.getByText(simulation.sender_address!)).toBeVisible()
    await userEvent.click(screen.getByRole('checkbox'))
    await userEvent.click(confirm)
    expect(onConfirm).toHaveBeenCalledWith('decision-1')
  })

  it('shows the exact live gate reason and remains blocked', () => {
    render(
      <ExecutionReview
        analysis={analysis}
        simulation={simulation}
        liveBlockReason="Live execution is disabled by backend configuration."
        pending={false}
        onCancel={vi.fn()}
        onConfirm={vi.fn()}
      />,
    )
    expect(screen.getByText('Live execution is disabled by backend configuration.')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Execute via KeeperHub MCP' })).toBeDisabled()
  })

  it('traps focus, closes on Escape, and returns focus to the trigger', async () => {
    const onCancel = vi.fn()
    const trigger = document.createElement('button')
    document.body.append(trigger)
    trigger.focus()
    const { unmount } = render(
      <ExecutionReview
        analysis={analysis}
        simulation={simulation}
        liveBlockReason={null}
        pending={false}
        onCancel={onCancel}
        onConfirm={vi.fn()}
      />,
    )
    expect(screen.getByRole('button', { name: 'Cancel' })).toHaveFocus()
    await userEvent.click(screen.getByRole('checkbox'))
    await userEvent.keyboard('{Shift>}{Tab}{/Shift}')
    expect(screen.getByRole('button', { name: 'Execute via KeeperHub MCP' })).toHaveFocus()
    await userEvent.keyboard('{Escape}')
    expect(onCancel).toHaveBeenCalledOnce()
    unmount()
    expect(trigger).toHaveFocus()
    trigger.remove()
  })
})
