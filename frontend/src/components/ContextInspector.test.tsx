import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import type { ContextInspectorProps } from './ContextInspector'
import { ContextInspector } from './ContextInspector'

const props = {
  activeTab: 'context',
  onTabChange: vi.fn(),
  health: null,
  portfolio: null,
  market: null,
  analysis: null,
  result: null,
  executions: [],
  events: [],
  selectedDecisionId: undefined,
} satisfies ContextInspectorProps

describe('ContextInspector', () => {
  it('uses accessible tabs and requests tab changes', async () => {
    render(<ContextInspector {...props} />)
    const tabs = screen.getByRole('tablist', { name: 'Task inspector' })
    expect(within(tabs).getAllByRole('tab')).toHaveLength(4)
    await userEvent.click(within(tabs).getByRole('tab', { name: 'Audit' }))
    expect(props.onTabChange).toHaveBeenCalledWith('audit')
  })

  it('keeps REST simulation and MCP execution labels distinct', () => {
    render(<ContextInspector
      {...props}
      activeTab="execution"
      selectedDecisionId="decision-1"
      executions={[
        {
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
          sender_address: '0x1111111111111111111111111111111111111111',
          status: 'simulated',
          error: null,
          retryable: false,
          created_at: '2026-07-24T12:00:00Z',
        },
      ]}
    />)
    expect(screen.getByText('KeeperHub REST simulation')).toBeVisible()
    expect(screen.queryByText('MCP simulation')).not.toBeInTheDocument()
  })
})
