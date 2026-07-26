import json
from decimal import Decimal

import pytest

from app.schemas import ExecutionRequest
from app.services.keeperhub import KeeperHubAdapter
from tests.fakes import FakeSessionFactory, FakeTool


SENDER = "0x2222222222222222222222222222222222222222"


def required_tools(*, idempotency: bool = True) -> list[FakeTool]:
    properties = {
        "chain_id": {"type": "string"},
        "to_address": {"type": "string"},
        "amount": {"type": "string"},
        "token_address": {"type": "string"},
    }
    if idempotency:
        properties["idempotency_key"] = {"type": "string"}
    return [
        FakeTool("tools_documentation", {"type": "object", "properties": {}}),
        FakeTool("execute_transfer", {"type": "object", "properties": properties}),
        FakeTool(
            "get_direct_execution_status",
            {"type": "object", "properties": {"execution_id": {"type": "string"}}},
        ),
        FakeTool("list_integrations", {"type": "object", "properties": {}}),
        FakeTool(
            "get_wallet_integration",
            {
                "type": "object",
                "properties": {"integrationId": {"type": "string"}},
                "required": ["integrationId"],
            },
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
async def test_execute_maps_hosted_live_schema_without_simulation_or_token_fields():
    fake = FakeSessionFactory(
        tools=required_tools(),
        results=[tool_success({"execution_id": "direct_1", "status": "pending"})],
    )

    receipt = await (await ready_adapter(fake)).execute(execution_request())
    name, arguments = fake.fake_session.calls[-1]

    assert name == "execute_transfer"
    assert arguments == {
        "chain_id": "11155111",
        "to_address": execution_request().recipient,
        "amount": "0.0001",
        "idempotency_key": "decision-1",
    }
    assert "simulate" not in arguments
    assert "token_address" not in arguments
    assert receipt.status == "pending"
    assert receipt.raw["invocation"] == {
        "transport": "mcp",
        "operation": "execute_transfer",
        "arguments": arguments,
    }


@pytest.mark.asyncio
async def test_execute_omits_decision_id_when_idempotency_is_not_discovered():
    fake = FakeSessionFactory(
        tools=required_tools(idempotency=False),
        results=[tool_success({"execution_id": "direct_1", "status": "pending"})],
    )

    receipt = await (await ready_adapter(fake)).execute(execution_request())
    _, arguments = fake.fake_session.calls[-1]

    assert "simulate" not in arguments
    assert "idempotency_key" not in arguments
    assert receipt.execution_id == "direct_1"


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
async def test_tool_error_becomes_failed_receipt():
    fake = FakeSessionFactory(tools=required_tools(), results=[tool_error("insufficient balance")])

    receipt = await (await ready_adapter(fake)).execute(execution_request())

    assert receipt.status == "failed"
    assert receipt.error == "insufficient balance"
    assert receipt.transaction_hash is None
    assert receipt.retryable is False


@pytest.mark.asyncio
async def test_transport_interruption_becomes_unknown_non_retryable_receipt():
    class InterruptingSession:
        async def list_tools(self):
            return type("Tools", (), {"tools": required_tools()})()

        async def call_tool(self, name, arguments=None):
            if name == "execute_transfer":
                raise RuntimeError("response stream interrupted")
            return None

    class InterruptingFactory:
        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def session(self):
            yield InterruptingSession()

    receipt = await (await ready_adapter(InterruptingFactory())).execute(
        execution_request()
    )

    assert receipt.status == "unknown"
    assert receipt.retryable is False
    assert "may have been broadcast" in receipt.error
    assert receipt.raw["invocation"]["operation"] == "execute_transfer"


@pytest.mark.asyncio
async def test_status_transport_failure_becomes_unknown_retryable_receipt():
    class InterruptingSession:
        async def list_tools(self):
            return type("Tools", (), {"tools": required_tools()})()

        async def call_tool(self, name, arguments=None):
            if name == "get_direct_execution_status":
                raise RuntimeError("connection dropped mid-response")
            return None

    class InterruptingFactory:
        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def session(self):
            yield InterruptingSession()

    receipt = await (await ready_adapter(InterruptingFactory())).get_status("direct_1")

    assert receipt.status == "unknown"
    assert receipt.retryable is True
    assert receipt.error == "KeeperHub status request failed"
    assert receipt.raw["invocation"]["operation"] == "get_direct_execution_status"


@pytest.mark.asyncio
async def test_explicit_unknown_status_is_not_downgraded_to_failed():
    fake = FakeSessionFactory(
        tools=required_tools(),
        results=[
            tool_success(
                {
                    "status": "unknown",
                    "error": "Broadcast acknowledgement unavailable",
                }
            )
        ],
    )

    receipt = await (await ready_adapter(fake)).execute(execution_request())

    assert receipt.status == "unknown"
    assert receipt.error == "Broadcast acknowledgement unavailable"


@pytest.mark.asyncio
async def test_get_status_uses_discovered_execution_id_field_and_normalizes_response():
    fake = FakeSessionFactory(
        tools=required_tools(),
        results=[
            tool_success(
                {
                    "execution_id": "direct_1",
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
    assert arguments == {"execution_id": "direct_1"}
    assert receipt.status == "completed"
    assert receipt.transaction_hash == "0xabc"
    assert receipt.transaction_link == "https://sepolia.example/tx/0xabc"
    assert receipt.gas_used_wei == "21000"
    assert receipt.raw["invocation"] == {
        "transport": "mcp",
        "operation": "get_direct_execution_status",
        "arguments": arguments,
    }


@pytest.mark.asyncio
async def test_whitespace_recipient_fails_without_execute_transfer_call():
    fake = FakeSessionFactory(tools=required_tools())
    request = execution_request().model_copy(update={"recipient": "   "})
    adapter = await ready_adapter(fake)

    receipt = await adapter.execute(request)

    assert receipt.status == "failed"
    assert receipt.error == "A transfer recipient is required"
    assert [name for name, _ in fake.fake_session.calls] == ["tools_documentation"]


@pytest.mark.asyncio
async def test_plain_error_preserves_sanitized_raw_mcp_evidence():
    raw_error = {
        "isError": True,
        "content": [{"type": "text", "text": "insufficient balance", "api-token": "never-store"}],
        "authorization_header": "Bearer never-store",
    }
    fake = FakeSessionFactory(tools=required_tools(), results=[raw_error])

    receipt = await (await ready_adapter(fake)).execute(execution_request())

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
        "structuredContent": {"execution_id": "direct_1", "status": "pending", "client_secret": "never-store"},
        "content": [{"type": "text", "text": "fallback", "token": "ETH"}],
    }
    fake = FakeSessionFactory(tools=required_tools(), results=[raw_result])

    receipt = await (await ready_adapter(fake)).execute(execution_request())

    assert receipt.execution_id == "direct_1"
    assert receipt.raw["isError"] is False
    assert receipt.raw["structuredContent"]["execution_id"] == "direct_1"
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
    receipt = await (await ready_adapter(fake)).execute(execution_request())

    assert receipt.raw["content"] == [{"type": "text", "text": "plain MCP failure"}]
    assert "TextBlock object" not in json.dumps(receipt.raw)


@pytest.mark.asyncio
@pytest.mark.parametrize("gas_field", ["gasUsedWei", "gas_used_wei", "gasEstimate"])
async def test_explicit_null_gas_value_normalizes_to_none(gas_field: str):
    fake = FakeSessionFactory(
        tools=required_tools(),
        results=[tool_success({"status": "pending", gas_field: None})],
    )

    receipt = await (await ready_adapter(fake)).execute(execution_request())

    assert receipt.gas_used_wei is None


def integration_result(payload: dict, *, error: bool = False):
    return {"structuredContent": payload, "content": [], "isError": error}


@pytest.mark.asyncio
async def test_resolve_live_sender_approves_one_non_safe_wallet_integration():
    fake = FakeSessionFactory(
        tools=required_tools(),
        results_by_name={
            "list_integrations": [
                integration_result({"integrations": [{"id": "int_wallet", "type": "web3"}]})
            ],
            "get_wallet_integration": [
                integration_result({"walletAddress": SENDER, "type": "web3"})
            ],
        },
    )
    adapter = await ready_adapter(fake)

    evidence = await adapter.resolve_live_sender()

    assert fake.fake_session.calls[-2:] == [
        ("list_integrations", {}),
        ("get_wallet_integration", {"integrationId": "int_wallet"}),
    ]
    assert evidence.address == SENDER
    assert evidence.integration_type == "web3"
    assert evidence.safe_sender is False
    assert evidence.approved is True


@pytest.mark.asyncio
async def test_resolve_live_sender_accepts_bare_list_from_text_content():
    fake = FakeSessionFactory(
        tools=required_tools(),
        results_by_name={
            "list_integrations": [
                {
                    "structuredContent": None,
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(
                                [{"id": "int_wallet", "type": "web3"}]
                            ),
                        }
                    ],
                    "isError": False,
                }
            ],
            "get_wallet_integration": [
                integration_result({"walletAddress": SENDER, "type": "web3"})
            ],
        },
    )
    adapter = await ready_adapter(fake)

    evidence = await adapter.resolve_live_sender()

    assert fake.fake_session.calls[-2:] == [
        ("list_integrations", {}),
        ("get_wallet_integration", {"integrationId": "int_wallet"}),
    ]
    assert evidence.address == SENDER
    assert evidence.integration_type == "web3"
    assert evidence.safe_sender is False
    assert evidence.approved is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("integrations", "expected_error"),
    [
        ([], "exactly one wallet integration"),
        ([{"id": "a", "type": "wallet"}, {"id": "b", "type": "turnkey"}], "exactly one wallet integration"),
        ([{"type": "web3"}], "missing an identifier"),
    ],
)
async def test_resolve_live_sender_fails_closed_for_invalid_wallet_candidates(integrations, expected_error):
    fake = FakeSessionFactory(
        tools=required_tools(),
        results_by_name={"list_integrations": [integration_result({"integrations": integrations})]},
    )

    evidence = await (await ready_adapter(fake)).resolve_live_sender()

    assert evidence.approved is False
    assert expected_error in evidence.error
    assert [name for name, _ in fake.fake_session.calls] == [
        "tools_documentation",
        "list_integrations",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("details", "expected_error"),
    [
        ({}, "valid sender address"),
        ({"walletAddress": "not-an-address"}, "valid sender address"),
        ({"data": {"senderAddress": "not-an-address"}}, "valid sender address"),
        ({"walletAddress": SENDER, "provider": "Safe"}, "Safe sender"),
        ({"walletAddress": SENDER, "type": "safe"}, "Safe sender"),
        ({"walletAddress": SENDER, "sender": "SAFE"}, "Safe sender"),
    ],
)
async def test_resolve_live_sender_fails_closed_for_unsafe_or_invalid_details(details, expected_error):
    fake = FakeSessionFactory(
        tools=required_tools(),
        results_by_name={
            "list_integrations": [
                integration_result({"integrations": [{"id": "int_wallet", "type": "web3"}]})
            ],
            "get_wallet_integration": [integration_result(details)],
        },
    )

    evidence = await (await ready_adapter(fake)).resolve_live_sender()

    assert evidence.approved is False
    assert expected_error in evidence.error


@pytest.mark.asyncio
async def test_resolve_live_sender_fails_closed_for_tool_error_or_unrecognized_shape():
    tool_error_fake = FakeSessionFactory(
        tools=required_tools(),
        results_by_name={
            "list_integrations": [
                integration_result({"integrations": [{"id": "int_wallet", "type": "web3"}]})
            ],
            "get_wallet_integration": [tool_error("integration unavailable")],
        },
    )
    shape_fake = FakeSessionFactory(
        tools=required_tools(),
        results_by_name={"list_integrations": [integration_result({"wallets": []})]},
    )

    tool_error_evidence = await (await ready_adapter(tool_error_fake)).resolve_live_sender()
    shape_evidence = await (await ready_adapter(shape_fake)).resolve_live_sender()

    assert tool_error_evidence.approved is False
    assert tool_error_evidence.error == "KeeperHub wallet integration lookup failed"
    assert shape_evidence.approved is False
    assert shape_evidence.error == "KeeperHub integrations response is invalid"
