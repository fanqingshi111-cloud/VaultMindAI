import json
import re
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
from typing import Any

from app.schemas import ExecutionReceipt, ExecutionRequest
from app.sanitization import sanitize_payload
from app.services.mcp_client import McpConfigurationError, SessionFactory


REQUIRED_TOOLS = (
    "tools_documentation",
    "execute_transfer",
    "get_direct_execution_status",
    "list_integrations",
    "get_wallet_integration",
)


@dataclass(frozen=True)
class KeeperHubToolContract:
    network_field: str
    recipient_field: str
    amount_field: str
    execution_id_field: str
    idempotency_field: str | None = None
    network_uses_chain_id: bool = False


@dataclass(frozen=True)
class KeeperHubCapabilities:
    ready: bool
    missing_tools: tuple[str, ...] = ()
    transfer_schema_hash: str | None = None
    contract: KeeperHubToolContract | None = None
    error: str | None = None


@dataclass(frozen=True)
class SenderEvidence:
    address: str | None = None
    integration_type: str | None = None
    safe_sender: bool = False
    error: str | None = None

    @property
    def approved(self) -> bool:
        return (
            self.error is None
            and self.address is not None
            and re.fullmatch(r"0x[0-9a-fA-F]{40}", self.address) is not None
            and not self.safe_sender
        )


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


def _resolve_optional_alias(
    properties: dict[str, Any], aliases: tuple[str, ...], semantic: str
) -> str | None:
    matches = [alias for alias in aliases if alias in properties]
    if len(matches) > 1:
        raise ValueError(f"ambiguous {semantic} aliases")
    return matches[0] if matches else None


def _canonical_schema_hash(schema: dict[str, Any]) -> str:
    canonical = json.dumps(schema, sort_keys=True, separators=(",", ":")).encode()
    return sha256(canonical).hexdigest()


class KeeperHubAdapter:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory
        self._capabilities: KeeperHubCapabilities | None = None
        self._tool_schemas: dict[str, dict[str, Any]] = {}
        self.documentation: Any = None

    @property
    def is_ready(self) -> bool:
        return self._capabilities is not None and self._capabilities.ready

    @property
    def capabilities(self) -> KeeperHubCapabilities | None:
        """Expose the immutable discovery snapshot without mutable adapter state."""
        return self._capabilities

    async def discover(self) -> KeeperHubCapabilities:
        self.documentation = None
        self._tool_schemas = {}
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
                    transfer_properties, ("chain_id", "chainId", "network"), "network"
                )
                recipient = _resolve_alias(
                    transfer_properties,
                    ("to_address", "recipientAddress", "recipient"),
                    "recipient",
                )
                amount = _resolve_alias(transfer_properties, ("amount",), "amount")
                idempotency = _resolve_optional_alias(
                    transfer_properties,
                    ("idempotency_key", "idempotencyKey"),
                    "idempotency",
                )

                status_schema = _schema(tools["get_direct_execution_status"])
                status_properties = _properties(status_schema)
                execution_id = _resolve_alias(
                    status_properties,
                    ("execution_id", "executionId"),
                    "status",
                )
                contract = KeeperHubToolContract(
                    network_field=network,
                    recipient_field=recipient,
                    amount_field=amount,
                    execution_id_field=execution_id,
                    idempotency_field=idempotency,
                    network_uses_chain_id=network in {"chain_id", "chainId"},
                )
                schema_hash = _canonical_schema_hash(transfer_schema)
                self.documentation = await session.call_tool("tools_documentation", {})
                self._tool_schemas = {
                    "execute_transfer": deepcopy(transfer_schema),
                    "get_direct_execution_status": deepcopy(status_schema),
                }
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

    def get_tool_schema(self, tool_name: str) -> dict[str, Any]:
        """Return a copy of a successfully discovered tool schema for audit evidence."""
        schema = self._tool_schemas.get(tool_name)
        if schema is None:
            raise ValueError(f"KeeperHub tool schema is not available: {tool_name}")
        return deepcopy(schema)

    async def execute(self, request: ExecutionRequest) -> ExecutionReceipt:
        return await self._transfer(request)

    async def get_status(self, execution_id: str) -> ExecutionReceipt:
        capabilities = self._capabilities
        if capabilities is None or not capabilities.ready or capabilities.contract is None:
            return self._failed_receipt("KeeperHub adapter is not ready")
        arguments = {capabilities.contract.execution_id_field: execution_id}
        try:
            async with self._session_factory.session() as session:
                result = await session.call_tool("get_direct_execution_status", arguments)
            return self._attach_invocation(
                self._normalize_result(result), "get_direct_execution_status", arguments
            )
        except Exception:
            # A failed status query proves nothing about the chain outcome, so it
            # must not surface as a terminal execution failure.
            return self._attach_invocation(
                ExecutionReceipt(
                    status="unknown",
                    error="KeeperHub status request failed",
                    retryable=True,
                ),
                "get_direct_execution_status",
                arguments,
            )

    async def _transfer(self, request: ExecutionRequest) -> ExecutionReceipt:
        error = self._route_a_error(request)
        if error is not None:
            return self._failed_receipt(error)
        capabilities = self._capabilities
        if capabilities is None or not capabilities.ready or capabilities.contract is None:
            return self._failed_receipt("KeeperHub adapter is not ready")
        contract = capabilities.contract
        arguments = {
            contract.network_field: (
                str(request.chain_id) if contract.network_uses_chain_id else "sepolia"
            ),
            contract.recipient_field: request.recipient,
            contract.amount_field: str(request.amount),
        }
        if contract.idempotency_field is not None:
            arguments[contract.idempotency_field] = request.idempotency_key
        try:
            async with self._session_factory.session() as session:
                result = await session.call_tool("execute_transfer", arguments)
            return self._attach_invocation(
                self._normalize_result(result),
                "execute_transfer",
                arguments,
            )
        except Exception:
            return self._attach_invocation(
                ExecutionReceipt(
                    status="unknown",
                    error=(
                        "KeeperHub submission response was interrupted. "
                        "The transaction may have been broadcast; do not retry."
                    ),
                    retryable=False,
                ),
                "execute_transfer",
                arguments,
            )

    @staticmethod
    def _route_a_error(request: ExecutionRequest) -> str | None:
        if request.kind != "transfer":
            return "Only Route A transfers are supported"
        if request.chain_id != 11155111 or request.token != "ETH":
            return "Only native Sepolia ETH transfers are supported"
        if not request.recipient or not request.recipient.strip():
            return "A transfer recipient is required"
        return None

    async def resolve_live_sender(self) -> SenderEvidence:
        """Fail closed unless one explicit non-Safe wallet proves a valid EOA sender."""
        try:
            async with self._session_factory.session() as session:
                integrations_result = await session.call_tool("list_integrations", {})
                if bool(self._value(integrations_result, "isError", False)):
                    return SenderEvidence(error="KeeperHub integrations lookup failed")
                integrations_payload, integrations_text = self._payload_and_text(
                    integrations_result
                )
                integrations = integrations_payload.get("integrations")
                if not isinstance(integrations, list) and integrations_text:
                    try:
                        bare_integrations = json.loads(integrations_text)
                    except json.JSONDecodeError:
                        bare_integrations = None
                    if isinstance(bare_integrations, list):
                        integrations = bare_integrations
                if not isinstance(integrations, list):
                    return SenderEvidence(error="KeeperHub integrations response is invalid")
                candidates = [
                    integration
                    for integration in integrations
                    if isinstance(integration, dict)
                    and isinstance(integration.get("type"), str)
                    and integration["type"].lower() in {"web3", "wallet", "turnkey"}
                ]
                if len(candidates) != 1:
                    return SenderEvidence(
                        error="KeeperHub requires exactly one wallet integration"
                    )
                candidate = candidates[0]
                integration_id = candidate.get("id")
                if not isinstance(integration_id, str) or not integration_id.strip():
                    return SenderEvidence(
                        error="KeeperHub wallet integration is missing an identifier"
                    )
                integration_type = candidate["type"].lower()
                details_result = await session.call_tool(
                    "get_wallet_integration", {"integrationId": integration_id}
                )
        except Exception:
            return SenderEvidence(error="KeeperHub sender preflight failed")

        if bool(self._value(details_result, "isError", False)):
            return SenderEvidence(error="KeeperHub wallet integration lookup failed")
        details, _ = self._payload_and_text(details_result)
        if self._has_safe_marker(details):
            return SenderEvidence(
                integration_type=integration_type,
                safe_sender=True,
                error="KeeperHub Safe sender is not approved",
            )
        address = self._sender_address(details)
        if address is None or re.fullmatch(r"0x[0-9a-fA-F]{40}", address) is None:
            return SenderEvidence(
                integration_type=integration_type,
                error="KeeperHub wallet integration has no valid sender address",
            )
        return SenderEvidence(address=address, integration_type=integration_type)

    @staticmethod
    def _has_safe_marker(payload: dict[str, Any]) -> bool:
        sources = [payload]
        data = payload.get("data")
        if isinstance(data, dict):
            sources.append(data)
        for source in sources:
            for key in ("provider", "type", "sender"):
                value = source.get(key)
                if isinstance(value, str) and "safe" in value.lower():
                    return True
        return False

    @staticmethod
    def _sender_address(payload: dict[str, Any]) -> str | None:
        sources = [payload]
        data = payload.get("data")
        if isinstance(data, dict):
            sources.append(data)
        addresses = [
            source[key]
            for source in sources
            for key in ("walletAddress", "senderAddress", "address")
            if isinstance(source.get(key), str)
        ]
        unique = set(addresses)
        return addresses[0] if len(unique) == 1 and addresses else None

    @staticmethod
    def _value(source: Any, name: str, default: Any = None) -> Any:
        if isinstance(source, dict):
            return source.get(name, default)
        return getattr(source, name, default)

    @classmethod
    def _payload_and_text(cls, result: Any) -> tuple[dict[str, Any], str]:
        structured = cls._value(result, "structuredContent")
        if isinstance(structured, dict):
            return structured, ""
        texts: list[str] = []
        for item in cls._value(result, "content", []) or []:
            text = cls._value(item, "text")
            if isinstance(text, str):
                texts.append(text)
        plain_text = "\n".join(texts)
        if plain_text:
            try:
                parsed = json.loads(plain_text)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, dict):
                return parsed, plain_text
        return {}, plain_text

    @classmethod
    def _normalize_result(cls, result: Any) -> ExecutionReceipt:
        payload, plain_text = cls._payload_and_text(result)
        raw_evidence = cls._raw_evidence(result)
        is_error = bool(cls._value(result, "isError", False))
        error = payload.get("error")
        if not isinstance(error, str) or not error:
            error = plain_text or None
        if is_error:
            return cls._failed_receipt(
                error or "KeeperHub tool returned an error", raw=raw_evidence
            )

        status_value = payload.get("status", payload.get("result", "pending"))
        status = str(status_value).lower()
        allowed_statuses = {
            "simulated", "pending", "running", "completed", "failed", "unknown"
        }
        if status not in allowed_statuses:
            status = "failed" if error else "pending"
        if error and status != "unknown":
            status = "failed"
        return ExecutionReceipt(
            execution_id=payload.get("executionId", payload.get("execution_id")),
            status=status,
            transaction_hash=payload.get("transactionHash", payload.get("transaction_hash")),
            transaction_link=payload.get("transactionLink", payload.get("transaction_link")),
            gas_used_wei=cls._optional_string(
                payload, "gasUsedWei", "gas_used_wei", "gasEstimate"
            ),
            raw=raw_evidence,
            error=error,
            retryable=bool(payload.get("retryable", False)),
        )

    @staticmethod
    def _failed_receipt(
        error: str, *, raw: dict[str, Any] | None = None, retryable: bool = False
    ) -> ExecutionReceipt:
        return ExecutionReceipt(
            status="failed", raw=raw or {}, error=error, retryable=retryable
        )

    @staticmethod
    def _attach_invocation(
        receipt: ExecutionReceipt, tool_name: str, arguments: dict[str, Any]
    ) -> ExecutionReceipt:
        invocation = sanitize_payload(
            {
                "transport": "mcp",
                "operation": tool_name,
                "arguments": arguments,
            }
        )
        raw = {**receipt.raw, "invocation": invocation}
        return receipt.model_copy(update={"raw": raw})

    @staticmethod
    def _optional_string(payload: dict[str, Any], *keys: str) -> str | None:
        for key in keys:
            if key in payload:
                value = payload[key]
                return None if value is None else str(value)
        return None

    @classmethod
    def _raw_evidence(cls, result: Any) -> dict[str, Any]:
        evidence: dict[str, Any] = {"isError": bool(cls._value(result, "isError", False))}
        structured = cls._value(result, "structuredContent")
        content = cls._value(result, "content")
        if structured is not None:
            evidence["structuredContent"] = structured
        if content is not None:
            evidence["content"] = content
        sanitized = sanitize_payload(evidence)
        return sanitized if isinstance(sanitized, dict) else {}
