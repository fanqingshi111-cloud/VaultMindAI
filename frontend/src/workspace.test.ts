import { describe, expect, it } from 'vitest'

import type { ExecutionRecord } from './types'
import {
  deriveExecutionStage,
  derivePersistedTasks,
  hasSuccessfulSimulation,
} from './workspace'

function record(overrides: Partial<ExecutionRecord>): ExecutionRecord {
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

describe('workspace selectors', () => {
  it('groups persisted task rows by decision and orders newest first', () => {
    const tasks = derivePersistedTasks([
      record({ id: 1, decision_id: 'decision-1' }),
      record({
        id: 2,
        decision_id: 'decision-2',
        transport: 'mcp',
        tool_name: 'execute_transfer',
        status: 'completed',
        created_at: '2026-07-24T12:01:00Z',
      }),
    ])

    expect(tasks.map((task) => task.decisionId)).toEqual(['decision-2', 'decision-1'])
    expect(tasks[0]).toMatchObject({
      title: 'Transfer · decision',
      stage: 'completed',
      latestAt: '2026-07-24T12:01:00Z',
    })
  })

  it('requires a matching successful REST simulation', () => {
    const executions = [
      record({ decision_id: 'decision-1' }),
      record({ id: 2, decision_id: 'decision-2', status: 'failed' }),
    ]

    expect(hasSuccessfulSimulation(executions, 'decision-1')).toBe(true)
    expect(hasSuccessfulSimulation(executions, 'decision-2')).toBe(false)
  })

  it('does not confuse REST and MCP states', () => {
    expect(deriveExecutionStage([record({})], 'decision-1')).toBe('simulation_ready')
    expect(deriveExecutionStage([
      record({}),
      record({
        id: 2,
        transport: 'mcp',
        tool_name: 'execute_transfer',
        status: 'pending',
      }),
    ], 'decision-1')).toBe('executing')
    expect(deriveExecutionStage([
      record({
        transport: 'mcp',
        tool_name: 'get_direct_execution_status',
        status: 'completed',
      }),
    ], 'decision-1')).toBe('completed')
  })
})
