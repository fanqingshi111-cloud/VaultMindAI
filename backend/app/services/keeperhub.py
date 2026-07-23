import json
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
)


@dataclass(frozen=True)
class KeeperHubToolContract:
    network_field: str
    recipient_field: str
    amount_field: str
    simulate_field: str
    execution_id_field: str
    network_uses_chain_id: bool = False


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

                status_schema = _schema(tools["get_direct_execution_status"])
                status_properties = _properties(status_schema)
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
                    network_uses_chain_id=network == "chainId",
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

    async def simulate(self, request: ExecutionRequest) -> ExecutionReceipt:
        return await self._transfer(request, simulate=True)

    async def execute(self, request: ExecutionRequest) -> ExecutionReceipt:
        return await self._transfer(request, simulate=False)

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
            return self._attach_invocation(
                self._failed_receipt("KeeperHub status request failed", retryable=True),
                "get_direct_execution_status",
                arguments,
            )

    async def _transfer(
        self, request: ExecutionRequest, *, simulate: bool
    ) -> ExecutionReceipt:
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
            contract.simulate_field: simulate,
        }
        try:
            async with self._session_factory.session() as session:
                result = await session.call_tool("execute_transfer", arguments)
            return self._attach_invocation(
                self._normalize_result(result, simulated=simulate),
                "execute_transfer",
                arguments,
            )
        except Exception:
            return self._attach_invocation(
                self._failed_receipt("KeeperHub transfer request failed", retryable=True),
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
    def _normalize_result(
        cls, result: Any, *, simulated: bool = False
    ) -> ExecutionReceipt:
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
        allowed_statuses = {"simulated", "pending", "running", "completed", "failed"}
        if simulated:
            status = "simulated"
        elif status not in allowed_statuses:
            status = "failed" if error else "pending"
        if error:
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
            {"tool_name": tool_name, "arguments": arguments}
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
