from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from types import SimpleNamespace

import pytest
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import init_database, make_engine
from app.schemas import (
    AgentDecision,
    AnalyzeRequest,
    ExecuteAgentRequest,
    ExecutionReceipt,
    MarketSnapshot,
    PortfolioState,
    RiskEvaluation,
)
from app.services.orchestrator import TreasuryOrchestrator
from app.services.agent import AgentService
from app.services.audit import AuditService
from app.services.keeperhub import KeeperHubAdapter, SenderEvidence
from app.services.simulation import REST_SIMULATION_CONTRACT
from tests.fakes import FakeSessionFactory, FakeTool


@dataclass
class Call:
    name: str
    payload: object | None = None


class FakePortfolio:
    def get_state(self, risk_profile: str) -> PortfolioState:
        return PortfolioState(
            vault_id="vault-1",
            base_asset="ETH",
            total_balance=Decimal("1"),
            available_balance=Decimal("0.8"),
            reserved_balance=Decimal("0.2"),
            risk_profile=risk_profile,
        )


class FakeMarket:
    def get_snapshot(self) -> MarketSnapshot:
        return MarketSnapshot(timestamp=datetime.now(timezone.utc))


class FakeAgent:
    def __init__(self, decision: AgentDecision) -> None:
        self.decision = decision

    async def decide(self, portfolio, market, objective: str) -> AgentDecision:
        return self.decision


class FakeRisk:
    def __init__(self, allowed: bool) -> None:
        self.allowed = allowed

    def evaluate(self, decision: AgentDecision, portfolio: PortfolioState) -> RiskEvaluation:
        return RiskEvaluation(
            decision_id=decision.id,
            allowed=self.allowed,
            blocked_reason=None if self.allowed else "risk policy rejected the decision",
        )


class FakeAudit:
    def __init__(self) -> None:
        self.decisions: list[AgentDecision] = []
        self.risks: list[RiskEvaluation] = []
        self.executions: list[SimpleNamespace] = []
        self.event_types: list[str] = []
        self.events: list[SimpleNamespace] = []
        self.commits = 0
        self.updated: list[tuple[str, ExecutionReceipt]] = []
        self.update_counts_at_commit: list[int] = []
        self.live_claims: set[str] = set()

    def commit(self) -> None:
        self.commits += 1
        self.update_counts_at_commit.append(len(self.updated))

    def record_decision(self, decision: AgentDecision) -> None:
        self.decisions.append(decision)

    def get_decision(self, decision_id: str) -> AgentDecision | None:
        return next(
            (decision for decision in reversed(self.decisions) if decision.id == decision_id),
            None,
        )

    def record_risk(self, risk: RiskEvaluation) -> None:
        self.risks.append(risk)

    def record_execution(self, receipt: ExecutionReceipt, **kwargs) -> None:
        self.executions.append(SimpleNamespace(receipt=receipt, **kwargs))

    def claim_live_submission(self, decision_id: str, idempotency_key: str) -> bool:
        if decision_id in self.live_claims or idempotency_key in self.live_claims:
            return False
        self.live_claims.add(decision_id)
        self.live_claims.add(idempotency_key)
        self.commit()
        return True

    def update_execution_state(self, execution_id: str, receipt: ExecutionReceipt) -> None:
        for entry in reversed(self.executions):
            if entry.receipt.execution_id == execution_id:
                entry.receipt = receipt
                self.updated.append((execution_id, receipt))
                return
        raise LookupError(f"No KeeperHub execution found for {execution_id}")

    def record_event(self, event_type: str, message: str, **kwargs) -> None:
        self.event_types.append(event_type)
        self.events.append(SimpleNamespace(event_type=event_type, message=message, **kwargs))


class FakeKeeperHub:
    def __init__(
        self,
        *,
        sender: SenderEvidence | None = None,
        execution: ExecutionReceipt | None = None,
        statuses: list[ExecutionReceipt] | None = None,
    ) -> None:
        self.sender = sender or SenderEvidence(address=SENDER, integration_type="web3")
        self.execution = execution or ExecutionReceipt(status="pending", execution_id="direct-1")
        self.statuses = list(statuses or [])
        self.calls: list[Call] = []
        self.execution_transport = "mcp"
        self.execution_operation = "execute_transfer"
        self.schemas = {
            "execute_transfer": {
                "type": "object",
                "properties": {
                    "network": {"type": "string"},
                    "recipientAddress": {"type": "string"},
                    "amount": {"type": "string"},
                    "simulate": {"type": "boolean"},
                },
            },
            "get_direct_execution_status": {
                "type": "object",
                "properties": {"executionId": {"type": "string"}},
            },
        }
        self.unavailable_schemas: set[str] = set()

    def get_tool_schema(self, tool_name: str) -> dict:
        if tool_name in self.unavailable_schemas:
            raise ValueError("schema unavailable")
        return self.schemas[tool_name]

    def _with_invocation(
        self, receipt: ExecutionReceipt, transport: str, operation: str, arguments: dict
    ) -> ExecutionReceipt:
        return receipt.model_copy(
            update={
                "raw": {
                    **receipt.raw,
                    "invocation": {
                        "transport": transport,
                        "operation": operation,
                        "arguments": arguments,
                    },
                }
            }
        )

    @property
    def live_calls(self) -> list[Call]:
        return self.calls

    async def resolve_live_sender(self) -> SenderEvidence:
        self.calls.append(Call("resolve_live_sender"))
        return self.sender

    async def execute(self, request) -> ExecutionReceipt:
        self.calls.append(Call("execute", request))
        return self._with_invocation(
            self.execution,
            self.execution_transport,
            self.execution_operation,
            {
                "chain_id": str(request.chain_id),
                "to_address": request.recipient,
                "amount": str(request.amount),
                "idempotency_key": request.idempotency_key,
            },
        )

    async def get_status(self, execution_id: str) -> ExecutionReceipt:
        self.calls.append(Call("get_status", execution_id))
        receipt = self.statuses.pop(0) if self.statuses else ExecutionReceipt(
            status="running", execution_id=execution_id
        )
        return self._with_invocation(
            receipt,
            "mcp",
            "get_direct_execution_status",
            {"execution_id": execution_id},
        )


class FakeSimulator:
    contract_schema = REST_SIMULATION_CONTRACT

    def __init__(self, simulation: ExecutionReceipt) -> None:
        self.simulation = simulation
        self.calls: list[Call] = []

    async def simulate(self, request) -> ExecutionReceipt:
        self.calls.append(Call("simulate", request))
        return self.simulation


async def no_sleep(_: float) -> None:
    return None


def safe_decision() -> AgentDecision:
    return AgentDecision(
        id="decision-1",
        action="TRANSFER",
        amount=Decimal("0.1"),
        token="ETH",
        target="demo",
        target_address="0xrecipient",
        chain_id=11155111,
        reason="approved test transfer",
        confidence=0.9,
        requires_execution=True,
    )


def unsafe_decision() -> AgentDecision:
    return safe_decision().model_copy(update={"id": "decision-unsafe"})


SENDER = "0x2222222222222222222222222222222222222222"


def simulated_receipt(
    *, sender_address: str | None = SENDER, gas_estimate: str | None = "21000"
) -> ExecutionReceipt:
    return ExecutionReceipt(
        status="simulated",
        sender_address=sender_address,
        gas_estimate=gas_estimate,
        raw={
            "structuredContent": {"ok": True},
            "invocation": {
                "transport": "keeperhub_rest",
                "operation": "execute_transfer_simulation",
                "arguments": {
                    "chainId": "11155111",
                    "recipientAddress": "0xrecipient",
                    "amount": "0.1",
                    "simulate": True,
                },
            },
        },
    )


def pending_receipt(execution_id: str) -> ExecutionReceipt:
    return ExecutionReceipt(status="pending", execution_id=execution_id)


def running_receipt(execution_id: str) -> ExecutionReceipt:
    return ExecutionReceipt(status="running", execution_id=execution_id)


def completed_receipt(execution_id: str, transaction_hash: str) -> ExecutionReceipt:
    return ExecutionReceipt(
        status="completed", execution_id=execution_id, transaction_hash=transaction_hash
    )


def orchestrator_harness(
    *,
    decision: AgentDecision | None = None,
    risk_allowed: bool = True,
    server_live: bool = False,
    simulation: ExecutionReceipt | None = None,
    execution: ExecutionReceipt | None = None,
    statuses: list[ExecutionReceipt] | None = None,
    timeout_seconds: float = 30.0,
    clock=None,
    sleep=no_sleep,
    audit=None,
    keeperhub=None,
    simulator=None,
    agent=None,
):
    audit = audit or FakeAudit()
    simulator = simulator or FakeSimulator(simulation or simulated_receipt())
    keeperhub = keeperhub or FakeKeeperHub(execution=execution, statuses=statuses)
    settings = Settings(
        demo_recipient_address="0xrecipient",
        keeperhub_live_enabled=server_live,
        keeperhub_poll_timeout_seconds=timeout_seconds,
    )
    return SimpleNamespace(
        audit=audit,
        keeperhub=keeperhub,
        simulator=simulator,
        orchestrator=TreasuryOrchestrator(
            portfolio=FakePortfolio(),
            market=FakeMarket(),
            agent=agent or FakeAgent(decision or safe_decision()),
            risk=FakeRisk(risk_allowed),
            audit=audit,
            keeperhub=keeperhub,
            simulator=simulator,
            settings=settings,
            sleep=sleep,
            clock=clock,
        ),
    )


def approve_decision(harness, approved: AgentDecision | None = None) -> str:
    approved = approved or safe_decision()
    harness.audit.record_decision(approved)
    harness.audit.commit()
    return approved.id


@pytest.mark.asyncio
async def test_analyze_persists_one_decision_and_its_risk_preview():
    harness = orchestrator_harness()

    result = await harness.orchestrator.analyze(
        AnalyzeRequest(risk_profile="MEDIUM", objective="test the route")
    )

    assert result.decision.id == "decision-1"
    assert result.risk_preview.decision_id == "decision-1"
    assert harness.audit.decisions == [result.decision]
    assert harness.audit.risks == [result.risk_preview]
    assert harness.audit.commits >= 2


@pytest.mark.asyncio
async def test_analyze_persists_two_fixed_candidates_and_recommendation():
    agent = AgentService(provider=None, recipient_address="0xrecipient")
    harness = orchestrator_harness(agent=agent)

    result = await harness.orchestrator.analyze(
        AnalyzeRequest(risk_profile="MEDIUM", objective="compare both routes")
    )

    assert len(result.candidates) == 2
    assert {candidate.candidate_id for candidate in result.candidates} == {
        "conservative",
        "growth",
    }
    assert sum(candidate.recommended for candidate in result.candidates) == 1
    assert result.decision.target == "conservative-candidate"
    assert {decision.amount for decision in harness.audit.decisions} == {
        Decimal("0.0001"),
        Decimal("0.0002"),
    }
    assert "TRANSACTION_CANDIDATES_CREATED" in harness.audit.event_types
    assert harness.audit.event_types.count("CANDIDATE_DECISION_CREATED") == 2


@pytest.mark.asyncio
async def test_human_selected_growth_candidate_is_bound_to_simulation():
    agent = AgentService(provider=None, recipient_address="0xrecipient")
    harness = orchestrator_harness(agent=agent)
    analysis = await harness.orchestrator.analyze(
        AnalyzeRequest(risk_profile="MEDIUM", objective="compare both routes")
    )
    growth = next(
        candidate
        for candidate in analysis.candidates
        if candidate.candidate_id == "growth"
    )

    result = await harness.orchestrator.execute(
        ExecuteAgentRequest(
            mode="simulate",
            confirm_live_execution=False,
            confirmed_decision_id=growth.decision.id,
        )
    )

    assert result.outcome == "simulated_only"
    assert result.decision.id == growth.decision.id
    assert result.decision.amount == Decimal("0.0002")
    assert harness.simulator.calls[-1].payload.amount == Decimal("0.0002")
    assert "HUMAN_CANDIDATE_SELECTED" in harness.audit.event_types


@pytest.mark.asyncio
async def test_blocked_decision_never_calls_keeperhub():
    harness = orchestrator_harness(decision=unsafe_decision(), risk_allowed=False)

    result = await harness.orchestrator.execute(ExecuteAgentRequest(mode="simulate"))

    assert result.outcome == "blocked"
    assert harness.keeperhub.calls == []
    assert "RISK_CHECK_BLOCKED" in harness.audit.event_types


@pytest.mark.asyncio
async def test_executable_non_transfer_decision_is_fail_closed_before_mcp():
    decision = safe_decision().model_copy(update={"action": "SUPPLY_TO_PROTOCOL"})
    harness = orchestrator_harness(decision=decision)

    result = await harness.orchestrator.execute(ExecuteAgentRequest(mode="simulate"))

    assert result.outcome == "blocked"
    assert harness.keeperhub.calls == []
    assert result.risk_evaluation.allowed is False
    assert result.risk_evaluation.blocked_reason == "Failed risk checks: action_allowlist"
    assert result.risk_evaluation.checks[-1].name == "action_allowlist"
    assert result.risk_evaluation.checks[-1].passed is False
    assert harness.audit.risks[-1] == result.risk_evaluation
    assert "RISK_CHECK_BLOCKED" in harness.audit.event_types


@pytest.mark.asyncio
async def test_hold_never_calls_keeperhub():
    harness = orchestrator_harness(
        decision=safe_decision().model_copy(
            update={"action": "HOLD", "requires_execution": False, "amount": Decimal("0")}
        )
    )

    result = await harness.orchestrator.execute(ExecuteAgentRequest(mode="simulate"))

    assert result.outcome == "held"
    assert harness.keeperhub.calls == []
    assert "DECISION_HELD" in harness.audit.event_types


@pytest.mark.asyncio
async def test_simulated_only_path_does_not_fabricate_mcp_evidence():
    harness = orchestrator_harness(simulation=simulated_receipt())

    result = await harness.orchestrator.execute(ExecuteAgentRequest(mode="simulate"))

    assert result.outcome == "simulated_only"
    assert [call.name for call in harness.simulator.calls] == ["simulate"]
    assert harness.simulator.calls[0].payload.idempotency_key == "decision-1"
    assert harness.keeperhub.live_calls == []
    assert [entry.transport for entry in harness.audit.executions] == ["keeperhub_rest"]
    assert "KEEPERHUB_REST_SIMULATION_PASSED" in harness.audit.event_types


@pytest.mark.asyncio
async def test_missing_simulation_gas_estimate_fails_closed_before_sender_or_mcp():
    harness = orchestrator_harness(simulation=simulated_receipt(gas_estimate=None))

    result = await harness.orchestrator.execute(ExecuteAgentRequest(mode="simulate"))

    assert result.outcome == "failed"
    assert result.execution_receipt.status == "failed"
    assert result.execution_receipt.error == "KeeperHub REST simulation is incomplete"
    assert harness.keeperhub.calls == []
    assert "KEEPERHUB_REST_SIMULATION_FAILED" in harness.audit.event_types


@pytest.mark.asyncio
async def test_failed_rest_simulation_stops_before_sender_or_mcp():
    harness = orchestrator_harness(
        simulation=ExecutionReceipt(status="failed", error="dry-run rejected")
    )

    result = await harness.orchestrator.execute(ExecuteAgentRequest(mode="simulate"))

    assert result.outcome == "failed"
    assert [call.name for call in harness.simulator.calls] == ["simulate"]
    assert harness.keeperhub.calls == []
    assert "KEEPERHUB_REST_SIMULATION_FAILED" in harness.audit.event_types


@pytest.mark.parametrize(
    "sender",
    [
        SenderEvidence(error="wallet unavailable"),
        SenderEvidence(address=SENDER, integration_type="web3", safe_sender=True),
    ],
    ids=["unapproved", "safe_sender"],
)
@pytest.mark.asyncio
async def test_unapproved_live_sender_fails_closed_without_mcp_execute(sender):
    harness = orchestrator_harness(
        server_live=True,
        keeperhub=FakeKeeperHub(sender=sender),
    )
    confirmed_decision_id = approve_decision(harness)

    result = await harness.orchestrator.execute(
        ExecuteAgentRequest(
            mode="live",
            confirm_live_execution=True,
            confirmed_decision_id=confirmed_decision_id,
        )
    )

    assert result.outcome == "failed"
    assert result.execution_receipt.error == "KeeperHub live sender preflight failed"
    assert [call.name for call in harness.keeperhub.calls] == ["resolve_live_sender"]
    assert "KEEPERHUB_SENDER_PREFLIGHT_BLOCKED" in harness.audit.event_types


@pytest.mark.asyncio
async def test_sender_mismatch_fails_closed_without_mcp_execute():
    harness = orchestrator_harness(
        server_live=True,
        simulation=simulated_receipt(sender_address=SENDER),
        keeperhub=FakeKeeperHub(
            sender=SenderEvidence(
                address="0x3333333333333333333333333333333333333333",
                integration_type="web3",
            )
        ),
    )
    confirmed_decision_id = approve_decision(harness)

    result = await harness.orchestrator.execute(
        ExecuteAgentRequest(
            mode="live",
            confirm_live_execution=True,
            confirmed_decision_id=confirmed_decision_id,
        )
    )

    assert result.outcome == "failed"
    assert [call.name for call in harness.keeperhub.calls] == ["resolve_live_sender"]


@pytest.mark.asyncio
async def test_unavailable_status_schema_preserves_pending_submission_without_status_call():
    harness = orchestrator_harness(
        server_live=True,
        execution=pending_receipt("direct-1"),
    )
    harness.keeperhub.unavailable_schemas.add("get_direct_execution_status")
    confirmed_decision_id = approve_decision(harness)

    result = await harness.orchestrator.execute(
        ExecuteAgentRequest(
            mode="live",
            confirm_live_execution=True,
            confirmed_decision_id=confirmed_decision_id,
        )
    )

    assert result.outcome == "pending"
    assert result.execution_receipt.execution_id == "direct-1"
    assert result.execution_receipt.retryable is True
    assert result.execution_receipt.error == "KeeperHub status monitoring is unavailable"
    assert "get_status" not in [call.name for call in harness.keeperhub.calls]
    assert "KEEPERHUB_MONITORING_STOPPED" in harness.audit.event_types
    assert "KEEPERHUB_EXECUTION_FAILED" not in harness.audit.event_types
    assert harness.audit.updated[-1][0] == "direct-1"
    assert harness.audit.updated[-1][1] == result.execution_receipt
    assert harness.audit.update_counts_at_commit[-1] == 1


@pytest.mark.asyncio
async def test_audit_events_record_snapshot_then_simulation_then_submission():
    harness = orchestrator_harness(
        server_live=True,
        execution=completed_receipt("direct-1", "0xabc"),
    )
    confirmed_decision_id = approve_decision(harness)

    await harness.orchestrator.execute(
        ExecuteAgentRequest(
            mode="live",
            confirm_live_execution=True,
            confirmed_decision_id=confirmed_decision_id,
        )
    )

    assert [event.event_type for event in harness.audit.events] == [
        "CONFIRMED_DECISION_LOADED",
        "RISK_CHECK_PASSED",
        "KEEPERHUB_REST_SIMULATION_STARTED",
        "KEEPERHUB_REST_SIMULATION_PASSED",
        "KEEPERHUB_SENDER_PREFLIGHT_PASSED",
        "KEEPERHUB_EXECUTION_SUBMITTED",
        "KEEPERHUB_EXECUTION_CONFIRMED",
    ]


@pytest.mark.parametrize(
    ("server_live", "mode", "confirmed"),
    [(True, "live", False), (True, "simulate", True)],
)
@pytest.mark.asyncio
async def test_live_requires_all_three_gates(server_live, mode, confirmed):
    harness = orchestrator_harness(server_live=server_live, simulation=simulated_receipt())

    result = await harness.orchestrator.execute(
        ExecuteAgentRequest(mode=mode, confirm_live_execution=confirmed)
    )

    assert result.outcome == "simulated_only"
    assert [call.name for call in harness.simulator.calls] == ["simulate"]
    assert harness.keeperhub.calls == []


@pytest.mark.asyncio
async def test_server_live_disabled_simulates_valid_confirmed_decision_without_submission():
    harness = orchestrator_harness(server_live=False, simulation=simulated_receipt())
    confirmed_decision_id = approve_decision(harness)

    result = await harness.orchestrator.execute(
        ExecuteAgentRequest(
            mode="live",
            confirm_live_execution=True,
            confirmed_decision_id=confirmed_decision_id,
        )
    )

    assert result.outcome == "simulated_only"
    assert [call.name for call in harness.simulator.calls] == ["simulate"]
    assert harness.keeperhub.calls == []


@pytest.mark.asyncio
async def test_live_execution_polls_to_completed():
    harness = orchestrator_harness(
        server_live=True,
        simulation=simulated_receipt(),
        execution=pending_receipt("direct-1"),
        statuses=[running_receipt("direct-1"), completed_receipt("direct-1", "0xabc")],
    )
    confirmed_decision_id = approve_decision(harness)

    result = await harness.orchestrator.execute(
        ExecuteAgentRequest(
            mode="live",
            confirm_live_execution=True,
            confirmed_decision_id=confirmed_decision_id,
        )
    )

    assert result.outcome == "completed"
    assert result.execution_receipt.transaction_hash == "0xabc"
    assert "KEEPERHUB_EXECUTION_CONFIRMED" in harness.audit.event_types
    assert [call.name for call in harness.keeperhub.calls] == [
        "resolve_live_sender",
        "execute",
        "get_status",
        "get_status",
    ]
    assert [entry.tool_name for entry in harness.audit.executions] == [
        "execute_transfer_simulation",
        "execute_transfer",
        "get_direct_execution_status",
        "get_direct_execution_status",
    ]


@pytest.mark.asyncio
async def test_live_mcp_and_status_audit_evidence_uses_standardized_invocations():
    recipient = "0x1111111111111111111111111111111111111111"
    approved = safe_decision().model_copy(update={"target_address": recipient})
    harness = orchestrator_harness(
        decision=approved,
        server_live=True,
        execution=pending_receipt("direct_1"),
        statuses=[completed_receipt("direct_1", "0xabc")],
    )
    confirmed_decision_id = approve_decision(harness, approved)

    await harness.orchestrator.execute(
        ExecuteAgentRequest(
            mode="live",
            confirm_live_execution=True,
            confirmed_decision_id=confirmed_decision_id,
        )
    )

    submission, status = harness.audit.executions[-2:]
    assert submission.transport == "mcp"
    assert submission.tool_name == "execute_transfer"
    assert submission.arguments == {
        "chain_id": "11155111",
        "to_address": recipient,
        "amount": "0.1",
        "idempotency_key": "decision-1",
    }
    assert status.transport == "mcp"
    assert status.tool_name == "get_direct_execution_status"
    assert status.arguments == {"execution_id": "direct_1"}


@pytest.mark.parametrize(
    ("transport", "operation"),
    [
        ("mcp", "get_direct_execution_status"),
        ("keeperhub_rest", "execute_transfer"),
    ],
)
@pytest.mark.asyncio
async def test_live_submission_does_not_persist_mismatched_invocation_evidence(
    transport, operation
):
    harness = orchestrator_harness(
        server_live=True,
        execution=completed_receipt("direct-1", "0xabc"),
    )
    harness.keeperhub.execution_transport = transport
    harness.keeperhub.execution_operation = operation
    confirmed_decision_id = approve_decision(harness)

    result = await harness.orchestrator.execute(
        ExecuteAgentRequest(
            mode="live",
            confirm_live_execution=True,
            confirmed_decision_id=confirmed_decision_id,
        )
    )

    assert result.outcome == "completed"
    assert [entry.tool_name for entry in harness.audit.executions] == [
        "execute_transfer_simulation"
    ]


@pytest.mark.asyncio
async def test_live_executes_the_exact_previously_analyzed_decision():
    approved = safe_decision()
    changed = approved.model_copy(
        update={"id": "decision-changed", "target_address": "0xdifferent", "amount": Decimal("0.2")}
    )
    audit = FakeAudit()
    audit.decisions.append(approved)
    harness = orchestrator_harness(
        decision=changed,
        server_live=True,
        audit=audit,
        execution=completed_receipt("direct-1", "0xabc"),
    )

    result = await harness.orchestrator.execute(
        ExecuteAgentRequest(
            mode="live",
            confirm_live_execution=True,
            confirmed_decision_id=approved.id,
        )
    )

    submitted = next(call.payload for call in harness.keeperhub.calls if call.name == "execute")
    assert result.decision == approved
    assert submitted.recipient == approved.target_address
    assert submitted.amount == approved.amount


@pytest.mark.asyncio
async def test_simulate_uses_the_exact_previously_analyzed_decision_when_referenced():
    approved = safe_decision()
    changed = approved.model_copy(
        update={"id": "decision-changed", "target_address": "0xdifferent", "amount": Decimal("0.2")}
    )
    audit = FakeAudit()
    audit.decisions.append(approved)
    harness = orchestrator_harness(decision=changed, audit=audit)

    result = await harness.orchestrator.execute(
        ExecuteAgentRequest(mode="simulate", confirmed_decision_id=approved.id)
    )

    simulated = harness.simulator.calls[0].payload
    assert result.decision == approved
    assert simulated.recipient == approved.target_address
    assert simulated.amount == approved.amount


@pytest.mark.asyncio
async def test_audit_execution_rows_hash_the_discovered_tool_schemas():
    engine = make_engine("sqlite://")
    init_database(engine)
    with Session(engine) as session:
        audit = AuditService(session)
        keeperhub = FakeKeeperHub(
            execution=pending_receipt("direct-1"),
            statuses=[completed_receipt("direct-1", "0xabc")],
        )
        harness = orchestrator_harness(
            server_live=True,
            audit=audit,
            keeperhub=keeperhub,
        )
        confirmed_decision_id = approve_decision(harness)

        await harness.orchestrator.execute(
            ExecuteAgentRequest(
                mode="live",
                confirm_live_execution=True,
                confirmed_decision_id=confirmed_decision_id,
            )
        )
        rows = list(reversed(audit.list_executions()))

    def schema_hash(schema: dict) -> str:
        encoded = json.dumps(schema, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(encoded).hexdigest()

    assert [row.tool_name for row in rows] == [
        "execute_transfer_simulation",
        "execute_transfer",
        "get_direct_execution_status",
    ]
    assert [row.tool_schema_hash for row in rows] == [
        schema_hash(REST_SIMULATION_CONTRACT),
        schema_hash(keeperhub.schemas["execute_transfer"]),
        schema_hash(keeperhub.schemas["get_direct_execution_status"]),
    ]


@pytest.mark.asyncio
async def test_poll_timeout_preserves_last_pending_state_and_is_retryable():
    moments = iter([0.0, 0.0, 0.0, 2.0])
    harness = orchestrator_harness(
        server_live=True,
        execution=pending_receipt("direct-1"),
        statuses=[running_receipt("direct-1")],
        timeout_seconds=1.0,
        clock=lambda: next(moments),
    )
    confirmed_decision_id = approve_decision(harness)

    result = await harness.orchestrator.execute(
        ExecuteAgentRequest(
            mode="live",
            confirm_live_execution=True,
            confirmed_decision_id=confirmed_decision_id,
        )
    )

    assert result.outcome == "running"
    assert result.execution_receipt.status == "running"
    assert result.execution_receipt.retryable is True
    assert result.execution_receipt.error == "KeeperHub status polling timed out"
    assert [call.name for call in harness.keeperhub.calls].count("execute") == 1
    assert harness.audit.updated[-1][0] == "direct-1"
    assert harness.audit.updated[-1][1] == result.execution_receipt
    assert harness.audit.update_counts_at_commit[-1] == 1


@pytest.mark.asyncio
async def test_poll_timeout_after_sleep_makes_no_late_status_call():
    now = [0.0]

    async def advance_past_deadline(_: float) -> None:
        now[0] = 2.0

    harness = orchestrator_harness(
        server_live=True,
        execution=pending_receipt("direct-1"),
        timeout_seconds=1.0,
        clock=lambda: now[0],
        sleep=advance_past_deadline,
    )
    confirmed_decision_id = approve_decision(harness)

    result = await harness.orchestrator.execute(
        ExecuteAgentRequest(
            mode="live",
            confirm_live_execution=True,
            confirmed_decision_id=confirmed_decision_id,
        )
    )

    assert result.outcome == "pending"
    assert result.execution_receipt.retryable is True
    assert result.execution_receipt.error == "KeeperHub status polling timed out"
    assert "get_status" not in [call.name for call in harness.keeperhub.calls]


@pytest.mark.asyncio
async def test_transient_status_failure_keeps_polling_without_reporting_execution_failed():
    harness = orchestrator_harness(
        server_live=True,
        execution=pending_receipt("direct-1"),
        statuses=[
            ExecutionReceipt(
                status="unknown",
                error="KeeperHub status request failed",
                retryable=True,
            ),
            completed_receipt("direct-1", "0xabc"),
        ],
    )
    confirmed_decision_id = approve_decision(harness)

    result = await harness.orchestrator.execute(
        ExecuteAgentRequest(
            mode="live",
            confirm_live_execution=True,
            confirmed_decision_id=confirmed_decision_id,
        )
    )

    assert result.outcome == "completed"
    assert result.execution_receipt.transaction_hash == "0xabc"
    assert "KEEPERHUB_EXECUTION_FAILED" not in harness.audit.event_types
    assert "KEEPERHUB_EXECUTION_CONFIRMED" in harness.audit.event_types
    assert [call.name for call in harness.keeperhub.calls].count("get_status") == 2


@pytest.mark.asyncio
async def test_polling_reuses_original_execution_id_when_status_omits_it():
    harness = orchestrator_harness(
        server_live=True,
        execution=pending_receipt("direct-1"),
        statuses=[
            ExecutionReceipt(status="running"),
            ExecutionReceipt(status="completed", transaction_hash="0xabc"),
        ],
    )
    confirmed_decision_id = approve_decision(harness)

    result = await harness.orchestrator.execute(
        ExecuteAgentRequest(
            mode="live",
            confirm_live_execution=True,
            confirmed_decision_id=confirmed_decision_id,
        )
    )

    assert [
        call.payload for call in harness.keeperhub.calls if call.name == "get_status"
    ] == ["direct-1", "direct-1"]
    assert result.execution_receipt.execution_id == "direct-1"
    assert result.execution_receipt.transaction_hash == "0xabc"


@pytest.mark.asyncio
async def test_concurrent_live_runs_submit_a_decision_only_once():
    class BlockingKeeperHub(FakeKeeperHub):
        def __init__(self) -> None:
            super().__init__(execution=completed_receipt("direct-1", "0xabc"))
            self.started = asyncio.Event()
            self.release = asyncio.Event()

        async def execute(self, request) -> ExecutionReceipt:
            self.calls.append(Call("execute", request))
            self.started.set()
            await self.release.wait()
            return self.execution

    harness = orchestrator_harness(server_live=True)
    keeperhub = BlockingKeeperHub()
    harness.orchestrator._keeperhub = keeperhub
    confirmed_decision_id = approve_decision(harness)
    first = asyncio.create_task(
        harness.orchestrator.execute(
            ExecuteAgentRequest(
                mode="live",
                confirm_live_execution=True,
                confirmed_decision_id=confirmed_decision_id,
            )
        )
    )
    await keeperhub.started.wait()
    second = asyncio.create_task(
        harness.orchestrator.execute(
            ExecuteAgentRequest(
                mode="live",
                confirm_live_execution=True,
                confirmed_decision_id=confirmed_decision_id,
            )
        )
    )
    keeperhub.release.set()

    first_result, second_result = await asyncio.gather(first, second)

    assert [call.name for call in keeperhub.calls].count("execute") == 1
    assert {first_result.outcome, second_result.outcome} == {"completed", "unknown"}
    duplicate = next(result for result in (first_result, second_result) if result.outcome == "unknown")
    assert duplicate.execution_receipt.retryable is False
    assert "KEEPERHUB_LIVE_DUPLICATE_BLOCKED" in harness.audit.event_types


@pytest.mark.asyncio
async def test_uncertain_mcp_exception_keeps_submitted_decision_marker():
    class RaisingKeeperHub(FakeKeeperHub):
        async def execute(self, request) -> ExecutionReceipt:
            self.calls.append(Call("execute", request))
            raise RuntimeError("transport interrupted after submission")

    keeperhub = RaisingKeeperHub()
    harness = orchestrator_harness(server_live=True, keeperhub=keeperhub)
    confirmed_decision_id = approve_decision(harness)
    request = ExecuteAgentRequest(
        mode="live",
        confirm_live_execution=True,
        confirmed_decision_id=confirmed_decision_id,
    )

    with pytest.raises(RuntimeError, match="transport interrupted"):
        await harness.orchestrator.execute(request)
    retry = await harness.orchestrator.execute(request)

    assert retry.outcome == "unknown"
    assert retry.execution_receipt.retryable is False
    assert [call.name for call in keeperhub.calls].count("execute") == 1
    assert "KEEPERHUB_LIVE_DUPLICATE_BLOCKED" in harness.audit.event_types


@pytest.mark.asyncio
async def test_live_submission_claim_survives_orchestrator_restart():
    engine = make_engine("sqlite://")
    init_database(engine)
    with Session(engine) as session:
        audit = AuditService(session)
        approved = safe_decision()
        audit.record_decision(approved)
        audit.commit()

        first_keeperhub = FakeKeeperHub(
            execution=completed_receipt("direct-1", "0xabc")
        )
        first = orchestrator_harness(
            server_live=True,
            audit=audit,
            keeperhub=first_keeperhub,
        )
        request = ExecuteAgentRequest(
            mode="live",
            confirm_live_execution=True,
            confirmed_decision_id=approved.id,
        )
        first_result = await first.orchestrator.execute(request)

        second_keeperhub = FakeKeeperHub(
            execution=completed_receipt("direct-2", "0xdef")
        )
        restarted = orchestrator_harness(
            server_live=True,
            audit=audit,
            keeperhub=second_keeperhub,
        )
        retry_result = await restarted.orchestrator.execute(request)

    assert first_result.outcome == "completed"
    assert retry_result.outcome == "unknown"
    assert [call.name for call in first_keeperhub.calls].count("execute") == 1
    assert [call.name for call in second_keeperhub.calls].count("execute") == 0
