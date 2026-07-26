import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { ApiError } from './api'
import App from './App'
import {
  REST_SIMULATION_ENDPOINT,
  type ExecuteResult,
  type ExecutionRecord,
} from './types'

const RECIPIENT = '0x1111111111111111111111111111111111111111'

const conservativeDecision = {
  id: 'decision-1',
  action: 'TRANSFER' as const,
  amount: '0.0001',
  token: 'ETH',
  target: 'conservative-candidate',
  target_address: RECIPIENT,
  chain_id: 11155111,
  reason: 'Preserves more treasury reserves.',
  confidence: 0.91,
  requires_execution: true,
}

const growthDecision = {
  ...conservativeDecision,
  id: 'decision-2',
  amount: '0.0002',
  target: 'growth-candidate',
  reason: 'Uses the larger approved allocation.',
}

const conservativeRisk = {
  decision_id: 'decision-1',
  allowed: true,
  checks: [],
  blocked_reason: null,
}

const growthRisk = {
  ...conservativeRisk,
  decision_id: 'decision-2',
}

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

function deferred<T>() {
  let resolve!: (value: T | PromiseLike<T>) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise
    reject = rejectPromise
  })
  return { promise, resolve, reject }
}

function readyLiveHealth() {
  return {
    status: 'ok',
    live_enabled: true,
    decision_provider: 'openai',
    decision_model: 'gpt-5.6-sol',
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
      decision_provider: 'deterministic',
      decision_model: null,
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
      decision: conservativeDecision,
      risk_preview: conservativeRisk,
      candidates: [
        {
          candidate_id: 'conservative',
          label: 'Conservative transfer',
          thesis: 'Preserve more available balance.',
          recommended: true,
          decision: conservativeDecision,
          risk_preview: conservativeRisk,
        },
        {
          candidate_id: 'growth',
          label: 'Growth transfer',
          thesis: 'Use the larger approved allocation.',
          recommended: false,
          decision: growthDecision,
          risk_preview: growthRisk,
        },
      ],
    }),
    execute: vi.fn(),
    executions: vi.fn().mockResolvedValue([]),
    audit: vi.fn().mockResolvedValue([]),
    ...overrides,
  }
}

describe('VaultMind operator workflow', () => {
  it('exposes the fixed semantic regions and English-only controls', async () => {
    render(<App api={fakeApi() as never} />)
    expect(await screen.findByRole('navigation', { name: 'VaultMind tasks' })).toBeVisible()
    expect(document.querySelector('.app-workspace')).not.toBeNull()
    expect(document.querySelector('.app-inspector')).not.toBeNull()
    expect(screen.getByRole('button', { name: 'New Task' })).toBeVisible()
    expect(screen.getByRole('button', { name: 'Settings' })).toBeVisible()
    expect(screen.queryByText('操作')).not.toBeInTheDocument()
  })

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

  it('lets the human override the AI recommendation before simulation', async () => {
    const api = fakeApi({
      execute: vi.fn().mockResolvedValue({
        outcome: 'simulated_only',
        decision: growthDecision,
        risk_evaluation: growthRisk,
        execution_receipt: null,
      }),
    })
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    const growth = screen.getByRole('radio', { name: /Growth transfer/ })
    expect(screen.getByText('AI recommended')).toBeVisible()
    expect(document.querySelector('.recommendation-rationale')).toHaveTextContent(
      'Preserves more treasury reserves.',
    )
    expect(growth).toHaveAttribute('aria-checked', 'false')

    await userEvent.click(growth)
    expect(growth).toHaveAttribute('aria-checked', 'true')
    await userEvent.click(screen.getByRole('button', { name: 'Run Simulation' }))

    expect(api.execute).toHaveBeenCalledWith({
      mode: 'simulate',
      confirm_live_execution: false,
      confirmed_decision_id: 'decision-2',
    })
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

  it('ignores an analyze response after New Task invalidates the request', async () => {
    const analyzed = await fakeApi().analyze()
    const analyzeRequest = deferred<typeof analyzed>()
    const api = fakeApi({
      analyze: vi.fn().mockReturnValue(analyzeRequest.promise),
    })
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    await userEvent.click(screen.getByRole('button', { name: 'New Task' }))
    await act(async () => {
      analyzeRequest.resolve(analyzed)
      await analyzeRequest.promise
    })

    expect(screen.queryByText('Risk passed')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Analyze' })).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Review & Execute' })).not.toBeInTheDocument()
  })

  it('ignores a simulation response after New Task invalidates the request', async () => {
    const analyzed = await fakeApi().analyze()
    const simulationResult = {
      outcome: 'simulated_only',
      decision: analyzed.decision,
      risk_evaluation: analyzed.risk_preview,
      execution_receipt: null,
    } satisfies ExecuteResult
    const simulationRequest = deferred<ExecuteResult>()
    const api = fakeApi({
      execute: vi.fn().mockReturnValue(simulationRequest.promise),
      executions: vi.fn()
        .mockResolvedValueOnce([])
        .mockResolvedValue([simulationRecord]),
    })
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    await userEvent.click(screen.getByRole('button', { name: 'Run Simulation' }))
    await userEvent.click(screen.getByRole('button', { name: 'New Task' }))
    await act(async () => {
      simulationRequest.resolve(simulationResult)
      await simulationRequest.promise
    })

    expect(screen.queryByText('Risk passed')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Analyze' })).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Review & Execute' })).not.toBeInTheDocument()
  })

  it('ignores a simulation evidence refresh after New Task invalidates the request', async () => {
    const analyzed = await fakeApi().analyze()
    const evidenceRefresh = deferred<ExecutionRecord[]>()
    const api = fakeApi({
      execute: vi.fn().mockResolvedValue({
        outcome: 'simulated_only',
        decision: analyzed.decision,
        risk_evaluation: analyzed.risk_preview,
        execution_receipt: null,
      }),
      executions: vi.fn()
        .mockResolvedValueOnce([])
        .mockReturnValueOnce(evidenceRefresh.promise),
    })
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    await userEvent.click(screen.getByRole('button', { name: 'Run Simulation' }))
    await waitFor(() => expect(api.executions).toHaveBeenCalledTimes(2))
    await userEvent.click(screen.getByRole('button', { name: 'New Task' }))
    await act(async () => {
      evidenceRefresh.resolve([simulationRecord])
      await evidenceRefresh.promise
    })

    expect(screen.queryByText('Transfer · decision')).not.toBeInTheDocument()
    expect(screen.queryByText('Risk passed')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Analyze' })).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Review & Execute' })).not.toBeInTheDocument()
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
    const historicalCompleted = {
      ...completedMcpRecord,
      decision_id: 'history-1',
    } satisfies ExecutionRecord
    const api = fakeApi({
      audit: vi.fn()
        .mockResolvedValueOnce([])
        .mockRejectedValueOnce(new Error('Audit refresh unavailable')),
      executions: vi.fn().mockResolvedValue([historicalCompleted]),
      execute: vi.fn().mockResolvedValue({
        outcome: 'simulated_only',
        decision: analyzed.decision,
        risk_evaluation: analyzed.risk_preview,
        execution_receipt: null,
      }),
    })
    render(<App api={api as never} />)
    expect(await screen.findByText('Transfer · history-')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Analyze' }))
    await userEvent.click(screen.getByRole('button', { name: 'Run Simulation' }))
    expect(await screen.findByText('Evidence refresh incomplete. Previously loaded evidence is preserved.')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: /Transfer · history-/ }))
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
    expect(screen.getByRole('button', { name: 'New Task' })).toBeDisabled()
    expect(api.execute).toHaveBeenCalledTimes(2)
  })

  it('offers no further action once the decision has a live submission', async () => {
    const analyzed = await fakeApi().analyze()
    const api = fakeApi({
      health: vi.fn().mockResolvedValue(readyLiveHealth()),
      execute: vi.fn()
        .mockResolvedValueOnce({
          outcome: 'simulated_only',
          decision: analyzed.decision,
          risk_evaluation: analyzed.risk_preview,
          execution_receipt: null,
        })
        .mockResolvedValueOnce({
          outcome: 'completed',
          decision: analyzed.decision,
          risk_evaluation: analyzed.risk_preview,
          execution_receipt: null,
        }),
      executions: vi.fn()
        .mockResolvedValueOnce([])
        .mockResolvedValueOnce([simulationRecord])
        .mockResolvedValue([simulationRecord, completedMcpRecord]),
    })
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    await userEvent.click(screen.getByRole('button', { name: 'Run Simulation' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Review & Execute' }))
    await userEvent.click(screen.getByRole('checkbox'))
    await userEvent.click(screen.getByRole('button', { name: 'Execute via KeeperHub MCP' }))
    await waitFor(() => expect(api.executions).toHaveBeenCalledTimes(3))

    expect(screen.queryByRole('button', { name: 'Review & Execute' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Run Simulation' })).not.toBeInTheDocument()
  })

  it('offers no further action for a persisted unknown live submission', async () => {
    const unknownSubmission = {
      ...completedMcpRecord,
      status: 'unknown',
      transaction_hash: null,
      transaction_link: null,
      error: 'Submission outcome is unknown.',
      retryable: false,
    } satisfies ExecutionRecord
    const api = fakeApi({
      health: vi.fn().mockResolvedValue(readyLiveHealth()),
      executions: vi.fn().mockResolvedValue([simulationRecord, unknownSubmission]),
    })
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))

    expect(screen.queryByRole('button', { name: 'Review & Execute' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Run Simulation' })).not.toBeInTheDocument()
  })

  it('shows the server rejection reason and allows retry when live is rejected before broadcast', async () => {
    const analyzed = await fakeApi().analyze()
    const api = fakeApi({
      health: vi.fn().mockResolvedValue(readyLiveHealth()),
      execute: vi.fn()
        .mockResolvedValueOnce({
          outcome: 'simulated_only',
          decision: analyzed.decision,
          risk_evaluation: analyzed.risk_preview,
          execution_receipt: null,
        })
        .mockRejectedValueOnce(new ApiError(503, 'KeeperHub MCP live execution is not ready')),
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

    expect(await screen.findByText('KeeperHub MCP live execution is not ready')).toBeVisible()
    expect(screen.queryByText('Execution status unknown. Check Audit before retrying.')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Review & Execute' })).toBeVisible()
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

  it('treats an explicit unknown MCP receipt as non-retryable', async () => {
    const analyzed = await fakeApi().analyze()
    const api = fakeApi({
      health: vi.fn().mockResolvedValue(readyLiveHealth()),
      execute: vi.fn()
        .mockResolvedValueOnce({
          outcome: 'simulated_only',
          decision: analyzed.decision,
          risk_evaluation: analyzed.risk_preview,
          execution_receipt: null,
        })
        .mockResolvedValueOnce({
          outcome: 'unknown',
          decision: analyzed.decision,
          risk_evaluation: analyzed.risk_preview,
          execution_receipt: {
            execution_id: null,
            status: 'unknown',
            transaction_hash: null,
            transaction_link: null,
            gas_used_wei: null,
            gas_estimate: null,
            sender_address: null,
            error: 'The transaction may have been broadcast; do not retry.',
            retryable: false,
            raw: {},
          },
        }),
      executions: vi.fn()
        .mockResolvedValueOnce([])
        .mockResolvedValue([simulationRecord]),
    })
    render(<App api={api as never} />)

    expect(await screen.findByText('Sepolia live demo mode is enabled. Test ETH can move through KeeperHub MCP.')).toBeVisible()
    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    await userEvent.click(screen.getByRole('button', { name: 'Run Simulation' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Review & Execute' }))
    await userEvent.click(screen.getByRole('checkbox'))
    await userEvent.click(screen.getByRole('button', { name: 'Execute via KeeperHub MCP' }))

    expect(await screen.findByText('Execution status unknown. Check Audit before retrying.')).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Review & Execute' })).not.toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Audit' })).toHaveAttribute('aria-selected', 'true')
  })

  it('keeps the unknown live status warning when the evidence refresh also fails', async () => {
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
        .mockResolvedValueOnce([simulationRecord])
        .mockRejectedValueOnce(new Error('Execution refresh unavailable')),
      audit: vi.fn()
        .mockResolvedValueOnce([])
        .mockResolvedValueOnce([])
        .mockRejectedValueOnce(new Error('Audit refresh unavailable')),
    })
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    await userEvent.click(screen.getByRole('button', { name: 'Run Simulation' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Review & Execute' }))
    await userEvent.click(screen.getByRole('checkbox'))
    await userEvent.click(screen.getByRole('button', { name: 'Execute via KeeperHub MCP' }))
    await waitFor(() => expect(api.audit).toHaveBeenCalledTimes(3))

    expect(screen.getByText('Execution status unknown. Check Audit before retrying.')).toBeVisible()
    expect(screen.queryByText('Evidence refresh incomplete. Previously loaded evidence is preserved.')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Review & Execute' })).not.toBeInTheDocument()
  })

  it('shows the backend live-disabled reason and blocks acknowledged execution', async () => {
    const api = fakeApi({
      health: vi.fn().mockResolvedValue({
        ...readyLiveHealth(),
        live_enabled: false,
      }),
      executions: vi.fn().mockResolvedValue([simulationRecord]),
    })
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    await userEvent.click(screen.getByRole('button', { name: 'Review & Execute' }))
    await userEvent.click(screen.getByRole('checkbox'))

    expect(screen.getByText('Live execution is disabled by backend configuration.')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Execute via KeeperHub MCP' })).toBeDisabled()
    expect(api.execute).not.toHaveBeenCalled()
  })

  it('shows the backend MCP-unready reason and blocks acknowledged execution', async () => {
    const ready = readyLiveHealth()
    const api = fakeApi({
      health: vi.fn().mockResolvedValue({
        ...ready,
        mcp: {
          ...ready.mcp,
          ready: false,
          missing_tools: ['execute_transfer'],
        },
      }),
      executions: vi.fn().mockResolvedValue([simulationRecord]),
    })
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    await userEvent.click(screen.getByRole('button', { name: 'Review & Execute' }))
    await userEvent.click(screen.getByRole('checkbox'))

    expect(screen.getByText('KeeperHub MCP is not ready.')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Execute via KeeperHub MCP' })).toBeDisabled()
    expect(api.execute).not.toHaveBeenCalled()
  })

  it('shows the missing-recipient reason and blocks acknowledged execution', async () => {
    const analyzed = await fakeApi().analyze()
    const api = fakeApi({
      health: vi.fn().mockResolvedValue(readyLiveHealth()),
      analyze: vi.fn().mockResolvedValue({
        ...analyzed,
        decision: {
          ...analyzed.decision,
          target_address: null,
        },
      }),
      executions: vi.fn().mockResolvedValue([simulationRecord]),
    })
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
    await userEvent.click(screen.getByRole('button', { name: 'Review & Execute' }))
    await userEvent.click(screen.getByRole('checkbox'))

    expect(screen.getByText('The decision has no recipient address.')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Execute via KeeperHub MCP' })).toBeDisabled()
    expect(api.execute).not.toHaveBeenCalled()
  })

  it.each([
    ['transport', { ...simulationRecord, transport: 'mcp' }],
    ['tool', { ...simulationRecord, tool_name: 'execute_transfer' }],
    ['status', { ...simulationRecord, status: 'completed' }],
  ])('does not enable review for simulation evidence with the wrong %s', async (_field, invalidRecord) => {
    const api = fakeApi({
      health: vi.fn().mockResolvedValue(readyLiveHealth()),
      executions: vi.fn().mockResolvedValue([invalidRecord]),
    })
    render(<App api={api as never} />)

    await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))

    expect(screen.getByRole('button', { name: 'Run Simulation' })).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Review & Execute' })).not.toBeInTheDocument()
    expect(api.execute).not.toHaveBeenCalled()
  })
})
