import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import App from './App'
import { REST_SIMULATION_ENDPOINT } from './types'

const RECIPIENT = '0x1111111111111111111111111111111111111111'

function readyLiveHealth() {
  return {
    status: 'ok',
    live_enabled: true,
    simulation: {
      transport: 'keeperhub_rest',
      configured: true,
      endpoint: REST_SIMULATION_ENDPOINT,
    },
    mcp: { required_tools: [], ready: true, missing_tools: [], error: null },
  }
}

function fakeApi(overrides: Record<string, unknown> = {}) {
  return {
    health: vi.fn().mockResolvedValue({
      status: 'ok',
      live_enabled: false,
      simulation: {
        transport: 'keeperhub_rest',
        configured: true,
        endpoint: REST_SIMULATION_ENDPOINT,
      },
      mcp: {
        required_tools: [
          'tools_documentation',
          'execute_transfer',
          'get_direct_execution_status',
        ],
        ready: true,
        missing_tools: [],
        error: null,
      },
    }),
    portfolio: vi.fn().mockResolvedValue({
      vault_id: 'demo-vault',
      owner_label: 'Operator',
      base_asset: 'ETH',
      total_balance: '1.25',
      available_balance: '1.00',
      reserved_balance: '0.25',
      risk_profile: 'MEDIUM',
    }),
    market: vi.fn().mockResolvedValue({
      timestamp: '2026-07-23T00:00:00Z',
      opportunities: [],
    }),
    analyze: vi.fn().mockResolvedValue({
      decision: {
        id: 'decision-1',
        action: 'TRANSFER',
        amount: '0.001',
        token: 'ETH',
        target: 'Sepolia recipient',
        target_address: RECIPIENT,
        chain_id: 11155111,
        reason: 'Controlled test transfer',
        confidence: 0.91,
        requires_execution: true,
      },
      risk_preview: {
        decision_id: 'decision-1',
        allowed: true,
        checks: [],
        blocked_reason: null,
      },
    }),
    execute: vi.fn(),
    executions: vi.fn().mockResolvedValue([]),
    audit: vi.fn().mockResolvedValue([]),
    ...overrides,
  }
}

describe('VaultMind operator dashboard', () => {
  it('keeps REST simulation readiness separate from MCP live readiness', async () => {
    render(<App api={fakeApi() as never} />)

    expect(await screen.findByText('REST simulation ready')).toBeVisible()
    expect(screen.getByText('MCP live execution ready')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Simulate' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Live Execute' })).toBeDisabled()
  })

  it('keeps analyze, simulate, and live actions distinct', async () => {
    render(<App api={fakeApi() as never} />)

    expect(await screen.findByRole('button', { name: 'Analyze' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Simulate' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Live Execute' })).toBeDisabled()
    expect(screen.getByText('execute_transfer')).toBeVisible()
  })

  it('shows the full Sepolia recipient before live confirmation', async () => {
    const api = fakeApi({
      health: vi.fn().mockResolvedValue(readyLiveHealth()),
    })
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Live Execute' }))

    const dialog = screen.getByRole('dialog', { name: /Confirm live Sepolia transfer/ })
    expect(within(dialog).getByText(RECIPIENT)).toBeVisible()
    expect(within(dialog).getByText(/Sepolia/)).toBeVisible()
    expect(api.execute).not.toHaveBeenCalled()
  })

  it('keeps simulation fail-safe and separate from live execution', async () => {
    const api = fakeApi()
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Simulate' }))

    expect(api.execute).toHaveBeenCalledWith({
      mode: 'simulate',
      confirm_live_execution: false,
    })
  })

  it('simulates the exact analyzed decision when one is displayed', async () => {
    const api = fakeApi()
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Simulate' }))

    expect(api.execute).toHaveBeenLastCalledWith({
      mode: 'simulate',
      confirm_live_execution: false,
      confirmed_decision_id: 'decision-1',
    })
  })

  it('keeps live execution disabled when risk blocks the analyzed decision', async () => {
    const allowed = await fakeApi().analyze()
    const api = fakeApi({
      health: vi.fn().mockResolvedValue(readyLiveHealth()),
      analyze: vi.fn().mockResolvedValue({
        ...allowed,
        risk_preview: {
          ...allowed.risk_preview,
          allowed: false,
          blocked_reason: 'Recipient is not allowlisted.',
        },
      }),
    })
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))

    await waitFor(() => expect(screen.getByRole('button', { name: 'Live Execute' })).toBeDisabled())
    expect(screen.getAllByText('Recipient is not allowlisted.')).toHaveLength(2)
  })

  it('sends the explicit live confirmation only from the confirmation dialog', async () => {
    const api = fakeApi({
      health: vi.fn().mockResolvedValue(readyLiveHealth()),
      execute: vi.fn().mockResolvedValue({
        outcome: 'completed',
        decision: (await fakeApi().analyze()).decision,
        risk_evaluation: (await fakeApi().analyze()).risk_preview,
        execution_receipt: null,
      }),
    })
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Live Execute' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm live execution' }))

    expect(api.execute).toHaveBeenCalledWith({
      mode: 'live',
      confirm_live_execution: true,
      confirmed_decision_id: 'decision-1',
    })
  })

  it('shows decision correlation and keeps modal keyboard focus contained', async () => {
    const api = fakeApi({
      health: vi.fn().mockResolvedValue(readyLiveHealth()),
      audit: vi.fn().mockResolvedValue([{
        id: 1,
        event_type: 'AGENT_DECISION_CREATED',
        message: 'Decision recorded.',
        decision_id: 'decision-1',
        correlation_id: null,
        created_at: '2026-07-23T00:00:00Z',
      }]),
    })
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    expect(screen.getByText('decision-1')).toBeVisible()
    expect(screen.getByText('decision: decision-1')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Live Execute' }))

    expect(screen.getByRole('button', { name: 'Cancel' })).toHaveFocus()
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Live Execute' })).toHaveFocus()
  })

  it('shows persisted simulation evidence after reload', async () => {
    const api = fakeApi({
      executions: vi.fn().mockResolvedValue([{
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
        sender_address: RECIPIENT,
        status: 'simulated',
        error: null,
        retryable: false,
        created_at: '2026-07-23T00:00:00Z',
      }]),
    })
    render(<App api={api as never} />)

    const explorer = await screen.findByRole('heading', { name: 'Transaction explorer' })
    expect(within(explorer.closest('section')!).getByText('Passed')).toBeVisible()
  })

  it('shows separate REST and MCP evidence rows for the current decision', async () => {
    const api = fakeApi({
      executions: vi.fn().mockResolvedValue([
        {
          id: 3,
          decision_id: 'decision-1',
          transport: 'mcp',
          tool_name: 'get_direct_execution_status',
          tool_schema_hash: 'c'.repeat(64),
          execution_id: 'mcp-status-id',
          transaction_hash: '0xstatus',
          transaction_link: 'https://sepolia.etherscan.io/tx/0xstatus',
          gas_used_wei: null,
          gas_estimate: null,
          sender_address: null,
          status: 'completed',
          error: null,
          retryable: false,
          created_at: '2026-07-23T00:03:00Z',
        },
        {
          id: 2,
          decision_id: 'decision-1',
          transport: 'mcp',
          tool_name: 'execute_transfer',
          tool_schema_hash: 'b'.repeat(64),
          execution_id: 'mcp-execution-id',
          transaction_hash: '0xmcp',
          transaction_link: 'https://sepolia.etherscan.io/tx/0xmcp',
          gas_used_wei: '21000',
          gas_estimate: null,
          sender_address: null,
          status: 'completed',
          error: null,
          retryable: false,
          created_at: '2026-07-23T00:02:00Z',
        },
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
          gas_estimate: '30000',
          sender_address: RECIPIENT,
          status: 'simulated',
          error: null,
          retryable: false,
          created_at: '2026-07-23T00:01:00Z',
        },
      ]),
    })
    render(<App api={api as never} />)

    const restLabel = await screen.findByText('KeeperHub REST Dry-Run')
    const restRow = restLabel.closest('dl')!
    const submissionRow = screen.getByText('KeeperHub MCP Live Submission').closest('dl')!
    const statusRow = screen.getByText('KeeperHub MCP Status').closest('dl')!

    expect(restRow).toHaveTextContent('30000')
    expect(restRow).toHaveTextContent(RECIPIENT)
    expect(restRow).not.toHaveTextContent('mcp-execution-id')
    expect(restRow).not.toHaveTextContent('0xmcp')
    expect(submissionRow).toHaveTextContent('mcp-execution-id')
    expect(submissionRow).toHaveTextContent('0xmcp')
    expect(within(submissionRow).getByRole('link', { name: 'Open explorer record' })).toHaveAttribute(
      'href',
      'https://sepolia.etherscan.io/tx/0xmcp',
    )
    expect(statusRow).toHaveTextContent('mcp-status-id')
  })

  it('clears execution evidence after a successful re-analysis chooses a new decision', async () => {
    const decisionA = await fakeApi().analyze()
    const decisionB = {
      ...decisionA,
      decision: { ...decisionA.decision, id: 'decision-2' },
      risk_preview: { ...decisionA.risk_preview, decision_id: 'decision-2' },
    }
    const api = fakeApi({
      analyze: vi.fn().mockResolvedValueOnce(decisionA).mockResolvedValueOnce(decisionB),
      execute: vi.fn().mockResolvedValue({
        outcome: 'simulated_only',
        decision: decisionA.decision,
        risk_evaluation: decisionA.risk_preview,
        execution_receipt: null,
      }),
      executions: vi.fn().mockResolvedValue([{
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
        sender_address: RECIPIENT,
        status: 'simulated',
        error: null,
        retryable: false,
        created_at: '2026-07-23T00:00:00Z',
      }]),
    })
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    await userEvent.click(screen.getByRole('button', { name: 'Simulate' }))
    expect(await screen.findByText('KeeperHub REST Dry-Run')).toBeVisible()

    await userEvent.click(screen.getByRole('button', { name: 'Analyze' }))

    await waitFor(() => expect(api.analyze).toHaveBeenCalledTimes(2))
    expect(screen.queryByText('KeeperHub REST Dry-Run')).not.toBeInTheDocument()
  })

  it('keeps focus inside the dialog while a live submission is pending', async () => {
    const api = fakeApi({
      health: vi.fn().mockResolvedValue(readyLiveHealth()),
      execute: vi.fn().mockReturnValue(new Promise(() => undefined)),
    })
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    await userEvent.click(screen.getByRole('button', { name: 'Live Execute' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm live execution' }))

    const dialog = screen.getByRole('dialog')
    await waitFor(() => expect(dialog).toHaveFocus())
    await userEvent.tab()
    expect(dialog).toHaveFocus()
  })

  it('does not reuse simulation evidence from a different decision', async () => {
    const record = {
      id: 2,
      decision_id: 'decision-2',
      transport: 'mcp',
      tool_name: 'execute_transfer',
      tool_schema_hash: 'b'.repeat(64),
      execution_id: 'execution-2',
      transaction_hash: '0xabc',
      transaction_link: null,
      gas_used_wei: '21000',
      status: 'completed',
      error: null,
      retryable: false,
      created_at: '2026-07-23T00:01:00Z',
    }
    const api = fakeApi({
      executions: vi.fn().mockResolvedValue([
        record,
        { ...record, id: 1, decision_id: 'decision-1', status: 'simulated' },
      ]),
    })
    render(<App api={api as never} />)

    const explorer = await screen.findByRole('heading', { name: 'Transaction explorer' })
    expect(within(explorer.closest('section')!).queryByText('Passed')).not.toBeInTheDocument()
  })
})
