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
