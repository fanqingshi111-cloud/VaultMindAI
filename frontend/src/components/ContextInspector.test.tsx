import { useState } from 'react'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import type { AnalyzeResult, ExecuteResult, ExecutionRecord } from '../types'
import type { ContextInspectorProps, InspectorTab } from './ContextInspector'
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

const analysis = {
  decision: {
    id: 'decision-1',
    action: 'TRANSFER',
    amount: '0.01',
    token: 'ETH',
    target: 'Treasury',
    target_address: '0x2222222222222222222222222222222222222222',
    chain_id: 11155111,
    reason: 'Rebalance available funds',
    confidence: 0.9,
    requires_execution: true,
  },
  risk_preview: {
    decision_id: 'decision-1',
    allowed: true,
    checks: [{ name: 'amount_limit', passed: true, detail: 'Within limit' }],
    blocked_reason: null,
  },
  candidates: [],
} satisfies AnalyzeResult

const result = {
  outcome: 'running',
  decision: analysis.decision,
  risk_evaluation: analysis.risk_preview,
  execution_receipt: {
    execution_id: 'execution-1',
    status: 'running',
    transaction_hash: null,
    transaction_link: null,
    gas_used_wei: null,
    gas_estimate: '21000',
    sender_address: '0x1111111111111111111111111111111111111111',
    error: null,
    retryable: false,
    raw: {},
  },
} satisfies ExecuteResult

function execution(overrides: Partial<ExecutionRecord> = {}): ExecutionRecord {
  return {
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
    ...overrides,
  }
}

function ControlledInspector() {
  const [activeTab, setActiveTab] = useState<InspectorTab>('context')
  return (
    <ContextInspector
      {...props}
      activeTab={activeTab}
      onTabChange={setActiveTab}
    />
  )
}

describe('ContextInspector', () => {
  it('keeps every controlled tab associated with a persistent panel', async () => {
    const user = userEvent.setup()
    render(<ControlledInspector />)
    const tablist = screen.getByRole('tablist', { name: 'Task inspector' })
    const tabButtons = within(tablist).getAllByRole('tab')

    function expectActiveTab(label: string) {
      const panels = screen.getAllByRole('tabpanel', { hidden: true })
      const activeTab = within(tablist).getByRole('tab', { name: label })
      const visiblePanels = screen.getAllByRole('tabpanel')

      expect(panels.map((panel) => panel.id)).toEqual([
        'inspector-panel-context',
        'inspector-panel-decision',
        'inspector-panel-execution',
        'inspector-panel-audit',
      ])
      expect(visiblePanels).toHaveLength(1)
      expect(activeTab).toHaveAttribute('aria-selected', 'true')
      expect(activeTab).toHaveAttribute('tabindex', '0')
      expect(visiblePanels[0]).toHaveAttribute('aria-labelledby', activeTab.id)

      for (const tab of tabButtons) {
        const panelId = tab.getAttribute('aria-controls')
        const panel = panelId ? document.getElementById(panelId) : null
        expect(panel).not.toBeNull()
        expect(panel).toHaveAttribute('role', 'tabpanel')
        expect(panel).toHaveAttribute('aria-labelledby', tab.id)
        expect(tab).toHaveAttribute(
          'tabindex',
          tab === activeTab ? '0' : '-1',
        )
        expect(tab).toHaveAttribute(
          'aria-selected',
          tab === activeTab ? 'true' : 'false',
        )
        if (tab === activeTab) {
          expect(panel).not.toHaveAttribute('hidden')
        } else {
          expect(panel).toHaveAttribute('hidden')
        }
      }
    }

    expectActiveTab('Context')

    const auditTab = within(tablist).getByRole('tab', { name: 'Audit' })
    await user.click(auditTab)
    expectActiveTab('Audit')

    auditTab.focus()
    await user.keyboard('{ArrowLeft}')
    expectActiveTab('Execution')
    expect(within(tablist).getByRole('tab', { name: 'Execution' })).toHaveFocus()
  })

  it('associates accessible tabs with their panel and requests click changes', async () => {
    const onTabChange = vi.fn()
    render(<ContextInspector {...props} onTabChange={onTabChange} />)
    const tabs = screen.getByRole('tablist', { name: 'Task inspector' })
    const tabButtons = within(tabs).getAllByRole('tab')
    const contextTab = within(tabs).getByRole('tab', { name: 'Context' })
    const auditTab = within(tabs).getByRole('tab', { name: 'Audit' })
    const panel = screen.getByRole('tabpanel')

    expect(tabButtons).toHaveLength(4)
    expect(contextTab).toHaveAttribute('aria-selected', 'true')
    expect(contextTab).toHaveAttribute('tabindex', '0')
    expect(auditTab).toHaveAttribute('aria-selected', 'false')
    expect(auditTab).toHaveAttribute('tabindex', '-1')
    expect(contextTab).toHaveAttribute('aria-controls', panel.id)
    expect(panel).toHaveAttribute('aria-labelledby', contextTab.id)

    await userEvent.click(auditTab)
    expect(onTabChange).toHaveBeenCalledWith('audit')
  })

  it('moves tab focus with ArrowLeft, ArrowRight, Home, and End', async () => {
    const user = userEvent.setup()
    const onTabChange = vi.fn()
    render(<ContextInspector {...props} onTabChange={onTabChange} />)
    const tabs = screen.getByRole('tablist', { name: 'Task inspector' })
    const contextTab = within(tabs).getByRole('tab', { name: 'Context' })
    const decisionTab = within(tabs).getByRole('tab', { name: 'Decision' })
    const executionTab = within(tabs).getByRole('tab', { name: 'Execution' })
    const auditTab = within(tabs).getByRole('tab', { name: 'Audit' })

    contextTab.focus()
    await user.keyboard('{ArrowRight}')
    expect(decisionTab).toHaveFocus()
    expect(onTabChange).toHaveBeenLastCalledWith('decision')

    await user.keyboard('{ArrowRight}')
    expect(executionTab).toHaveFocus()
    expect(onTabChange).toHaveBeenLastCalledWith('execution')

    await user.keyboard('{ArrowLeft}')
    expect(decisionTab).toHaveFocus()
    expect(onTabChange).toHaveBeenLastCalledWith('decision')

    await user.keyboard('{End}')
    expect(auditTab).toHaveFocus()
    expect(onTabChange).toHaveBeenLastCalledWith('audit')

    await user.keyboard('{Home}')
    expect(contextTab).toHaveFocus()
    expect(onTabChange).toHaveBeenLastCalledWith('context')
  })

  it('trusts only exact REST and MCP evidence pairs', () => {
    render(<ContextInspector
      {...props}
      activeTab="execution"
      selectedDecisionId="decision-1"
      executions={[
        execution(),
        execution({ id: 2, transport: 'mcp', tool_name: 'execute_transfer' }),
        execution({ id: 3, transport: 'mcp', tool_name: 'get_direct_execution_status' }),
        execution({ id: 4, transport: 'keeperhub_rest', tool_name: 'execute_transfer' }),
        execution({ id: 5, transport: 'mcp', tool_name: 'execute_transfer_simulation' }),
        execution({ id: 6, transport: 'unknown', tool_name: 'get_direct_execution_status' }),
      ]}
    />)
    expect(screen.getByText('KeeperHub REST simulation')).toBeVisible()
    expect(screen.getByText('KeeperHub MCP submission')).toBeVisible()
    expect(screen.getByText('KeeperHub MCP status')).toBeVisible()
    expect(screen.getAllByText('Unknown execution evidence')).toHaveLength(3)
  })

  it('does not render analysis for a different selected decision', () => {
    render(<ContextInspector
      {...props}
      activeTab="decision"
      analysis={analysis}
      selectedDecisionId="decision-2"
    />)
    expect(screen.getByText('No decision evidence for selected task')).toBeVisible()
    expect(screen.queryByText(analysis.decision.reason)).not.toBeInTheDocument()
  })

  it('renders only a correlated receipt alongside persisted evidence', () => {
    const { rerender } = render(<ContextInspector
      {...props}
      activeTab="execution"
      selectedDecisionId="decision-1"
      result={result}
      executions={[execution()]}
    />)
    expect(screen.getByText('KeeperHub REST simulation')).toBeVisible()
    expect(screen.getByText('Transaction receipt')).toBeVisible()
    expect(screen.getByText('Status running')).toBeVisible()
    expect(screen.getByText('execution-1')).toBeVisible()

    rerender(<ContextInspector
      {...props}
      activeTab="execution"
      selectedDecisionId="decision-2"
      result={result}
      executions={[]}
    />)
    expect(screen.queryByText('Transaction receipt')).not.toBeInTheDocument()
    expect(screen.queryByText('Status running')).not.toBeInTheDocument()
  })
})
