import type { Health } from '../types'
import type { WorkspaceTask } from '../workspace'
import { Icon } from './Icon'

interface TaskSidebarProps {
  health: Health | null
  tasks: WorkspaceTask[]
  activeDecisionId?: string
  currentTitle: string
  newTaskDisabled: boolean
  onNewTask(): void
  onSelectTask(decisionId: string): void
  onOpenSettings(): void
}

export function TaskSidebar({
  health,
  tasks,
  activeDecisionId,
  currentTitle,
  newTaskDisabled,
  onNewTask,
  onSelectTask,
  onOpenSettings,
}: TaskSidebarProps) {
  const decisionStatus = health && health.decision_provider !== 'deterministic'
    ? `LLM ${health.decision_provider} ${health.decision_model ?? 'ready'}`
    : 'Deterministic decision fallback'
  return (
    <nav className="task-sidebar" aria-label="VaultMind tasks">
      <div className="brand"><span className="brand-mark">V</span><strong>VaultMind</strong></div>
      <button
        className="new-task"
        type="button"
        disabled={newTaskDisabled}
        onClick={onNewTask}
      >
        <Icon name="plus" />New Task
      </button>
      <p className="nav-label">Current</p>
      <div className="current-task" aria-current="page">{currentTitle || 'Untitled task'}</div>
      <p className="nav-label">Recent executions</p>
      <div className="task-list">
        {tasks.length === 0 && <p className="empty">No persisted executions</p>}
        {tasks.map((task) => (
          <button
            key={task.decisionId}
            type="button"
            className="task-row"
            aria-current={task.decisionId === activeDecisionId ? 'page' : undefined}
            onClick={() => onSelectTask(task.decisionId)}
          >
            <span>{task.title}</span>
            <small>{task.stage.replace('_', ' ')}</small>
          </button>
        ))}
      </div>
      <div className="sidebar-status">
        <span>{health?.simulation.configured ? 'REST simulation ready' : 'REST simulation unavailable'}</span>
        <span>{health?.mcp.ready ? 'MCP ready' : 'MCP unavailable'}</span>
        <span>{decisionStatus}</span>
        <span>Sepolia · 11155111</span>
      </div>
      <button className="settings-button" type="button" onClick={onOpenSettings}><Icon name="settings" />Settings</button>
    </nav>
  )
}
