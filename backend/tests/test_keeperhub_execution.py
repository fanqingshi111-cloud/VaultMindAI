from decimal import Decimal
import json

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
    assert receipt.raw["invocation"] == {
        "tool_name": "execute_transfer",
        "arguments": arguments,
    }


@pytest.mark.asyncio
async def test_discovered_tool_schemas_are_available_for_audit_evidence():
    transfer_schema = required_tools()[1].inputSchema
    status_schema = required_tools()[2].inputSchema
    adapter = await ready_adapter(FakeSessionFactory(tools=required_tools()))

    assert adapter.get_tool_schema("execute_transfer") == transfer_schema
    assert adapter.get_tool_schema("get_direct_execution_status") == status_schema
    with pytest.raises(ValueError, match="not available"):
        adapter.get_tool_schema("tools_documentation")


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
    assert receipt.raw["invocation"] == {
        "tool_name": "get_direct_execution_status",
        "arguments": arguments,
    }


@pytest.mark.asyncio
async def test_whitespace_recipient_fails_without_execute_transfer_call():
    fake = FakeSessionFactory(tools=required_tools())
    request = execution_request().model_copy(update={"recipient": "   "})
    adapter = await ready_adapter(fake)

    receipt = await adapter.simulate(request)

    assert receipt.status == "failed"
    assert receipt.error == "A transfer recipient is required"
    assert [name for name, _ in fake.fake_session.calls] == ["tools_documentation"]


@pytest.mark.asyncio
async def test_plain_error_preserves_sanitized_raw_mcp_evidence():
    raw_error = {
        "isError": True,
        "content": [
            {
                "type": "text",
                "text": "insufficient balance",
                "api-token": "never-store",
            }
        ],
        "authorization_header": "Bearer never-store",
    }
    fake = FakeSessionFactory(tools=required_tools(), results=[raw_error])

    receipt = await (await ready_adapter(fake)).simulate(execution_request())

    assert receipt.status == "failed"
    assert receipt.raw["isError"] is True
    assert receipt.raw["content"][0]["text"] == "insufficient balance"
    serialized = json.dumps(receipt.raw)
    assert "authorization_header" not in serialized
    assert "api-token" not in serialized
    assert "never-store" not in serialized


@pytest.mark.asyncio
async def test_structured_result_preserves_sanitized_raw_mcp_evidence():
    raw_result = {
        "isError": False,
        "structuredContent": {
            "executionId": "direct_1",
            "status": "pending",
            "client_secret": "never-store",
        },
        "content": [{"type": "text", "text": "fallback", "token": "ETH"}],
    }
    fake = FakeSessionFactory(tools=required_tools(), results=[raw_result])

    receipt = await (await ready_adapter(fake)).execute(execution_request())

    assert receipt.execution_id == "direct_1"
    assert receipt.raw["isError"] is False
    assert receipt.raw["structuredContent"]["executionId"] == "direct_1"
    assert receipt.raw["content"][0]["token"] == "ETH"
    serialized = json.dumps(receipt.raw)
    assert "client_secret" not in serialized
    assert "never-store" not in serialized


@pytest.mark.asyncio
async def test_object_content_is_preserved_as_json_evidence_without_repr():
    class TextBlock:
        type = "text"
        text = "plain MCP failure"

        def model_dump(self, mode: str):
            return {"type": self.type, "text": self.text, "secret": "never-store"}

    class ToolResult:
        isError = True
        structuredContent = None
        content = [TextBlock()]

    fake = FakeSessionFactory(tools=required_tools(), results=[ToolResult()])
    receipt = await (await ready_adapter(fake)).simulate(execution_request())

    assert receipt.raw["content"] == [{"type": "text", "text": "plain MCP failure"}]
    assert "TextBlock object" not in json.dumps(receipt.raw)


@pytest.mark.asyncio
@pytest.mark.parametrize("gas_field", ["gasUsedWei", "gas_used_wei", "gasEstimate"])
async def test_explicit_null_gas_value_normalizes_to_none(gas_field: str):
    fake = FakeSessionFactory(
        tools=required_tools(),
        results=[tool_success({"status": "simulated", gas_field: None})],
    )

    receipt = await (await ready_adapter(fake)).simulate(execution_request())

    assert receipt.gas_used_wei is None
