from copy import deepcopy
from decimal import Decimal
import json
import re
from typing import Any, Literal

import httpx

from app.config import Settings
from app.sanitization import sanitize_payload
from app.schemas import ExecutionReceipt, ExecutionRequest


REST_SIMULATION_OPERATION = "execute_transfer_simulation"
RestSimulationEndpoint = Literal["/api/execute/transfer"]
REST_SIMULATION_PUBLIC_ENDPOINT: RestSimulationEndpoint = "/api/execute/transfer"
REST_SIMULATION_PATH = REST_SIMULATION_PUBLIC_ENDPOINT.removeprefix("/api")
REST_SIMULATION_CONTRACT = {
    "type": "object",
    "required": ["chainId", "recipientAddress", "amount", "simulate"],
    "properties": {
        "chainId": {"type": "string", "const": "11155111"},
        "recipientAddress": {"type": "string", "pattern": "^0x[0-9a-fA-F]{40}$"},
        "amount": {"type": "string", "enum": ["0.0001", "0.0002"]},
        "simulate": {"type": "boolean", "const": True},
    },
}

_ADDRESS = re.compile(r"^0x[0-9a-fA-F]{40}$")
_RESPONSE_EVIDENCE_FIELDS = (
    "success",
    "status",
    "from",
    "to",
    "value",
    "gasEstimate",
    "wouldRevert",
    "revertReason",
    "error",
)


class KeeperHubSimulationClient:
    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._settings = settings
        self._transport = transport
        self._timeout_seconds = timeout_seconds

    @property
    def is_configured(self) -> bool:
        secret = self._settings.keeperhub_api_key
        return secret is not None and bool(secret.get_secret_value().strip())

    @property
    def contract_schema(self) -> dict[str, Any]:
        return deepcopy(REST_SIMULATION_CONTRACT)

    async def simulate(self, request: ExecutionRequest) -> ExecutionReceipt:
        return await self._simulate_transfer(request)

    async def _simulate_transfer(self, request: ExecutionRequest) -> ExecutionReceipt:
        error = self._request_error(request)
        if error is not None:
            return self._failed(error)
        if not self.is_configured:
            return self._failed("KeeperHub simulation API key is not configured")

        wei = self._wei_amount(request.amount)
        if wei is None:
            return self._failed("amount must convert exactly to an integral wei value")
        body = {
            "chainId": "11155111",
            "recipientAddress": request.recipient,
            "amount": str(request.amount),
            "simulate": True,
        }
        invocation = {
            "transport": "keeperhub_rest",
            "operation": REST_SIMULATION_OPERATION,
            "arguments": body,
        }
        url = f"{str(self._settings.keeperhub_direct_api_url).rstrip('/')}{REST_SIMULATION_PATH}"
        headers = {
            "Authorization": f"Bearer {self._settings.keeperhub_api_key.get_secret_value().strip()}"
        }

        try:
            async with httpx.AsyncClient(
                transport=self._transport,
                timeout=self._timeout_seconds,
                headers=headers,
            ) as client:
                response = await client.post(
                    url,
                    json=body,
                )
        except (httpx.TimeoutException, httpx.ConnectError):
            return self._attach_invocation(
                self._failed("KeeperHub simulation connectivity failure", retryable=True),
                invocation,
            )
        except httpx.HTTPError:
            return self._attach_invocation(
                self._failed("KeeperHub simulation request failed"), invocation
            )

        if response.status_code != 200:
            return self._attach_invocation(
                self._failed(
                    f"KeeperHub simulation returned HTTP {response.status_code}",
                    raw={"response": self._http_response_evidence(response)},
                    retryable=response.status_code == 429,
                ),
                invocation,
            )
        try:
            payload = response.json()
        except (json.JSONDecodeError, ValueError):
            return self._attach_invocation(
                self._failed(
                    "KeeperHub simulation returned malformed JSON",
                    raw={"response": self._http_response_evidence(response)},
                ),
                invocation,
            )
        if not isinstance(payload, dict):
            return self._attach_invocation(
                self._failed("KeeperHub simulation returned an invalid payload"), invocation
            )

        validation_error = self._response_error(payload, recipient=request.recipient, wei=wei)
        raw = {"response": self._response_evidence(payload)}
        if validation_error is not None:
            return self._attach_invocation(self._failed(validation_error, raw=raw), invocation)
        return self._attach_invocation(
            ExecutionReceipt(
                status="simulated",
                gas_estimate=payload["gasEstimate"],
                sender_address=payload["from"],
                raw=raw,
            ),
            invocation,
        )

    def _request_error(self, request: ExecutionRequest) -> str | None:
        if request.kind != "transfer":
            return "Only transfer simulations are supported"
        if request.token != "ETH":
            return "Only native ETH simulations are supported"
        if request.chain_id != 11155111:
            return "Only Sepolia simulations are supported"
        if request.amount not in {Decimal("0.0001"), Decimal("0.0002")}:
            return "Only the fixed candidate amounts 0.0001 or 0.0002 ETH are supported"
        if not request.recipient or not request.recipient.strip():
            return "A transfer recipient is required"
        if not _ADDRESS.fullmatch(request.recipient):
            return "recipient must be a valid address"
        configured_recipient = self._settings.demo_recipient_address
        if (
            not isinstance(configured_recipient, str)
            or not configured_recipient.strip()
            or not _ADDRESS.fullmatch(configured_recipient)
        ):
            return "A valid configured recipient is required"
        if request.recipient.lower() != configured_recipient.lower():
            return "recipient must match the configured recipient"
        return None

    @staticmethod
    def _wei_amount(amount: Decimal) -> str | None:
        if not amount.is_finite() or amount <= 0:
            return None
        digits = "".join(str(digit) for digit in amount.as_tuple().digits)
        coefficient = int(digits or "0")
        exponent = amount.as_tuple().exponent + 18
        if exponent >= 0:
            return str(coefficient * (10**exponent))
        divisor = 10 ** (-exponent)
        wei, remainder = divmod(coefficient, divisor)
        return str(wei) if remainder == 0 else None

    @staticmethod
    def _response_error(payload: dict[str, Any], *, recipient: str, wei: str) -> str | None:
        if type(payload.get("wouldRevert")) is not bool or payload["wouldRevert"] is not False:
            return "wouldRevert must be boolean false (revert)"
        if type(payload.get("success")) is not bool or payload["success"] is not True:
            return "success must be boolean true"
        if payload.get("status") != "simulated":
            return "status must be simulated"
        if payload.get("executionId") is not None or payload.get("execution_id") is not None:
            return "execution must not be present for a simulation"
        if payload.get("transactionHash") is not None or payload.get("transaction_hash") is not None:
            return "transaction must not be present for a simulation"
        if payload.get("to") != recipient:
            return "recipient does not match simulation request"
        if payload.get("value") != wei:
            return "value does not match simulation request"
        sender = payload.get("from")
        if not isinstance(sender, str) or not _ADDRESS.fullmatch(sender):
            return "sender must be a valid address"
        gas = payload.get("gasEstimate")
        if not isinstance(gas, str) or not gas.isdigit() or int(gas) <= 0:
            return "gas estimate must be a positive integer string"
        return None

    def _http_response_evidence(self, http_response: httpx.Response) -> dict[str, Any]:
        try:
            body: Any = http_response.json()
        except (json.JSONDecodeError, ValueError):
            body = {}
        return self._response_evidence(body)

    def _response_evidence(self, payload: Any) -> dict[str, Any]:
        if not isinstance(payload, dict):
            return {}
        sanitized = sanitize_payload(
            {key: payload[key] for key in _RESPONSE_EVIDENCE_FIELDS if key in payload}
        )
        return self._redact_api_key(sanitized) if isinstance(sanitized, dict) else {}

    def _redact_api_key(self, value: Any) -> Any:
        secret = self._settings.keeperhub_api_key
        api_key = secret.get_secret_value().strip() if secret is not None else ""
        if isinstance(value, str):
            return value.replace(api_key, "[REDACTED]") if api_key else value
        if isinstance(value, dict):
            return {key: self._redact_api_key(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self._redact_api_key(item) for item in value]
        return value

    @staticmethod
    def _failed(
        error: str, *, raw: dict[str, Any] | None = None, retryable: bool = False
    ) -> ExecutionReceipt:
        return ExecutionReceipt(
            status="failed", error=error, raw=raw or {}, retryable=retryable
        )

    @staticmethod
    def _attach_invocation(
        receipt: ExecutionReceipt, invocation: dict[str, Any]
    ) -> ExecutionReceipt:
        raw = {**receipt.raw, "invocation": sanitize_payload(invocation)}
        return receipt.model_copy(update={"raw": raw})
