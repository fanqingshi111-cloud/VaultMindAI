import json
from dataclasses import FrozenInstanceError
from hashlib import sha256

import pytest

from app.config import Settings
from app.services.keeperhub import KeeperHubAdapter
from app.services.mcp_client import McpSessionFactory
from tests.fakes import FakeSessionFactory, FakeTool


def documentation_tool() -> FakeTool:
    return FakeTool("tools_documentation", {"type": "object", "properties": {}})


def transfer_schema(
    *,
    network: str = "chain_id",
    recipient: str = "to_address",
    idempotency: str | None = "idempotency_key",
) -> dict:
    properties = {
        network: {"type": "string"},
        recipient: {"type": "string"},
        "amount": {"type": "string"},
        "token_address": {"type": "string"},
    }
    if idempotency is not None:
        properties[idempotency] = {"type": "string"}
    return {
        "type": "object",
        "properties": properties,
        "required": [network, recipient, "amount"],
    }


def transfer_tool(**kwargs) -> FakeTool:
    return FakeTool("execute_transfer", transfer_schema(**kwargs))


def status_tool(field: str = "execution_id") -> FakeTool:
    return FakeTool(
        "get_direct_execution_status",
        {
            "type": "object",
            "properties": {field: {"type": "string"}},
            "required": [field],
        },
    )


def required_tools(**transfer_kwargs) -> list[FakeTool]:
    return [
        documentation_tool(),
        transfer_tool(**transfer_kwargs),
        status_tool(),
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


def canonical_schema_json(schema: dict) -> bytes:
    return json.dumps(schema, sort_keys=True, separators=(",", ":")).encode()


@pytest.mark.asyncio
async def test_discovery_requires_current_keeperhub_tools():
    adapter = KeeperHubAdapter(FakeSessionFactory(tools=[transfer_tool(), status_tool()]))

    capabilities = await adapter.discover()

    assert capabilities.ready is False
    assert set(capabilities.missing_tools) == {
        "tools_documentation",
        "list_integrations",
        "get_wallet_integration",
    }


@pytest.mark.asyncio
async def test_discovery_hashes_hosted_schema_without_simulation_field():
    schema = transfer_schema()
    factory = FakeSessionFactory(
        tools=[
            documentation_tool(),
            FakeTool("execute_transfer", schema),
            status_tool(),
            *required_tools()[3:],
        ],
        documentation={"content": "diagnostic docs"},
    )
    adapter = KeeperHubAdapter(factory)

    capabilities = await adapter.discover()

    assert capabilities.ready is True
    assert capabilities.transfer_schema_hash == sha256(
        canonical_schema_json(schema)
    ).hexdigest()
    assert adapter.is_ready is True
    assert adapter.documentation == {"content": "diagnostic docs"}
    assert factory.fake_session.calls == [("tools_documentation", {})]


@pytest.mark.asyncio
async def test_discovery_exposes_an_immutable_capabilities_snapshot():
    adapter = KeeperHubAdapter(FakeSessionFactory(tools=required_tools()))

    discovered = await adapter.discover()
    snapshot = adapter.capabilities

    assert snapshot == discovered
    with pytest.raises(FrozenInstanceError):
        snapshot.ready = False
    assert adapter.is_ready is True


@pytest.mark.asyncio
async def test_discovery_builds_current_hosted_alias_contract():
    capabilities = await KeeperHubAdapter(
        FakeSessionFactory(tools=required_tools())
    ).discover()

    assert capabilities.ready is True
    contract = capabilities.contract
    assert contract.network_field == "chain_id"
    assert contract.recipient_field == "to_address"
    assert contract.amount_field == "amount"
    assert contract.idempotency_field == "idempotency_key"
    assert contract.execution_id_field == "execution_id"


@pytest.mark.asyncio
@pytest.mark.parametrize("semantic", ["network", "recipient", "amount", "status"])
async def test_discovery_fails_closed_for_missing_required_semantics(semantic):
    transfer = transfer_schema()
    status = status_tool()
    if semantic == "status":
        status = FakeTool("get_direct_execution_status", {"properties": {}})
    else:
        field = {
            "network": "chain_id",
            "recipient": "to_address",
            "amount": "amount",
        }[semantic]
        del transfer["properties"][field]
    tools = [
        documentation_tool(),
        FakeTool("execute_transfer", transfer),
        status,
        *required_tools()[3:],
    ]

    capabilities = await KeeperHubAdapter(FakeSessionFactory(tools=tools)).discover()

    assert capabilities.ready is False
    assert semantic in capabilities.error


@pytest.mark.asyncio
@pytest.mark.parametrize("semantic", ["network", "recipient", "idempotency", "status"])
async def test_discovery_fails_closed_for_ambiguous_aliases(semantic):
    transfer = transfer_schema()
    status = status_tool()
    if semantic == "network":
        transfer["properties"]["chainId"] = {"type": "string"}
    elif semantic == "recipient":
        transfer["properties"]["recipient"] = {"type": "string"}
    elif semantic == "idempotency":
        transfer["properties"]["idempotencyKey"] = {"type": "string"}
    else:
        status.inputSchema["properties"]["executionId"] = {"type": "string"}
    tools = [
        documentation_tool(),
        FakeTool("execute_transfer", transfer),
        status,
        *required_tools()[3:],
    ]

    capabilities = await KeeperHubAdapter(FakeSessionFactory(tools=tools)).discover()

    assert capabilities.ready is False
    assert "ambiguous" in capabilities.error


@pytest.mark.asyncio
async def test_missing_credentials_return_safe_readiness_error():
    settings = Settings(_env_file=None, keeperhub_api_key=None)

    capabilities = await KeeperHubAdapter(McpSessionFactory(settings)).discover()

    assert capabilities.ready is False
    assert capabilities.error == "KeeperHub API key is not configured"
