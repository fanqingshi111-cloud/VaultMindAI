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
    base_asset: str
    total_balance: Decimal
    available_balance: Decimal
    reserved_balance: Decimal
    risk_profile: Literal["LOW", "MODERATE", "HIGH"]


class MarketOpportunity(ContractModel):
    name: str
    summary: str
    confidence: float = Field(ge=0, le=1)


class MarketSnapshot(ContractModel):
    timestamp: datetime
    opportunities: list[MarketOpportunity] = Field(default_factory=list)


class AgentDecision(ContractModel):
    id: str
    action: Literal["HOLD", "TRANSFER"]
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


class ExecutionRequest(ContractModel):
    kind: Literal["transfer"]
    chain_id: int
    token: str
    amount: Decimal
    recipient: str
    idempotency_key: str


class ExecutionReceipt(ContractModel):
    status: Literal["simulated", "pending", "running", "completed", "failed"]
    request_id: str | None = None
    transaction_hash: str | None = None
    retryable: bool = False
    raw: dict[str, Any] = Field(default_factory=dict)


class AnalyzeRequest(ContractModel):
    risk_profile: Literal["LOW", "MODERATE", "HIGH"]
    objective: str


class ExecuteAgentRequest(ContractModel):
    mode: Literal["simulate", "live"] = "simulate"
    confirm_live_execution: bool = False


class AnalyzeResponse(ContractModel):
    decision: AgentDecision
    risk_preview: RiskEvaluation


class ExecuteAgentResponse(ContractModel):
    outcome: Literal[
        "blocked",
        "held",
        "simulated_only",
        "pending",
        "running",
        "completed",
        "failed",
    ] = "held"
    decision: AgentDecision
    risk_evaluation: RiskEvaluation
    execution_receipt: ExecutionReceipt | None = None
