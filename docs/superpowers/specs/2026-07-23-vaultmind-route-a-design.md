# VaultMind AI Route A Design

**Date:** 2026-07-23  
**Status:** Approved design  
**Scope:** Sepolia native ETH transfer through the hosted KeeperHub MCP server

## 1. Goal

VaultMind AI is an autonomous treasury-agent MVP that observes a demo portfolio and market snapshot, produces a structured candidate action, applies deterministic risk policy, simulates the action through KeeperHub, and executes a real Sepolia transaction only after an explicit live request and two independent live confirmations. It stores an auditable record from observation through transaction confirmation and exposes that record in an operator dashboard.

The required end-to-end proof is:

```text
Agent decision
-> Risk Engine approval
-> KeeperHub simulation
-> KeeperHub live execution
-> Real transaction hash
-> Dashboard and audit record
```

Route A is the only implemented blockchain action in this iteration: a small native Sepolia ETH transfer to an explicitly configured recipient. Route B protocol actions remain represented in shared schemas and adapter boundaries but are not implemented or presented as working.

## 2. Scope and Non-Goals

### In scope

- FastAPI backend with Pydantic, SQLAlchemy, SQLite, pytest, and httpx.
- React, TypeScript, Vite, and TailwindCSS operator dashboard.
- Structured Agent decisions with an OpenAI provider and deterministic fallback.
- Deterministic Risk Engine with itemized pass/fail checks.
- Hosted KeeperHub MCP client for runtime tool discovery, simulation, live transfer, and status lookup.
- Persistent decisions, risk evaluations, execution records, audit events, and schema version.
- Analyze, simulate, and live-execute user flows.
- A real Sepolia transaction after local KeeperHub credentials and test funds are available.
- README, KeeperHub integration notes, and a 90-second demo script.

### Out of scope

- Aave or other protocol-action implementation.
- Mainnet transfers, ERC-20 transfers, cross-chain actions, leverage, arbitrage, or market making.
- Direct wallet signing, private-key handling, bare RPC broadcasting, `web3.py` transaction submission, or `ethers.Wallet`.
- Custody-product claims or production treasury guarantees.
- Displaying chain-of-thought. Only a concise decision reason is stored and shown.
- Automatic retry of live transactions.

## 3. Confirmed Overrides and Compatibility Decisions

The preparation documents use Base chain ID `8453` and USDC as defaults or examples. This design intentionally overrides those examples with Sepolia chain ID `11155111` and native ETH, as approved for the live demo. Native transfer requests omit `tokenAddress`.

KeeperHub MCP is a required part of the delivered execution stack. The current Codex host does not expose KeeperHub as a built-in tool, so the FastAPI application creates its own authenticated Streamable HTTP MCP client session against `https://app.keeperhub.com/mcp`. Both simulation and live execution are MCP tool calls. There is no REST execution fallback and no non-KeeperHub broadcast path.

The application discovers tools and their JSON input schemas from the live MCP server instead of assuming an undocumented shape. It requires `execute_transfer`, `get_direct_execution_status`, and `tools_documentation`. If the discovered `execute_transfer` schema cannot represent a strict boolean simulation request, MCP readiness fails and Live Execute remains disabled.

`KeeperHubAdapter.simulate`, `execute`, and `get_status` all return `ExecutionReceipt`. The adapter is backed by MCP. Simulation-specific tool output remains in `raw`, while normalized fields use `status="simulated"`.

The MVP uses SQLAlchemy metadata to initialize tables and records the schema version in a small `schema_versions` table. It does not add Alembic. Any future incompatible schema change must introduce a real migration mechanism before upgrading existing databases.

## 4. Architecture

```text
React Dashboard
  |
FastAPI API
  |
Execution Orchestrator
  +-- Portfolio Service
  +-- Market Service
  +-- Agent Decision Service
  +-- Risk Engine
  +-- KeeperHub Adapter
  +-- Audit Service
  |
SQLite
  |
KeeperHub hosted MCP server
  |
Sepolia
```

The backend is a modular monolith. Each service has one responsibility and exposes typed interfaces. The orchestrator is the only component that sequences the services. It does not contain provider HTTP details or duplicate risk rules.

The frontend never receives a KeeperHub API key and never calls KeeperHub directly. It communicates only with FastAPI.

## 5. Core Data Contracts

All monetary values use Python `Decimal` and JSON decimal strings. Database monetary columns store strings to avoid binary floating-point drift.

### PortfolioState

- `vault_id: str`
- `owner_label: str | None`
- `base_asset: str` with MVP value `ETH`
- `total_balance: Decimal`
- `available_balance: Decimal`
- `reserved_balance: Decimal`
- `risk_profile: Literal["LOW", "MEDIUM", "HIGH"]`

### MarketSnapshot

- `timestamp: datetime`
- `opportunities: list[MarketOpportunity]`

The MVP market source is deterministic and local. It is decision context, not a claim of live market pricing.

### AgentDecision

- `id: str`
- `action: Literal["HOLD", "TRANSFER", "SUPPLY_TO_PROTOCOL", "WITHDRAW_FROM_PROTOCOL"]`
- `amount: Decimal`
- `token: str`
- `target: str`
- `target_address: str | None`
- `chain_id: int`
- `reason: str`
- `confidence: float`
- `requires_execution: bool`

The OpenAI path must request structured JSON and validate it with Pydantic. Invalid output is rejected and never reaches execution. With no `OPENAI_API_KEY`, the fallback produces only `HOLD` or a small `TRANSFER`. It never fabricates protocol actions.

### RiskEvaluation

- `decision_id: str`
- `allowed: bool`
- `checks: list[RiskCheck]`
- `blocked_reason: str | None`

Every configured check is returned, including failures. A failed check makes the evaluation blocked.

### ExecutionRequest

- `kind: Literal["transfer", "contract_call", "protocol_action"]`
- `chain_id: int`
- `token: str`
- `amount: Decimal`
- `recipient: str | None`
- `contract_address: str | None`
- `function_name: str | None`
- `function_args: list | None`
- `protocol_action: str | None`
- `idempotency_key: str`

Only `kind="transfer"` is executable in Route A. Other kinds fail closed with an unsupported-action error.

### ExecutionReceipt

- `execution_id: str | None`
- `status: Literal["simulated", "pending", "running", "completed", "failed"]`
- `transaction_hash: str | None`
- `transaction_link: str | None`
- `gas_used_wei: str | None`
- `raw: dict`
- `error: str | None`
- `retryable: bool`

`retryable` is presentation guidance, not authorization for automatic retry. Risk rejection, insufficient funds, invalid input, and reverts are not retryable. Transient transport errors and a polling timeout may be marked retryable for manual review.

## 6. Backend Components

### Portfolio Service

Returns a deterministic demo portfolio. The values are configuration-backed and do not imply a live wallet balance. The dashboard labels them as demo portfolio values.

### Market Service

Creates a timestamped local snapshot containing a reserve opportunity and a Sepolia transfer demonstration context. External market APIs are not required for the MVP.

### Agent Decision Service

Consumes portfolio, market snapshot, risk profile, and objective. It returns an `AgentDecision` only. It cannot access the KeeperHub adapter.

The reason field is a short summary suitable for audit and display. Prompts and responses do not request or expose private chain-of-thought.

### Risk Engine

Runs these checks:

1. Amount is greater than zero for executable actions.
2. Amount is less than or equal to available balance.
3. Amount is at most 30% of total balance.
4. Post-execution reserve is at least 20% of total balance.
5. Confidence is at least `0.70`.
6. Chain ID is allowlisted; Route A permits only `11155111`.
7. Token is allowlisted; Route A permits only native `ETH`.
8. Target address is present, valid, and exactly allowlisted for a transfer.

`HOLD` requires no execution and is returned safely without constructing a KeeperHub request.

### KeeperHub MCP Adapter

The adapter uses the official Python MCP SDK and the hosted Streamable HTTP endpoint. It authenticates with `Authorization: Bearer <kh_ API key>` from server-only configuration, initializes an MCP session, and calls `tools/list` before execution.

Readiness requires these tools:

- `tools_documentation` for current KeeperHub tool guidance.
- `execute_transfer` for native or ERC-20 transfer simulation and execution.
- `get_direct_execution_status` for normalized status, transaction hash, link, gas, and error.

At connection time, the adapter records a sanitized capability snapshot containing tool names and input-schema hashes. It never stores tool descriptions that contain secrets, authorization headers, or the API key. Before the first execution, it calls `tools_documentation` and validates the discovered `execute_transfer` input schema.

The canonical Route A request supplies the Sepolia network value accepted by the discovered schema, the configured recipient, and a decimal-string amount. It omits token configuration for native ETH. Simulation must be represented by the schema as a strict boolean and must be sent as boolean `true`, never a string or number. Live execution uses a separate MCP `execute_transfer` call only after simulation succeeds and all live gates pass.

`ExecutionRequest.idempotency_key` remains the local run identity. It is passed to MCP only when the discovered tool schema explicitly supports an idempotency field; otherwise it is retained for audit correlation and the backend prevents concurrent duplicate submission for the same decision. The adapter does not invent unsupported tool arguments.

Tool calls parse MCP `content`, `structuredContent`, and `isError`. Missing credentials, initialization failure, missing tools, incompatible schemas, and MCP tool errors return clear failed receipts and do not fabricate execution IDs.

Status polling calls `get_direct_execution_status` until `completed`, `failed`, or the application timeout. A timeout preserves the last `pending` or `running` state and records a polling-timeout error; it is not converted to a false chain failure.

### Audit Service

Stores and lists decisions, risk evaluations, KeeperHub executions, and audit events. A shared `decision_id` links the complete run. KeeperHub's simulated request does not create a KeeperHub execution row, but VaultMind records its own simulation event and normalized result for observability.

Each KeeperHub execution record also stores `transport="mcp"`, the exact MCP tool name, a hash of the discovered input schema, sanitized tool arguments, and normalized tool output. This is the evidence that the Agent Runtime discovered and invoked KeeperHub through MCP. The LLM itself does not receive an unrestricted write tool: the orchestrator exposes MCP execution only after the deterministic Risk Engine has allowed the candidate decision.

Required event types are:

- `MARKET_SNAPSHOT_RECORDED`
- `AGENT_DECISION_CREATED`
- `RISK_CHECK_PASSED`
- `RISK_CHECK_BLOCKED`
- `KEEPERHUB_SIMULATION_STARTED`
- `KEEPERHUB_SIMULATION_PASSED`
- `KEEPERHUB_SIMULATION_FAILED`
- `KEEPERHUB_MCP_CAPABILITIES_DISCOVERED`
- `KEEPERHUB_EXECUTION_SUBMITTED`
- `KEEPERHUB_EXECUTION_CONFIRMED`
- `KEEPERHUB_EXECUTION_FAILED`

## 7. API and Orchestration

### Read endpoints

- `GET /health`
- `GET /portfolio`
- `GET /market`
- `GET /executions`
- `GET /audit`

### `POST /agent/analyze`

Accepts `risk_profile` and `objective`. It loads portfolio and market data, creates and validates a decision, runs a risk preview, and returns both. It does not call KeeperHub.

### `POST /agent/execute`

Accepts `mode: Literal["simulate", "live"]` and `confirm_live_execution: bool`.

The sequence is fixed:

1. Create and record a market snapshot event.
2. Generate and persist an Agent decision.
3. Run and persist the Risk Engine result.
4. Return `blocked` when risk fails.
5. Return safely when the decision is `HOLD`.
6. Construct a Route A `ExecutionRequest`.
7. Record simulation start and call KeeperHub `execute_transfer` through MCP in simulation mode.
8. Persist and return simulation failure when simulation fails.
9. Return `simulated_only` unless all live gates pass.
10. Call KeeperHub `execute_transfer` through MCP in live mode.
11. If an execution ID is present and the result is non-terminal, poll `get_direct_execution_status` through MCP.
12. Persist transaction hash, transaction link, gas, terminal or timeout state, raw response, and error.

Live execution requires all of:

- Request mode is `live`.
- `confirm_live_execution` is exactly `true`.
- Server configuration `KEEPERHUB_LIVE_ENABLED` is exactly `true`.
- Risk evaluation is allowed.
- KeeperHub simulation succeeded.

No single frontend value can bypass these server-side gates.

## 8. Persistence

SQLite contains:

- `schema_versions`
- `agent_decisions`
- `risk_evaluations`
- `keeperhub_executions`
- `audit_events`

Records preserve normalized searchable columns plus JSON payloads for provider-specific details. API keys, authorization headers, private keys, and seed phrases are never persisted.

`keeperhub_executions` includes the MCP evidence fields `transport`, `tool_name`, `tool_schema_hash`, `sanitized_arguments_json`, and `raw_result_json` in addition to execution ID, transaction data, gas, status, and error.

Database initialization is idempotent for a fresh MVP database. The initial schema version is `1`.

## 9. Dashboard

The dashboard is a single-page operator console, not a marketing landing page. It uses a two-column desktop layout and a single-column narrow layout.

The top status bar shows backend health, Sepolia, and whether server live mode is enabled. Four functional areas follow:

1. **Overview:** demo portfolio balance, available and reserved values, risk profile, allowlisted chain and token, and latest action.
2. **Agent Decision:** action, amount, target, concise reason, confidence, and individual risk checks.
3. **Transaction Explorer:** KeeperHub MCP tool name, MCP readiness, simulation status, execution ID, status, transaction hash and link, gas, error, and manual retry eligibility.
4. **Audit Timeline:** timestamped events in newest-first order with refresh support.

The action controls are distinct:

- `Analyze` calls analysis only.
- `Simulate` runs the execution endpoint in simulation mode.
- `Live Execute` opens a confirmation dialog showing Sepolia, amount, and the complete recipient address. Only explicit confirmation sends a live request.

After a reload, executions and audit events are restored from backend read endpoints. The browser never stores or transmits KeeperHub credentials.

## 10. Configuration and Security

Required configuration includes:

```text
OPENAI_API_KEY=
KEEPERHUB_API_KEY=
KEEPERHUB_MCP_URL=https://app.keeperhub.com/mcp
KEEPERHUB_LIVE_ENABLED=false
DEFAULT_CHAIN_ID=11155111
DEMO_TOKEN_SYMBOL=ETH
DEMO_RECIPIENT_ADDRESS=
DATABASE_URL=sqlite:///./vaultmind.db
```

`DEMO_RECIPIENT_ADDRESS` is required for a transfer and is also the sole Route A recipient allowlist entry. Missing or invalid configuration blocks execution. The live flag defaults to false.

The repository contains no real secrets. Local `.env` is ignored. The backend does not log environment contents or authorization headers.

## 11. Error Handling

Errors are normalized into explicit API outcomes and audit events. Missing configuration, MCP initialization failure, required-tool absence, incompatible tool schema, validation failures, risk blocks, simulation reverts, authorization errors, wallet configuration errors, rate limits, transport failures, execution failures, and polling timeout remain distinguishable.

The application does not swallow KeeperHub errors and does not report a transaction hash unless KeeperHub returns one. It never substitutes a mock success in production paths.

Automatic live retry is prohibited. The UI may label transient transport failures or polling timeout as manually retryable. Idempotency keys make an intentional retry safer, but a retry remains a separate user action after status review.

## 12. Testing Strategy

Backend development follows red-green-refactor TDD. Coverage includes:

- Fallback Agent `HOLD` and small-transfer decisions.
- Pydantic rejection of invalid decisions.
- Risk allow case.
- Individual blocks for amount, available balance, maximum allocation, reserve ratio, confidence, chain, token, and recipient.
- Audit insertion, ordering, and correlation.
- KeeperHub missing-key error.
- MCP session initialization, tool discovery, and required-tool readiness.
- MCP `execute_transfer` simulation arguments use a strict boolean.
- MCP content, structured-content, and tool-error normalization.
- `get_direct_execution_status` polling through MCP.
- Analyze endpoint.
- Execute endpoint blocked path.
- Execute endpoint simulation-failure path.
- Execute endpoint simulated-only path.
- Live double-gate enforcement.
- Mock successful and failed live execution persistence.

Frontend verification includes TypeScript checks and a production Vite build. Focused component tests cover button-state separation, confirmation behavior, and API error display when the chosen test setup remains proportionate to the MVP.

Repository scans verify:

- No real API keys or secrets are committed.
- No hardcoded private keys or seed phrases exist.
- No direct blockchain broadcast implementation exists.

## 13. Acceptance Criteria

Automated acceptance requires all backend tests and the frontend production build to pass, plus clean secret and forbidden-broadcast scans.

Manual live acceptance requires:

1. A local `kh_` organization API key configured outside version control.
2. An initialized session to `https://app.keeperhub.com/mcp` whose discovered tools include `execute_transfer`, `get_direct_execution_status`, and `tools_documentation`.
3. A configured KeeperHub organization wallet with a small Sepolia ETH balance.
4. A user-controlled Sepolia recipient configured in `DEMO_RECIPIENT_ADDRESS`.
5. Successful simulation through the MCP `execute_transfer` tool.
6. Explicit activation of server live mode and UI confirmation.
7. Successful live call to MCP `execute_transfer` or a truthful recorded failure.
8. For success, a transaction link from MCP status output that opens in a Sepolia block explorer.
9. The same MCP tool name, execution ID, and transaction hash in the dashboard, SQLite records, and README demo evidence.

The README includes setup, KeeperHub configuration, simulation steps, live execution steps, risk controls, audit behavior, architecture, and a hackathon submission checklist. `docs/demo-script.md` contains the approved 90-second demonstration sequence.

## 14. Implementation Boundary

This design authorizes implementation of the MCP-backed Route A MVP only. Protocol actions remain closed extension points. Any REST execution fallback, non-KeeperHub broadcast path, mainnet execution, ERC-20 contracts, Aave, autonomous scheduling, or automatic retry requires a separate design review.
