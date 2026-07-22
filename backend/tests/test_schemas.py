from datetime import datetime, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas import (
    AgentDecision,
    AnalyzeRequest,
    AnalyzeResponse,
    ExecuteAgentRequest,
    ExecuteAgentResponse,
    ExecutionReceipt,
    ExecutionRequest,
    MarketOpportunity,
    MarketSnapshot,
    PortfolioState,
    RiskCheck,
    RiskEvaluation,
)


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
            id="dec-1",
            action="TRANSFER",
            amount="0.0001",
            token="ETH",
            target="demo-recipient",
            target_address="0x1111111111111111111111111111111111111111",
            chain_id=11155111,
            reason="Safe demo transfer",
            confidence=1.1,
            requires_execution=True,
        )


def test_core_contracts_preserve_literals_defaults_and_response_shape():
    decision = AgentDecision(
        id="dec-1",
        action="HOLD",
        amount=Decimal("0"),
        token="ETH",
        target="vault",
        chain_id=11155111,
        reason="No action",
        confidence=0.7,
        requires_execution=False,
    )
    risk = RiskEvaluation(
        decision_id=decision.id,
        allowed=True,
        checks=[RiskCheck(name="no_execution_required", passed=True, detail="Hold")],
    )
    snapshot = MarketSnapshot(
        timestamp=datetime.now(timezone.utc),
        opportunities=[MarketOpportunity(name="demo", summary="local", confidence=0.7)],
    )

    assert PortfolioState(
        vault_id="demo-vault",
        base_asset="ETH",
        total_balance="1",
        available_balance="1",
        reserved_balance="0",
        risk_profile="LOW",
    ).model_dump(mode="json")["total_balance"] == "1"
    assert snapshot.opportunities[0].name == "demo"
    assert AnalyzeRequest(risk_profile="LOW", objective="preserve capital").risk_profile == "LOW"
    assert ExecuteAgentRequest(mode="simulate").confirm_live_execution is False
    assert AnalyzeResponse(decision=decision, risk_preview=risk).risk_preview.allowed is True
    assert ExecuteAgentResponse(decision=decision, risk_evaluation=risk).outcome == "held"
    assert ExecutionReceipt(status="simulated", raw={}).retryable is False


@pytest.mark.parametrize(
    "action",
    ["HOLD", "TRANSFER", "SUPPLY_TO_PROTOCOL", "WITHDRAW_FROM_PROTOCOL"],
)
def test_agent_decision_supports_all_approved_actions(action):
    decision = AgentDecision(
        id="dec-1",
        action=action,
        amount="0.0001",
        token="ETH",
        target="demo-target",
        chain_id=11155111,
        reason="Approved action",
        confidence=0.8,
        requires_execution=action != "HOLD",
    )

    assert decision.action == action


@pytest.mark.parametrize("kind", ["transfer", "contract_call", "protocol_action"])
def test_execution_request_supports_all_approved_kinds(kind):
    request = ExecutionRequest(
        kind=kind,
        chain_id=11155111,
        token="ETH",
        amount="0.0001",
        recipient=None,
        idempotency_key="decision-1",
        contract_address=None,
        function_name=None,
        function_args=["0x1111111111111111111111111111111111111111", "1000"],
        protocol_action=None,
    )

    assert request.kind == kind
    assert request.function_args == [
        "0x1111111111111111111111111111111111111111",
        "1000",
    ]


def test_execution_request_rejects_named_function_arguments():
    with pytest.raises(ValidationError):
        ExecutionRequest(
            kind="contract_call",
            chain_id=11155111,
            token="ETH",
            amount="0.0001",
            idempotency_key="decision-1",
            function_args={"recipient": "0x1111111111111111111111111111111111111111"},
        )


def test_contracts_include_optional_context_and_execution_receipt_fields():
    portfolio = PortfolioState(
        vault_id="demo-vault",
        owner_label="Demo owner",
        base_asset="ETH",
        total_balance="1",
        available_balance="1",
        reserved_balance="0",
        risk_profile="MEDIUM",
    )
    risk = RiskEvaluation(
        decision_id="dec-1",
        allowed=False,
        blocked_reason="Live execution disabled",
    )
    receipt = ExecutionReceipt(
        execution_id="exec-1",
        status="completed",
        transaction_hash="0xabc123",
        transaction_link="https://example.test/tx/1",
        gas_used_wei="21000",
        error=None,
        raw={"provider": "keeperhub"},
    )

    assert portfolio.owner_label == "Demo owner"
    assert portfolio.risk_profile == "MEDIUM"
    assert risk.blocked_reason == "Live execution disabled"
    assert receipt.execution_id == "exec-1"
    assert receipt.model_dump(mode="json")["transaction_hash"] == "0xabc123"
    assert receipt.transaction_link == "https://example.test/tx/1"
    assert receipt.gas_used_wei == "21000"
    assert isinstance(receipt.gas_used_wei, str)
    assert receipt.error is None
