from decimal import Decimal
from typing import Any, Protocol
from uuid import uuid4

from app.schemas import AgentDecision, MarketSnapshot, PortfolioState


class DecisionGenerationError(RuntimeError):
    """Raised when a configured decision provider cannot produce a decision."""


class DecisionProvider(Protocol):
    async def create_decision(
        self,
        portfolio: PortfolioState,
        market: MarketSnapshot,
        objective: str,
    ) -> AgentDecision: ...


class OpenAIDecisionProvider:
    def __init__(self, client: Any, model: str = "gpt-4.1-mini") -> None:
        self._client = client
        self._model = model

    async def create_decision(
        self,
        portfolio: PortfolioState,
        market: MarketSnapshot,
        objective: str,
    ) -> AgentDecision:
        completion = await self._client.beta.chat.completions.parse(
            model=self._model,
            messages=[
                {
                    "role": "system",
                    "content": "Return a safe, concise VaultMind decision without chain-of-thought.",
                },
                {
                    "role": "user",
                    "content": (
                        f"Objective: {objective}\n"
                        f"Portfolio: {portfolio.model_dump(mode='json')}\n"
                        f"Market: {market.model_dump(mode='json')}"
                    ),
                },
            ],
            response_format=AgentDecision,
        )
        choices = getattr(completion, "choices", [])
        message = getattr(choices[0], "message", None) if choices else None
        parsed = getattr(message, "parsed", None)
        if not isinstance(parsed, AgentDecision):
            raise DecisionGenerationError("OpenAI returned an empty or invalid decision")
        return parsed


class AgentService:
    def __init__(
        self,
        openai_client: DecisionProvider | None,
        recipient_address: str | None,
    ) -> None:
        self._provider = openai_client
        self._recipient_address = recipient_address

    async def decide(
        self,
        portfolio: PortfolioState,
        market: MarketSnapshot,
        objective: str,
    ) -> AgentDecision:
        if self._provider is not None:
            return await self._provider.create_decision(portfolio, market, objective)
        return self._fallback_decision(objective)

    def _fallback_decision(self, objective: str) -> AgentDecision:
        if self._recipient_address:
            return AgentDecision(
                id=f"fallback-{uuid4()}",
                action="TRANSFER",
                amount=Decimal("0.0001"),
                token="ETH",
                target="demo-recipient",
                target_address=self._recipient_address,
                chain_id=11155111,
                reason=f"Safe Sepolia demo transfer for: {objective}",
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
            reason="No configured demo recipient; holding funds.",
            confidence=1.0,
            requires_execution=False,
        )
