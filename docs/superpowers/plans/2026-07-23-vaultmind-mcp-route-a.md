# VaultMind MCP Route A Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and verify a hackathon-ready VaultMind AI MVP that makes a risk-gated native Sepolia ETH transfer through KeeperHub's hosted MCP server and records auditable MCP and transaction evidence.

**Architecture:** A React operator console calls a modular FastAPI backend. The backend generates a typed candidate decision, applies a deterministic Risk Engine, then uses an injected KeeperHub MCP adapter to discover and call `execute_transfer` and `get_direct_execution_status`; SQLAlchemy persists decisions, risk evaluations, MCP evidence, execution receipts, and audit events.

**Tech Stack:** Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2, SQLite, official MCP Python SDK v1 (`mcp>=1.27,<2`), httpx, pytest, React, TypeScript, Vite, TailwindCSS, Vitest.

## Global Constraints

- Every blockchain write must be a KeeperHub MCP tool call; there is no REST execution fallback, bare RPC broadcast, `web3.py` submission, `ethers.Wallet`, private-key handling, or seed-phrase handling.
- Route A only: native Sepolia ETH, chain ID `11155111`, to the single address configured by `DEMO_RECIPIENT_ADDRESS`.
- Route B types may exist in schemas, but protocol-action execution is unsupported and must fail closed.
- A candidate decision never executes until every deterministic risk check passes.
- Simulation through MCP `execute_transfer` must succeed before live execution.
- Live execution requires request mode `live`, `confirm_live_execution=true`, and `KEEPERHUB_LIVE_ENABLED=true`.
- MCP tool names and input schemas must be discovered at runtime; incompatible schemas disable Live Execute.
- Never persist or return KeeperHub API keys, authorization headers, private keys, or seed phrases.
- All monetary values use `Decimal` in Python, decimal strings in JSON, and strings in SQLite.
- LLM chain-of-thought is neither requested nor displayed; only a concise reason summary is stored.
- Backend feature work follows red-green-refactor TDD, with a witnessed expected failure before production code.
- The repository owner must configure a truthful Git `user.name` and `user.email` before commit steps; implementation workers must not invent an identity.

Before Task 1, after the repository owner has configured Git identity, commit the already staged approved design and then commit this plan:

```powershell
git commit -m "docs: add VaultMind MCP Route A design"
git add -- docs/superpowers/plans/2026-07-23-vaultmind-mcp-route-a.md
git commit -m "docs: add VaultMind MCP implementation plan"
```

---

## File Map

### Root and documentation

- `.env.example`: safe configuration template with live mode disabled.
- `.gitignore`: Python, Node, SQLite, environment, and build artifacts.
- `README.md`: architecture, setup, MCP configuration, demo, safety, and submission checklist.
- `docs/keeperhub-integration-notes.md`: MCP transport, discovered tools, schema-validation rules, and no-REST boundary.
- `docs/demo-script.md`: 90-second demonstration script.
- `scripts/verify_no_direct_broadcast.ps1`: secret and forbidden-broadcast scan.

### Backend

- `backend/pyproject.toml`: runtime and test dependencies.
- `backend/app/config.py`: validated server configuration and boolean parsing.
- `backend/app/schemas.py`: API and service data contracts.
- `backend/app/database.py`: engine, session factory, schema initialization, and version record.
- `backend/app/models.py`: SQLAlchemy persistence models.
- `backend/app/services/portfolio.py`: deterministic demo portfolio.
- `backend/app/services/market.py`: deterministic timestamped market snapshot.
- `backend/app/services/agent.py`: OpenAI structured decision provider and deterministic fallback.
- `backend/app/services/risk.py`: pure deterministic risk checks.
- `backend/app/services/audit.py`: persistence and timeline queries.
- `backend/app/services/mcp_client.py`: official SDK session creation and normalized MCP primitives.
- `backend/app/services/keeperhub.py`: KeeperHub tool discovery, schema validation, tool calls, and receipt normalization.
- `backend/app/services/orchestrator.py`: analyze and execute state machine.
- `backend/app/main.py`: FastAPI construction, dependency wiring, and routes.
- `backend/tests/`: unit and API integration tests.

### Frontend

- `frontend/src/types.ts`: API response types.
- `frontend/src/api.ts`: typed backend client.
- `frontend/src/components/Overview.tsx`: portfolio and environment state.
- `frontend/src/components/AgentDecision.tsx`: decision and risk checks.
- `frontend/src/components/TransactionExplorer.tsx`: MCP and transaction evidence.
- `frontend/src/components/AuditTimeline.tsx`: audit events.
- `frontend/src/components/LiveConfirmDialog.tsx`: explicit live confirmation.
- `frontend/src/App.tsx`: dashboard state and action orchestration.
- `frontend/src/App.test.tsx`: button separation and live confirmation tests.

---

### Task 1: Backend Project Foundation and Core Schemas

**Files:**
- Create: `.gitignore`
- Create: `.env.example`
- Create: `backend/pyproject.toml`
- Create: `backend/app/__init__.py`
- Create: `backend/app/config.py`
- Create: `backend/app/schemas.py`
- Create: `backend/tests/test_config.py`
- Create: `backend/tests/test_schemas.py`

**Interfaces:**
- Produces: `Settings`, `PortfolioState`, `MarketOpportunity`, `MarketSnapshot`, `AgentDecision`, `RiskCheck`, `RiskEvaluation`, `ExecutionRequest`, `ExecutionReceipt`, `AnalyzeRequest`, `ExecuteAgentRequest`, and API result models.
- Consumes: no application interfaces.

- [ ] **Step 1: Create dependency and safe-environment manifests**

Use this backend dependency set in `backend/pyproject.toml`:

```toml
[project]
name = "vaultmind-backend"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
  "fastapi>=0.115,<1",
  "httpx>=0.27,<1",
  "mcp>=1.27,<2",
  "openai>=1,<3",
  "pydantic>=2.10,<3",
  "pydantic-settings>=2.7,<3",
  "sqlalchemy>=2.0,<3",
  "uvicorn[standard]>=0.34,<1",
]

[project.optional-dependencies]
test = [
  "pytest>=8,<9",
  "pytest-asyncio>=0.25,<1",
]

[tool.pytest.ini_options]
pythonpath = ["."]
asyncio_mode = "auto"
testpaths = ["tests"]
```

Set `.env.example` to the exact safe defaults approved in the design, including `KEEPERHUB_LIVE_ENABLED=false`, `DEFAULT_CHAIN_ID=11155111`, `DEMO_TOKEN_SYMBOL=ETH`, and an empty `DEMO_RECIPIENT_ADDRESS`. Ignore `.env`, `.venv`, `__pycache__`, `.pytest_cache`, `*.db`, `node_modules`, `dist`, and coverage artifacts.

Install the editable backend and test extras before the first test run:

```powershell
Set-Location backend
python -m pip install -e ".[test]"
```

- [ ] **Step 2: Write failing configuration and schema tests**

```python
def test_live_mode_defaults_off(monkeypatch):
    monkeypatch.delenv("KEEPERHUB_LIVE_ENABLED", raising=False)
    settings = Settings(_env_file=None)
    assert settings.keeperhub_live_enabled is False
    assert settings.default_chain_id == 11155111
    assert settings.demo_token_symbol == "ETH"


def test_execution_amount_serializes_as_decimal_string():
    request = ExecutionRequest(
        kind="transfer",
        chain_id=11155111,
        token="ETH",
        amount=Decimal("0.0001"),
        recipient="0x1111111111111111111111111111111111111111",
        idempotency_key="decision-1",
    )
    assert request.model_dump(mode="json")["amount"] == "0.0001"


def test_confidence_outside_unit_interval_is_rejected():
    with pytest.raises(ValidationError):
        AgentDecision(
            id="dec-1", action="TRANSFER", amount="0.0001", token="ETH",
            target="demo-recipient",
            target_address="0x1111111111111111111111111111111111111111",
            chain_id=11155111, reason="Safe demo transfer", confidence=1.1,
            requires_execution=True,
        )
```

- [ ] **Step 3: Run tests and verify the expected RED state**

Run: `cd backend; python -m pytest tests/test_config.py tests/test_schemas.py -v`

Expected: collection fails because `app.config` and `app.schemas` do not exist.

- [ ] **Step 4: Implement minimal validated settings and schemas**

Use `pydantic_settings.BaseSettings` with `env_file=".env"`, `extra="ignore"`, and typed fields. Define a shared Pydantic base model with JSON encoding that emits `Decimal` as a plain string. Apply `Field(ge=0, le=1)` to confidence. Preserve the exact literals from the approved design and include `retryable: bool = False` on `ExecutionReceipt`.

Define `AnalyzeResponse` with `decision` and `risk_preview`. Define `ExecuteAgentResponse.outcome` as `Literal["blocked", "held", "simulated_only", "pending", "running", "completed", "failed"]`, plus the persisted decision, risk evaluation, and optional execution receipt. These names are the shared contract used by orchestrator, API, and frontend tasks.

The configuration must expose:

```python
class Settings(BaseSettings):
    openai_api_key: SecretStr | None = None
    keeperhub_api_key: SecretStr | None = None
    keeperhub_mcp_url: AnyHttpUrl = "https://app.keeperhub.com/mcp"
    keeperhub_live_enabled: bool = False
    default_chain_id: int = 11155111
    demo_token_symbol: str = "ETH"
    demo_recipient_address: str | None = None
    database_url: str = "sqlite:///./vaultmind.db"
    keeperhub_poll_timeout_seconds: float = 30.0
```

Do not expose a method that returns secret values as a dictionary.

- [ ] **Step 5: Run foundation tests and verify GREEN**

Run: `cd backend; python -m pytest tests/test_config.py tests/test_schemas.py -v`

Expected: all configuration and schema tests pass.

- [ ] **Step 6: Commit the foundation**

```powershell
git add -- .gitignore .env.example backend/pyproject.toml backend/app backend/tests/test_config.py backend/tests/test_schemas.py
git commit -m "feat: add VaultMind backend contracts"
```

---

### Task 2: Portfolio, Market, and Deterministic Agent Services

**Files:**
- Create: `backend/app/services/__init__.py`
- Create: `backend/app/services/portfolio.py`
- Create: `backend/app/services/market.py`
- Create: `backend/app/services/agent.py`
- Create: `backend/tests/test_agent.py`

**Interfaces:**
- Consumes: `Settings`, `PortfolioState`, `MarketSnapshot`, and `AgentDecision` from Task 1.
- Produces: `PortfolioService.get_state(risk_profile)`, `MarketService.get_snapshot()`, and `AgentService.decide(portfolio, market, objective)`.

- [ ] **Step 1: Write failing fallback-decision tests**

```python
@pytest.mark.asyncio
async def test_fallback_creates_small_sepolia_transfer_when_recipient_is_configured():
    service = AgentService(openai_client=None, recipient_address=RECIPIENT)
    decision = await service.decide(portfolio(), market(), "Demonstrate a safe transfer")
    assert decision.action == "TRANSFER"
    assert decision.amount == Decimal("0.0001")
    assert decision.chain_id == 11155111
    assert decision.token == "ETH"
    assert decision.target_address == RECIPIENT
    assert decision.confidence >= 0.70


@pytest.mark.asyncio
async def test_fallback_holds_when_recipient_is_missing():
    decision = await AgentService(openai_client=None, recipient_address=None).decide(
        portfolio(), market(), "Preserve capital"
    )
    assert decision.action == "HOLD"
    assert decision.requires_execution is False
```

- [ ] **Step 2: Run the test and verify RED**

Run: `cd backend; python -m pytest tests/test_agent.py -v`

Expected: import fails because the three services do not exist.

- [ ] **Step 3: Implement deterministic services and the optional OpenAI boundary**

`PortfolioService` returns total `0.01`, available `0.008`, reserved `0.002`, base asset `ETH`, and the requested risk profile. `MarketService` uses an injected clock and returns a reserve opportunity plus a Sepolia transfer-demo opportunity.

`AgentService` accepts an optional provider and configured recipient with this protocol:

```python
class DecisionProvider(Protocol):
    async def create_decision(
        self,
        portfolio: PortfolioState,
        market: MarketSnapshot,
        objective: str,
    ) -> AgentDecision: ...
```

The fallback amount is exactly `Decimal("0.0001")`. It uses the configured recipient when present; otherwise it returns `HOLD` with amount `0`, confidence `1.0`, and `requires_execution=False`. The OpenAI implementation requests a Pydantic structured response and returns only the parsed model. Invalid or empty model output raises `DecisionGenerationError`; it never silently executes fallback after an invalid LLM response.

- [ ] **Step 4: Run agent tests and verify GREEN**

Run: `cd backend; python -m pytest tests/test_agent.py -v`

Expected: fallback transfer and hold tests pass.

- [ ] **Step 5: Commit the decision services**

```powershell
git add -- backend/app/services backend/tests/test_agent.py
git commit -m "feat: add deterministic treasury decisions"
```

---

### Task 3: Pure Risk Engine

**Files:**
- Create: `backend/app/services/risk.py`
- Create: `backend/tests/test_risk.py`

**Interfaces:**
- Consumes: `PortfolioState`, `AgentDecision`, `RiskEvaluation`, and `Settings`.
- Produces: `RiskEngine.evaluate(decision, portfolio) -> RiskEvaluation`.

- [ ] **Step 1: Write parameterized failing risk tests**

```python
def test_safe_small_transfer_is_allowed():
    result = engine().evaluate(transfer(amount="0.0001"), portfolio())
    assert result.allowed is True
    assert all(check.status == "PASS" for check in result.checks)


@pytest.mark.parametrize(
    ("decision", "expected_check"),
    [
        (transfer(amount="0"), "positive_amount"),
        (transfer(amount="0.009"), "available_balance"),
        (transfer(amount="0.0031"), "max_allocation"),
        (transfer(amount="0.0061"), "reserve_ratio"),
        (transfer(confidence=0.69), "confidence"),
        (transfer(chain_id=8453), "chain_allowlist"),
        (transfer(token="USDC"), "token_allowlist"),
        (transfer(target_address="0x2222222222222222222222222222222222222222"), "target_allowlist"),
    ],
)
def test_unsafe_transfer_is_blocked(decision, expected_check):
    result = engine().evaluate(decision, portfolio())
    assert result.allowed is False
    assert any(c.name == expected_check and c.status == "FAIL" for c in result.checks)
    assert result.blocked_reason
```

- [ ] **Step 2: Run the test and verify RED**

Run: `cd backend; python -m pytest tests/test_risk.py -v`

Expected: import fails because `RiskEngine` is missing.

- [ ] **Step 3: Implement all eight checks as pure functions**

Construct every `RiskCheck` in a stable order and evaluate all checks even after one failure. Use `Decimal("0.30")`, `Decimal("0.20")`, and confidence `0.70`. Allow only chain `11155111`, token `ETH`, and exact case-insensitive equality with the configured recipient. For `HOLD`, return an allowed evaluation with a `no_execution_required` pass and no KeeperHub-oriented checks.

- [ ] **Step 4: Run risk tests and the existing suite**

Run: `cd backend; python -m pytest tests/test_risk.py -v; python -m pytest -q`

Expected: risk tests pass and the full existing suite is green.

- [ ] **Step 5: Commit the Risk Engine**

```powershell
git add -- backend/app/services/risk.py backend/tests/test_risk.py
git commit -m "feat: enforce treasury risk policy"
```

---

### Task 4: SQLite Models, Schema Version, and Audit Service

**Files:**
- Create: `backend/app/database.py`
- Create: `backend/app/models.py`
- Create: `backend/app/services/audit.py`
- Create: `backend/tests/test_audit.py`

**Interfaces:**
- Consumes: schemas from Task 1.
- Produces: `init_database(engine)`, `AuditService.record_decision`, `record_risk`, `record_execution`, `record_event`, `list_executions`, and `list_events`.

- [ ] **Step 1: Write failing persistence tests against temporary SQLite**

```python
def test_schema_version_is_initialized(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    init_database(engine)
    with Session(engine) as session:
        assert session.scalar(select(SchemaVersion.version)) == 1


def test_audit_events_are_listed_newest_first(session):
    service = AuditService(session)
    service.record_event("AGENT_DECISION_CREATED", "first", created_at=dt(1))
    service.record_event("RISK_CHECK_PASSED", "second", created_at=dt(2))
    session.commit()
    assert [event.message for event in service.list_events()] == ["second", "first"]


def test_mcp_evidence_is_persisted_without_authorization_header(session):
    service = AuditService(session)
    service.record_execution(execution_record(tool_name="execute_transfer"))
    session.commit()
    row = service.list_executions()[0]
    assert row.transport == "mcp"
    assert row.tool_schema_hash
    assert "Authorization" not in row.sanitized_arguments_json
```

- [ ] **Step 2: Run audit tests and verify RED**

Run: `cd backend; python -m pytest tests/test_audit.py -v`

Expected: imports fail because database models and service are missing.

- [ ] **Step 3: Implement models and idempotent schema initialization**

Create the five approved tables: `schema_versions`, `agent_decisions`, `risk_evaluations`, `keeperhub_executions`, and `audit_events`. Use timezone-aware UTC timestamps, text columns for Decimal values and JSON payloads, and indexes on `created_at`, `decision_id`, `execution_id`, and `event_type` where applicable.

The KeeperHub model must include:

```python
transport: Mapped[str]
tool_name: Mapped[str]
tool_schema_hash: Mapped[str]
sanitized_arguments_json: Mapped[str]
raw_result_json: Mapped[str]
execution_id: Mapped[str | None]
transaction_hash: Mapped[str | None]
transaction_link: Mapped[str | None]
gas_used_wei: Mapped[str | None]
status: Mapped[str]
error: Mapped[str | None]
```

Audit serialization must accept typed Pydantic models and never receive a settings object or HTTP headers.

- [ ] **Step 4: Run persistence tests and verify GREEN**

Run: `cd backend; python -m pytest tests/test_audit.py -v; python -m pytest -q`

Expected: audit tests and the full suite pass.

- [ ] **Step 5: Commit persistence**

```powershell
git add -- backend/app/database.py backend/app/models.py backend/app/services/audit.py backend/tests/test_audit.py
git commit -m "feat: persist treasury audit trail"
```

---

### Task 5: MCP Session Factory and Capability Discovery

**Files:**
- Create: `backend/app/services/mcp_client.py`
- Create: `backend/app/services/keeperhub.py`
- Create: `backend/tests/fakes.py`
- Create: `backend/tests/test_keeperhub_discovery.py`

**Interfaces:**
- Consumes: `Settings` and KeeperHub API key.
- Produces: `McpSessionFactory.session()`, `KeeperHubAdapter.discover() -> KeeperHubCapabilities`, and `KeeperHubAdapter.is_ready`.

- [ ] **Step 1: Write failing capability-discovery tests with an in-memory fake session**

```python
@pytest.mark.asyncio
async def test_discovery_requires_keeperhub_tools():
    adapter = KeeperHubAdapter(FakeSessionFactory(tools=[transfer_tool(), status_tool()]))
    capabilities = await adapter.discover()
    assert capabilities.ready is False
    assert "tools_documentation" in capabilities.missing_tools


@pytest.mark.asyncio
async def test_discovery_hashes_schema_and_accepts_boolean_simulation():
    adapter = KeeperHubAdapter(FakeSessionFactory(tools=required_tools()))
    capabilities = await adapter.discover()
    assert capabilities.ready is True
    assert capabilities.transfer_schema_hash == sha256(canonical_schema_json()).hexdigest()


@pytest.mark.asyncio
async def test_discovery_rejects_non_boolean_simulate_schema():
    tools = required_tools(simulate_schema={"type": "string"})
    capabilities = await KeeperHubAdapter(FakeSessionFactory(tools=tools)).discover()
    assert capabilities.ready is False
    assert "strict boolean simulation" in capabilities.error
```

- [ ] **Step 2: Run discovery tests and verify RED**

Run: `cd backend; python -m pytest tests/test_keeperhub_discovery.py -v`

Expected: imports fail because the MCP client and KeeperHub adapter are missing.

- [ ] **Step 3: Implement the official SDK session factory**

Use the stable v1 API:

```python
async with httpx.AsyncClient(
    headers={"Authorization": f"Bearer {api_key}"},
    follow_redirects=True,
) as http_client:
    async with streamable_http_client(mcp_url, http_client=http_client) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            yield session
```

Wrap the SDK behind protocols for `list_tools()` and `call_tool(name, arguments)`. The fake implements the same narrow protocol without importing network clients.

- [ ] **Step 4: Implement discovery and fail-closed schema validation**

Require exact tool names `tools_documentation`, `execute_transfer`, and `get_direct_execution_status`. Canonicalize JSON schemas with sorted keys and compact separators before SHA-256 hashing. Locate the simulation property from the actual tool schema; accept it only when its JSON Schema type is exactly `boolean`. Validate that required transfer semantics can be mapped from discovered properties: network, recipient, amount, and simulation. Return a typed readiness result rather than raising from `/health`.

Build a deterministic `KeeperHubToolContract` from the discovered schemas. It accepts `network` or `chainId` for the network semantic, `recipientAddress` or `recipient` for the recipient semantic, exact `amount` and `simulate` fields, and `executionId` or `execution_id` for status lookup. Missing or ambiguous matches fail readiness; the adapter never sends multiple aliases speculatively.

Call `tools_documentation` only after successful discovery and retain its result in memory for diagnostics; do not write full documentation text to SQLite.

- [ ] **Step 5: Run discovery tests and verify GREEN**

Run: `cd backend; python -m pytest tests/test_keeperhub_discovery.py -v; python -m pytest -q`

Expected: discovery, schema rejection, and the full suite pass.

- [ ] **Step 6: Commit MCP discovery**

```powershell
git add -- backend/app/services/mcp_client.py backend/app/services/keeperhub.py backend/tests/fakes.py backend/tests/test_keeperhub_discovery.py
git commit -m "feat: discover KeeperHub MCP capabilities"
```

---

### Task 6: KeeperHub MCP Simulation, Execution, and Status Normalization

**Files:**
- Modify: `backend/app/services/keeperhub.py`
- Modify: `backend/tests/fakes.py`
- Create: `backend/tests/test_keeperhub_execution.py`

**Interfaces:**
- Consumes: `ExecutionRequest` and discovered KeeperHub tool schemas.
- Produces: `KeeperHubAdapter.simulate`, `execute`, and `get_status`, all returning `ExecutionReceipt`.

- [ ] **Step 1: Write failing simulation and tool-result tests**

```python
@pytest.mark.asyncio
async def test_simulate_calls_execute_transfer_with_boolean_true():
    fake = FakeSessionFactory(tools=required_tools(), results=[tool_success({"status": "simulated", "gasEstimate": "21000"})])
    receipt = await ready_adapter(fake).simulate(execution_request())
    call = fake.calls[-1]
    assert call.name == "execute_transfer"
    assert call.arguments["simulate"] is True
    assert type(call.arguments["simulate"]) is bool
    assert receipt.status == "simulated"


@pytest.mark.asyncio
async def test_execute_never_sends_simulation_true():
    fake = FakeSessionFactory(tools=required_tools(), results=[tool_success({"executionId": "direct_1", "status": "pending"})])
    receipt = await ready_adapter(fake).execute(execution_request())
    assert fake.calls[-1].name == "execute_transfer"
    assert fake.calls[-1].arguments.get("simulate") is not True
    assert receipt.execution_id == "direct_1"


@pytest.mark.asyncio
async def test_tool_error_becomes_failed_receipt():
    fake = FakeSessionFactory(tools=required_tools(), results=[tool_error("insufficient balance")])
    receipt = await ready_adapter(fake).simulate(execution_request())
    assert receipt.status == "failed"
    assert receipt.error == "insufficient balance"
    assert receipt.transaction_hash is None
    assert receipt.retryable is False
```

- [ ] **Step 2: Run execution tests and verify RED**

Run: `cd backend; python -m pytest tests/test_keeperhub_execution.py -v`

Expected: tests fail because adapter execution methods are absent.

- [ ] **Step 3: Implement schema-derived argument mapping and result parsing**

Build arguments only from discovered property names and reject unsupported Route B kinds. The Sepolia value must follow the discovered schema: use string chain ID `"11155111"` when the schema/documentation accepts chain IDs, otherwise use documented network value `"sepolia"`. Never send both speculatively.

Parse `structuredContent` first, then JSON text content, then safe plain-text errors. Normalize `executionId`, `transactionHash`, `transactionLink`, `gasUsedWei`, status, gas estimate, result, and error. Preserve the sanitized raw tool result. Treat `isError=true` as failed even when content is parseable.

- [ ] **Step 4: Add and implement status polling primitives**

Add a failing test asserting `get_status("direct_1")` calls `get_direct_execution_status` with the argument name discovered from that tool's schema and normalizes a completed response containing hash, link, and gas. Implement only a single status call in the adapter; timeout and repeated polling belong to the orchestrator.

- [ ] **Step 5: Run adapter tests and verify GREEN**

Run: `cd backend; python -m pytest tests/test_keeperhub_discovery.py tests/test_keeperhub_execution.py -v; python -m pytest -q`

Expected: all KeeperHub and existing tests pass without network access.

- [ ] **Step 6: Commit MCP execution**

```powershell
git add -- backend/app/services/keeperhub.py backend/tests/fakes.py backend/tests/test_keeperhub_execution.py
git commit -m "feat: execute transfers through KeeperHub MCP"
```

---

### Task 7: Analyze and Execute Orchestrator

**Files:**
- Create: `backend/app/services/orchestrator.py`
- Create: `backend/tests/test_orchestrator.py`

**Interfaces:**
- Consumes: portfolio, market, agent, risk, audit, KeeperHub adapter, settings, and an injected async sleep/clock.
- Produces: `TreasuryOrchestrator.analyze(request)` and `TreasuryOrchestrator.execute(request)`.

- [ ] **Step 1: Write failing blocked and simulated-only flow tests**

```python
@pytest.mark.asyncio
async def test_blocked_decision_never_calls_keeperhub():
    harness = orchestrator_harness(decision=unsafe_decision())
    result = await harness.orchestrator.execute(ExecuteAgentRequest(mode="simulate"))
    assert result.outcome == "blocked"
    assert harness.keeperhub.calls == []
    assert "RISK_CHECK_BLOCKED" in harness.audit.event_types


@pytest.mark.asyncio
async def test_simulated_only_path_records_mcp_evidence():
    harness = orchestrator_harness(simulation=simulated_receipt())
    result = await harness.orchestrator.execute(ExecuteAgentRequest(mode="simulate"))
    assert result.outcome == "simulated_only"
    assert [c.name for c in harness.keeperhub.calls] == ["simulate"]
    assert harness.audit.executions[-1].tool_name == "execute_transfer"
    assert "KEEPERHUB_SIMULATION_PASSED" in harness.audit.event_types
```

- [ ] **Step 2: Run orchestrator tests and verify RED**

Run: `cd backend; python -m pytest tests/test_orchestrator.py -v`

Expected: import fails because `TreasuryOrchestrator` is missing.

- [ ] **Step 3: Implement analyze and the pre-live state machine**

Follow the exact twelve-step sequence in the design. Generate one `decision_id` per run and derive `ExecutionRequest.idempotency_key` from it. Persist after each state transition so a subsequent failure remains observable. A `HOLD` returns outcome `held` without MCP calls.

- [ ] **Step 4: Write failing live-gate and polling tests**

```python
@pytest.mark.parametrize(
    ("server_live", "mode", "confirmed"),
    [
        (False, "live", True),
        (True, "live", False),
        (True, "simulate", True),
    ],
)
@pytest.mark.asyncio
async def test_live_requires_all_three_gates(server_live, mode, confirmed):
    harness = orchestrator_harness(server_live=server_live, simulation=simulated_receipt())
    result = await harness.orchestrator.execute(ExecuteAgentRequest(mode=mode, confirm_live_execution=confirmed))
    assert result.outcome == "simulated_only"
    assert "execute" not in [c.name for c in harness.keeperhub.calls]


@pytest.mark.asyncio
async def test_live_execution_polls_to_completed():
    harness = orchestrator_harness(
        server_live=True,
        simulation=simulated_receipt(),
        execution=pending_receipt("direct_1"),
        statuses=[running_receipt("direct_1"), completed_receipt("direct_1", "0xabc")],
    )
    result = await harness.orchestrator.execute(ExecuteAgentRequest(mode="live", confirm_live_execution=True))
    assert result.outcome == "completed"
    assert result.execution.transaction_hash == "0xabc"
    assert "KEEPERHUB_EXECUTION_CONFIRMED" in harness.audit.event_types
```

- [ ] **Step 5: Implement live execution and bounded polling**

Poll with injected sleep until terminal state or `keeperhub_poll_timeout_seconds`. Do not turn a timeout into `failed`; preserve the last state and set a polling-timeout error with `retryable=True`. Prevent a second concurrent live submission for the same decision ID. Never automatically retry an MCP write call.

- [ ] **Step 6: Run orchestrator tests and verify GREEN**

Run: `cd backend; python -m pytest tests/test_orchestrator.py -v; python -m pytest -q`

Expected: all state-machine and existing tests pass.

- [ ] **Step 7: Commit orchestration**

```powershell
git add -- backend/app/services/orchestrator.py backend/tests/test_orchestrator.py
git commit -m "feat: orchestrate risk-gated MCP execution"
```

---

### Task 8: FastAPI Application and Integration Tests

**Files:**
- Create: `backend/app/main.py`
- Create: `backend/tests/test_api.py`

**Interfaces:**
- Consumes: all backend services from Tasks 1-7.
- Produces: `create_app(settings, dependencies=None) -> FastAPI` and the seven approved HTTP endpoints.

- [ ] **Step 1: Write failing health, analyze, and simulated-only API tests**

```python
def test_health_exposes_mcp_readiness_without_secrets(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["mcp"]["requiredTools"] == [
        "tools_documentation", "execute_transfer", "get_direct_execution_status"
    ]
    assert "apiKey" not in response.text


def test_analyze_returns_decision_and_risk_preview(client):
    response = client.post("/agent/analyze", json={"risk_profile": "LOW", "objective": "Preserve capital"})
    assert response.status_code == 200
    assert response.json()["decision"]["action"] in ["HOLD", "TRANSFER"]
    assert "risk_preview" in response.json()


def test_execute_defaults_to_simulation(client):
    response = client.post("/agent/execute", json={"mode": "simulate", "confirm_live_execution": False})
    assert response.status_code == 200
    assert response.json()["outcome"] == "simulated_only"
```

- [ ] **Step 2: Run API tests and verify RED**

Run: `cd backend; python -m pytest tests/test_api.py -v`

Expected: import fails because the FastAPI application is missing.

- [ ] **Step 3: Implement app factory, dependency wiring, and routes**

Initialize SQLite in lifespan, construct production services once, and expose:

```text
GET  /health
GET  /portfolio
GET  /market
POST /agent/analyze
POST /agent/execute
GET  /executions
GET  /audit
```

Use response models. Map validation to 422, missing KeeperHub configuration and MCP readiness to a safe 503 for MCP-dependent flows, and internal errors to a correlation ID plus an audit event. CORS allows only the configured local frontend origin in development.

- [ ] **Step 4: Add API tests for blocked, MCP failure, and live double gate**

Inject fakes through `create_app`. Assert no live adapter call when any gate is false, a simulation tool error is persisted and returned truthfully, and `/executions` plus `/audit` return the correlated records created by the request.

- [ ] **Step 5: Run API tests and full backend suite**

Run: `cd backend; python -m pytest tests/test_api.py -v; python -m pytest -q`

Expected: all API and backend tests pass.

- [ ] **Step 6: Commit the backend API**

```powershell
git add -- backend/app/main.py backend/tests/test_api.py
git commit -m "feat: expose VaultMind agent API"
```

---

### Task 9: React Operator Dashboard

**Files:**
- Create: `frontend/package.json` and Vite configuration through the Vite React TypeScript scaffold.
- Create: `frontend/src/types.ts`
- Create: `frontend/src/api.ts`
- Create: `frontend/src/components/Overview.tsx`
- Create: `frontend/src/components/AgentDecision.tsx`
- Create: `frontend/src/components/TransactionExplorer.tsx`
- Create: `frontend/src/components/AuditTimeline.tsx`
- Create: `frontend/src/components/LiveConfirmDialog.tsx`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/index.css`
- Create: `frontend/src/App.test.tsx`

**Interfaces:**
- Consumes: the seven backend endpoints and their Task 1 response models.
- Produces: a responsive dashboard with Analyze, Simulate, and Live Execute controls.

- [ ] **Step 1: Scaffold frontend and install test/style dependencies**

Run from the repository root:

```powershell
npm create vite@latest frontend -- --template react-ts
Set-Location frontend
npm install
npm install -D tailwindcss @tailwindcss/vite vitest jsdom @testing-library/react @testing-library/user-event @testing-library/jest-dom
```

Commit `package-lock.json` so resolved versions are reproducible.

- [ ] **Step 2: Write failing interaction tests**

```tsx
it('keeps analyze, simulate, and live actions distinct', async () => {
  render(<App api={fakeApi()} />)
  expect(screen.getByRole('button', { name: 'Analyze' })).toBeEnabled()
  expect(screen.getByRole('button', { name: 'Simulate' })).toBeEnabled()
  expect(screen.getByRole('button', { name: 'Live Execute' })).toBeDisabled()
})

it('shows the full Sepolia recipient before live confirmation', async () => {
  const api = fakeApi({
    liveEnabled: true,
    recipient: RECIPIENT,
    executableDecision: true,
    riskAllowed: true,
  })
  render(<App api={api} />)
  await userEvent.click(screen.getByRole('button', { name: 'Live Execute' }))
  expect(screen.getByText(RECIPIENT)).toBeVisible()
  expect(screen.getByText(/Sepolia/)).toBeVisible()
  expect(api.execute).not.toHaveBeenCalled()
})
```

- [ ] **Step 3: Run frontend tests and verify RED**

Run: `cd frontend; npm test -- --run`

Expected: tests fail because the dashboard contract and components do not exist.

- [ ] **Step 4: Implement typed API client and dashboard components**

Use dependency injection for the API client in `App` to keep tests deterministic. The live button is enabled only when backend health says MCP ready and live enabled, a decision is executable, risk allowed, and a recipient exists. The confirmation dialog sends `{mode:"live", confirm_live_execution:true}` only after the user confirms.

Transaction Explorer must show `transport`, `toolName`, `toolSchemaHash`, simulation status, execution ID, transaction link, gas, error, and retry eligibility. Never display credential fields. Poll only the backend read endpoints after submission; the browser never connects to KeeperHub.

- [ ] **Step 5: Implement the approved visual system**

Use a dark operator-console layout, two columns on desktop and one on narrow screens. Apply accessible labels, visible focus states, status colors that are not the sole carrier of meaning, and disabled-state explanations. Avoid marketing hero copy and decorative blockchain animation.

- [ ] **Step 6: Run component tests, type check, and production build**

Run: `cd frontend; npm test -- --run; npm run build`

Expected: all tests pass and Vite produces `dist` without TypeScript errors.

- [ ] **Step 7: Commit the dashboard**

```powershell
git add -- frontend
git commit -m "feat: add VaultMind operator dashboard"
```

---

### Task 10: Documentation, Demo Script, and Static Safety Verification

**Files:**
- Create: `README.md`
- Create: `docs/keeperhub-integration-notes.md`
- Create: `docs/demo-script.md`
- Create: `scripts/verify_no_direct_broadcast.ps1`

**Interfaces:**
- Consumes: actual commands, endpoints, and environment names implemented in Tasks 1-9.
- Produces: reproducible local setup, MCP and live-demo instructions, and machine-checkable safety scans.

- [ ] **Step 1: Write the safety scan before documentation claims**

The PowerShell script must fail when tracked source contains any of these forbidden implementation patterns outside documentation and the scan itself:

```text
eth_sendRawTransaction
send_raw_transaction
sendTransaction(
ethers.Wallet
from_private_key
PRIVATE_KEY=
SEED_PHRASE=
kh_[A-Za-z0-9]
```

It must also fail if `.env` is tracked. Use `git ls-files` as the scan input and print only filenames and rule labels, never matching secret content.

- [ ] **Step 2: Run the scan and verify its initial result**

Run: `powershell -ExecutionPolicy Bypass -File scripts/verify_no_direct_broadcast.ps1`

Expected: PASS on source; if preparation documents contain explanatory forbidden strings, exclude `准备工作/` and `docs/` from code-path scans while still scanning them for `kh_` credential-shaped values.

- [ ] **Step 3: Write README and integration notes from implemented behavior**

README sections must be: project purpose, why KeeperHub MCP is the sole execution layer, architecture, prerequisites, environment variables, backend startup, frontend startup, MCP readiness check, simulation demo, live Sepolia transaction demo, risk controls, audit model, tests, security boundary, known limitations, and hackathon checklist.

`docs/keeperhub-integration-notes.md` must name the hosted endpoint, Bearer authentication, official MCP SDK v1 boundary, Streamable HTTP transport, runtime discovery, required tools, strict simulation-schema check, MCP evidence fields, and fail-closed no-REST behavior.

- [ ] **Step 4: Write the exact 90-second script**

Use these timed sections:

```text
0-15: AI decisions need a reliable, observable execution layer.
15-30: Show the Sepolia vault, risk limits, and MCP readiness.
30-45: Analyze and display the structured transfer decision.
45-60: Show itemized Risk Engine passes and MCP simulation.
60-75: Confirm Live Execute and show execute_transfer plus execution ID/hash.
75-90: Open the Sepolia explorer and show the correlated audit timeline.
```

- [ ] **Step 5: Run all automated verification commands**

Run:

```powershell
Set-Location backend
python -m pytest -q
Set-Location ..\frontend
npm test -- --run
npm run build
Set-Location ..
powershell -ExecutionPolicy Bypass -File scripts/verify_no_direct_broadcast.ps1
git status --short
```

Expected: backend tests pass, frontend tests pass, production build succeeds, safety scan passes, and only intentional uncommitted evidence remains.

- [ ] **Step 6: Commit documentation and verification**

```powershell
git add -- README.md docs/keeperhub-integration-notes.md docs/demo-script.md scripts/verify_no_direct_broadcast.ps1
git commit -m "docs: add MCP demo and verification guide"
```

---

### Task 11: Live KeeperHub MCP Verification and Public Evidence

**Files:**
- Modify after success only: `README.md`
- Create locally but never track: `.env`

**Interfaces:**
- Consumes: user-owned `kh_` organization API key, KeeperHub wallet with small Sepolia ETH, and user-controlled Sepolia recipient.
- Produces: one real transaction hash and public Sepolia explorer link returned by KeeperHub MCP.

- [ ] **Step 1: Verify local prerequisites without printing secrets**

Confirm `.env` is ignored, `KEEPERHUB_API_KEY` is non-empty without echoing its value, `DEMO_RECIPIENT_ADDRESS` is a valid 20-byte hex address, and `KEEPERHUB_LIVE_ENABLED=false`. Start with live disabled.

- [ ] **Step 2: Verify authenticated MCP discovery**

Start the backend, call `/health`, and confirm it reports MCP initialized, required tools present, strict boolean simulation support, and a non-empty schema hash. Save no authorization header or API key in output artifacts.

- [ ] **Step 3: Run simulation with live mode disabled**

Call:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/agent/execute -ContentType 'application/json' -Body '{"mode":"simulate","confirm_live_execution":false}'
```

Expected: outcome `simulated_only`, transport `mcp`, tool `execute_transfer`, simulation passed, and no transaction hash.

- [ ] **Step 4: Obtain explicit user confirmation before enabling live mode**

Show the exact network, amount, recipient, simulation result, and expected gas to the user. Change `KEEPERHUB_LIVE_ENABLED=true` only after confirmation. This step is a mandatory human gate and is not automated.

- [ ] **Step 5: Submit exactly one live request**

Use the Dashboard confirmation dialog or:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/agent/execute -ContentType 'application/json' -Body '{"mode":"live","confirm_live_execution":true}'
```

Expected: an MCP `execute_transfer` call, execution ID, terminal completed status, transaction hash, transaction link, and gas. If KeeperHub returns a truthful failure, stop and diagnose from the saved MCP error; do not switch execution transports.

- [ ] **Step 6: Cross-check public and local evidence**

Open the returned Sepolia explorer link. Confirm the hash matches `/executions`, `/audit`, the Dashboard, and SQLite. Confirm the recipient and amount match the approved request.

- [ ] **Step 7: Record public evidence without secrets**

Add only the transaction hash, public explorer link, Sepolia network, UTC timestamp, and KeeperHub MCP tool name to README. Do not add wallet credentials, API keys, authorization data, or the complete `.env`.

- [ ] **Step 8: Re-run final verification and commit public evidence**

```powershell
Set-Location backend
python -m pytest -q
Set-Location ..\frontend
npm run build
Set-Location ..
powershell -ExecutionPolicy Bypass -File scripts/verify_no_direct_broadcast.ps1
git diff --check
git add -- README.md
git commit -m "docs: record KeeperHub MCP Sepolia transaction"
```

Expected: all checks pass and the final commit contains only public transaction evidence.
