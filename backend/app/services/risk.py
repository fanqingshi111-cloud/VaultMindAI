from collections.abc import Callable
from decimal import Decimal
from typing import Literal

from app.config import Settings
from app.schemas import AgentDecision, PortfolioState, RiskCheck, RiskEvaluation


MAX_ALLOCATION_RATIO = Decimal("0.30")
MIN_RESERVE_RATIO = Decimal("0.20")
MIN_CONFIDENCE = 0.70
ALLOWED_CHAIN_ID = 11155111
ALLOWED_TOKEN = "ETH"
ALLOWED_CANDIDATE_AMOUNTS = {Decimal("0.0001"), Decimal("0.0002")}


class _PolicyRiskCheck(RiskCheck):
    @property
    def status(self) -> Literal["PASS", "FAIL"]:
        return "PASS" if self.passed else "FAIL"


def _check(name: str, passed: bool, detail: str) -> _PolicyRiskCheck:
    return _PolicyRiskCheck(name=name, passed=passed, detail=detail)


def _positive_amount(
    decision: AgentDecision, portfolio: PortfolioState, settings: Settings
) -> _PolicyRiskCheck:
    return _check(
        "positive_amount",
        decision.amount > Decimal("0"),
        "Transfer amount must be positive.",
    )


def _available_balance(
    decision: AgentDecision, portfolio: PortfolioState, settings: Settings
) -> _PolicyRiskCheck:
    return _check(
        "available_balance",
        decision.amount <= portfolio.available_balance,
        "Transfer amount must not exceed available balance.",
    )


def _candidate_amount_allowlist(
    decision: AgentDecision, portfolio: PortfolioState, settings: Settings
) -> _PolicyRiskCheck:
    return _check(
        "candidate_amount_allowlist",
        decision.amount in ALLOWED_CANDIDATE_AMOUNTS,
        "Amount must match one of the two fixed transaction candidates.",
    )


def _max_allocation(
    decision: AgentDecision, portfolio: PortfolioState, settings: Settings
) -> _PolicyRiskCheck:
    limit = portfolio.total_balance * MAX_ALLOCATION_RATIO
    return _check(
        "max_allocation",
        decision.amount <= limit,
        "Transfer amount must not exceed 30% of total balance.",
    )


def _reserve_ratio(
    decision: AgentDecision, portfolio: PortfolioState, settings: Settings
) -> _PolicyRiskCheck:
    required_reserve = portfolio.total_balance * MIN_RESERVE_RATIO
    remaining_available = portfolio.available_balance - decision.amount
    return _check(
        "reserve_ratio",
        remaining_available >= required_reserve,
        "Transfer must leave at least 20% of total balance available.",
    )


def _confidence(
    decision: AgentDecision, portfolio: PortfolioState, settings: Settings
) -> _PolicyRiskCheck:
    return _check(
        "confidence",
        decision.confidence >= MIN_CONFIDENCE,
        "Decision confidence must be at least 0.70.",
    )


def _chain_allowlist(
    decision: AgentDecision, portfolio: PortfolioState, settings: Settings
) -> _PolicyRiskCheck:
    return _check(
        "chain_allowlist",
        decision.chain_id == ALLOWED_CHAIN_ID,
        "Only Sepolia chain 11155111 is allowed.",
    )


def _token_allowlist(
    decision: AgentDecision, portfolio: PortfolioState, settings: Settings
) -> _PolicyRiskCheck:
    return _check(
        "token_allowlist",
        decision.token == ALLOWED_TOKEN,
        "Only ETH is allowed.",
    )


def _target_allowlist(
    decision: AgentDecision, portfolio: PortfolioState, settings: Settings
) -> _PolicyRiskCheck:
    configured = settings.demo_recipient_address
    passed = (
        configured is not None
        and decision.target_address is not None
        and bool(configured.strip())
        and bool(decision.target_address.strip())
        and decision.target_address.casefold() == configured.casefold()
    )
    return _check(
        "target_allowlist",
        passed,
        "Target must match the configured demo recipient.",
    )


RiskRule = Callable[[AgentDecision, PortfolioState, Settings], _PolicyRiskCheck]

RISK_RULES: tuple[RiskRule, ...] = (
    _positive_amount,
    _candidate_amount_allowlist,
    _available_balance,
    _max_allocation,
    _reserve_ratio,
    _confidence,
    _chain_allowlist,
    _token_allowlist,
    _target_allowlist,
)


class RiskEngine:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def evaluate(
        self, decision: AgentDecision, portfolio: PortfolioState
    ) -> RiskEvaluation:
        if decision.action == "HOLD":
            return RiskEvaluation(
                decision_id=decision.id,
                allowed=True,
                checks=[
                    _check(
                        "no_execution_required",
                        True,
                        "Hold decisions require no execution.",
                    )
                ],
            )

        checks = [
            rule(decision, portfolio, self._settings) for rule in RISK_RULES
        ]
        failed_names = [check.name for check in checks if not check.passed]
        return RiskEvaluation(
            decision_id=decision.id,
            allowed=not failed_names,
            checks=checks,
            blocked_reason=(
                None
                if not failed_names
                else f"Failed risk checks: {', '.join(failed_names)}"
            ),
        )
