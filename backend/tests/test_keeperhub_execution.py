from decimal import Decimal

import pytest

from app.schemas import ExecutionRequest
from app.services.keeperhub import KeeperHubAdapter
from tests.fakes import FakeSessionFactory, FakeTool


def required_tools() -> list[FakeTool]:
    return [
        FakeTool("tools_documentation", {"type": "object", "properties": {}}),
        FakeTool(
            "execute_transfer",
            {
                "type": "object",
                "properties": {
                    "network": {"type": "string"},
                    "recipientAddress": {"type": "string"},
                    "amount": {"type": "string"},
                    "simulate": {"type": "boolean"},
                },
            },
        ),
        FakeTool(
            "get_direct_execution_status",
            {"type": "object", "properties": {"executionId": {"type": "string"}}},
        ),
    ]


def execution_request() -> ExecutionRequest:
    return ExecutionRequest(
        kind="transfer",
        chain_id=11155111,
        token="ETH",
        amount=Decimal("0.0001"),
        recipient="0x1111111111111111111111111111111111111111",
        idempotency_key="decision-1",
    )


def tool_success(payload: dict):
    return {"structuredContent": payload, "content": [], "isError": False}


def tool_error(message: str):
    return {"content": [{"type": "text", "text": message}], "isError": True}


async def ready_adapter(fake: FakeSessionFactory) -> KeeperHubAdapter:
    adapter = KeeperHubAdapter(fake)
    assert (await adapter.discover()).ready is True
    return adapter


@pytest.mark.asyncio
async def test_simulate_calls_execute_transfer_with_boolean_true():
    fake = FakeSessionFactory(
        tools=required_tools(),
        results=[tool_success({"status": "simulated", "gasEstimate": "21000"})],
    )
    receipt = await (await ready_adapter(fake)).simulate(execution_request())
    name, arguments = fake.fake_session.calls[-1]

    assert name == "execute_transfer"
    assert arguments["simulate"] is True
    assert type(arguments["simulate"]) is bool
    assert receipt.status == "simulated"
    assert receipt.gas_used_wei == "21000"


@pytest.mark.asyncio
async def test_execute_never_sends_simulation_true():
    fake = FakeSessionFactory(
        tools=required_tools(),
        results=[tool_success({"executionId": "direct_1", "status": "pending"})],
    )
    receipt = await (await ready_adapter(fake)).execute(execution_request())
    name, arguments = fake.fake_session.calls[-1]

    assert name == "execute_transfer"
    assert arguments.get("simulate") is not True
    assert receipt.execution_id == "direct_1"


@pytest.mark.asyncio
async def test_tool_error_becomes_failed_receipt():
    fake = FakeSessionFactory(tools=required_tools(), results=[tool_error("insufficient balance")])

    receipt = await (await ready_adapter(fake)).simulate(execution_request())

    assert receipt.status == "failed"
    assert receipt.error == "insufficient balance"
    assert receipt.transaction_hash is None
    assert receipt.retryable is False


@pytest.mark.asyncio
async def test_get_status_uses_discovered_execution_id_field_and_normalizes_response():
    fake = FakeSessionFactory(
        tools=required_tools(),
        results=[
            tool_success(
                {
                    "executionId": "direct_1",
                    "status": "completed",
                    "transactionHash": "0xabc",
                    "transactionLink": "https://sepolia.example/tx/0xabc",
                    "gasUsedWei": "21000",
                }
            )
        ],
    )
    receipt = await (await ready_adapter(fake)).get_status("direct_1")
    name, arguments = fake.fake_session.calls[-1]

    assert name == "get_direct_execution_status"
    assert arguments == {"executionId": "direct_1"}
    assert receipt.status == "completed"
    assert receipt.transaction_hash == "0xabc"
    assert receipt.transaction_link == "https://sepolia.example/tx/0xabc"
    assert receipt.gas_used_wei == "21000"
