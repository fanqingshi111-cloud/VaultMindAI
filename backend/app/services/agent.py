import json
import re
from decimal import Decimal
from typing import Any, Literal, Protocol
from uuid import uuid4

from pydantic import BaseModel, Field, ValidationError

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
    selection: Literal["HOLD", "conservative", "growth"]
    reason: str = Field(min_length=1, max_length=240)
    confidence: float = Field(ge=0, le=1)


_CANDIDATE_ROUTES = {
    "conservative": {
        "label": "Conservative transfer",
        "thesis": "Use the smallest approved amount to preserve more treasury reserves.",
        "amount": Decimal("0.0001"),
    },
    "growth": {
        "label": "Growth transfer",
        "thesis": "Commit a larger approved amount when the objective values impact over maximum reserve preservation.",
        "amount": Decimal("0.0002"),
    },
}


_DECISION_INSTRUCTIONS = (
    "Compare the two server-approved Sepolia ETH transaction candidates and recommend "
    "one, or choose HOLD. The server owns every executable parameter. Never invent or "
    "change an amount, asset, network, recipient, protocol action, or tool call. Prefer "
    "the conservative candidate when reserve preservation dominates; prefer growth only "
    "when the objective justifies the larger approved allocation and portfolio context "
    "supports it. Return only JSON with selection, a concise comparative reason, and "
    "confidence from 0 to 1. Example: "
    '{"selection":"conservative","reason":"Preserves more reserves.","confidence":0.9}'
)


class _RouteBoundDecisionProvider:
    def __init__(
        self,
        *,
        recipient_address: str | None,
        model: str,
        provider_name: str,
    ) -> None:
        self._recipient_address = recipient_address
        self._model = model
        self.provider_name = provider_name

    @property
    def model(self) -> str:
        return self._model

    def _input_json(
        self,
        portfolio: PortfolioState,
        market: MarketSnapshot,
        objective: str,
    ) -> str:
        return json.dumps(
            {
                "objective": objective,
                "portfolio": portfolio.model_dump(mode="json"),
                "market": market.model_dump(mode="json"),
                "approved_candidates": [
                    {
                        "candidate_id": candidate_id,
                        "label": route["label"],
                        "thesis": route["thesis"],
                        "amount": str(route["amount"]),
                        "token": "ETH",
                        "chain_id": 11155111,
                        "recipient_configured": bool(self._recipient_address),
                    }
                    for candidate_id, route in _CANDIDATE_ROUTES.items()
                ],
            },
            separators=(",", ":"),
        )

    def _decision(self, proposal: ModelDecisionProposal) -> AgentDecision:
        prefix = re.sub(r"[^a-z0-9]+", "-", self.provider_name.lower()).strip("-")
        prefix = prefix or "llm"
        if proposal.selection in _CANDIDATE_ROUTES and self._recipient_address:
            route = _CANDIDATE_ROUTES[proposal.selection]
            return AgentDecision(
                id=f"{prefix}-{proposal.selection}-{uuid4()}",
                action="TRANSFER",
                amount=route["amount"],
                token="ETH",
                target=f"{proposal.selection}-candidate",
                target_address=self._recipient_address,
                chain_id=11155111,
                reason=proposal.reason,
                confidence=proposal.confidence,
                requires_execution=True,
            )
        return AgentDecision(
            id=f"{prefix}-{uuid4()}",
            action="HOLD",
            amount=Decimal("0"),
            token="ETH",
            target="vault",
            chain_id=11155111,
            reason=(
                proposal.reason
                if proposal.selection == "HOLD"
                else "No approved recipient is configured; funds held."
            ),
            confidence=proposal.confidence,
            requires_execution=False,
        )


class OpenAIResponsesDecisionProvider(_RouteBoundDecisionProvider):
    def __init__(
        self,
        client: Any,
        *,
        recipient_address: str | None,
        model: str,
        provider_name: str = "openai",
        reasoning_effort: str = "low",
    ) -> None:
        super().__init__(
            recipient_address=recipient_address,
            model=model,
            provider_name=provider_name,
        )
        self._client = client
        self._reasoning_effort = reasoning_effort

    async def create_decision(
        self,
        portfolio: PortfolioState,
        market: MarketSnapshot,
        objective: str,
    ) -> AgentDecision:
        try:
            response = await self._client.responses.parse(
                model=self._model,
                instructions=_DECISION_INSTRUCTIONS,
                input=self._input_json(portfolio, market, objective),
                text_format=ModelDecisionProposal,
                reasoning={"effort": self._reasoning_effort},
                max_output_tokens=500,
                store=False,
            )
        except Exception as exc:
            raise DecisionGenerationError("LLM decision request failed") from exc

        proposal = getattr(response, "output_parsed", None)
        if not isinstance(proposal, ModelDecisionProposal):
            raise DecisionGenerationError("LLM returned an empty or invalid decision")
        return self._decision(proposal)


class CompatibleChatDecisionProvider(_RouteBoundDecisionProvider):
    """Decision provider for DeepSeek and other OpenAI-compatible chat APIs."""

    def __init__(
        self,
        client: Any,
        *,
        recipient_address: str | None,
        model: str,
        provider_name: str,
    ) -> None:
        super().__init__(
            recipient_address=recipient_address,
            model=model,
            provider_name=provider_name,
        )
        self._client = client

    async def create_decision(
        self,
        portfolio: PortfolioState,
        market: MarketSnapshot,
        objective: str,
    ) -> AgentDecision:
        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": _DECISION_INSTRUCTIONS},
                    {
                        "role": "user",
                        "content": self._input_json(portfolio, market, objective),
                    },
                ],
                response_format={"type": "json_object"},
                max_tokens=500,
                stream=False,
            )
            content = response.choices[0].message.content
            if not isinstance(content, str) or not content.strip():
                raise ValueError("empty response")
            proposal = ModelDecisionProposal.model_validate_json(content)
        except (ValidationError, ValueError, IndexError, AttributeError) as exc:
            raise DecisionGenerationError("LLM returned an empty or invalid decision") from exc
        except Exception as exc:
            raise DecisionGenerationError("LLM decision request failed") from exc
        return self._decision(proposal)


class AgentService:
    def __init__(
        self,
        provider: DecisionProvider | None,
        recipient_address: str | None,
    ) -> None:
        self._provider = provider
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

    def candidate_decisions(self, recommendation: AgentDecision) -> list[AgentDecision]:
        if self._recipient_address is None:
            return []
        provider_prefix = re.sub(
            r"[^a-z0-9]+", "-", self.provider_name.lower()
        ).strip("-") or "llm"
        candidates: list[AgentDecision] = []
        for candidate_id, route in _CANDIDATE_ROUTES.items():
            if recommendation.target == f"{candidate_id}-candidate":
                candidates.append(recommendation)
                continue
            candidates.append(
                AgentDecision(
                    id=f"{provider_prefix}-{candidate_id}-{uuid4()}",
                    action="TRANSFER",
                    amount=route["amount"],
                    token="ETH",
                    target=f"{candidate_id}-candidate",
                    target_address=self._recipient_address,
                    chain_id=11155111,
                    reason=f"Alternative fixed route: {route['thesis']}",
                    confidence=(
                        recommendation.confidence
                        if recommendation.action == "TRANSFER"
                        else 0.0
                    ),
                    requires_execution=True,
                )
            )
        return candidates

    def _fallback_decision(self) -> AgentDecision:
        if self._recipient_address:
            return AgentDecision(
                id=f"fallback-{uuid4()}",
                action="TRANSFER",
                amount=Decimal("0.0001"),
                token="ETH",
                target="conservative-candidate",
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
