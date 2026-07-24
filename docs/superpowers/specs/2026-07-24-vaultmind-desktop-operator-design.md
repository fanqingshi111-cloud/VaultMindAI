# VaultMind Desktop Operator Interface Design

**Date:** 2026-07-24  
**Status:** Approved for planning  
**Audience:** VaultMind operators and maintainers  
**Primary use:** Daily desktop operation of the Sepolia treasury workflow

## 1. Purpose

VaultMind needs a desktop operator interface that makes an AI-proposed treasury
action safe to inspect and straightforward to execute. The interface must present
the complete path from objective to auditable on-chain evidence without looking
like a generic monitoring dashboard.

The product language is English. The visual direction combines the workflow
clarity of Codex with the restraint, spacing, and tonal consistency associated
with Apple interfaces. It must not copy proprietary components or branding.

The primary workflow is:

`Objective → Analyze → Risk Checks → REST Simulation → Human Confirmation → KeeperHub MCP Execution → Audit`

## 2. Goals

- Make the current task and next safe action immediately apparent.
- Support repeated daily operation rather than optimize only for a scripted demo.
- Keep AI reasoning, deterministic policy, simulation, human authorization, MCP
  execution, and chain evidence visually distinct.
- Preserve the existing fail-closed execution boundary.
- Show enough evidence for an operator to understand and audit an action without
  exposing credentials or raw authentication material.
- Provide a calm, spacious desktop experience at widths of 1280px and above.

## 3. Non-goals

The first release will not include:

- Mobile or tablet layouts.
- Theme switching.
- Complex market charts.
- Multiple wallets or accounts.
- Multiple execution networks.
- Mainnet execution.
- x402 or MPP payment flows.
- Direct browser access to KeeperHub.
- Automatic retries for live transfers.
- A redesign of the backend execution contract.

## 4. Considered Approaches

### 4.1 Three-column operator workspace — selected

The left column manages tasks, the center column contains the active workflow,
and the right column inspects context and evidence. This most closely fits daily
operation and the requested Codex-style interaction model. It requires a wide
desktop viewport, which is acceptable for this release.

### 4.2 Focused execution wizard

A wizard would make individual transfers easy to follow, but it would hide
history and make comparison between current context, risk evidence, and execution
evidence slower.

### 4.3 Modular monitoring dashboard

Restyling the current card dashboard would be the least expensive option, but it
would retain a flat information hierarchy and would not provide a clear
task-oriented workspace.

The selected design uses the three-column workspace and incorporates the
wizard's single-next-action principle in the center workflow.

## 5. Information Architecture

### 5.1 Left sidebar

The fixed left sidebar is 256px wide and contains:

- VaultMind product identity.
- A prominent but visually restrained `New Task` action.
- The active task.
- Recent task history.
- Sepolia and KeeperHub connection status.
- A Settings entry.

The current task row uses a short objective-derived title. Persisted history is
limited to execution-backed tasks returned by the existing execution and audit
endpoints; those rows use the operation, a shortened decision ID, the latest
workflow state, and a timestamp. An analyze-only task remains available for the
current browser session but does not appear as persisted history after reload.
The interface must not imply that an unimplemented remote session system exists.

`Settings` opens a read-only system panel containing the frontend API target,
Sepolia chain ID, backend live flag, and integration readiness. It does not expose
credentials or edit backend configuration.

### 5.2 Center workspace

The center column receives the largest share of available width. It contains:

- The active task title and compact task metadata.
- A chronological `Agent Activity` stream.
- Decision and transaction summaries inserted at the relevant workflow stage.
- A composer anchored to the bottom of the active workspace.
- One context-aware primary action at a time.

The center workspace is the narrative and operational spine of the product. It
must not present Analyze, Simulate, and Live Execute as three equally available
buttons.

### 5.3 Right context inspector

The right column is 360px wide and uses four tabs:

- `Context`: portfolio balances, risk profile, network, and integration readiness.
- `Decision`: structured AI decision and all deterministic risk checks.
- `Execution`: REST dry-run evidence, MCP submission/status evidence, and receipt.
- `Audit`: newest-first correlated audit events.

Selecting an activity in the center switches the inspector to the most relevant
tab without discarding the user's ability to choose another tab.

### 5.4 Top region

There is no heavy global navigation bar. The top region shows only the current
task name, Sepolia identity, connection state, and a compact overflow menu.

## 6. Core Workflow

### 6.1 Create and analyze a task

The operator enters a treasury objective in the composer. The initial suggested
text is:

`Preserve capital and validate a small Sepolia ETH transfer`

Submitting the objective creates an active task and calls the Analyze endpoint.
The activity stream progressively represents:

1. Reading portfolio state.
2. Evaluating market context.
3. Producing an agent decision.
4. Running deterministic risk checks.

These labels describe product stages. The interface must not fabricate
fine-grained streaming events when the backend only returns a completed response;
before the response, the UI shows one truthful `Analyzing` state.

### 6.2 Review the decision

Analysis produces a compact Decision Summary containing:

- Action.
- Amount and asset.
- Network and chain ID.
- Full recipient address.
- Confidence.
- Risk result.

The detailed reason, decision ID, and every risk check remain available in the
Decision inspector. If risk is blocked, the activity stream shows the blocking
reason and offers only a safe route back to edit or create a new objective.

### 6.3 Run the simulation

When the decision requires execution and risk checks pass, the sole primary
action becomes `Run Simulation`.

Simulation is explicitly described as:

`Simulation only · No funds moved`

The first release reflects the approved hybrid boundary: KeeperHub REST is used
only for a dry-run with simulation enabled. It is never used for the live write.
The interface must label this as REST simulation and must not call it MCP
simulation.

Simulation evidence includes readiness, sender, estimated gas, would-revert
status when available, and the normalized result. Simulation and MCP readiness
remain separate states.

### 6.4 Review and authorize live execution

After a successful simulation, the primary action becomes `Review & Execute`.
It opens the Execution inspector as a dedicated confirmation surface containing:

- Full amount and asset.
- Full recipient address.
- Sepolia network and chain ID.
- Sender address from the fresh simulation when available.
- Simulation result.
- Gas estimate.
- Risk summary.
- A clear statement that KeeperHub MCP will submit a live Sepolia transaction.

The operator must explicitly select an acknowledgement before
`Execute via KeeperHub MCP` becomes available. The confirmation must be tied to
the currently displayed decision and must not authorize a different or stale
decision.

### 6.5 Execute and monitor

The activity state progresses through the truthful states available from the
backend:

`Preparing → Submitted → Confirming → Completed`

If the backend cannot distinguish one of these states, the UI must not invent it.
KeeperHub MCP is the only live write and live status path. There is no REST
fallback and no automatic transfer retry.

On completion, a Transaction Receipt remains in the activity stream and
Execution inspector. It includes the transaction hash, status, execution ID when
available, and a Sepolia Etherscan link.

## 7. Visual System

### 7.1 Color

- Base background: neutral near-black.
- Elevated regions: one or two restrained dark-gray levels.
- Primary accent: one low-saturation system blue.
- Success: muted green.
- Waiting or confirmation: muted amber.
- Blocking or failure: muted red.

Status colors are semantic and must not become large decorative surfaces.
Gradients, neon glows, purple Web3 styling, and multiple competing accent colors
are excluded.

### 7.2 Typography

- Interface text: Inter with native system-font fallbacks.
- Addresses, hashes, execution IDs, and schema/tool names: a platform-appropriate
  monospace stack.
- Headings rely on weight, spacing, and scale rather than decorative treatment.
- Product copy is concise, factual, and free of promotional language.

### 7.3 Spacing, shape, and elevation

- Shared spacing tokens create a calm vertical rhythm.
- Corners use a consistent 10–14px family.
- Borders are subtle and used only where they improve separation.
- Elevation comes primarily from tonal contrast and whitespace.
- Controls retain a clear keyboard focus state.

### 7.4 Motion

Motion is limited to short fades, progress transitions, and a restrained active
status indicator. Completed stages reduce their visual prominence. No ornamental
motion or continuous large animation is used.

### 7.5 Icons

Use a consistent thin-line icon set. Emoji are not part of the interface
language. Icons supplement labels and do not replace safety-critical wording.

## 8. Component Boundaries

- `AppShell`: desktop layout, shared task selection, and top-level loading/error
  boundaries.
- `TaskSidebar`: new task action, active task, history, network state, and
  Settings entry.
- `AgentActivity`: ordered workflow stages and selection of evidence.
- `ObjectiveComposer`: objective input, submission state, and primary next action.
- `DecisionSummary`: compact decision and risk result.
- `ExecutionReview`: complete execution confirmation and acknowledgement.
- `ContextInspector`: Context, Decision, Execution, and Audit tabs.
- `TransactionReceipt`: completed or unresolved chain evidence.
- `StatusBanner`: actionable connection, blocking, timeout, and error feedback.

Each component receives typed data and callbacks. KeeperHub access remains behind
the VaultMind backend; no component owns KeeperHub credentials or calls KeeperHub
directly.

## 9. Data Flow

The frontend data flow remains:

`Objective → Analyze API → Decision/Risk → Simulation API → Explicit Confirmation → MCP Execution → Audit Refresh`

The selected decision ID is the correlation key between analysis, confirmation,
execution records, and audit evidence. The frontend must preserve completed
results when a later refresh fails.

The first implementation must reuse the existing VaultMind API and types and must
not change backend endpoints. When the backend lacks data for a richer task
history or execution state, the interface uses the explicitly limited behavior
defined in this specification instead of inventing data. A future backend
contract change requires a separate design.

## 10. Safety and Error Handling

- REST simulation readiness and MCP readiness are separately visible.
- Live execution is disabled when backend live mode is off, MCP is unavailable,
  risk is blocked, the recipient is missing, or no matching decision is selected.
- Disabled actions include a concise reason, not only a disabled visual state.
- A failed request preserves the active objective and all completed evidence.
- A timeout or interrupted status check produces `Status unknown`, not a false
  failure or success.
- No uncertain state triggers an automatic live retry.
- The client prevents duplicate clicks while a request is pending; server-side
  idempotency and duplicate blocking remain authoritative.
- Reloading or revisiting an execution displays persisted evidence and does not
  submit a new transaction.
- Error messages display sanitized server responses and never expose credentials.
- Full recipient and transaction identifiers are visible where operator
  verification requires them; they use wrapping or copy controls rather than
  truncation in the confirmation surface.

## 11. Accessibility

- All controls are keyboard reachable.
- Focus indicators remain visible against the dark palette.
- Status is conveyed with text and icons, not color alone.
- Tabs, dialogs, activity selection, and banners use appropriate accessible
  names and semantics.
- Confirmation focus moves into the review surface and returns to its trigger
  when cancelled.
- Text and controls target WCAG AA contrast.

## 12. Testing and Verification

Automated coverage must include:

- Rendering and selection behavior for all three columns.
- Analyze, blocked risk, successful risk, simulation, confirmation, execution,
  and audit refresh flows.
- Every condition that disables live execution.
- Decision ID binding between review and execution.
- Duplicate-click protection.
- Request failure, timeout, and unknown-status behavior.
- Persistence of completed evidence across later refresh failures.
- Transaction receipt and external explorer link behavior.
- Keyboard navigation, focus return, dialog semantics, and accessible status
  labels.

Visual verification is required at desktop widths of 1280px, 1440px, and 1920px.
The 1280px layout must remain usable without horizontal page scrolling. Long
addresses and hashes must not break the layout.

The existing backend tests, frontend tests, production build, and safety scan
remain mandatory completion gates.

## 13. Success Criteria

The design succeeds when:

- An operator can identify the current task, current stage, and next safe action
  without scanning unrelated panels.
- A live execution cannot be initiated without a matching analyzed decision,
  successful risk evaluation, successful simulation, backend live gate, MCP
  readiness, and explicit human confirmation.
- The UI accurately distinguishes REST dry-run from KeeperHub MCP live
  execution.
- After execution, the operator can locate the correlated decision, risk,
  execution, transaction, and audit evidence.
- The interface remains visually consistent and calm across the supported
  desktop widths.
- No browser-visible state contains KeeperHub credentials.
