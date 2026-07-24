import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import App from './App'
import { REST_SIMULATION_ENDPOINT, type ExecutionRecord } from './types'

const RECIPIENT = '0x1111111111111111111111111111111111111111'

const simulationRecord: ExecutionRecord = {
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
  created_at: '2026-07-24T12:00:00Z',
}

const completedMcpRecord: ExecutionRecord = {
  id: 2,
  decision_id: 'decision-1',
  transport: 'mcp',
  tool_name: 'execute_transfer',
  tool_schema_hash: 'b'.repeat(64),
  execution_id: 'keeperhub-execution-1',
  transaction_hash: '0xabc',
  transaction_link: 'https://sepolia.etherscan.io/tx/0xabc',
  gas_used_wei: '21000',
  gas_estimate: null,
  sender_address: null,
  status: 'completed',
  error: null,
  retryable: false,
  created_at: '2026-07-24T12:01:00Z',
}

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

describe('VaultMind operator workflow', () => {
  it('renders the three-column operator workspace', async () => {
    render(<App api={fakeApi() as never} />)
    expect(await screen.findByRole('navigation', { name: 'VaultMind tasks' })).toBeVisible()
    expect(screen.getByText('Agent activity')).toBeVisible()
    expect(screen.getByRole('tablist', { name: 'Task inspector' })).toBeVisible()
  })

  it('offers exactly one safe next action through analyze and simulation', async () => {
    const api = fakeApi({
      execute: vi.fn().mockResolvedValue({
        outcome: 'simulated_only',
        decision: (await fakeApi().analyze()).decision,
        risk_evaluation: (await fakeApi().analyze()).risk_preview,
        execution_receipt: {
          execution_id: null,
          status: 'simulated',
          transaction_hash: null,
          transaction_link: null,
          gas_used_wei: null,
          gas_estimate: '21000',
          sender_address: RECIPIENT,
          error: null,
          retryable: false,
          raw: {},
        },
      }),
      executions: vi.fn()
        .mockResolvedValueOnce([])
        .mockResolvedValue([simulationRecord]),
    })
    render(<App api={api as never} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    expect(screen.getByRole('button', { name: 'Run Simulation' })).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Review & Execute' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Run Simulation' }))
    expect(api.execute).toHaveBeenCalledWith({
      mode: 'simulate',
      confirm_live_execution: false,
      confirmed_decision_id: 'decision-1',
    })
    expect(await screen.findByText('Simulation completed')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Review & Execute' })).toBeVisible()
  })

  it('offers no execution action when risk blocks the displayed decision', async () => {
    const analyzed = await fakeApi().analyze()
    const api = fakeApi({
      analyze: vi.fn().mockResolvedValue({
        ...analyzed,
        risk_preview: {
          ...analyzed.risk_preview,
          allowed: false,
          blocked_reason: 'Recipient is not allowlisted.',
        },
      }),
    })
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))

    expect(screen.getByText('Blocked')).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Run Simulation' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Review & Execute' })).not.toBeInTheDocument()
    expect(api.execute).not.toHaveBeenCalled()
  })

  it('binds live confirmation to the displayed decision and matching simulation', async () => {
    const api = fakeApi({
      health: vi.fn().mockResolvedValue(readyLiveHealth()),
      execute: vi.fn()
        .mockResolvedValueOnce({
          outcome: 'simulated_only',
          decision: (await fakeApi().analyze()).decision,
          risk_evaluation: (await fakeApi().analyze()).risk_preview,
          execution_receipt: null,
        })
        .mockResolvedValueOnce({
          outcome: 'completed',
          decision: (await fakeApi().analyze()).decision,
          risk_evaluation: (await fakeApi().analyze()).risk_preview,
          execution_receipt: null,
        }),
      executions: vi.fn()
        .mockResolvedValueOnce([])
        .mockResolvedValue([simulationRecord]),
    })
    render(<App api={api as never} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    await userEvent.click(screen.getByRole('button', { name: 'Run Simulation' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Review & Execute' }))
    await userEvent.click(screen.getByRole('checkbox'))
    await userEvent.click(screen.getByRole('button', { name: 'Execute via KeeperHub MCP' }))
    expect(api.execute).toHaveBeenLastCalledWith({
      mode: 'live',
      confirm_live_execution: true,
      confirmed_decision_id: 'decision-1',
    })
  })

  it('does not offer live review for a persisted task that differs from the displayed decision', async () => {
    const historicalSimulation = {
      ...simulationRecord,
      id: 3,
      decision_id: 'history-2',
      created_at: '2026-07-24T12:02:00Z',
    } satisfies ExecutionRecord
    const api = fakeApi({
      health: vi.fn().mockResolvedValue(readyLiveHealth()),
      executions: vi.fn().mockResolvedValue([
        historicalSimulation,
        simulationRecord,
      ]),
    })
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    expect(screen.getByRole('button', { name: 'Review & Execute' })).toBeVisible()

    await userEvent.click(screen.getByRole('button', { name: /Transfer · history-/ }))

    expect(screen.queryByRole('button', { name: 'Review & Execute' })).not.toBeInTheDocument()
    expect(api.execute).not.toHaveBeenCalled()
  })

  it('preserves completed evidence when an audit refresh fails', async () => {
    const analyzed = await fakeApi().analyze()
    const api = fakeApi({
      audit: vi.fn()
        .mockResolvedValueOnce([])
        .mockRejectedValueOnce(new Error('Audit refresh unavailable')),
      executions: vi.fn().mockResolvedValue([completedMcpRecord]),
      execute: vi.fn().mockResolvedValue({
        outcome: 'simulated_only',
        decision: analyzed.decision,
        risk_evaluation: analyzed.risk_preview,
        execution_receipt: null,
      }),
    })
    render(<App api={api as never} />)
    expect(await screen.findByText('Transfer · decision')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Analyze' }))
    await userEvent.click(screen.getByRole('button', { name: 'Run Simulation' }))
    expect(await screen.findByText('Evidence refresh incomplete. Previously loaded evidence is preserved.')).toBeVisible()
    await userEvent.click(screen.getByRole('tab', { name: 'Execution' }))
    expect(screen.getByText('KeeperHub MCP submission')).toBeVisible()
  })

  it('disables duplicate live submission while the first request is pending', async () => {
    const api = fakeApi({
      health: vi.fn().mockResolvedValue(readyLiveHealth()),
      execute: vi.fn()
        .mockResolvedValueOnce({
          outcome: 'simulated_only',
          decision: (await fakeApi().analyze()).decision,
          risk_evaluation: (await fakeApi().analyze()).risk_preview,
          execution_receipt: null,
        })
        .mockReturnValueOnce(new Promise(() => undefined)),
      executions: vi.fn()
        .mockResolvedValueOnce([])
        .mockResolvedValue([simulationRecord]),
    })
    render(<App api={api as never} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    await userEvent.click(screen.getByRole('button', { name: 'Run Simulation' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Review & Execute' }))
    await userEvent.click(screen.getByRole('checkbox'))
    const execute = screen.getByRole('button', { name: 'Execute via KeeperHub MCP' })
    await userEvent.click(execute)
    expect(screen.getByRole('button', { name: 'Submitting…' })).toBeDisabled()
    expect(api.execute).toHaveBeenCalledTimes(2)
  })

  it('marks an interrupted live request as unknown and does not offer retry', async () => {
    const api = fakeApi({
      health: vi.fn().mockResolvedValue(readyLiveHealth()),
      execute: vi.fn()
        .mockResolvedValueOnce({
          outcome: 'simulated_only',
          decision: (await fakeApi().analyze()).decision,
          risk_evaluation: (await fakeApi().analyze()).risk_preview,
          execution_receipt: null,
        })
        .mockRejectedValueOnce(new Error('Connection interrupted')),
      executions: vi.fn()
        .mockResolvedValueOnce([])
        .mockResolvedValue([simulationRecord]),
    })
    render(<App api={api as never} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    await userEvent.click(screen.getByRole('button', { name: 'Run Simulation' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Review & Execute' }))
    await userEvent.click(screen.getByRole('checkbox'))
    await userEvent.click(screen.getByRole('button', { name: 'Execute via KeeperHub MCP' }))
    expect(await screen.findByText('Execution status unknown. Check Audit before retrying.')).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Review & Execute' })).not.toBeInTheDocument()
  })
})
