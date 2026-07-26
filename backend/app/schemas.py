from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, field_serializer


class ContractModel(BaseModel):
    @field_serializer("*", when_used="json", check_fields=False)
    def serialize_decimal(self, value: Any) -> Any:
        if isinstance(value, Decimal):
            return str(value)
        return value


class PortfolioState(ContractModel):
    vault_id: str
    owner_label: str | None = None
    base_asset: str
    total_balance: Decimal
    available_balance: Decimal
    reserved_balance: Decimal
    risk_profile: Literal["LOW", "MEDIUM", "HIGH"]


class MarketOpportunity(ContractModel):
    name: str
    summary: str
    confidence: float = Field(ge=0, le=1)


class MarketSnapshot(ContractModel):
    timestamp: datetime
    opportunities: list[MarketOpportunity] = Field(default_factory=list)


class AgentDecision(ContractModel):
    id: str
    action: Literal[
        "HOLD", "TRANSFER", "SUPPLY_TO_PROTOCOL", "WITHDRAW_FROM_PROTOCOL"
    ]
    amount: Decimal
    token: str
    target: str
    target_address: str | None = None
    chain_id: int
    reason: str
    confidence: float = Field(ge=0, le=1)
    requires_execution: bool


class RiskCheck(ContractModel):
    name: str
    passed: bool
    detail: str


class RiskEvaluation(ContractModel):
    decision_id: str
    allowed: bool
    checks: list[RiskCheck] = Field(default_factory=list)
    blocked_reason: str | None = None


class ExecutionRequest(ContractModel):
    kind: Literal["transfer", "contract_call", "protocol_action"]
    chain_id: int
    token: str
    amount: Decimal
    recipient: str | None = None
    idempotency_key: str
    contract_address: str | None = None
    function_name: str | None = None
    function_args: list[Any] | None = None
    protocol_action: str | None = None


class ExecutionReceipt(ContractModel):
    execution_id: str | None = None
    status: Literal["simulated", "pending", "running", "completed", "failed", "unknown"]
    transaction_hash: str | None = None
    transaction_link: str | None = None
    gas_used_wei: str | None = None
    gas_estimate: str | None = None
    sender_address: str | None = None
    error: str | None = None
    retryable: bool = False
    raw: dict[str, Any] = Field(default_factory=dict)


class AnalyzeRequest(ContractModel):
    risk_profile: Literal["LOW", "MEDIUM", "HIGH"]
    objective: str


class ExecuteAgentRequest(ContractModel):
    mode: Literal["simulate", "live"] = "simulate"
    confirm_live_execution: bool = False
    confirmed_decision_id: str | None = None


class CandidateAnalysis(ContractModel):
    candidate_id: Literal["conservative", "growth"]
    label: str
    thesis: str
    recommended: bool
    decision: AgentDecision
    risk_preview: RiskEvaluation


class AnalyzeResponse(ContractModel):
    decision: AgentDecision
    risk_preview: RiskEvaluation
    candidates: list[CandidateAnalysis] = Field(default_factory=list)


class ExecuteAgentResponse(ContractModel):
    outcome: Literal[
        "blocked",
        "held",
        "simulated_only",
        "pending",
        "running",
        "completed",
        "failed",
        "unknown",
    ] = "held"
    decision: AgentDecision
    risk_evaluation: RiskEvaluation
    execution_receipt: ExecutionReceipt | None = None
