import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { REST_SIMULATION_ENDPOINT } from '../types'
import { TaskSidebar } from './TaskSidebar'

const health = {
  status: 'ok' as const,
  live_enabled: false,
  decision_provider: 'deepseek',
  decision_model: 'deepseek-v4-flash',
  simulation: {
    transport: 'keeperhub_rest' as const,
    configured: true,
    endpoint: REST_SIMULATION_ENDPOINT,
  },
  mcp: {
    required_tools: ['execute_transfer'],
    ready: true,
    missing_tools: [],
    error: null,
  },
}

describe('TaskSidebar', () => {
  it('shows current task, persisted history, and separate readiness', async () => {
    const onSelectTask = vi.fn()
    render(
      <TaskSidebar
        health={health}
        tasks={[{
          decisionId: 'decision-1',
          title: 'Transfer · decision',
          stage: 'completed',
          latestAt: '2026-07-24T12:00:00Z',
        }]}
        activeDecisionId="decision-1"
        currentTitle="Preserve capital"
        newTaskDisabled={false}
        onNewTask={vi.fn()}
        onSelectTask={onSelectTask}
        onOpenSettings={vi.fn()}
      />,
    )

    expect(screen.getByText('Preserve capital')).toBeVisible()
    expect(screen.getByText('REST simulation ready')).toBeVisible()
    expect(screen.getByText('MCP ready')).toBeVisible()
    expect(screen.getByText('LLM deepseek deepseek-v4-flash')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: /Transfer · decision/ }))
    expect(onSelectTask).toHaveBeenCalledWith('decision-1')
  })

  it('disables New Task during safety-critical live status resolution', async () => {
    const onNewTask = vi.fn()
    render(
      <TaskSidebar
        health={health}
        tasks={[]}
        currentTitle="Preserve capital"
        newTaskDisabled
        onNewTask={onNewTask}
        onSelectTask={vi.fn()}
        onOpenSettings={vi.fn()}
      />,
    )

    const newTask = screen.getByRole('button', { name: 'New Task' })
    expect(newTask).toBeDisabled()
    await userEvent.click(newTask)
    expect(onNewTask).not.toHaveBeenCalled()
  })
})
