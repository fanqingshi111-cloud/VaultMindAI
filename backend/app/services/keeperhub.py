import json
from dataclasses import dataclass
from hashlib import sha256
from typing import Any

from app.services.mcp_client import McpConfigurationError, SessionFactory


REQUIRED_TOOLS = (
    "tools_documentation",
    "execute_transfer",
    "get_direct_execution_status",
)


@dataclass(frozen=True)
class KeeperHubToolContract:
    network_field: str
    recipient_field: str
    amount_field: str
    simulate_field: str
    execution_id_field: str


@dataclass(frozen=True)
class KeeperHubCapabilities:
    ready: bool
    missing_tools: tuple[str, ...] = ()
    transfer_schema_hash: str | None = None
    contract: KeeperHubToolContract | None = None
    error: str | None = None


def _schema(tool: Any) -> dict[str, Any]:
    schema = getattr(tool, "inputSchema", None)
    if not isinstance(schema, dict):
        raise ValueError(f"{tool.name} has no valid input schema")
    return schema


def _properties(schema: dict[str, Any]) -> dict[str, Any]:
    properties = schema.get("properties")
    return properties if isinstance(properties, dict) else {}


def _resolve_alias(
    properties: dict[str, Any], aliases: tuple[str, ...], semantic: str
) -> str:
    matches = [alias for alias in aliases if alias in properties]
    if not matches:
        raise ValueError(f"missing {semantic} semantic")
    if len(matches) > 1:
        raise ValueError(f"ambiguous {semantic} aliases")
    return matches[0]


def _canonical_schema_hash(schema: dict[str, Any]) -> str:
    canonical = json.dumps(schema, sort_keys=True, separators=(",", ":")).encode()
    return sha256(canonical).hexdigest()


class KeeperHubAdapter:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory
        self._capabilities: KeeperHubCapabilities | None = None
        self.documentation: Any = None

    @property
    def is_ready(self) -> bool:
        return self._capabilities is not None and self._capabilities.ready

    async def discover(self) -> KeeperHubCapabilities:
        self.documentation = None
        try:
            async with self._session_factory.session() as session:
                listed = await session.list_tools()
                tools = {tool.name: tool for tool in listed.tools}
                missing = tuple(name for name in REQUIRED_TOOLS if name not in tools)
                if missing:
                    return self._remember(
                        KeeperHubCapabilities(
                            ready=False,
                            missing_tools=missing,
                            error="Required KeeperHub tools are missing",
                        )
                    )

                transfer_schema = _schema(tools["execute_transfer"])
                transfer_properties = _properties(transfer_schema)
                network = _resolve_alias(
                    transfer_properties, ("network", "chainId"), "network"
                )
                recipient = _resolve_alias(
                    transfer_properties,
                    ("recipientAddress", "recipient"),
                    "recipient",
                )
                amount = _resolve_alias(transfer_properties, ("amount",), "amount")
                simulate = _resolve_alias(
                    transfer_properties, ("simulate",), "simulate"
                )
                simulate_schema = transfer_properties[simulate]
                if (
                    not isinstance(simulate_schema, dict)
                    or simulate_schema.get("type") != "boolean"
                ):
                    raise ValueError("simulate requires strict boolean simulation")

                status_properties = _properties(
                    _schema(tools["get_direct_execution_status"])
                )
                execution_id = _resolve_alias(
                    status_properties,
                    ("executionId", "execution_id"),
                    "status",
                )
                contract = KeeperHubToolContract(
                    network_field=network,
                    recipient_field=recipient,
                    amount_field=amount,
                    simulate_field=simulate,
                    execution_id_field=execution_id,
                )
                schema_hash = _canonical_schema_hash(transfer_schema)
                self.documentation = await session.call_tool("tools_documentation", {})
                return self._remember(
                    KeeperHubCapabilities(
                        ready=True,
                        transfer_schema_hash=schema_hash,
                        contract=contract,
                    )
                )
        except McpConfigurationError as exc:
            return self._remember(
                KeeperHubCapabilities(ready=False, error=str(exc))
            )
        except ValueError as exc:
            return self._remember(
                KeeperHubCapabilities(ready=False, error=str(exc))
            )
        except Exception:
            return self._remember(
                KeeperHubCapabilities(
                    ready=False,
                    error="KeeperHub capability discovery failed",
                )
            )

    def _remember(self, capabilities: KeeperHubCapabilities) -> KeeperHubCapabilities:
        self._capabilities = capabilities
        return capabilities
