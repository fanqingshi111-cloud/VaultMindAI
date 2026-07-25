import json
from decimal import Decimal
from typing import Any, Literal, Protocol
from uuid import uuid4

from pydantic import BaseModel, Field

from app.schemas import AgentDecision, MarketSnapshot, PortfolioState


class DecisionGenerationError(RuntimeError):
    """Raised when a configured decision provider cannot produce a decision."""


class DecisionProvider(Protocol):
    provider_name: str
    model: str

    async def create_decision(
        self,
        portfolio: PortfolioState,
        market: MarketSnapshot,
        objective: str,
    ) -> AgentDecision: ...


class ModelDecisionProposal(BaseModel):
    action: Literal["HOLD", "TRANSFER"]
    reason: str = Field(min_length=1, max_length=240)
    confidence: float = Field(ge=0, le=1)


class OpenAIDecisionProvider:
    provider_name = "openai"

    def __init__(
        self,
        client: Any,
        *,
        recipient_address: str | None,
        model: str = "gpt-5.6-sol",
        reasoning_effort: str = "low",
    ) -> None:
        self._client = client
        self._recipient_address = recipient_address
        self._model = model
        self._reasoning_effort = reasoning_effort

    @property
    def model(self) -> str:
        return self._model

    async def create_decision(
        self,
        portfolio: PortfolioState,
        market: MarketSnapshot,
        objective: str,
    ) -> AgentDecision:
        try:
            response = await self._client.responses.parse(
                model=self._model,
                instructions=(
                    "Decide whether VaultMind should HOLD or recommend the single "
                    "pre-approved Sepolia demo transfer. The execution route is fixed "
                    "by server policy: 0.0001 native ETH to the configured allowlisted "
                    "recipient on chain 11155111. Never propose another amount, asset, "
                    "network, address, protocol action, or autonomous execution. Choose "
                    "TRANSFER only when the user's objective calls for the approved demo "
                    "and the supplied portfolio context supports it; otherwise choose HOLD. "
                    "Return a concise reason, confidence, and no chain-of-thought."
                ),
                input=json.dumps(
                    {
                        "objective": objective,
                        "portfolio": portfolio.model_dump(mode="json"),
                        "market": market.model_dump(mode="json"),
                        "approved_route_available": bool(self._recipient_address),
                    },
                    separators=(",", ":"),
                ),
                text_format=ModelDecisionProposal,
                reasoning={"effort": self._reasoning_effort},
                max_output_tokens=500,
                store=False,
            )
        except Exception as exc:
            raise DecisionGenerationError("OpenAI decision request failed") from exc

        proposal = getattr(response, "output_parsed", None)
        if not isinstance(proposal, ModelDecisionProposal):
            raise DecisionGenerationError("OpenAI returned an empty or invalid decision")
        if proposal.action == "TRANSFER" and self._recipient_address:
            return AgentDecision(
                id=f"openai-{uuid4()}",
                action="TRANSFER",
                amount=Decimal("0.0001"),
                token="ETH",
                target="demo-recipient",
                target_address=self._recipient_address,
                chain_id=11155111,
                reason=proposal.reason,
                confidence=proposal.confidence,
                requires_execution=True,
            )
        return AgentDecision(
            id=f"openai-{uuid4()}",
            action="HOLD",
            amount=Decimal("0"),
            token="ETH",
            target="vault",
            chain_id=11155111,
            reason=(
                proposal.reason
                if proposal.action == "HOLD"
                else "No approved recipient is configured; funds held."
            ),
            confidence=proposal.confidence,
            requires_execution=False,
        )


class AgentService:
    def __init__(
        self,
        openai_client: DecisionProvider | None,
        recipient_address: str | None,
    ) -> None:
        self._provider = openai_client
        self._recipient_address = recipient_address

    @property
    def provider_name(self) -> str:
        if self._provider is None:
            return "deterministic"
        return getattr(self._provider, "provider_name", "custom")

    @property
    def model(self) -> str | None:
        return getattr(self._provider, "model", None)

    async def decide(
        self,
        portfolio: PortfolioState,
        market: MarketSnapshot,
        objective: str,
    ) -> AgentDecision:
        if self._provider is not None:
            return await self._provider.create_decision(portfolio, market, objective)
        return self._fallback_decision()

    def _fallback_decision(self) -> AgentDecision:
        if self._recipient_address:
            return AgentDecision(
                id=f"fallback-{uuid4()}",
                action="TRANSFER",
                amount=Decimal("0.0001"),
                token="ETH",
                target="demo-recipient",
                target_address=self._recipient_address,
                chain_id=11155111,
                reason="Safe Sepolia demo transfer.",
                confidence=0.75,
                requires_execution=True,
            )
        return AgentDecision(
            id=f"fallback-{uuid4()}",
            action="HOLD",
            amount=Decimal("0"),
            token="ETH",
            target="vault",
            chain_id=11155111,
            reason="No demo recipient configured; funds held.",
            confidence=1.0,
            requires_execution=False,
        )
