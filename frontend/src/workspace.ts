import type { ExecutionRecord } from './types'

export type WorkspaceStage =
  | 'simulation_ready'
  | 'executing'
  | 'completed'
  | 'failed'
  | 'unknown'

export interface WorkspaceTask {
  decisionId: string
  title: string
  stage: WorkspaceStage
  latestAt: string
}

const isSimulation = (execution: ExecutionRecord) =>
  execution.transport === 'keeperhub_rest'
  && execution.tool_name === 'execute_transfer_simulation'

const isMcp = (execution: ExecutionRecord) =>
  execution.transport === 'mcp'
  && (
    execution.tool_name === 'execute_transfer'
    || execution.tool_name === 'get_direct_execution_status'
  )

export function hasSuccessfulSimulation(
  executions: ExecutionRecord[],
  decisionId: string,
): boolean {
  return executions.some(
    (execution) =>
      execution.decision_id === decisionId
      && isSimulation(execution)
      && execution.status === 'simulated',
  )
}

export function deriveExecutionStage(
  executions: ExecutionRecord[],
  decisionId: string,
): WorkspaceStage {
  const rows = executions
    .filter((execution) => execution.decision_id === decisionId)
    .sort((left, right) =>
      right.created_at.localeCompare(left.created_at) || right.id - left.id,
    )
  const latestMcp = rows.find(isMcp)
  if (latestMcp?.status === 'completed') return 'completed'
  if (latestMcp?.status === 'failed') return 'failed'
  if (latestMcp?.status === 'pending' || latestMcp?.status === 'running') {
    return 'executing'
  }
  if (hasSuccessfulSimulation(rows, decisionId)) return 'simulation_ready'
  return 'unknown'
}

export function derivePersistedTasks(
  executions: ExecutionRecord[],
): WorkspaceTask[] {
  const latestByDecision = new Map<string, ExecutionRecord>()
  for (const execution of executions) {
    const current = latestByDecision.get(execution.decision_id)
    if (
      !current
      || execution.created_at > current.created_at
      || (execution.created_at === current.created_at && execution.id > current.id)
    ) {
      latestByDecision.set(execution.decision_id, execution)
    }
  }
  return [...latestByDecision.values()]
    .sort((left, right) =>
      right.created_at.localeCompare(left.created_at) || right.id - left.id,
    )
    .map((execution) => ({
      decisionId: execution.decision_id,
      title: `Transfer · ${execution.decision_id.slice(0, 8)}`,
      stage: deriveExecutionStage(executions, execution.decision_id),
      latestAt: execution.created_at,
    }))
}
