from decimal import Decimal

import pytest

from app.config import Settings
from app.schemas import AgentDecision, PortfolioState
from app.services.risk import RiskEngine


RECIPIENT = "0xaAaAaAaaAaAaAaaAaAAAAAAAAaaaAaAaAaaAaaAa"
CHECK_ORDER = [
    "positive_amount",
    "candidate_amount_allowlist",
    "available_balance",
    "max_allocation",
    "reserve_ratio",
    "confidence",
    "chain_allowlist",
    "token_allowlist",
    "target_allowlist",
]


def engine(recipient: str | None = RECIPIENT) -> RiskEngine:
    settings = Settings(_env_file=None, demo_recipient_address=recipient)
    return RiskEngine(settings)


def portfolio() -> PortfolioState:
    return PortfolioState(
        vault_id="demo-vault",
        base_asset="ETH",
        total_balance=Decimal("0.0100"),
        available_balance=Decimal("0.0080"),
        reserved_balance=Decimal("0.0020"),
        risk_profile="LOW",
    )


def transfer(**overrides) -> AgentDecision:
    values = {
        "id": "dec-1",
        "action": "TRANSFER",
        "amount": Decimal("0.0001"),
        "token": "ETH",
        "target": "demo-recipient",
        "target_address": RECIPIENT.lower(),
        "chain_id": 11155111,
        "reason": "Safe demo transfer",
        "confidence": 0.70,
        "requires_execution": True,
    }
    values.update(overrides)
    return AgentDecision(**values)


def test_safe_small_transfer_is_allowed():
    result = engine().evaluate(transfer(), portfolio())

    assert result.allowed is True
    assert all(check.status == "PASS" for check in result.checks)


def test_growth_candidate_is_allowed():
    result = engine().evaluate(transfer(amount="0.0002"), portfolio())

    assert result.allowed is True
    assert all(check.status == "PASS" for check in result.checks)


@pytest.mark.parametrize(
    ("decision", "expected_check"),
    [
        (transfer(amount="0"), "positive_amount"),
        (transfer(amount="0.0003"), "candidate_amount_allowlist"),
        (transfer(amount="0.009"), "available_balance"),
        (transfer(amount="0.0031"), "max_allocation"),
        (transfer(amount="0.0061"), "reserve_ratio"),
        (transfer(confidence=0.69), "confidence"),
        (transfer(chain_id=8453), "chain_allowlist"),
        (transfer(token="USDC"), "token_allowlist"),
        (
            transfer(target_address="0x2222222222222222222222222222222222222222"),
            "target_allowlist",
        ),
    ],
)
def test_unsafe_transfer_is_blocked(decision, expected_check):
    result = engine().evaluate(decision, portfolio())

    assert result.allowed is False
    assert any(
        check.name == expected_check and check.status == "FAIL"
        for check in result.checks
    )
    assert result.blocked_reason


def test_all_checks_run_in_stable_order_after_failures():
    result = engine().evaluate(
        transfer(
            amount="0",
            confidence=0.69,
            chain_id=8453,
            token="USDC",
            target_address="0x2222222222222222222222222222222222222222",
        ),
        portfolio(),
    )

    assert [check.name for check in result.checks] == CHECK_ORDER
    assert [check.status for check in result.checks].count("FAIL") == 6


def test_hold_is_allowed_without_execution_checks():
    result = engine().evaluate(
        transfer(action="HOLD", amount="0", requires_execution=False), portfolio()
    )

    assert result.allowed is True
    assert [(check.name, check.status) for check in result.checks] == [
        ("no_execution_required", "PASS")
    ]
    assert result.blocked_reason is None


@pytest.mark.parametrize("configured_recipient", [None, "", "   "])
def test_missing_or_blank_configured_recipient_blocks_transfer(configured_recipient):
    decision_target = RECIPIENT if configured_recipient is None else configured_recipient
    result = engine(configured_recipient).evaluate(
        transfer(target_address=decision_target), portfolio()
    )

    assert result.allowed is False
    assert any(
        check.name == "target_allowlist" and check.status == "FAIL"
        for check in result.checks
    )


@pytest.mark.parametrize("decision_target", ["", "   "])
def test_blank_decision_target_blocks_transfer(decision_target):
    result = engine().evaluate(
        transfer(target_address=decision_target), portfolio()
    )

    assert result.allowed is False
    assert any(
        check.name == "target_allowlist" and check.status == "FAIL"
        for check in result.checks
    )
