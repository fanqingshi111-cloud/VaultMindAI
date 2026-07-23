# KeeperHub REST Simulation + MCP Execution Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the unavailable MCP dry-run field with a strict KeeperHub REST dry-run while preserving KeeperHub MCP as the only live blockchain-write and status transport.

**Architecture:** A focused REST simulator maps the existing typed `ExecutionRequest` to `POST /api/execute/transfer` with boolean `simulate: true`, validates and binds the response to the request, and returns normalized evidence. The orchestrator runs that dry-run before any live gate, then performs sender consistency checks and submits exactly one live MCP `execute_transfer` followed by MCP status polling.

**Tech Stack:** Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2, SQLite, httpx, official MCP Python SDK v1 (`mcp>=1.27,<2`), pytest, React, TypeScript, Vite, Vitest.

## Global Constraints

- Route A only: native Sepolia ETH, chain ID `11155111`, amount `0.0001`, and the single configured `DEMO_RECIPIENT_ADDRESS`.
- REST is allowed only for `POST /api/execute/transfer` with strict JSON boolean `simulate: true`; REST may never sign, broadcast, poll a live execution, or serve as a live fallback.
- Every real blockchain write must be the hosted KeeperHub MCP `execute_transfer` tool.
- Live status must be read through KeeperHub MCP `get_direct_execution_status`.
- A REST simulation must pass immediately before any live submission; an earlier simulation never authorizes a later request.
- Simulation passes only with `success is True`, `status == "simulated"`, `wouldRevert is False`, no execution ID/hash, exact recipient and wei value, positive gas estimate, and a valid sender.
- Any REST timeout, HTTP error, rate limit, malformed payload, revert, mismatch, Safe Sender, ambiguous wallet integration, sender mismatch, or incompatible MCP schema fails closed.
- Live execution requires request mode `live`, `confirm_live_execution=true`, a previously audited confirmed decision ID, `KEEPERHUB_LIVE_ENABLED=true`, risk approval, fresh simulation approval, and sender preflight approval.
- An uncertain MCP write is never automatically retried; a decision ID may produce at most one live MCP call per process.
- Never persist or return API keys, Authorization headers, integration configuration, private keys, seed phrases, or arbitrary secret-bearing exception representations.
- All monetary values use `Decimal` in Python and decimal strings at JSON/audit boundaries.
- Automated tests use fakes or `httpx.MockTransport`; they never contact KeeperHub.
- Backend feature changes follow witnessed red-green-refactor TDD and each task receives an independent review before the next task.

---

## File Map

### Configuration and REST simulation

- Modify: `.env.example` — add the safe KeeperHub Direct API base URL.
- Modify: `backend/app/config.py` — add `keeperhub_direct_api_url`.
- Modify: `backend/app/schemas.py` — expose normalized simulation gas estimate and sender.
- Create: `backend/app/services/simulation.py` — the only REST dry-run client and strict response validator.
- Modify: `backend/tests/test_config.py` — verify the safe REST base URL default.
- Create: `backend/tests/test_simulation.py` — request, response, failure, and redaction tests.

### MCP live execution and sender preflight

- Modify: `backend/app/services/keeperhub.py` — accept current snake_case schema, remove MCP simulation, add integration discovery and sender evidence.
- Modify: `backend/tests/fakes.py` — deterministic per-tool fake results.
- Modify: `backend/tests/test_keeperhub_discovery.py` — current hosted schema and required integration tools.
- Modify: `backend/tests/test_keeperhub_execution.py` — live-only mapping, status, and sender-preflight tests.

### Audit, orchestration, and API

- Modify: `backend/app/services/audit.py` — persist explicit REST or MCP transport.
- Modify: `backend/app/services/orchestrator.py` — REST simulation followed by gated MCP execution.
- Modify: `backend/app/main.py` — dependency wiring and separate readiness.
- Modify: `backend/tests/test_audit.py` — transport-specific evidence tests.
- Modify: `backend/tests/test_orchestrator.py` — fail-closed hybrid flow tests.
- Modify: `backend/tests/test_api.py` — readiness and route integration tests.

### Frontend and documentation

- Modify: `frontend/src/types.ts` — simulation readiness and normalized receipt fields.
- Modify: `frontend/src/App.tsx` — separate simulate and live readiness gates.
- Modify: `frontend/src/components/Overview.tsx` — show REST and MCP readiness independently.
- Modify: `frontend/src/components/TransactionExplorer.tsx` — show REST dry-run, MCP submission, and MCP status separately.
- Modify: `frontend/src/App.test.tsx` — hybrid transport interaction and evidence tests.
- Modify: `README.md` — accurate setup, simulation, live execution, and limitations.
- Modify: `docs/keeperhub-integration-notes.md` — transport boundary and current schemas.
- Modify: `docs/demo-script.md` — 90-second hybrid transport narrative.
- Modify: `scripts/verify_no_direct_broadcast.ps1` — permit only the dry-run REST path and continue rejecting REST broadcast code.

---

### Task 1: Strict KeeperHub REST Simulation Client

**Files:**
- Modify: `.env.example`
- Modify: `backend/app/config.py`
- Modify: `backend/app/schemas.py`
- Create: `backend/app/services/simulation.py`
- Modify: `backend/tests/test_config.py`
- Create: `backend/tests/test_simulation.py`

**Interfaces:**
- Consumes: `Settings` and `ExecutionRequest`.
- Produces: `KeeperHubSimulationClient.is_configured`, `KeeperHubSimulationClient.contract_schema`, and `async KeeperHubSimulationClient.simulate(request: ExecutionRequest) -> ExecutionReceipt`.
- Adds to `ExecutionReceipt`: `gas_estimate: str | None` and `sender_address: str | None`.

- [ ] **Step 1: Write failing configuration and successful-dry-run tests**

Add this assertion to `backend/tests/test_config.py`:

```python
assert str(settings.keeperhub_direct_api_url).rstrip("/") == "https://app.keeperhub.com/api"
```

Create `backend/tests/test_simulation.py` with a `httpx.MockTransport` test that captures the request and returns:

```python
{
    "success": True,
    "status": "simulated",
    "from": "0x2222222222222222222222222222222222222222",
    "to": "0x1111111111111111111111111111111111111111",
    "value": "100000000000000",
    "gasEstimate": "21000",
    "simulatedReturnValue": None,
    "wouldRevert": False,
}
```

Assert all of:

```python
assert request.method == "POST"
assert request.url == httpx.URL("https://app.keeperhub.com/api/execute/transfer")
assert request.headers["Authorization"] == "Bearer kh_test"
assert json.loads(request.content) == {
    "chainId": "11155111",
    "recipientAddress": RECIPIENT,
    "amount": "0.0001",
    "simulate": True,
}
assert type(json.loads(request.content)["simulate"]) is bool
assert receipt.status == "simulated"
assert receipt.gas_estimate == "21000"
assert receipt.sender_address == SENDER
assert receipt.transaction_hash is None
assert receipt.execution_id is None
assert "kh_test" not in json.dumps(receipt.raw)
assert "Authorization" not in json.dumps(receipt.raw)
```

- [ ] **Step 2: Run the focused tests and witness RED**

Run:

```powershell
Set-Location backend
python -m pytest tests/test_config.py tests/test_simulation.py -v -p no:cacheprovider
```

Expected: collection fails because `keeperhub_direct_api_url`,
`KeeperHubSimulationClient`, `gas_estimate`, and `sender_address` do not exist.

- [ ] **Step 3: Add settings and normalized receipt fields**

Add to `Settings`:

```python
keeperhub_direct_api_url: AnyHttpUrl = "https://app.keeperhub.com/api"
```

Add to `.env.example`:

```dotenv
KEEPERHUB_DIRECT_API_URL=https://app.keeperhub.com/api
```

Add to `ExecutionReceipt`:

```python
gas_estimate: str | None = None
sender_address: str | None = None
```

- [ ] **Step 4: Implement the minimal strict simulator**

In `backend/app/services/simulation.py`, define:

```python
REST_SIMULATION_OPERATION = "execute_transfer_simulation"
REST_SIMULATION_CONTRACT = {
    "type": "object",
    "required": ["chainId", "recipientAddress", "amount", "simulate"],
    "properties": {
        "chainId": {"type": "string", "const": "11155111"},
        "recipientAddress": {"type": "string", "pattern": "^0x[0-9a-fA-F]{40}$"},
        "amount": {"type": "string"},
        "simulate": {"type": "boolean", "const": True},
    },
}


class KeeperHubSimulationClient:
    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._settings = settings
        self._transport = transport
        self._timeout_seconds = timeout_seconds

    @property
    def is_configured(self) -> bool:
        secret = self._settings.keeperhub_api_key
        return secret is not None and bool(secret.get_secret_value().strip())

    @property
    def contract_schema(self) -> dict[str, Any]:
        return deepcopy(REST_SIMULATION_CONTRACT)

    async def simulate(self, request: ExecutionRequest) -> ExecutionReceipt:
        return await self._simulate_transfer(request)
```

Define `_simulate_transfer()` in the same class and make it perform these exact
operations:

1. reject non-transfer, non-ETH, non-Sepolia, missing-recipient, and invalid-address requests;
2. convert `request.amount * Decimal(10**18)` exactly to an integral wei string;
3. build only the four approved body fields;
4. create `httpx.AsyncClient` with the Bearer header and injected transport;
5. parse JSON without storing request headers;
6. validate identity, boolean, recipient, value, sender, and gas fields;
7. return a failed, non-retryable receipt for every rejected remote result;
8. return `retryable=True` only for timeout/connectivity/429 diagnostics, without retrying;
9. sanitize the raw response through `sanitize_payload`;
10. attach this safe invocation:

```python
{
    "transport": "keeperhub_rest",
    "operation": REST_SIMULATION_OPERATION,
    "arguments": body,
}
```

- [ ] **Step 5: Add failing edge-case tests**

Parameterize these response cases in `test_simulation.py`:

```python
[
    ({"success": False, "status": "simulated", "wouldRevert": True}, "revert"),
    ({"success": "true", "status": "simulated", "wouldRevert": False}, "success"),
    ({"success": True, "status": "completed", "wouldRevert": False}, "status"),
    ({"success": True, "status": "simulated", "wouldRevert": "false"}, "wouldRevert"),
    (SUCCESS | {"executionId": "direct_1"}, "execution"),
    (SUCCESS | {"transactionHash": "0xabc"}, "transaction"),
    (SUCCESS | {"to": OTHER_RECIPIENT}, "recipient"),
    (SUCCESS | {"value": "999"}, "value"),
    (SUCCESS | {"gasEstimate": "0"}, "gas"),
    (SUCCESS | {"from": "not-an-address"}, "sender"),
]
```

Also test malformed JSON, HTTP `401`, HTTP `429`, `httpx.ConnectError`, and
`httpx.TimeoutException`. Assert each returns `status == "failed"` and that the
mock recorded zero follow-up requests.

- [ ] **Step 6: Run Task 1 tests and the backend suite**

Run:

```powershell
Set-Location backend
python -m pytest tests/test_config.py tests/test_simulation.py -v -p no:cacheprovider
python -m pytest -q -p no:cacheprovider
```

Expected: all focused tests pass and the full pre-existing backend suite remains green.

- [ ] **Step 7: Commit Task 1**

```powershell
git add -- .env.example backend/app/config.py backend/app/schemas.py backend/app/services/simulation.py backend/tests/test_config.py backend/tests/test_simulation.py
git commit -m "feat: add strict KeeperHub REST simulation"
```

---

### Task 2: Current MCP Live Schema and Sender Preflight

**Files:**
- Modify: `backend/app/services/keeperhub.py`
- Modify: `backend/tests/fakes.py`
- Modify: `backend/tests/test_keeperhub_discovery.py`
- Modify: `backend/tests/test_keeperhub_execution.py`

**Interfaces:**
- Consumes: `SessionFactory`, runtime MCP schemas, `ExecutionRequest`, and normalized MCP tool results.
- Produces: `KeeperHubAdapter.discover()`, `KeeperHubAdapter.execute(request)`, `KeeperHubAdapter.get_status(execution_id)`, and `KeeperHubAdapter.resolve_live_sender() -> SenderEvidence`.
- Defines immutable `SenderEvidence(address: str | None, integration_type: str | None, safe_sender: bool, error: str | None)` with `approved` derived from valid EOA, non-Safe, unambiguous evidence.

- [ ] **Step 1: Replace legacy discovery expectations with failing current-schema tests**

Update `required_tools()` fixtures to include:

```python
FakeTool("list_integrations", {"type": "object", "properties": {}}),
FakeTool(
    "get_wallet_integration",
    {
        "type": "object",
        "properties": {"integrationId": {"type": "string"}},
        "required": ["integrationId"],
    },
),
```

Use this hosted transfer fixture:

```python
{
    "type": "object",
    "properties": {
        "chain_id": {"type": "string"},
        "to_address": {"type": "string"},
        "amount": {"type": "string"},
        "token_address": {"type": "string"},
        "idempotency_key": {"type": "string"},
    },
    "required": ["chain_id", "to_address", "amount"],
}
```

Assert discovery succeeds without a `simulate` property and resolves:

```python
assert contract.network_field == "chain_id"
assert contract.recipient_field == "to_address"
assert contract.amount_field == "amount"
assert contract.idempotency_field == "idempotency_key"
assert contract.execution_id_field == "execution_id"
```

- [ ] **Step 2: Run discovery tests and witness RED**

Run:

```powershell
Set-Location backend
python -m pytest tests/test_keeperhub_discovery.py -v -p no:cacheprovider
```

Expected: failures show the adapter still requires the legacy MCP `simulate` field
and does not recognize snake_case network/recipient fields or integration tools.

- [ ] **Step 3: Implement current live-only discovery and argument mapping**

Change `REQUIRED_TOOLS` to:

```python
REQUIRED_TOOLS = (
    "tools_documentation",
    "execute_transfer",
    "get_direct_execution_status",
    "list_integrations",
    "get_wallet_integration",
)
```

Change `KeeperHubToolContract` to:

```python
@dataclass(frozen=True)
class KeeperHubToolContract:
    network_field: str
    recipient_field: str
    amount_field: str
    execution_id_field: str
    idempotency_field: str | None = None
    network_uses_chain_id: bool = False
```

Resolve aliases exactly from:

```python
network: ("chain_id", "chainId", "network")
recipient: ("to_address", "recipientAddress", "recipient")
amount: ("amount",)
idempotency: ("idempotency_key", "idempotencyKey")  # optional, never ambiguous
status: ("execution_id", "executionId")
```

Delete `simulate()` from the production adapter. `execute()` must never include a
`simulate` argument. It must include the decision ID only when the discovered
idempotency field exists and must omit token fields for native ETH.

Every MCP receipt must attach standardized safe invocation evidence:

```python
{
    "invocation": {
        "transport": "mcp",
        "operation": tool_name,
        "arguments": sanitize_payload(arguments),
    }
}
```

- [ ] **Step 4: Write failing sender-preflight tests**

Enhance `FakeSession` with deterministic `results_by_name: dict[str, list[Any]]`
so integration discovery does not depend on call ordering.

Add tests that assert:

```python
evidence = await adapter.resolve_live_sender()
assert fake.calls[-2] == ("list_integrations", {})
assert fake.calls[-1] == ("get_wallet_integration", {"integrationId": "int_wallet"})
assert evidence.address == SENDER
assert evidence.integration_type == "web3"
assert evidence.safe_sender is False
assert evidence.approved is True
```

Add fail-closed cases for:

- no wallet candidate;
- two wallet candidates;
- missing integration ID;
- `get_wallet_integration` tool error;
- missing or malformed address;
- integration details reporting Safe as sender/provider/type;
- unrecognized integration payload shape.

The fake payloads must contain public addresses but no credentials.

- [ ] **Step 5: Implement `SenderEvidence` and strict integration parsing**

Define:

```python
@dataclass(frozen=True)
class SenderEvidence:
    address: str | None = None
    integration_type: str | None = None
    safe_sender: bool = False
    error: str | None = None

    @property
    def approved(self) -> bool:
        return (
            self.error is None
            and self.address is not None
            and re.fullmatch(r"0x[0-9a-fA-F]{40}", self.address) is not None
            and not self.safe_sender
        )
```

`resolve_live_sender()` must:

1. call `list_integrations` with `{}`;
2. normalize structured content first, then JSON text content;
3. select exactly one wallet candidate using explicit `type` values accepted by
   tests (`web3`, `wallet`, or `turnkey`);
4. call `get_wallet_integration` with the discovered `id`;
5. accept only `walletAddress`, `senderAddress`, or `address` at the normalized
   top level, or the same keys under a normalized `data` object;
6. reject any explicit Safe provider/type/sender marker;
7. return safe errors without including raw integration configuration.

- [ ] **Step 6: Run MCP tests and the backend suite**

Run:

```powershell
Set-Location backend
python -m pytest tests/test_keeperhub_discovery.py tests/test_keeperhub_execution.py -v -p no:cacheprovider
python -m pytest -q -p no:cacheprovider
```

Expected: all MCP tests pass, no call arguments contain `simulate`, and the full suite is green.

- [ ] **Step 7: Commit Task 2**

```powershell
git add -- backend/app/services/keeperhub.py backend/tests/fakes.py backend/tests/test_keeperhub_discovery.py backend/tests/test_keeperhub_execution.py
git commit -m "feat: align MCP execution with hosted schemas"
```

---

### Task 3: Transport-Aware Audit Evidence

**Files:**
- Modify: `backend/app/services/audit.py`
- Modify: `backend/app/services/orchestrator.py`
- Modify: `backend/tests/test_audit.py`
- Modify: `backend/tests/test_orchestrator.py`

**Interfaces:**
- Consumes: normalized `ExecutionReceipt.raw["invocation"]`.
- Produces: `AuditService.record_execution(receipt: ExecutionReceipt, *, decision_id: str, transport: str, tool_name: str, tool_schema: dict[str, Any], arguments: dict[str, Any])` and persisted REST/MCP evidence with existing database compatibility.

- [ ] **Step 1: Write failing audit transport tests**

Add a REST simulation record test:

```python
row = service.record_execution(
    simulated_receipt(),
    decision_id="dec-1",
    transport="keeperhub_rest",
    tool_name="execute_transfer_simulation",
    tool_schema=REST_SIMULATION_CONTRACT,
    arguments={
        "chainId": "11155111",
        "recipientAddress": RECIPIENT,
        "amount": "0.0001",
        "simulate": True,
    },
)
session.commit()
assert row.transport == "keeperhub_rest"
assert row.tool_name == "execute_transfer_simulation"
assert "Authorization" not in row.sanitized_arguments_json
assert "kh_" not in row.raw_result_json
```

Keep an MCP assertion proving `transport == "mcp"`.

- [ ] **Step 2: Run focused audit tests and witness RED**

Run:

```powershell
Set-Location backend
python -m pytest tests/test_audit.py -v -p no:cacheprovider
```

Expected: `record_execution()` rejects the new `transport` argument because it
still hardcodes `"mcp"`.

- [ ] **Step 3: Implement explicit transport persistence**

Change the method signature to:

```python
def record_execution(
    self,
    receipt: ExecutionReceipt,
    *,
    decision_id: str,
    transport: str,
    tool_name: str,
    tool_schema: dict[str, Any],
    arguments: dict[str, Any],
    created_at: datetime | None = None,
) -> KeeperHubExecution:
```

Allow only `transport in {"keeperhub_rest", "mcp"}` and sanitize `arguments`,
`receipt.raw`, and nested aliases again before JSON serialization. Keep the
existing table and schema version; the current `transport`, `tool_name`,
`tool_schema_hash`, and `raw_result_json` columns already store all required
evidence.

- [ ] **Step 4: Standardize orchestration consumption of invocation evidence**

Assert the REST adapter already attaches:

```python
{
    "invocation": {
        "transport": "keeperhub_rest",
        "operation": "execute_transfer_simulation",
        "arguments": {
            "chainId": "11155111",
            "recipientAddress": "0x1111111111111111111111111111111111111111",
            "amount": "0.0001",
            "simulate": True,
        },
    }
}
```

Assert MCP live submission already attaches:

```python
{
    "invocation": {
        "transport": "mcp",
        "operation": "execute_transfer",
        "arguments": {
            "chain_id": "11155111",
            "to_address": "0x1111111111111111111111111111111111111111",
            "amount": "0.0001",
            "idempotency_key": "dec-1",
        },
    }
}
```

MCP status evidence uses the same shape with operation
`get_direct_execution_status` and arguments `{"execution_id": "direct_1"}`.

Update the orchestrator `_record_execution()` helper to verify those exact keys
and pass the explicit transport and operation to `AuditService`. Invalid
invocation evidence must not be persisted as a misleading execution record.

- [ ] **Step 5: Run audit and orchestrator regression tests**

Run:

```powershell
Set-Location backend
python -m pytest tests/test_audit.py tests/test_orchestrator.py -v -p no:cacheprovider
python -m pytest -q -p no:cacheprovider
```

Expected: transport tests and every existing persistence/orchestration test pass.

- [ ] **Step 6: Commit Task 3**

```powershell
git add -- backend/app/services/audit.py backend/app/services/orchestrator.py backend/tests/test_audit.py backend/tests/test_orchestrator.py
git commit -m "feat: audit REST simulation and MCP execution"
```

---

### Task 4: Hybrid Fail-Closed Orchestrator

**Files:**
- Modify: `backend/app/services/orchestrator.py`
- Modify: `backend/tests/test_orchestrator.py`

**Interfaces:**
- Consumes: injected `simulator`, `keeperhub`, existing decision/risk/audit services, and `Settings`.
- Produces: unchanged public `TreasuryOrchestrator.analyze()` and `execute()` APIs with REST simulation and MCP-only live execution.

- [ ] **Step 1: Write failing hybrid-flow tests**

Extend the orchestrator harness with separate fakes:

```python
simulator = FakeSimulator(simulation=simulated_receipt(sender_address=SENDER))
keeperhub = FakeKeeperHub(
    sender=SenderEvidence(address=SENDER, integration_type="web3"),
    execution=pending_receipt("direct_1"),
    statuses=[completed_receipt("direct_1", "0xabc")],
)
```

Add assertions for:

```python
assert [call.name for call in simulator.calls] == ["simulate"]
assert keeperhub.live_calls == []
assert result.outcome == "simulated_only"
```

for simulate mode, and:

```python
assert [call.name for call in simulator.calls] == ["simulate"]
assert [call.name for call in keeperhub.calls] == [
    "resolve_live_sender",
    "execute",
    "get_status",
]
assert result.outcome == "completed"
```

for approved live mode.

- [ ] **Step 2: Add failing gate and mismatch tests**

Test each case independently:

- REST failed receipt means zero sender/MCP calls;
- missing gas estimate means zero sender/MCP calls;
- live flag false returns `simulated_only`;
- mode `simulate` returns `simulated_only`;
- confirmation false returns `simulated_only`;
- missing confirmed decision follows the existing conflict behavior;
- sender evidence not approved returns `failed`;
- sender address differs from simulation `from` returns `failed`;
- Safe Sender returns `failed`;
- repeated or concurrent confirmed decision IDs produce one MCP `execute`;
- an uncertain MCP exception does not remove the submitted-decision marker.

- [ ] **Step 3: Run orchestrator tests and witness RED**

Run:

```powershell
Set-Location backend
python -m pytest tests/test_orchestrator.py -v -p no:cacheprovider
```

Expected: failures show the orchestrator still calls
`self._keeperhub.simulate()` and has no injected simulator or sender gate.

- [ ] **Step 4: Implement the hybrid sequence**

Add `simulator` to `TreasuryOrchestrator.__init__`. In `execute()`:

```python
simulation_schema = self._simulator.contract_schema
self._record_event(
    "KEEPERHUB_REST_SIMULATION_STARTED",
    "KeeperHub REST dry-run is starting.",
    decision_id=decision.id,
)
simulation = await self._simulator.simulate(execution_request)
self._record_execution(
    simulation,
    decision,
    operation="execute_transfer_simulation",
    interface_schema=simulation_schema,
)
if simulation.status != "simulated":
    self._record_event(
        "KEEPERHUB_REST_SIMULATION_FAILED",
        "KeeperHub REST dry-run failed.",
        decision_id=decision.id,
    )
    return self._response("failed", decision, risk_evaluation, simulation)
if not self._live_gates_are_open(request):
    return self._response("simulated_only", decision, risk_evaluation, simulation)
sender = await self._keeperhub.resolve_live_sender()
if (
    not sender.approved
    or simulation.sender_address is None
    or sender.address is None
    or sender.address.lower() != simulation.sender_address.lower()
):
    failed = simulation.model_copy(
        update={
            "status": "failed",
            "error": "KeeperHub live sender preflight failed",
        }
    )
    self._record_event(
        "KEEPERHUB_SENDER_PREFLIGHT_BLOCKED",
        "KeeperHub sender preflight blocked live execution.",
        decision_id=decision.id,
    )
    return self._response("failed", decision, risk_evaluation, failed)
```

Only after that comparison may `_submit_live_once()` call
`self._keeperhub.execute()`. Preserve the existing lock, mark-before-write rule,
status polling, timeout behavior, and confirmed-decision binding.

- [ ] **Step 5: Run orchestrator tests and the backend suite**

Run:

```powershell
Set-Location backend
python -m pytest tests/test_orchestrator.py -v -p no:cacheprovider
python -m pytest -q -p no:cacheprovider
```

Expected: all hybrid, gate, duplicate, polling, and regression tests pass.

- [ ] **Step 6: Commit Task 4**

```powershell
git add -- backend/app/services/orchestrator.py backend/tests/test_orchestrator.py
git commit -m "feat: gate MCP writes behind REST simulation"
```

---

### Task 5: API Wiring and Separate Readiness

**Files:**
- Modify: `backend/app/main.py`
- Modify: `backend/tests/test_api.py`

**Interfaces:**
- Consumes: `KeeperHubSimulationClient`, `KeeperHubAdapter`, and `TreasuryOrchestrator`.
- Produces: `GET /health` with `simulation` and `mcp` sections; simulation mode works without MCP readiness; live mode requires both.

- [ ] **Step 1: Write failing health and route tests**

Require health JSON:

```python
{
    "status": "ok",
    "simulation": {
        "transport": "keeperhub_rest",
        "configured": True,
        "endpoint": "/api/execute/transfer",
    },
    "mcp": {
        "required_tools": [
            "tools_documentation",
            "execute_transfer",
            "get_direct_execution_status",
            "list_integrations",
            "get_wallet_integration",
        ],
        "ready": True,
        "missing_tools": [],
        "error": None,
    },
    "live_enabled": False,
}
```

Do not return the REST host if avoiding deployment metadata is preferred; the
public endpoint field must remain the fixed path only. Assert no API key appears.

Add route tests proving:

- simulate mode succeeds with REST configured even when MCP is not ready;
- live mode returns safe `503` when MCP is not ready;
- both modes return safe `503` when REST simulation is not configured;
- the production dependency graph injects one simulator into the orchestrator.

- [ ] **Step 2: Run API tests and witness RED**

Run:

```powershell
Set-Location backend
python -m pytest tests/test_api.py -v -p no:cacheprovider
```

Expected: health has no `simulation` object and the execute route rejects all
requests when MCP is not ready.

- [ ] **Step 3: Implement dependency and readiness wiring**

Add:

```python
class SimulationReadinessResponse(BaseModel):
    transport: Literal["keeperhub_rest"] = "keeperhub_rest"
    configured: bool
    endpoint: Literal["/api/execute/transfer"] = "/api/execute/transfer"
```

Add `simulation` to `HealthResponse`, `simulator` to `ApiDependencies` and
`_Runtime`, construct `KeeperHubSimulationClient(settings)` in lifespan, and
inject it into `TreasuryOrchestrator`.

Change the execute route guard to:

```python
if not current.simulator.is_configured:
    raise HTTPException(status_code=503, detail="KeeperHub REST simulation is not configured")
if body.mode == "live" and not _mcp_readiness(current.keeperhub).ready:
    raise HTTPException(status_code=503, detail="KeeperHub MCP live execution is not ready")
```

- [ ] **Step 4: Expose normalized gas estimate and sender safely**

Add `gas_estimate` and `sender_address` to `ExecutionResponse`. Map persisted
REST values from sanitized `raw_result_json`; malformed historical JSON returns
`None`. Never return full integration configuration or Authorization headers.

- [ ] **Step 5: Run API tests and the backend suite**

Run:

```powershell
Set-Location backend
python -m pytest tests/test_api.py -v -p no:cacheprovider
python -m pytest -q -p no:cacheprovider
```

Expected: API tests pass and the full backend suite remains green.

- [ ] **Step 6: Commit Task 5**

```powershell
git add -- backend/app/main.py backend/tests/test_api.py
git commit -m "feat: expose hybrid execution readiness"
```

---

### Task 6: Frontend Hybrid Evidence

**Files:**
- Modify: `frontend/src/types.ts`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/components/Overview.tsx`
- Modify: `frontend/src/components/TransactionExplorer.tsx`
- Modify: `frontend/src/App.test.tsx`

**Interfaces:**
- Consumes: the updated `/health`, `/agent/execute`, and `/executions` responses.
- Produces: independent REST simulation and MCP execution readiness, controls, and evidence labels.

- [ ] **Step 1: Write failing readiness and evidence tests**

Add tests that assert:

```tsx
expect(screen.getByText('REST simulation ready')).toBeVisible()
expect(screen.getByText('MCP live execution ready')).toBeVisible()
expect(screen.getByRole('button', { name: 'Simulate' })).toBeEnabled()
expect(screen.getByRole('button', { name: 'Live Execute' })).toBeDisabled()
```

when REST is configured and MCP/live mode is unavailable.

Add execution records with transports/operations:

```typescript
keeperhub_rest / execute_transfer_simulation
mcp / execute_transfer
mcp / get_direct_execution_status
```

Assert all three labels render and that the REST row shows gas estimate and
sender while only MCP rows may show execution ID, transaction hash, and explorer
link.

- [ ] **Step 2: Run frontend tests and witness RED**

Run:

```powershell
Set-Location frontend
npm test -- --run
```

Expected: type and assertion failures because the frontend has only one MCP
readiness state and displays only the newest execution record.

- [ ] **Step 3: Update types and gate logic**

Add:

```typescript
export interface SimulationReadiness {
  transport: 'keeperhub_rest'
  configured: boolean
  endpoint: '/api/execute/transfer'
}

export interface Health {
  status: 'ok'
  simulation: SimulationReadiness
  mcp: McpReadiness
  live_enabled: boolean
}
```

Add `gas_estimate` and `sender_address` to receipt and execution record types.
The Simulate button is disabled only when a request is pending or REST simulation
is not configured. `liveBlockReason` checks REST configuration before MCP
readiness and retains all existing risk, recipient, live flag, and decision
requirements.

- [ ] **Step 4: Render separate evidence rows**

Change `TransactionExplorer` to filter records by the current decision, sort them
newest-first as delivered, and render a compact row for each relevant operation.
Use these user-facing labels:

```typescript
const operationLabel = {
  execute_transfer_simulation: 'KeeperHub REST Dry-Run',
  execute_transfer: 'KeeperHub MCP Live Submission',
  get_direct_execution_status: 'KeeperHub MCP Status',
}
```

Do not render raw invocation bodies or any credential-bearing fields.

- [ ] **Step 5: Run frontend verification**

Run:

```powershell
Set-Location frontend
npm test -- --run
npm run build
```

Expected: all component tests pass and the production build succeeds without
TypeScript errors.

- [ ] **Step 6: Commit Task 6**

```powershell
git add -- frontend/src/types.ts frontend/src/App.tsx frontend/src/components/Overview.tsx frontend/src/components/TransactionExplorer.tsx frontend/src/App.test.tsx
git commit -m "feat: show REST simulation and MCP evidence"
```

---

### Task 7: Documentation, Static Verification, and Human-Gated Live Evidence

**Files:**
- Modify: `README.md`
- Modify: `docs/keeperhub-integration-notes.md`
- Modify: `docs/demo-script.md`
- Modify: `scripts/verify_no_direct_broadcast.ps1`
- Modify after successful live execution only: `README.md`
- Local ignored file only: `backend/.env`

**Interfaces:**
- Consumes: implemented commands, health shape, tests, and user-owned KeeperHub configuration.
- Produces: reproducible hybrid demo instructions, machine-checkable transport safety, one supervised REST dry-run, and—only after a separate user confirmation—one MCP Sepolia transaction.

- [ ] **Step 1: Update the static safety test before documentation**

Keep rejecting:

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

Add a rule that permits the literal path `/api/execute/transfer` only inside
`backend/app/services/simulation.py`, and fails if that file contains a request
without `"simulate": True` or contains REST status polling/broadcast helpers.
Continue failing if `.env` is tracked.

- [ ] **Step 2: Run the safety scan and witness any outdated assumptions**

Run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify_no_direct_broadcast.ps1
```

Expected before the script update is complete: failure or an explicit outdated
MCP-only assertion that identifies the hybrid boundary to update.

- [ ] **Step 3: Update documentation to the implemented truth**

Document:

- REST is dry-run only and uses strict `simulate: true`;
- MCP is the only live write and live status path;
- five required MCP tools;
- separate health readiness;
- Safe Sender is unsupported for Route A;
- live mode always performs a fresh dry-run;
- all failure paths close the live gate;
- Sepolia is accepted for the hackathon;
- no x402/MPP or mainnet transaction is required for this demo;
- exact setup, test, start, simulate, confirmation, and shutdown commands.

Replace every claim that simulation itself is MCP. Keep the browser boundary and
secret-handling sections.

- [ ] **Step 4: Run all automated verification**

Run:

```powershell
Set-Location backend
python -m pytest -q -p no:cacheprovider
Set-Location ..\frontend
npm test -- --run
npm run build
Set-Location ..
powershell -ExecutionPolicy Bypass -File scripts/verify_no_direct_broadcast.ps1
git diff --check
git status --short
```

Expected: backend and frontend tests pass, build succeeds, safety scan passes,
diff check is clean, and only intentional documentation/code changes are present.

- [ ] **Step 5: Commit documentation and safety verification**

```powershell
git add -- README.md docs/keeperhub-integration-notes.md docs/demo-script.md scripts/verify_no_direct_broadcast.ps1
git commit -m "docs: document hybrid KeeperHub safety flow"
```

- [ ] **Step 6: Verify local prerequisites without printing secrets**

Confirm:

```text
backend/.env is ignored
KEEPERHUB_API_KEY is non-empty and starts with kh_
DEMO_RECIPIENT_ADDRESS is a valid 20-byte EVM address
KEEPERHUB_LIVE_ENABLED=false
KEEPERHUB_DIRECT_API_URL=https://app.keeperhub.com/api
```

Do not print secret values or the complete environment file.

- [ ] **Step 7: Run authenticated read-only readiness**

Start the backend with live disabled and call `/health`. Require:

```text
simulation.configured=true
mcp.ready=true
missing_tools=[]
live_enabled=false
```

If MCP or wallet integration discovery is incompatible, stop. Do not switch the
live write to REST.

- [ ] **Step 8: Run exactly one supervised REST dry-run**

Call:

```powershell
$body = @{
    mode = "simulate"
    confirm_live_execution = $false
} | ConvertTo-Json

$simulation = Invoke-RestMethod `
    -Method Post `
    -Uri http://127.0.0.1:8000/agent/execute `
    -ContentType "application/json" `
    -Body $body
```

Require `outcome=simulated_only`, exact Sepolia network, exact amount and
recipient, valid sender, positive gas estimate, no execution ID, no transaction
hash, one REST audit row, and zero MCP live-submission rows.

- [ ] **Step 9: Stop for explicit human confirmation**

Show the user the values read directly from the response:

```text
Network: Ethereum Sepolia (11155111)
Amount: 0.0001 ETH
Full recipient: $simulation.decision.target_address
Full sender: $simulation.execution_receipt.sender_address
REST simulation: success
Would revert: false
Estimated gas units: $simulation.execution_receipt.gas_estimate
Live transport: KeeperHub MCP execute_transfer
```

Do not enable live mode or call MCP `execute_transfer` until the user explicitly
approves this exact request.

- [ ] **Step 10: Submit exactly one MCP live request after approval**

After approval only, set `KEEPERHUB_LIVE_ENABLED=true`, restart the backend, and
send:

```powershell
$body = @{
    mode = "live"
    confirm_live_execution = $true
    confirmed_decision_id = $simulation.decision.id
} | ConvertTo-Json

Invoke-RestMethod `
    -Method Post `
    -Uri http://127.0.0.1:8000/agent/execute `
    -ContentType "application/json" `
    -Body $body
```

The backend must perform a new REST dry-run, then one MCP `execute_transfer`, then
MCP status polling. On any failure, stop and preserve truthful sanitized evidence;
do not retry the write and do not use REST broadcast.

- [ ] **Step 11: Cross-check and commit public evidence**

Verify the returned Sepolia explorer link and exact hash against `/executions`,
`/audit`, the dashboard, and SQLite. Restore `KEEPERHUB_LIVE_ENABLED=false` and
restart or stop the backend.

Add only these public fields to `README.md`:

```text
network
UTC timestamp
MCP tool name
transaction hash
public Sepolia explorer link
```

Then run:

```powershell
Set-Location backend
python -m pytest -q -p no:cacheprovider
Set-Location ..\frontend
npm run build
Set-Location ..
powershell -ExecutionPolicy Bypass -File scripts/verify_no_direct_broadcast.ps1
git diff --check
git add -- README.md
git commit -m "docs: record KeeperHub MCP Sepolia transaction"
```

Expected: the final commit contains only public evidence and no local
configuration or credential material.
