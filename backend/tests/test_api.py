from contextlib import asynccontextmanager
from decimal import Decimal

import httpx
import pytest

from app.config import Settings
from app.database import make_engine
from app.schemas import AgentDecision, ExecutionReceipt
from app.services.keeperhub import REQUIRED_TOOLS, SenderEvidence
from app.services.simulation import REST_SIMULATION_CONTRACT


pytestmark = pytest.mark.asyncio

SENDER = "0x2222222222222222222222222222222222222222"


class FakeKeeperHub:
    def __init__(self) -> None:
        self.is_ready = True
        self.calls: list[str] = []
        self.schemas = {
            "execute_transfer": {"type": "object", "properties": {}},
            "get_direct_execution_status": {"type": "object", "properties": {}},
        }

    def get_tool_schema(self, name: str) -> dict:
        return self.schemas[name]

    async def resolve_live_sender(self) -> SenderEvidence:
        self.calls.append("resolve_live_sender")
        return SenderEvidence(address=SENDER, integration_type="web3")

    async def execute(self, request) -> ExecutionReceipt:
        self.calls.append("execute")
        return ExecutionReceipt(status="completed")

    async def get_status(self, execution_id: str) -> ExecutionReceipt:
        self.calls.append("get_status")
        return ExecutionReceipt(status="completed", execution_id=execution_id)


class FakeSimulator:
    contract_schema = REST_SIMULATION_CONTRACT

    def __init__(
        self, receipt: ExecutionReceipt | None = None, *, configured: bool = True
    ) -> None:
        self.calls: list[str] = []
        self.is_configured = configured
        self.receipt = receipt or ExecutionReceipt(
            status="simulated",
            gas_estimate="21000",
            sender_address=SENDER,
            raw={
                "response": {"gasEstimate": "21000", "from": SENDER},
                "invocation": {
                    "transport": "keeperhub_rest",
                    "operation": "execute_transfer_simulation",
                    "arguments": {
                        "chainId": "11155111",
                        "recipientAddress": "0xrecipient",
                        "amount": "0.0001",
                        "simulate": True,
                    },
                }
            },
        )

    async def simulate(self, request) -> ExecutionReceipt:
        self.calls.append("simulate")
        return self.receipt


class StaticAgent:
    def __init__(self, decision: AgentDecision) -> None:
        self.decision = decision

    async def decide(self, portfolio, market, objective: str) -> AgentDecision:
        return self.decision


class FailingPortfolio:
    def get_state(self, risk_profile: str):
        raise RuntimeError("unexpected backend failure")


def transfer_decision() -> AgentDecision:
    return AgentDecision(
        id="api-decision",
        action="TRANSFER",
        amount=Decimal("0.0001"),
        token="ETH",
        target="demo-recipient",
        target_address="0xrecipient",
        chain_id=11155111,
        reason="approved test transfer",
        confidence=0.9,
        requires_execution=True,
    )


@asynccontextmanager
async def make_client(
    *, agent=None, keeperhub=None, simulator=None, portfolio=None, live_enabled=False
):
    from app.main import ApiDependencies, create_app

    settings = Settings(
        database_url="sqlite://",
        demo_recipient_address="0xrecipient",
        keeperhub_live_enabled=live_enabled,
        keeperhub_api_key="test-api-key",
    )
    app = create_app(
        settings,
        ApiDependencies(
            engine=make_engine(settings.database_url),
            portfolio=portfolio,
            agent=agent or StaticAgent(transfer_decision()),
            simulator=simulator or FakeSimulator(),
            keeperhub=keeperhub or FakeKeeperHub(),
        ),
    )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client


async def test_health_exposes_mcp_readiness_without_secrets():
    async with make_client() as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "simulation": {
            "transport": "keeperhub_rest",
            "configured": True,
            "endpoint": "/api/execute/transfer",
        },
        "mcp": {
            "required_tools": list(REQUIRED_TOOLS),
            "ready": True,
            "missing_tools": [],
            "error": None,
        },
        "live_enabled": False,
        "decision_provider": "injected",
        "decision_model": None,
    }
    assert "test-api-key" not in response.text
    assert "api_key" not in response.text


async def test_health_exposes_explicit_live_execution_gate():
    async with make_client(live_enabled=True) as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json()["live_enabled"] is True


async def test_health_exposes_llm_decision_provider_without_api_key():
    agent = StaticAgent(transfer_decision())
    agent.provider_name = "openai"
    agent.model = "gpt-5.6-sol"

    async with make_client(agent=agent) as client:
        response = await client.get("/health")

    assert response.json()["decision_provider"] == "openai"
    assert response.json()["decision_model"] == "gpt-5.6-sol"
    assert "api_key" not in response.text


async def test_runtime_wires_compatible_chat_provider_when_key_is_configured(monkeypatch):
    from app.main import ApiDependencies, create_app

    class FakeOpenAI:
        def __init__(self, *, api_key, base_url):
            assert api_key == "test-deepseek-key"
            assert base_url == "https://api.deepseek.com"
            self.chat = object()

        async def close(self):
            return None

    monkeypatch.setattr("app.main.AsyncOpenAI", FakeOpenAI)
    settings = Settings(
        database_url="sqlite://",
        demo_recipient_address="0xrecipient",
        llm_api_key="test-deepseek-key",
        llm_provider="deepseek",
        llm_api_style="chat_completions",
        llm_base_url="https://api.deepseek.com",
        llm_model="deepseek-v4-flash",
    )
    app = create_app(
        settings,
        ApiDependencies(
            engine=make_engine(settings.database_url),
            simulator=FakeSimulator(),
            keeperhub=FakeKeeperHub(),
        ),
    )

    async with app.router.lifespan_context(app):
        assert app.state.runtime.agent.provider_name == "deepseek"
        assert app.state.runtime.agent.model == "deepseek-v4-flash"


async def test_analyze_returns_safe_503_when_llm_provider_fails():
    from app.services.agent import DecisionGenerationError

    class FailingAgent:
        provider_name = "openai"
        model = "gpt-5.6-sol"

        async def decide(self, portfolio, market, objective):
            raise DecisionGenerationError("provider details must remain private")

    async with make_client(agent=FailingAgent()) as client:
        response = await client.post(
            "/agent/analyze",
            json={"risk_profile": "MEDIUM", "objective": "Evaluate the route"},
        )

    assert response.status_code == 503
    assert response.json() == {"detail": "LLM decision provider is unavailable"}
    assert "provider details" not in response.text


async def test_runtime_injects_the_explicit_rest_simulator_into_orchestrator():
    from app.main import ApiDependencies, create_app

    settings = Settings(
        database_url="sqlite://",
        demo_recipient_address="0xrecipient",
        keeperhub_api_key="test-api-key",
    )
    simulator = FakeSimulator()
    app = create_app(
        settings,
        ApiDependencies(
            engine=make_engine(settings.database_url),
            simulator=simulator,
            keeperhub=FakeKeeperHub(),
        ),
    )

    async with app.router.lifespan_context(app):
        assert app.state.runtime.simulator is simulator
        assert app.state.runtime.orchestrator._simulator is simulator


async def test_analyze_returns_decision_and_risk_preview():
    async with make_client() as client:
        response = await client.post(
            "/agent/analyze",
            json={"risk_profile": "LOW", "objective": "Preserve capital"},
        )

    assert response.status_code == 200
    assert response.json()["decision"]["action"] == "TRANSFER"
    assert response.json()["risk_preview"]["allowed"] is True


async def test_execute_defaults_to_simulation_and_persists_correlated_records():
    async with make_client() as client:
        response = await client.post(
            "/agent/execute", json={"mode": "simulate", "confirm_live_execution": False}
        )
        executions = await client.get("/executions")
        audit = await client.get("/audit")

    assert response.status_code == 200
    assert response.json()["outcome"] == "simulated_only"
    assert executions.status_code == 200
    assert executions.json()[0]["decision_id"] == "api-decision"
    assert executions.json()[0]["transport"] == "keeperhub_rest"
    assert executions.json()[0]["tool_name"] == "execute_transfer_simulation"
    assert len(executions.json()[0]["tool_schema_hash"]) == 64
    assert executions.json()[0]["transaction_link"] is None
    assert executions.json()[0]["gas_used_wei"] is None
    assert executions.json()[0]["gas_estimate"] == "21000"
    assert executions.json()[0]["sender_address"] == SENDER
    assert audit.status_code == 200
    assert any(event["decision_id"] == "api-decision" for event in audit.json())


async def test_blocked_execution_never_calls_keeperhub():
    blocked = transfer_decision().model_copy(update={"id": "blocked", "amount": Decimal("1")})
    keeperhub = FakeKeeperHub()

    async with make_client(agent=StaticAgent(blocked), keeperhub=keeperhub) as client:
        response = await client.post("/agent/execute", json={"mode": "simulate"})

    assert response.status_code == 200
    assert response.json()["outcome"] == "blocked"
    assert keeperhub.calls == []


async def test_simulation_failure_is_returned_truthfully_and_persisted():
    simulator = FakeSimulator(
        FakeSimulator().receipt.model_copy(
            update={"status": "failed", "error": "simulation rejected"}
        )
    )

    async with make_client(simulator=simulator) as client:
        response = await client.post("/agent/execute", json={"mode": "simulate"})
        executions = await client.get("/executions")

    assert response.status_code == 200
    assert response.json()["outcome"] == "failed"
    assert response.json()["execution_receipt"]["error"] == "simulation rejected"
    assert executions.json()[0]["status"] == "failed"


@pytest.mark.parametrize(
    ("live_enabled", "payload"),
    [
        (True, {"mode": "live", "confirm_live_execution": False}),
        (True, {"mode": "simulate", "confirm_live_execution": True}),
    ],
)
async def test_live_execution_requires_all_three_gates(live_enabled, payload):
    keeperhub = FakeKeeperHub()
    simulator = FakeSimulator()

    async with make_client(
        keeperhub=keeperhub, simulator=simulator, live_enabled=live_enabled
    ) as client:
        response = await client.post("/agent/execute", json=payload)

    assert response.status_code == 200
    assert response.json()["outcome"] == "simulated_only"
    assert simulator.calls == ["simulate"]
    assert keeperhub.calls == []


async def test_live_disabled_simulates_a_valid_confirmed_decision_without_submission():
    keeperhub = FakeKeeperHub()
    simulator = FakeSimulator()
    async with make_client(
        keeperhub=keeperhub, simulator=simulator, live_enabled=False
    ) as client:
        analyzed = await client.post(
            "/agent/analyze",
            json={"risk_profile": "MEDIUM", "objective": "Confirm simulation only"},
        )
        response = await client.post(
            "/agent/execute",
            json={
                "mode": "live",
                "confirm_live_execution": True,
                "confirmed_decision_id": analyzed.json()["decision"]["id"],
            },
        )

    assert response.status_code == 200
    assert response.json()["outcome"] == "simulated_only"
    assert simulator.calls == ["simulate"]
    assert keeperhub.calls == []


async def test_simulate_succeeds_when_mcp_is_not_ready_but_rest_is_configured():
    keeperhub = FakeKeeperHub()
    keeperhub.is_ready = False

    async with make_client(keeperhub=keeperhub) as client:
        response = await client.post("/agent/execute", json={"mode": "simulate"})

    assert response.status_code == 200
    assert response.json()["outcome"] == "simulated_only"


async def test_live_returns_safe_503_when_mcp_is_not_ready():
    keeperhub = FakeKeeperHub()
    keeperhub.is_ready = False

    async with make_client(keeperhub=keeperhub) as client:
        response = await client.post("/agent/execute", json={"mode": "live"})

    assert response.status_code == 503
    assert response.json()["detail"] == "KeeperHub MCP live execution is not ready"
    assert "test-api-key" not in response.text


@pytest.mark.parametrize("mode", ["simulate", "live"])
async def test_execute_returns_safe_503_when_rest_simulation_is_not_configured(mode):
    async with make_client(simulator=FakeSimulator(configured=False)) as client:
        response = await client.post("/agent/execute", json={"mode": mode})

    assert response.status_code == 503
    assert response.json()["detail"] == "KeeperHub REST simulation is not configured"
    assert "test-api-key" not in response.text


async def test_executions_return_none_for_malformed_historical_simulation_evidence():
    async with make_client() as client:
        executed = await client.post("/agent/execute", json={"mode": "simulate"})
        app = client._transport.app
        row = app.state.runtime.audit.list_executions()[0]
        row.raw_result_json = "{malformed"
        app.state.runtime.audit.commit()
        executions = await client.get("/executions")

    assert executed.status_code == 200
    assert executions.status_code == 200
    assert executions.json()[0]["gas_estimate"] is None
    assert executions.json()[0]["sender_address"] is None


@pytest.mark.parametrize("live_enabled", [False, True])
async def test_live_rejects_an_unknown_confirmed_decision(live_enabled):
    async with make_client(live_enabled=live_enabled) as client:
        response = await client.post(
            "/agent/execute",
            json={
                "mode": "live",
                "confirm_live_execution": True,
                "confirmed_decision_id": "unknown",
            },
        )

    assert response.status_code == 409
    assert response.json()["detail"] == "Confirmed decision is unavailable"


async def test_live_executes_the_exact_decision_returned_by_analyze():
    keeperhub = FakeKeeperHub()
    async with make_client(keeperhub=keeperhub, live_enabled=True) as client:
        analyzed = await client.post(
            "/agent/analyze",
            json={"risk_profile": "MEDIUM", "objective": "Confirm this exact transfer"},
        )
        decision_id = analyzed.json()["decision"]["id"]
        executed = await client.post(
            "/agent/execute",
            json={
                "mode": "live",
                "confirm_live_execution": True,
                "confirmed_decision_id": decision_id,
            },
        )

    assert executed.status_code == 200
    assert executed.json()["decision"]["id"] == decision_id
    assert executed.json()["outcome"] == "completed"
    assert keeperhub.calls == ["resolve_live_sender", "execute"]


@pytest.mark.parametrize("live_enabled", [False, True])
async def test_live_rejects_a_missing_confirmed_decision_id(live_enabled):
    async with make_client(live_enabled=live_enabled) as client:
        response = await client.post(
            "/agent/execute",
            json={"mode": "live", "confirm_live_execution": True},
        )

    assert response.status_code == 409
    assert response.json()["detail"] == "Confirmed decision is unavailable"


async def test_request_validation_is_422():
    async with make_client() as client:
        response = await client.post("/agent/analyze", json={"risk_profile": "INVALID"})

    assert response.status_code == 422


async def test_internal_errors_return_correlation_id_and_are_audited():
    async with make_client(portfolio=FailingPortfolio()) as client:
        response = await client.get("/portfolio")
        audit = await client.get("/audit")

    assert response.status_code == 500
    assert response.json()["detail"] == "Internal server error"
    correlation_id = response.json()["correlation_id"]
    assert correlation_id
    matching_events = [
        event
        for event in audit.json()
        if event["event_type"] == "HTTP_INTERNAL_ERROR"
    ]
    assert matching_events[0]["correlation_id"] == correlation_id
