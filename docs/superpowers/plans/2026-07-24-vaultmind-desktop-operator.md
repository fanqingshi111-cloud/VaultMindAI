# VaultMind Desktop Operator Interface Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the flat VaultMind dashboard with an English-only, desktop-only, three-column operator workspace that exposes one safe next action and preserves the approved REST-simulation/KeeperHub-MCP execution boundary.

**Architecture:** Keep `App` as the workflow state owner and the existing `VaultMindApi` as the only data boundary. Add pure workspace selectors for persisted task history and execution state, then compose focused sidebar, activity, inspector, review, and receipt components around those selectors. Reuse the existing backend endpoints and types; do not introduce browser-to-KeeperHub access or backend contract changes.

**Tech Stack:** React 19.2, TypeScript 6.0, Vite 8.1, Vitest 4.1, Testing Library 16.3, CSS, existing VaultMind FastAPI endpoints.

## Global Constraints

- Product language is English.
- The supported viewport is desktop only, with a minimum width of 1280px.
- Use a fixed 256px left sidebar and a fixed 360px right inspector.
- Use neutral near-black and dark-gray surfaces with one low-saturation blue accent.
- Use muted green, amber, and red only for semantic status.
- Do not add a component framework, icon dependency, chart library, or state-management library.
- KeeperHub REST is used only for dry-run simulation.
- KeeperHub MCP is the only live write and live-status path.
- No REST live fallback and no automatic live-transfer retry.
- Live execution requires a matching analyzed decision, allowed risk evaluation, successful simulation, backend live gate, MCP readiness, and explicit acknowledgement.
- Reuse the existing VaultMind API and types; do not change backend endpoints.
- Never expose KeeperHub credentials or raw authentication data in browser state.
- Preserve completed evidence when a later refresh fails.
- Do not modify or stage `准备工作/`, `backend/.env`, `backend/vaultmind.db`, or `.superpowers/sdd/progress.md`.

---

## File Structure

### New files

- `frontend/src/workspace.ts` — pure task-history and execution-stage selectors.
- `frontend/src/workspace.test.ts` — selector unit tests.
- `frontend/src/components/AppShell.tsx` — semantic three-column desktop shell.
- `frontend/src/components/Icon.tsx` — dependency-free thin-line interface icons.
- `frontend/src/components/TaskSidebar.tsx` — new-task control, current task, persisted execution-backed history, and readiness.
- `frontend/src/components/TaskSidebar.test.tsx` — sidebar behavior and labeling tests.
- `frontend/src/components/SystemPanel.tsx` — read-only system/settings dialog.
- `frontend/src/components/AgentActivity.tsx` — truthful workflow activity stream.
- `frontend/src/components/ObjectiveComposer.tsx` — objective input and sole next action.
- `frontend/src/components/DecisionSummary.tsx` — compact decision/risk summary.
- `frontend/src/components/AgentActivity.test.tsx` — activity and next-action tests.
- `frontend/src/components/ContextInspector.tsx` — Context, Decision, Execution, and Audit tabs.
- `frontend/src/components/ContextInspector.test.tsx` — tab semantics and evidence tests.
- `frontend/src/components/ExecutionReview.tsx` — explicit live-execution acknowledgement surface.
- `frontend/src/components/ExecutionReview.test.tsx` — binding, acknowledgement, and focus tests.
- `frontend/src/components/TransactionReceipt.tsx` — final or unresolved chain evidence.
- `frontend/src/components/StatusBanner.tsx` — sanitized actionable error/status messages.

### Modified files

- `frontend/src/App.tsx` — workflow orchestration and composition.
- `frontend/src/App.test.tsx` — end-to-end component workflow and regression coverage.
- `frontend/src/index.css` — complete desktop visual system and layout.

### Removed files after replacement coverage passes

- `frontend/src/components/Overview.tsx`
- `frontend/src/components/AgentDecision.tsx`
- `frontend/src/components/AuditTimeline.tsx`
- `frontend/src/components/TransactionExplorer.tsx`
- `frontend/src/components/LiveConfirmDialog.tsx`

---

### Task 1: Add Pure Workspace Selectors

**Files:**
- Create: `frontend/src/workspace.ts`
- Create: `frontend/src/workspace.test.ts`

**Interfaces:**
- Consumes: `ExecutionRecord` from `frontend/src/types.ts`.
- Produces:
  - `WorkspaceStage`
  - `WorkspaceTask`
  - `derivePersistedTasks(executions: ExecutionRecord[]): WorkspaceTask[]`
  - `hasSuccessfulSimulation(executions: ExecutionRecord[], decisionId: string): boolean`
  - `deriveExecutionStage(executions: ExecutionRecord[], decisionId: string): WorkspaceStage`

- [ ] **Step 1: Write failing selector tests**

Create `frontend/src/workspace.test.ts`:

```ts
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
```

- [ ] **Step 2: Run the selector test to verify RED**

Run:

```powershell
npm test -- --run src/workspace.test.ts
```

Expected: FAIL because `./workspace` does not exist.

- [ ] **Step 3: Implement the selectors**

Create `frontend/src/workspace.ts`:

```ts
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
```

- [ ] **Step 4: Run selector tests to verify GREEN**

Run:

```powershell
npm test -- --run src/workspace.test.ts
```

Expected: 1 file passed, 3 tests passed.

- [ ] **Step 5: Commit the selector unit**

```powershell
git add frontend/src/workspace.ts frontend/src/workspace.test.ts
git commit -m "feat: add operator workspace selectors"
```

---

### Task 2: Build the Desktop Shell and Task Sidebar

**Files:**
- Create: `frontend/src/components/AppShell.tsx`
- Create: `frontend/src/components/Icon.tsx`
- Create: `frontend/src/components/TaskSidebar.tsx`
- Create: `frontend/src/components/TaskSidebar.test.tsx`
- Create: `frontend/src/components/SystemPanel.tsx`

**Interfaces:**
- Consumes: `Health`, `WorkspaceTask`, current objective title, and callbacks.
- Produces:
  - `AppShell({ sidebar, workspace, inspector }: AppShellProps)`
  - `Icon({ name, size }: { name: IconName; size?: number })`
  - `TaskSidebar({ health, tasks, activeDecisionId, currentTitle, onNewTask, onSelectTask, onOpenSettings }: TaskSidebarProps)`
  - `SystemPanel({ health, apiTarget, onClose }: SystemPanelProps)`

- [ ] **Step 1: Write failing sidebar tests**

Create `frontend/src/components/TaskSidebar.test.tsx`:

```tsx
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { REST_SIMULATION_ENDPOINT } from '../types'
import { TaskSidebar } from './TaskSidebar'

const health = {
  status: 'ok' as const,
  live_enabled: false,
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
        onNewTask={vi.fn()}
        onSelectTask={onSelectTask}
        onOpenSettings={vi.fn()}
      />,
    )

    expect(screen.getByText('Preserve capital')).toBeVisible()
    expect(screen.getByText('REST simulation ready')).toBeVisible()
    expect(screen.getByText('MCP ready')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: /Transfer · decision/ }))
    expect(onSelectTask).toHaveBeenCalledWith('decision-1')
  })
})
```

- [ ] **Step 2: Run the sidebar test to verify RED**

Run:

```powershell
npm test -- --run src/components/TaskSidebar.test.tsx
```

Expected: FAIL because `TaskSidebar` does not exist.

- [ ] **Step 3: Implement shell, sidebar, and read-only system panel**

Create `frontend/src/components/AppShell.tsx`:

```tsx
import type { ReactNode } from 'react'

interface AppShellProps {
  sidebar: ReactNode
  workspace: ReactNode
  inspector: ReactNode
}

export function AppShell({ sidebar, workspace, inspector }: AppShellProps) {
  return (
    <main className="app-shell">
      <aside className="app-sidebar">{sidebar}</aside>
      <section className="app-workspace">{workspace}</section>
      <aside className="app-inspector">{inspector}</aside>
    </main>
  )
}
```

Create `frontend/src/components/Icon.tsx`:

```tsx
import type { ReactNode } from 'react'

export type IconName = 'plus' | 'settings' | 'close' | 'external'

const paths: Record<IconName, ReactNode> = {
  plus: <path d="M12 5v14M5 12h14" />,
  settings: <path d="M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8Zm8 4 2-1-2-4-2 .5L16 5l.5-2h-5L12 5 9.5 7.5 7 7 5 11l2 1-2 1 2 4 2.5-.5L12 19l-.5 2h5L16 19l2-2.5 2 .5 2-4-2-1Z" />,
  close: <path d="m6 6 12 12M18 6 6 18" />,
  external: <path d="M14 5h5v5M19 5l-9 9M18 13v6H5V6h6" />,
}

export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {paths[name]}
    </svg>
  )
}
```

Create `frontend/src/components/TaskSidebar.tsx`:

```tsx
import type { Health } from '../types'
import type { WorkspaceTask } from '../workspace'
import { Icon } from './Icon'

interface TaskSidebarProps {
  health: Health | null
  tasks: WorkspaceTask[]
  activeDecisionId?: string
  currentTitle: string
  onNewTask(): void
  onSelectTask(decisionId: string): void
  onOpenSettings(): void
}

export function TaskSidebar({
  health,
  tasks,
  activeDecisionId,
  currentTitle,
  onNewTask,
  onSelectTask,
  onOpenSettings,
}: TaskSidebarProps) {
  return (
    <nav className="task-sidebar" aria-label="VaultMind tasks">
      <div className="brand"><span className="brand-mark">V</span><strong>VaultMind</strong></div>
      <button className="new-task" type="button" onClick={onNewTask}><Icon name="plus" />New Task</button>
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
        <span>Sepolia · 11155111</span>
      </div>
      <button className="settings-button" type="button" onClick={onOpenSettings}><Icon name="settings" />Settings</button>
    </nav>
  )
}
```

Create `frontend/src/components/SystemPanel.tsx`:

```tsx
import type { Health } from '../types'
import { Icon } from './Icon'

interface SystemPanelProps {
  health: Health | null
  apiTarget: string
  onClose(): void
}

export function SystemPanel({ health, apiTarget, onClose }: SystemPanelProps) {
  const closeRef = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    closeRef.current?.focus()
    return () => previous?.focus()
  }, [])
  return (
    <div className="dialog-backdrop" role="presentation">
      <section
        className="system-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="system-title"
        onKeyDown={(event) => {
          if (event.key === 'Escape') onClose()
          if (event.key === 'Tab') {
            event.preventDefault()
            closeRef.current?.focus()
          }
        }}
      >
        <div className="panel-title-row">
          <div><p className="eyebrow">Read only</p><h2 id="system-title">System settings</h2></div>
          <button ref={closeRef} type="button" className="icon-button" aria-label="Close settings" onClick={onClose}><Icon name="close" /></button>
        </div>
        <dl className="detail-list">
          <div><dt>API target</dt><dd>{apiTarget}</dd></div>
          <div><dt>Network</dt><dd>Ethereum Sepolia · 11155111</dd></div>
          <div><dt>Live execution</dt><dd>{health?.live_enabled ? 'Enabled' : 'Disabled'}</dd></div>
          <div><dt>REST simulation</dt><dd>{health?.simulation.configured ? 'Ready' : 'Unavailable'}</dd></div>
          <div><dt>KeeperHub MCP</dt><dd>{health?.mcp.ready ? 'Ready' : 'Unavailable'}</dd></div>
        </dl>
      </section>
    </div>
  )
}
```

Add these imports at the top of `SystemPanel.tsx`:

```tsx
import { useEffect, useRef } from 'react'
```

- [ ] **Step 4: Run sidebar tests to verify GREEN**

Run:

```powershell
npm test -- --run src/components/TaskSidebar.test.tsx
```

Expected: 1 file passed, 1 test passed.

- [ ] **Step 5: Commit the shell unit**

```powershell
git add frontend/src/components/AppShell.tsx frontend/src/components/Icon.tsx frontend/src/components/TaskSidebar.tsx frontend/src/components/TaskSidebar.test.tsx frontend/src/components/SystemPanel.tsx
git commit -m "feat: add desktop operator shell"
```

---

### Task 3: Add the Activity Stream and Single Next Action

**Files:**
- Create: `frontend/src/components/AgentActivity.tsx`
- Create: `frontend/src/components/ObjectiveComposer.tsx`
- Create: `frontend/src/components/DecisionSummary.tsx`
- Create: `frontend/src/components/AgentActivity.test.tsx`

**Interfaces:**
- Consumes: `AnalyzeResult`, `ExecuteResult`, pending state, simulation evidence, and callbacks.
- Produces:
  - `OperatorAction = 'analyze' | 'simulate' | 'review' | null`
  - `AgentActivity({ analysis, result, pending, simulationReady, onSelectDecision, onSelectExecution }: AgentActivityProps)`
  - `ObjectiveComposer({ objective, pending, nextAction, disabledReason, onObjectiveChange, onAnalyze, onSimulate, onReview }: ObjectiveComposerProps)`
  - `DecisionSummary({ analysis, onInspect }: DecisionSummaryProps)`

- [ ] **Step 1: Write failing activity tests**

Create `frontend/src/components/AgentActivity.test.tsx`:

```tsx
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { ObjectiveComposer } from './ObjectiveComposer'

describe('ObjectiveComposer', () => {
  it('renders one primary action at a time', () => {
    const props = {
      objective: 'Preserve capital',
      pending: null,
      disabledReason: null,
      onObjectiveChange: vi.fn(),
      onAnalyze: vi.fn(),
      onSimulate: vi.fn(),
      onReview: vi.fn(),
    } as const
    const { rerender } = render(<ObjectiveComposer {...props} nextAction="analyze" />)
    expect(screen.getByRole('button', { name: 'Analyze' })).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Run Simulation' })).not.toBeInTheDocument()

    rerender(<ObjectiveComposer {...props} nextAction="simulate" />)
    expect(screen.getByRole('button', { name: 'Run Simulation' })).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Analyze' })).not.toBeInTheDocument()

    rerender(<ObjectiveComposer {...props} nextAction="review" />)
    expect(screen.getByRole('button', { name: 'Review & Execute' })).toBeVisible()
  })

  it('explains why the current action is unavailable', () => {
    render(
      <ObjectiveComposer
        objective="Preserve capital"
        pending={null}
        nextAction="simulate"
        disabledReason="REST simulation is unavailable."
        onObjectiveChange={vi.fn()}
        onAnalyze={vi.fn()}
        onSimulate={vi.fn()}
        onReview={vi.fn()}
      />,
    )
    expect(screen.getByRole('button', { name: 'Run Simulation' })).toBeDisabled()
    expect(screen.getByText('REST simulation is unavailable.')).toBeVisible()
  })
})
```

- [ ] **Step 2: Run the activity test to verify RED**

Run:

```powershell
npm test -- --run src/components/AgentActivity.test.tsx
```

Expected: FAIL because `ObjectiveComposer` does not exist.

- [ ] **Step 3: Implement the activity components**

Create `frontend/src/components/ObjectiveComposer.tsx`:

```tsx
export type OperatorAction = 'analyze' | 'simulate' | 'review' | null

interface ObjectiveComposerProps {
  objective: string
  pending: 'analyze' | 'simulate' | 'live' | null
  nextAction: OperatorAction
  disabledReason: string | null
  onObjectiveChange(value: string): void
  onAnalyze(): void
  onSimulate(): void
  onReview(): void
}

const labels = {
  analyze: 'Analyze',
  simulate: 'Run Simulation',
  review: 'Review & Execute',
} as const

export function ObjectiveComposer(props: ObjectiveComposerProps) {
  const action = props.nextAction
  const callback = action === 'analyze'
    ? props.onAnalyze
    : action === 'simulate'
      ? props.onSimulate
      : props.onReview
  return (
    <div className="objective-composer">
      <label htmlFor="objective">Treasury objective</label>
      <textarea
        id="objective"
        rows={3}
        value={props.objective}
        onChange={(event) => props.onObjectiveChange(event.target.value)}
      />
      <div className="composer-footer">
        <span className="composer-note">
          {action === 'simulate' ? 'Simulation only · No funds moved' : props.disabledReason}
        </span>
        {action && (
          <button
            type="button"
            className="primary-action"
            disabled={props.pending !== null || Boolean(props.disabledReason)}
            onClick={callback}
          >
            {props.pending ? 'Working…' : labels[action]}
          </button>
        )}
      </div>
    </div>
  )
}
```

Create `frontend/src/components/DecisionSummary.tsx`:

```tsx
import type { AnalyzeResult } from '../types'

export function DecisionSummary({
  analysis,
  onInspect,
}: {
  analysis: AnalyzeResult
  onInspect(): void
}) {
  const { decision, risk_preview: risk } = analysis
  return (
    <button type="button" className="decision-summary" onClick={onInspect}>
      <span className={`status-dot ${risk.allowed ? 'success' : 'blocked'}`} />
      <span><small>Agent decision</small><strong>{decision.action}</strong></span>
      <span><small>Amount</small><strong>{decision.amount} {decision.token}</strong></span>
      <span><small>Network</small><strong>Sepolia</strong></span>
      <span><small>Confidence</small><strong>{Math.round(decision.confidence * 100)}%</strong></span>
      <span className="summary-result">{risk.allowed ? 'Risk passed' : 'Blocked'}</span>
    </button>
  )
}
```

Create `frontend/src/components/AgentActivity.tsx`:

```tsx
import type { AnalyzeResult, ExecuteResult } from '../types'
import { DecisionSummary } from './DecisionSummary'
import { TransactionReceipt } from './TransactionReceipt'

interface AgentActivityProps {
  analysis: AnalyzeResult | null
  result: ExecuteResult | null
  pending: 'analyze' | 'simulate' | 'live' | null
  simulationReady: boolean
  onSelectDecision(): void
  onSelectExecution(): void
}

export function AgentActivity(props: AgentActivityProps) {
  return (
    <div className="agent-activity" aria-live="polite">
      <div className="workspace-heading">
        <p className="eyebrow">Agent activity</p>
        <h1>Sepolia treasury operation</h1>
      </div>
      {!props.analysis && !props.pending && (
        <div className="welcome-state">
          <h2>What should VaultMind evaluate?</h2>
          <p>Describe the objective. Analysis cannot move funds.</p>
        </div>
      )}
      {props.pending === 'analyze' && <p className="activity-running">Analyzing portfolio, market context, and policy…</p>}
      {props.analysis && <DecisionSummary analysis={props.analysis} onInspect={props.onSelectDecision} />}
      {props.pending === 'simulate' && <p className="activity-running">Running KeeperHub REST dry-run…</p>}
      {props.simulationReady && (
        <button type="button" className="activity-event" onClick={props.onSelectExecution}>
          <span className="status-dot success" />
          <span><strong>Simulation completed</strong><small>No funds moved</small></span>
        </button>
      )}
      {props.pending === 'live' && <p className="activity-running">Submitting via KeeperHub MCP…</p>}
      {props.result?.execution_receipt && (
        <TransactionReceipt receipt={props.result.execution_receipt} />
      )}
    </div>
  )
}
```

`TransactionReceipt` is created in Task 4. Until Task 4 lands, create a temporary
test-only stub export at `frontend/src/components/TransactionReceipt.tsx`:

```tsx
import type { ExecutionReceipt } from '../types'

export function TransactionReceipt({ receipt }: { receipt: ExecutionReceipt }) {
  return <div>Transaction status: {receipt.status}</div>
}
```

- [ ] **Step 4: Run activity tests to verify GREEN**

Run:

```powershell
npm test -- --run src/components/AgentActivity.test.tsx
```

Expected: 1 file passed, 2 tests passed.

- [ ] **Step 5: Commit the activity unit**

```powershell
git add frontend/src/components/AgentActivity.tsx frontend/src/components/ObjectiveComposer.tsx frontend/src/components/DecisionSummary.tsx frontend/src/components/AgentActivity.test.tsx frontend/src/components/TransactionReceipt.tsx
git commit -m "feat: add guided agent activity workflow"
```

---

### Task 4: Build the Context Inspector and Evidence Views

**Files:**
- Create: `frontend/src/components/ContextInspector.tsx`
- Create: `frontend/src/components/ContextInspector.test.tsx`
- Modify: `frontend/src/components/TransactionReceipt.tsx`

**Interfaces:**
- Consumes: `Health`, `Portfolio`, `Market`, `AnalyzeResult`, `ExecuteResult`, `ExecutionRecord[]`, `AuditEvent[]`.
- Produces:
  - `InspectorTab = 'context' | 'decision' | 'execution' | 'audit'`
  - `ContextInspector({ activeTab, onTabChange, health, portfolio, market, analysis, result, executions, events, selectedDecisionId }: ContextInspectorProps)`
  - `TransactionReceipt({ receipt }: { receipt: ExecutionReceipt })`

- [ ] **Step 1: Write failing inspector tests**

Create `frontend/src/components/ContextInspector.test.tsx` with a shared fully
typed fixture and these assertions:

```tsx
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
```

- [ ] **Step 2: Run inspector tests to verify RED**

Run:

```powershell
npm test -- --run src/components/ContextInspector.test.tsx
```

Expected: FAIL because `ContextInspector` does not exist.

- [ ] **Step 3: Implement inspector and final receipt**

Implement `frontend/src/components/ContextInspector.tsx` with:

```tsx
import type {
  AnalyzeResult,
  AuditEvent,
  ExecuteResult,
  ExecutionRecord,
  Health,
  Market,
  Portfolio,
} from '../types'

export type InspectorTab = 'context' | 'decision' | 'execution' | 'audit'

export interface ContextInspectorProps {
  activeTab: InspectorTab
  onTabChange(tab: InspectorTab): void
  health: Health | null
  portfolio: Portfolio | null
  market: Market | null
  analysis: AnalyzeResult | null
  result: ExecuteResult | null
  executions: ExecutionRecord[]
  events: AuditEvent[]
  selectedDecisionId?: string
}

const tabs: { id: InspectorTab; label: string }[] = [
  { id: 'context', label: 'Context' },
  { id: 'decision', label: 'Decision' },
  { id: 'execution', label: 'Execution' },
  { id: 'audit', label: 'Audit' },
]

export function ContextInspector(props: ContextInspectorProps) {
  const relevantExecutions = props.executions.filter(
    (row) => row.decision_id === props.selectedDecisionId,
  )
  const relevantEvents = props.events.filter(
    (event) => !props.selectedDecisionId || event.decision_id === props.selectedDecisionId,
  )
  return (
    <section className="context-inspector">
      <div className="inspector-tabs" role="tablist" aria-label="Task inspector">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={props.activeTab === tab.id}
            onClick={() => props.onTabChange(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </div>
      <div className="inspector-content" role="tabpanel">
        {props.activeTab === 'context' && (
          <dl className="detail-list">
            <div><dt>Available</dt><dd>{props.portfolio ? `${props.portfolio.available_balance} ${props.portfolio.base_asset}` : '—'}</dd></div>
            <div><dt>Reserved</dt><dd>{props.portfolio ? `${props.portfolio.reserved_balance} ${props.portfolio.base_asset}` : '—'}</dd></div>
            <div><dt>Risk profile</dt><dd>{props.portfolio?.risk_profile ?? '—'}</dd></div>
            <div><dt>REST simulation</dt><dd>{props.health?.simulation.configured ? 'Ready' : 'Unavailable'}</dd></div>
            <div><dt>KeeperHub MCP</dt><dd>{props.health?.mcp.ready ? 'Ready' : 'Unavailable'}</dd></div>
            <div><dt>Market signals</dt><dd>{props.market?.opportunities.length ?? 0}</dd></div>
          </dl>
        )}
        {props.activeTab === 'decision' && (
          props.analysis ? (
            <>
              <dl className="detail-list">
                <div><dt>Decision ID</dt><dd className="mono">{props.analysis.decision.id}</dd></div>
                <div><dt>Action</dt><dd>{props.analysis.decision.action}</dd></div>
                <div><dt>Recipient</dt><dd className="mono break-all">{props.analysis.decision.target_address ?? 'None'}</dd></div>
                <div><dt>Reason</dt><dd>{props.analysis.decision.reason}</dd></div>
              </dl>
              <ul className="risk-list">
                {props.analysis.risk_preview.checks.map((check) => (
                  <li key={check.name}><strong>{check.passed ? 'Pass' : 'Fail'}</strong><span>{check.name}</span><small>{check.detail}</small></li>
                ))}
              </ul>
            </>
          ) : <p className="empty">No analyzed decision</p>
        )}
        {props.activeTab === 'execution' && (
          relevantExecutions.length ? relevantExecutions.map((row) => (
            <article className="evidence-row" key={row.id}>
              <strong>{row.transport === 'keeperhub_rest' ? 'KeeperHub REST simulation' : row.tool_name === 'execute_transfer' ? 'KeeperHub MCP submission' : 'KeeperHub MCP status'}</strong>
              <span>{row.status}</span>
              {row.gas_estimate && <small>Gas estimate: {row.gas_estimate}</small>}
              {row.transaction_link && <a href={row.transaction_link} target="_blank" rel="noreferrer">Open Sepolia transaction</a>}
            </article>
          )) : <p className="empty">No execution evidence</p>
        )}
        {props.activeTab === 'audit' && (
          relevantEvents.length ? <ol className="audit-list">{relevantEvents.map((event) => (
            <li key={event.id}><time dateTime={event.created_at}>{new Date(event.created_at).toLocaleTimeString()}</time><strong>{event.event_type}</strong><p>{event.message}</p></li>
          ))}</ol> : <p className="empty">No audit events</p>
        )}
      </div>
    </section>
  )
}
```

Replace `frontend/src/components/TransactionReceipt.tsx` with:

```tsx
import type { ExecutionReceipt } from '../types'

export function TransactionReceipt({ receipt }: { receipt: ExecutionReceipt }) {
  const unresolved = receipt.status === 'pending' || receipt.status === 'running'
  return (
    <article className="transaction-receipt">
      <div>
        <small>Transaction receipt</small>
        <strong>{unresolved ? 'Status pending' : receipt.status}</strong>
      </div>
      {receipt.execution_id && <code>{receipt.execution_id}</code>}
      {receipt.transaction_hash && <code className="break-all">{receipt.transaction_hash}</code>}
      {receipt.transaction_link && (
        <a href={receipt.transaction_link} target="_blank" rel="noreferrer">
          Open Sepolia transaction
        </a>
      )}
      {receipt.error && <p className="error-copy">{receipt.error}</p>}
    </article>
  )
}
```

- [ ] **Step 4: Run inspector tests to verify GREEN**

Run:

```powershell
npm test -- --run src/components/ContextInspector.test.tsx
```

Expected: 1 file passed, 2 tests passed.

- [ ] **Step 5: Commit the inspector unit**

```powershell
git add frontend/src/components/ContextInspector.tsx frontend/src/components/ContextInspector.test.tsx frontend/src/components/TransactionReceipt.tsx
git commit -m "feat: add task context inspector"
```

---

### Task 5: Add Explicit Execution Review

**Files:**
- Create: `frontend/src/components/ExecutionReview.tsx`
- Create: `frontend/src/components/ExecutionReview.test.tsx`
- Create: `frontend/src/components/StatusBanner.tsx`

**Interfaces:**
- Consumes: current `AnalyzeResult`, the matching successful REST `ExecutionRecord`, live gate reason, and live-pending state.
- Produces:
  - `ExecutionReview({ analysis, simulation, liveBlockReason, pending, onCancel, onConfirm }: ExecutionReviewProps)`
  - `StatusBanner({ message, tone }: { message: string; tone: 'info' | 'warning' | 'error' })`

- [ ] **Step 1: Write failing execution-review tests**

Create `frontend/src/components/ExecutionReview.test.tsx`:

```tsx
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
```

- [ ] **Step 2: Run execution-review tests to verify RED**

Run:

```powershell
npm test -- --run src/components/ExecutionReview.test.tsx
```

Expected: FAIL because `ExecutionReview` does not exist.

- [ ] **Step 3: Implement execution review and status banner**

Create `frontend/src/components/ExecutionReview.tsx`:

```tsx
import { useEffect, useRef, useState } from 'react'

import type { AnalyzeResult, ExecutionRecord } from '../types'

export interface ExecutionReviewProps {
  analysis: AnalyzeResult
  simulation: ExecutionRecord
  liveBlockReason: string | null
  pending: boolean
  onCancel(): void
  onConfirm(decisionId: string): void
}

export function ExecutionReview(props: ExecutionReviewProps) {
  const [acknowledged, setAcknowledged] = useState(false)
  const dialogRef = useRef<HTMLElement>(null)
  const cancelRef = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    cancelRef.current?.focus()
    return () => previous?.focus()
  }, [])
  function handleKeyDown(event: React.KeyboardEvent<HTMLElement>) {
    if (event.key === 'Escape' && !props.pending) {
      event.preventDefault()
      props.onCancel()
      return
    }
    if (event.key !== 'Tab') return
    const focusable = Array.from(
      dialogRef.current?.querySelectorAll<HTMLElement>(
        'button:not(:disabled), input:not(:disabled)',
      ) ?? [],
    )
    if (focusable.length === 0) {
      event.preventDefault()
      dialogRef.current?.focus()
      return
    }
    const first = focusable[0]
    const last = focusable[focusable.length - 1]
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault()
      last.focus()
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault()
      first.focus()
    }
  }
  const decision = props.analysis.decision
  return (
    <div className="dialog-backdrop" role="presentation">
      <section
        ref={dialogRef}
        className="execution-review"
        role="dialog"
        aria-modal="true"
        aria-labelledby="review-title"
        tabIndex={-1}
        onKeyDown={handleKeyDown}
      >
        <p className="eyebrow warning">Human authorization required</p>
        <h2 id="review-title">Review Sepolia execution</h2>
        <dl className="detail-list">
          <div><dt>Amount</dt><dd>{decision.amount} {decision.token}</dd></div>
          <div><dt>Network</dt><dd>Ethereum Sepolia · {decision.chain_id}</dd></div>
          <div><dt>Recipient</dt><dd className="mono break-all">{decision.target_address}</dd></div>
          <div><dt>Sender</dt><dd className="mono break-all">{props.simulation.sender_address}</dd></div>
          <div><dt>REST simulation</dt><dd>Passed · No funds moved</dd></div>
          <div><dt>Gas estimate</dt><dd>{props.simulation.gas_estimate ?? 'Unavailable'}</dd></div>
        </dl>
        {props.liveBlockReason && <p className="status-banner error">{props.liveBlockReason}</p>}
        <label className="acknowledgement">
          <input
            type="checkbox"
            checked={acknowledged}
            onChange={(event) => setAcknowledged(event.target.checked)}
            disabled={props.pending}
          />
          I reviewed the full recipient, amount, network, and simulation result.
        </label>
        <div className="dialog-actions">
          <button ref={cancelRef} type="button" onClick={props.onCancel} disabled={props.pending}>Cancel</button>
          <button
            type="button"
            className="danger-action"
            disabled={!acknowledged || Boolean(props.liveBlockReason) || props.pending}
            onClick={() => props.onConfirm(decision.id)}
          >
            {props.pending ? 'Submitting…' : 'Execute via KeeperHub MCP'}
          </button>
        </div>
      </section>
    </div>
  )
}
```

Create `frontend/src/components/StatusBanner.tsx`:

```tsx
export function StatusBanner({
  message,
  tone,
}: {
  message: string
  tone: 'info' | 'warning' | 'error'
}) {
  return <div className={`status-banner ${tone}`} role={tone === 'error' ? 'alert' : 'status'}>{message}</div>
}
```

- [ ] **Step 4: Run execution-review tests to verify GREEN**

Run:

```powershell
npm test -- --run src/components/ExecutionReview.test.tsx
```

Expected: 1 file passed, 3 tests passed.

- [ ] **Step 5: Commit the review unit**

```powershell
git add frontend/src/components/ExecutionReview.tsx frontend/src/components/ExecutionReview.test.tsx frontend/src/components/StatusBanner.tsx
git commit -m "feat: add explicit MCP execution review"
```

---

### Task 6: Integrate the Workflow in App

**Files:**
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/App.test.tsx`
- Delete after GREEN:
  - `frontend/src/components/Overview.tsx`
  - `frontend/src/components/AgentDecision.tsx`
  - `frontend/src/components/AuditTimeline.tsx`
  - `frontend/src/components/TransactionExplorer.tsx`
  - `frontend/src/components/LiveConfirmDialog.tsx`

**Interfaces:**
- Consumes all interfaces produced by Tasks 1–5 and the unchanged `VaultMindApi`.
- Produces the complete operator workflow and keeps `App({ api = apiClient })` unchanged for test injection.

- [ ] **Step 1: Replace obsolete dashboard assertions with failing operator-workflow tests**

Keep the existing `fakeApi`, `readyLiveHealth`, and fixtures in
`frontend/src/App.test.tsx`. Replace assertions tied to `Overview`,
`Transaction explorer`, and the three-button row. Add these integration tests:

```tsx
import type { ExecutionRecord } from './types'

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
  })
  render(<App api={api as never} />)
  await userEvent.click(await screen.findByRole('button', { name: 'Analyze' }))
  expect(screen.getByRole('button', { name: 'Run Simulation' })).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Review & Execute' })).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Run Simulation' }))
  expect(await screen.findByText('Simulation completed')).toBeVisible()
  expect(screen.getByRole('button', { name: 'Review & Execute' })).toBeVisible()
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
```

- [ ] **Step 2: Run App tests to verify RED**

Run:

```powershell
npm test -- --run src/App.test.tsx
```

Expected: FAIL because the old dashboard does not expose the three-column
workspace or single-next-action workflow.

- [ ] **Step 3: Recompose App around the new components**

Modify `frontend/src/App.tsx` to:

1. Keep the existing initial parallel reads and API request functions.
2. Add state:

```tsx
const [activeInspectorTab, setActiveInspectorTab] = useState<InspectorTab>('context')
const [selectedDecisionId, setSelectedDecisionId] = useState<string>()
const [reviewing, setReviewing] = useState(false)
const [settingsOpen, setSettingsOpen] = useState(false)
const [liveStatusUnknown, setLiveStatusUnknown] = useState(false)
```

3. Derive persisted tasks and matching simulation:

```tsx
const tasks = useMemo(() => derivePersistedTasks(executions), [executions])
const activeDecisionId = selectedDecisionId ?? analysis?.decision.id
const matchingSimulation = useMemo(
  () => executions
    .filter((row) =>
      row.decision_id === activeDecisionId
      && row.transport === 'keeperhub_rest'
      && row.tool_name === 'execute_transfer_simulation'
      && row.status === 'simulated',
    )
    .sort((left, right) =>
      right.created_at.localeCompare(left.created_at) || right.id - left.id,
    )[0],
  [activeDecisionId, executions],
)
```

4. Derive the one next action:

```tsx
const nextAction: OperatorAction = !analysis
  ? 'analyze'
  : liveStatusUnknown || !analysis.risk_preview.allowed || !analysis.decision.requires_execution
    ? null
    : !matchingSimulation
      ? 'simulate'
      : 'review'
```

5. Keep the live gate fail-closed and add matching simulation:

```tsx
const liveBlockReason = useMemo(() => {
  if (!health?.simulation.configured) return 'REST simulation is not configured.'
  if (!health?.mcp.ready) return 'KeeperHub MCP is not ready.'
  if (!health.live_enabled) return 'Live execution is disabled by backend configuration.'
  if (!analysis?.decision.requires_execution) return 'No executable decision is available.'
  if (!analysis.risk_preview.allowed) return analysis.risk_preview.blocked_reason ?? 'Risk evaluation blocked execution.'
  if (!analysis.decision.target_address) return 'The decision has no recipient address.'
  if (!matchingSimulation) return 'A successful simulation for this decision is required.'
  if (liveStatusUnknown) return 'Execution status unknown. Check Audit before retrying.'
  return null
}, [analysis, health, liveStatusUnknown, matchingSimulation])
```

6. Add exact task reset and evidence refresh helpers:

```tsx
function resetTask() {
  setAnalysis(null)
  setResult(null)
  setSelectedDecisionId(undefined)
  setReviewing(false)
  setLiveStatusUnknown(false)
  setError(null)
  setObjective('Preserve capital and validate a small Sepolia ETH transfer')
  setActiveInspectorTab('context')
}

async function refreshEvidence() {
  const [executionResult, auditResult] = await Promise.allSettled([
    api.executions(),
    api.audit(),
  ])
  if (executionResult.status === 'fulfilled') setExecutions(executionResult.value)
  if (auditResult.status === 'fulfilled') setEvents(auditResult.value)
  if (executionResult.status === 'rejected' || auditResult.status === 'rejected') {
    setError('Evidence refresh incomplete. Previously loaded evidence is preserved.')
  }
}
```

7. At the start of `runAnalyze`, clear selected persisted history, result, review
   state, and unknown live state. After success, bind the new decision:

```tsx
setSelectedDecisionId(undefined)
setResult(null)
setReviewing(false)
setLiveStatusUnknown(false)
const nextAnalysis = await api.analyze({
  risk_profile: portfolio?.risk_profile ?? 'MEDIUM',
  objective,
})
setAnalysis(nextAnalysis)
setSelectedDecisionId(nextAnalysis.decision.id)
setActiveInspectorTab('decision')
```

8. Keep `runExecution('simulate')` simulation-only, pass the exact displayed
   decision ID, refresh evidence, and switch to Execution:

```tsx
async function runSimulation() {
  setPending('simulate')
  setError(null)
  try {
    const nextResult = await api.execute({
      mode: 'simulate',
      confirm_live_execution: false,
      ...(analysis ? { confirmed_decision_id: analysis.decision.id } : {}),
    })
    setResult(nextResult)
    setAnalysis({
      decision: nextResult.decision,
      risk_preview: nextResult.risk_evaluation,
    })
    setSelectedDecisionId(nextResult.decision.id)
    await refreshEvidence()
    setActiveInspectorTab('execution')
  } catch (caught) {
    setError(caught instanceof Error ? caught.message : 'Simulation failed')
  } finally {
    setPending(null)
  }
}
```

9. Add a dedicated live method. It accepts the decision ID emitted by
   `ExecutionReview`, rejects a mismatch locally, disables duplicate clicks with
   `pending`, and treats an interrupted request as unknown rather than safe to
   retry:

```tsx
async function runLiveExecution(decisionId: string) {
  if (
    pending !== null
    || !analysis
    || decisionId !== analysis.decision.id
    || liveBlockReason !== null
  ) return
  setPending('live')
  setError(null)
  setLiveStatusUnknown(false)
  try {
    const nextResult = await api.execute({
      mode: 'live',
      confirm_live_execution: true,
      confirmed_decision_id: decisionId,
    })
    setResult(nextResult)
    setAnalysis({
      decision: nextResult.decision,
      risk_preview: nextResult.risk_evaluation,
    })
    await refreshEvidence()
    setReviewing(false)
    setActiveInspectorTab('execution')
  } catch {
    setLiveStatusUnknown(true)
    setReviewing(false)
    setError('Execution status unknown. Check Audit before retrying.')
    await refreshEvidence()
    setActiveInspectorTab('audit')
  } finally {
    setPending(null)
  }
}
```

10. Render:

```tsx
return (
  <>
    <AppShell
      sidebar={
        <TaskSidebar
          health={health}
          tasks={tasks}
          activeDecisionId={activeDecisionId}
          currentTitle={objective.trim() || 'Untitled task'}
          onNewTask={resetTask}
          onSelectTask={(decisionId) => {
            setSelectedDecisionId(decisionId)
            setActiveInspectorTab('execution')
          }}
          onOpenSettings={() => setSettingsOpen(true)}
        />
      }
      workspace={
        <>
          {error && <StatusBanner message={error} tone="error" />}
          <AgentActivity
            analysis={analysis}
            result={result}
            pending={pending}
            simulationReady={Boolean(matchingSimulation)}
            onSelectDecision={() => setActiveInspectorTab('decision')}
            onSelectExecution={() => setActiveInspectorTab('execution')}
          />
          <ObjectiveComposer
            objective={objective}
            pending={pending}
            nextAction={nextAction}
            disabledReason={
              nextAction === 'analyze' && !objective.trim()
                ? 'Enter a treasury objective.'
                : nextAction === 'simulate' && !health?.simulation.configured
                  ? 'REST simulation is unavailable.'
                  : null
            }
            onObjectiveChange={setObjective}
            onAnalyze={runAnalyze}
            onSimulate={runSimulation}
            onReview={() => setReviewing(true)}
          />
        </>
      }
      inspector={
        <ContextInspector
          activeTab={activeInspectorTab}
          onTabChange={setActiveInspectorTab}
          health={health}
          portfolio={portfolio}
          market={market}
          analysis={analysis}
          result={result}
          executions={executions}
          events={events}
          selectedDecisionId={activeDecisionId}
        />
      }
    />
    {reviewing && analysis && matchingSimulation && (
      <ExecutionReview
        analysis={analysis}
        simulation={matchingSimulation}
        liveBlockReason={liveBlockReason}
        pending={pending === 'live'}
        onCancel={() => setReviewing(false)}
        onConfirm={runLiveExecution}
      />
    )}
    {settingsOpen && (
      <SystemPanel
        health={health}
        apiTarget={window.location.origin}
        onClose={() => setSettingsOpen(false)}
      />
    )}
  </>
)
```

11. Replace the initial page-load effect with this fail-safe version so one
    rejected read does not discard successful responses:

```tsx
useEffect(() => {
  let active = true
  Promise.allSettled([
    api.health(),
    api.portfolio(),
    api.market(),
    api.executions(),
    api.audit(),
  ]).then(([healthResult, portfolioResult, marketResult, executionResult, auditResult]) => {
    if (!active) return
    if (healthResult.status === 'fulfilled') setHealth(healthResult.value)
    if (portfolioResult.status === 'fulfilled') setPortfolio(portfolioResult.value)
    if (marketResult.status === 'fulfilled') setMarket(marketResult.value)
    if (executionResult.status === 'fulfilled') setExecutions(executionResult.value)
    if (auditResult.status === 'fulfilled') setEvents(auditResult.value)
    if (
      healthResult.status === 'rejected'
      || portfolioResult.status === 'rejected'
      || marketResult.status === 'rejected'
      || executionResult.status === 'rejected'
      || auditResult.status === 'rejected'
    ) {
      setError('Some workspace data is unavailable. Loaded evidence is preserved.')
    }
  })
  return () => { active = false }
}, [api])
```

- [ ] **Step 4: Run App and component tests to verify GREEN**

Run:

```powershell
npm test -- --run src/App.test.tsx src/workspace.test.ts src/components/TaskSidebar.test.tsx src/components/AgentActivity.test.tsx src/components/ContextInspector.test.tsx src/components/ExecutionReview.test.tsx
```

Expected: all named files and tests pass.

- [ ] **Step 5: Remove superseded dashboard components**

Delete only these exact tracked files after the new App tests pass:

```powershell
git rm frontend/src/components/Overview.tsx frontend/src/components/AgentDecision.tsx frontend/src/components/AuditTimeline.tsx frontend/src/components/TransactionExplorer.tsx frontend/src/components/LiveConfirmDialog.tsx
```

Run the named tests again and expect the same pass result.

- [ ] **Step 6: Commit the integrated workflow**

```powershell
git add frontend/src/App.tsx frontend/src/App.test.tsx frontend/src/components
git commit -m "feat: integrate VaultMind operator workflow"
```

---

### Task 7: Apply the Visual System and Complete Verification

**Files:**
- Modify: `frontend/src/index.css`
- Modify only if a semantic label needs correction: `frontend/src/App.tsx`
- Modify only if a visual-state regression needs coverage: `frontend/src/App.test.tsx`

**Interfaces:**
- Consumes the class names introduced in Tasks 2–6.
- Produces a desktop-only, 256px/center/360px layout that remains usable at
  1280px, 1440px, and 1920px.

- [ ] **Step 1: Add failing structural assertions for the final shell**

Add to `frontend/src/App.test.tsx`:

```tsx
it('exposes the fixed semantic regions and English-only controls', async () => {
  render(<App api={fakeApi() as never} />)
  expect(await screen.findByRole('navigation', { name: 'VaultMind tasks' })).toBeVisible()
  expect(document.querySelector('.app-workspace')).not.toBeNull()
  expect(document.querySelector('.app-inspector')).not.toBeNull()
  expect(screen.getByRole('button', { name: 'New Task' })).toBeVisible()
  expect(screen.getByRole('button', { name: 'Settings' })).toBeVisible()
  expect(screen.queryByText('操作')).not.toBeInTheDocument()
})
```

Run:

```powershell
npm test -- --run src/App.test.tsx
```

Expected before final integration is complete: FAIL on at least one missing
semantic region or control. If Task 6 already makes it pass, retain this as a
regression test and proceed; do not manufacture a failure.

- [ ] **Step 2: Replace the stylesheet with the approved token system**

Rewrite `frontend/src/index.css` around these exact tokens and layout rules:

```css
:root {
  font-family: Inter, ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  color: #f2f4f7;
  background: #090a0c;
  font-synthesis: none;
  text-rendering: optimizeLegibility;
  --bg: #090a0c;
  --sidebar: #0d0f12;
  --surface: #121419;
  --surface-raised: #171a20;
  --border: #262a32;
  --text: #f2f4f7;
  --muted: #9299a6;
  --blue: #6ea8fe;
  --blue-strong: #8bb8ff;
  --green: #69c692;
  --amber: #d6a65f;
  --red: #df7379;
  --radius-sm: 10px;
  --radius-md: 14px;
}

* { box-sizing: border-box; }
html, body, #root { min-width: 1280px; min-height: 100vh; margin: 0; }
body { background: var(--bg); color: var(--text); }
button, textarea, input { font: inherit; }
button { color: inherit; }
button:focus-visible, textarea:focus-visible, input:focus-visible, a:focus-visible {
  outline: 2px solid var(--blue-strong);
  outline-offset: 2px;
}

.app-shell {
  display: grid;
  grid-template-columns: 256px minmax(640px, 1fr) 360px;
  min-height: 100vh;
}
.app-sidebar { position: sticky; top: 0; height: 100vh; background: var(--sidebar); border-right: 1px solid var(--border); }
.app-workspace { min-width: 0; display: flex; flex-direction: column; padding: 36px 44px 28px; }
.app-inspector { position: sticky; top: 0; height: 100vh; overflow: auto; background: var(--surface); border-left: 1px solid var(--border); }

.task-sidebar { display: flex; flex-direction: column; height: 100%; padding: 18px 14px; }
.brand { display: flex; align-items: center; gap: 10px; padding: 8px; }
.brand-mark { display: grid; width: 28px; height: 28px; place-items: center; border-radius: 8px; color: #08111f; background: var(--blue); font-weight: 800; }
.new-task, .primary-action { border: 0; border-radius: var(--radius-sm); background: var(--blue); color: #08111f; font-weight: 750; cursor: pointer; }
.new-task, .settings-button { display: flex; align-items: center; gap: 8px; }
.new-task { margin: 18px 0; padding: 10px 12px; text-align: left; }
.nav-label, .eyebrow { color: var(--muted); font-size: .7rem; font-weight: 700; letter-spacing: .12em; text-transform: uppercase; }
.current-task, .task-row, .settings-button { border: 0; border-radius: var(--radius-sm); background: transparent; text-align: left; }
.current-task, .task-row { padding: 10px; }
.task-row { display: grid; gap: 4px; width: 100%; cursor: pointer; }
.task-row:hover, .task-row[aria-current="page"] { background: var(--surface-raised); }
.task-row small, .sidebar-status, .composer-note, .empty { color: var(--muted); }
.task-list { overflow: auto; }
.sidebar-status { display: grid; gap: 7px; margin-top: auto; padding: 14px 8px; font-size: .75rem; }
.settings-button { padding: 10px; cursor: pointer; }

.agent-activity { flex: 1; width: min(820px, 100%); margin: 0 auto; }
.workspace-heading h1 { margin: 8px 0 32px; font-size: 1.75rem; letter-spacing: -.035em; }
.welcome-state { padding: 56px 0; text-align: center; color: var(--muted); }
.activity-running, .activity-event, .decision-summary, .transaction-receipt {
  width: 100%;
  margin: 12px 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
}
.activity-running { padding: 16px; color: var(--muted); }
.activity-event { display: flex; gap: 12px; padding: 16px; text-align: left; cursor: pointer; }
.decision-summary { display: grid; grid-template-columns: auto repeat(4, 1fr) auto; gap: 14px; align-items: center; padding: 16px; text-align: left; cursor: pointer; }
.decision-summary span { display: grid; gap: 4px; }
.decision-summary small { color: var(--muted); }
.status-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--muted); }
.status-dot.success { background: var(--green); }
.status-dot.blocked { background: var(--red); }

.objective-composer { position: sticky; bottom: 0; width: min(820px, 100%); margin: 24px auto 0; padding: 14px; border: 1px solid var(--border); border-radius: var(--radius-md); background: rgba(18, 20, 25, .96); backdrop-filter: blur(18px); }
.objective-composer label { display: block; margin-bottom: 8px; color: var(--muted); font-size: .78rem; }
.objective-composer textarea { width: 100%; resize: none; border: 0; outline: 0; color: var(--text); background: transparent; line-height: 1.5; }
.composer-footer { display: flex; align-items: center; justify-content: space-between; gap: 16px; }
.primary-action { min-width: 132px; padding: 10px 14px; }
.primary-action:disabled, button:disabled { opacity: .45; cursor: not-allowed; }

.inspector-tabs { position: sticky; top: 0; display: grid; grid-template-columns: repeat(4, 1fr); padding: 12px; background: rgba(18, 20, 25, .96); backdrop-filter: blur(18px); }
.inspector-tabs button { border: 0; border-bottom: 2px solid transparent; padding: 10px 4px; color: var(--muted); background: transparent; cursor: pointer; }
.inspector-tabs button[aria-selected="true"] { border-color: var(--blue); color: var(--text); }
.inspector-content { padding: 20px; }
.detail-list { display: grid; gap: 0; margin: 0; }
.detail-list div { padding: 14px 0; border-bottom: 1px solid var(--border); }
.detail-list dt { color: var(--muted); font-size: .72rem; text-transform: uppercase; }
.detail-list dd { margin: 6px 0 0; }
.mono, code { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; }
.break-all { overflow-wrap: anywhere; }
.risk-list, .audit-list { display: grid; gap: 10px; padding: 0; list-style: none; }
.evidence-row, .risk-list li, .audit-list li, .transaction-receipt { display: grid; gap: 7px; padding: 14px; }

.dialog-backdrop { position: fixed; inset: 0; z-index: 30; display: grid; place-items: center; padding: 24px; background: rgba(0, 0, 0, .72); backdrop-filter: blur(12px); }
.execution-review, .system-panel { width: min(620px, 100%); max-height: calc(100vh - 48px); overflow: auto; padding: 24px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--surface-raised); box-shadow: 0 28px 90px rgba(0, 0, 0, .45); }
.acknowledgement { display: flex; gap: 10px; margin: 20px 0; color: var(--muted); }
.dialog-actions { display: flex; justify-content: flex-end; gap: 10px; }
.dialog-actions button { border: 1px solid var(--border); border-radius: var(--radius-sm); padding: 10px 14px; background: var(--surface); }
.dialog-actions .danger-action { border-color: color-mix(in srgb, var(--red) 55%, var(--border)); color: #ffdadd; }
.status-banner { margin-bottom: 16px; padding: 12px 14px; border: 1px solid var(--border); border-radius: var(--radius-sm); }
.status-banner.error { border-color: color-mix(in srgb, var(--red) 55%, var(--border)); color: #ffc8cc; }
.status-banner.warning { border-color: color-mix(in srgb, var(--amber) 55%, var(--border)); color: #f2cf98; }
```

Do not add mobile media queries. Long values wrap inside their column; the page
itself must not horizontally scroll at 1280px.

- [ ] **Step 3: Run the complete frontend verification**

Run:

```powershell
npm test -- --run
npm run lint
npm run build
```

Expected:

- All frontend test files pass.
- oxlint exits 0 with no errors.
- TypeScript and Vite production build exit 0.

- [ ] **Step 4: Run repository safety verification**

From repository root:

```powershell
Set-Location backend
python -m pytest -p no:cacheprovider
Set-Location ..
python scripts/verify_simulation_ast.py backend/app/services/simulation.py
powershell -ExecutionPolicy Bypass -File scripts/verify_no_direct_broadcast.ps1
git diff --check
```

Expected:

- All backend tests pass.
- Output includes `PASS simulation-ast`.
- Output includes `PASS safety-boundary-scan`.
- `git diff --check` exits 0.

- [ ] **Step 5: Perform desktop visual verification**

From repository root, start the backend in the first terminal:

```powershell
Set-Location backend
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Start the frontend in a second terminal:

```powershell
Set-Location frontend
npm run dev
```

Keep `KEEPERHUB_LIVE_ENABLED=false` during visual verification. Open
`http://localhost:5173` with the in-app browser and inspect exactly 1280×800,
1440×900, and 1920×1080.

At every width verify:

- No horizontal page scrollbar.
- Sidebar remains 256px and inspector remains 360px.
- The center composer and primary action remain visible.
- Long recipient addresses and transaction hashes wrap without overlapping.
- Context Inspector tabs remain readable.
- Dialog content is reachable without clipping.
- Keyboard focus is visible.
- REST simulation and KeeperHub MCP evidence use distinct labels.
- No credential or raw authentication value is visible.

Record the three viewport checks and any corrected issues in the implementation
task report before completion.

- [ ] **Step 6: Commit the visual system**

```powershell
git add frontend/src/index.css frontend/src/App.tsx frontend/src/App.test.tsx
git commit -m "feat: apply VaultMind desktop visual system"
```

- [ ] **Step 7: Request independent review**

Invoke `superpowers:requesting-code-review` with:

- Design specification:
  `docs/superpowers/specs/2026-07-24-vaultmind-desktop-operator-design.md`
- Implementation plan:
  `docs/superpowers/plans/2026-07-24-vaultmind-desktop-operator.md`
- Base commit: the parent of Task 1's commit.
- Head commit: Task 7's commit.
- Required review focus: execution-gate preservation, decision/simulation
  correlation, truthful REST/MCP labeling, accessibility, and desktop overflow.

Fix every confirmed Critical or Important finding with a failing regression test,
then rerun Steps 3–5 before invoking `superpowers:verification-before-completion`.
