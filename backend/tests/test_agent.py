from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.schemas import AgentDecision, MarketSnapshot, PortfolioState
from app.services.agent import (
    AgentService,
    CompatibleChatDecisionProvider,
    DecisionGenerationError,
    ModelDecisionProposal,
    OpenAIResponsesDecisionProvider,
)
from app.services.market import MarketService
from app.services.portfolio import PortfolioService


RECIPIENT = "0x1111111111111111111111111111111111111111"


def portfolio() -> PortfolioState:
    return PortfolioState(
        vault_id="demo-vault",
        base_asset="ETH",
        total_balance=Decimal("0.01"),
        available_balance=Decimal("0.008"),
        reserved_balance=Decimal("0.002"),
        risk_profile="LOW",
    )


def market() -> MarketSnapshot:
    return MarketSnapshot(timestamp=datetime.now(timezone.utc), opportunities=[])


def test_portfolio_service_returns_fixed_demo_balances_and_requested_profile():
    state = PortfolioService().get_state("HIGH")

    assert state.base_asset == "ETH"
    assert state.total_balance == Decimal("0.01")
    assert state.available_balance == Decimal("0.008")
    assert state.reserved_balance == Decimal("0.002")
    assert state.risk_profile == "HIGH"


def test_market_service_uses_injected_clock_and_returns_demo_contexts():
    now = datetime(2026, 7, 23, tzinfo=timezone.utc)
    snapshot = MarketService(clock=lambda: now).get_snapshot()

    assert snapshot.timestamp == now
    assert len(snapshot.opportunities) == 2
    assert "reserve" in snapshot.opportunities[0].name.lower()
    assert "sepolia" in snapshot.opportunities[1].summary.lower()


@pytest.mark.asyncio
async def test_fallback_creates_small_sepolia_transfer_when_recipient_is_configured():
    service = AgentService(provider=None, recipient_address=RECIPIENT)

    decision = await service.decide(portfolio(), market(), "Demonstrate a safe transfer")

    assert decision.action == "TRANSFER"
    assert decision.amount == Decimal("0.0001")
    assert decision.chain_id == 11155111
    assert decision.token == "ETH"
    assert decision.target_address == RECIPIENT
    assert decision.confidence >= 0.70


@pytest.mark.asyncio
async def test_fallback_reason_is_concise_and_does_not_echo_untrusted_objective():
    objective = "untrusted-objective-" * 100

    decision = await AgentService(
        provider=None, recipient_address=RECIPIENT
    ).decide(portfolio(), market(), objective)

    assert decision.reason == "Safe Sepolia demo transfer."
    assert objective not in decision.reason
    assert len(decision.reason) <= 80


@pytest.mark.asyncio
async def test_fallback_holds_when_recipient_is_missing():
    decision = await AgentService(provider=None, recipient_address=None).decide(
        portfolio(), market(), "Preserve capital"
    )

    assert decision.action == "HOLD"
    assert decision.amount == Decimal("0")
    assert decision.confidence == 1.0
    assert decision.requires_execution is False


@pytest.mark.asyncio
async def test_agent_service_uses_configured_provider_instead_of_fallback():
    class Provider:
        async def create_decision(self, portfolio, market, objective):
            return AgentDecision(
                id="provider-decision",
                action="HOLD",
                amount="0",
                token="ETH",
                target="vault",
                chain_id=11155111,
                reason=objective,
                confidence=1.0,
                requires_execution=False,
            )

    decision = await AgentService(
        provider=Provider(), recipient_address=RECIPIENT
    ).decide(portfolio(), market(), "Provider decision")

    assert decision.id == "provider-decision"
    assert decision.action == "HOLD"


@pytest.mark.asyncio
async def test_openai_provider_uses_responses_api_and_server_owned_route():
    class Responses:
        kwargs = None

        async def parse(self, **kwargs):
            self.kwargs = kwargs
            return SimpleNamespace(
                output_parsed=ModelDecisionProposal(
                    selection="conservative",
                    reason="The approved demo matches the objective.",
                    confidence=0.86,
                )
            )

    class Client:
        responses = Responses()

    client = Client()
    provider = OpenAIResponsesDecisionProvider(
        client,
        recipient_address=RECIPIENT,
        model="gpt-5.6-sol",
        reasoning_effort="low",
    )
    decision = await provider.create_decision(
        portfolio(), market(), "Run the approved Sepolia demo"
    )

    assert decision.id.startswith("openai-")
    assert decision.action == "TRANSFER"
    assert decision.amount == Decimal("0.0001")
    assert decision.target_address == RECIPIENT
    assert decision.chain_id == 11155111
    assert client.responses.kwargs["model"] == "gpt-5.6-sol"
    assert client.responses.kwargs["text_format"] is ModelDecisionProposal
    assert client.responses.kwargs["store"] is False


@pytest.mark.asyncio
async def test_openai_provider_holds_when_model_selects_hold():
    class Responses:
        async def parse(self, **kwargs):
            return SimpleNamespace(
                output_parsed=ModelDecisionProposal(
                    selection="HOLD",
                    reason="The objective prioritizes reserves.",
                    confidence=0.91,
                )
            )

    client = SimpleNamespace(responses=Responses())
    decision = await OpenAIResponsesDecisionProvider(
        client, recipient_address=RECIPIENT, model="gpt-5.6-sol"
    ).create_decision(portfolio(), market(), "Preserve all funds")

    assert decision.action == "HOLD"
    assert decision.amount == Decimal("0")
    assert decision.requires_execution is False


@pytest.mark.asyncio
async def test_openai_provider_rejects_empty_structured_response():
    class Responses:
        async def parse(self, **kwargs):
            return SimpleNamespace(output_parsed=None)

    provider = OpenAIResponsesDecisionProvider(
        SimpleNamespace(responses=Responses()),
        recipient_address=RECIPIENT,
        model="gpt-5.6-sol",
    )

    with pytest.raises(DecisionGenerationError, match="empty"):
        await provider.create_decision(portfolio(), market(), "Reject empty output")


@pytest.mark.asyncio
async def test_openai_provider_normalizes_malformed_structured_response_to_error():
    class Responses:
        async def parse(self, **kwargs):
            raise RuntimeError("provider unavailable")

    with pytest.raises(DecisionGenerationError, match="request failed"):
        await OpenAIResponsesDecisionProvider(
            SimpleNamespace(responses=Responses()),
            recipient_address=RECIPIENT,
            model="gpt-5.6-sol",
        ).create_decision(
            portfolio(), market(), "Reject malformed output"
        )


@pytest.mark.asyncio
async def test_compatible_chat_provider_uses_json_output_and_server_owned_route():
    class Completions:
        kwargs = None

        async def create(self, **kwargs):
            self.kwargs = kwargs
            message = SimpleNamespace(
                content=(
                    '{"selection":"growth","reason":"Approved demo requested.",'
                    '"confidence":0.88}'
                )
            )
            return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    completions = Completions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    provider = CompatibleChatDecisionProvider(
        client,
        recipient_address=RECIPIENT,
        model="deepseek-v4-flash",
        provider_name="deepseek",
    )

    decision = await provider.create_decision(
        portfolio(), market(), "Run the approved Sepolia demo"
    )

    assert decision.id.startswith("deepseek-growth-")
    assert decision.amount == Decimal("0.0002")
    assert decision.target_address == RECIPIENT
    assert completions.kwargs["model"] == "deepseek-v4-flash"
    assert completions.kwargs["response_format"] == {"type": "json_object"}
    assert completions.kwargs["stream"] is False


@pytest.mark.asyncio
async def test_compatible_chat_provider_rejects_invalid_json():
    class Completions:
        async def create(self, **kwargs):
            message = SimpleNamespace(content="not-json")
            return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    client = SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
    provider = CompatibleChatDecisionProvider(
        client,
        recipient_address=RECIPIENT,
        model="custom-model",
        provider_name="custom",
    )

    with pytest.raises(DecisionGenerationError, match="invalid"):
        await provider.create_decision(portfolio(), market(), "Reject invalid output")


@pytest.mark.asyncio
async def test_agent_service_exposes_two_fixed_candidates_around_recommendation():
    service = AgentService(provider=None, recipient_address=RECIPIENT)
    recommendation = await service.decide(
        portfolio(), market(), "Prefer the conservative candidate"
    )

    candidates = service.candidate_decisions(recommendation)

    assert len(candidates) == 2
    assert {candidate.target for candidate in candidates} == {
        "conservative-candidate",
        "growth-candidate",
    }
    assert {candidate.amount for candidate in candidates} == {
        Decimal("0.0001"),
        Decimal("0.0002"),
    }
    assert recommendation in candidates
    assert all(candidate.target_address == RECIPIENT for candidate in candidates)
