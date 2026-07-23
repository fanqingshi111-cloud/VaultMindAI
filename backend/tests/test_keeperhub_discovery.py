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
    network: str = "network",
    recipient: str = "recipientAddress",
    simulate_schema: dict | None = None,
) -> dict:
    return {
        "type": "object",
        "properties": {
            network: {"type": "string"},
            recipient: {"type": "string"},
            "amount": {"type": "string"},
            "simulate": simulate_schema or {"type": "boolean"},
        },
        "required": [network, recipient, "amount", "simulate"],
    }


def transfer_tool(**kwargs) -> FakeTool:
    return FakeTool("execute_transfer", transfer_schema(**kwargs))


def status_tool(field: str = "executionId") -> FakeTool:
    return FakeTool(
        "get_direct_execution_status",
        {
            "type": "object",
            "properties": {field: {"type": "string"}},
            "required": [field],
        },
    )


def required_tools(**transfer_kwargs) -> list[FakeTool]:
    return [documentation_tool(), transfer_tool(**transfer_kwargs), status_tool()]


def canonical_schema_json(schema: dict) -> bytes:
    return json.dumps(schema, sort_keys=True, separators=(",", ":")).encode()


@pytest.mark.asyncio
async def test_discovery_requires_keeperhub_tools():
    adapter = KeeperHubAdapter(FakeSessionFactory(tools=[transfer_tool(), status_tool()]))

    capabilities = await adapter.discover()

    assert capabilities.ready is False
    assert "tools_documentation" in capabilities.missing_tools


@pytest.mark.asyncio
async def test_discovery_hashes_schema_and_accepts_boolean_simulation():
    schema = transfer_schema()
    factory = FakeSessionFactory(
        tools=[documentation_tool(), FakeTool("execute_transfer", schema), status_tool()],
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
async def test_discovery_rejects_non_boolean_simulate_schema():
    tools = required_tools(simulate_schema={"type": "string"})
    factory = FakeSessionFactory(tools=tools)

    capabilities = await KeeperHubAdapter(factory).discover()

    assert capabilities.ready is False
    assert "strict boolean simulation" in capabilities.error
    assert factory.fake_session.calls == []


@pytest.mark.asyncio
async def test_discovery_builds_deterministic_alias_contract():
    tools = [
        documentation_tool(),
        transfer_tool(network="chainId", recipient="recipient"),
        status_tool(field="execution_id"),
    ]

    capabilities = await KeeperHubAdapter(FakeSessionFactory(tools=tools)).discover()

    assert capabilities.ready is True
    assert capabilities.contract.network_field == "chainId"
    assert capabilities.contract.recipient_field == "recipient"
    assert capabilities.contract.amount_field == "amount"
    assert capabilities.contract.simulate_field == "simulate"
    assert capabilities.contract.execution_id_field == "execution_id"


@pytest.mark.asyncio
@pytest.mark.parametrize("semantic", ["network", "recipient", "amount", "simulate", "status"])
async def test_discovery_fails_closed_for_missing_semantics(semantic):
    transfer = transfer_schema()
    status = status_tool()
    if semantic == "status":
        status = FakeTool("get_direct_execution_status", {"properties": {}})
    else:
        field = {
            "network": "network",
            "recipient": "recipientAddress",
            "amount": "amount",
            "simulate": "simulate",
        }[semantic]
        del transfer["properties"][field]
    tools = [documentation_tool(), FakeTool("execute_transfer", transfer), status]

    capabilities = await KeeperHubAdapter(FakeSessionFactory(tools=tools)).discover()

    assert capabilities.ready is False
    assert semantic in capabilities.error


@pytest.mark.asyncio
@pytest.mark.parametrize("semantic", ["network", "recipient", "status"])
async def test_discovery_fails_closed_for_ambiguous_aliases(semantic):
    transfer = transfer_schema()
    status = status_tool()
    if semantic == "network":
        transfer["properties"]["chainId"] = {"type": "integer"}
    elif semantic == "recipient":
        transfer["properties"]["recipient"] = {"type": "string"}
    else:
        status.inputSchema["properties"]["execution_id"] = {"type": "string"}
    tools = [documentation_tool(), FakeTool("execute_transfer", transfer), status]

    capabilities = await KeeperHubAdapter(FakeSessionFactory(tools=tools)).discover()

    assert capabilities.ready is False
    assert "ambiguous" in capabilities.error


@pytest.mark.asyncio
async def test_missing_credentials_return_safe_readiness_error():
    settings = Settings(_env_file=None, keeperhub_api_key=None)

    capabilities = await KeeperHubAdapter(McpSessionFactory(settings)).discover()

    assert capabilities.ready is False
    assert capabilities.error == "KeeperHub API key is not configured"
