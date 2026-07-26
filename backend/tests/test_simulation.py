import json
from decimal import Decimal

import httpx
import pytest

from app.config import Settings
from app.schemas import ExecutionRequest
from app.services.simulation import KeeperHubSimulationClient


RECIPIENT = "0x1111111111111111111111111111111111111111"
OTHER_RECIPIENT = "0x3333333333333333333333333333333333333333"
SENDER = "0x2222222222222222222222222222222222222222"
SUCCESS = {
    "success": True,
    "status": "simulated",
    "from": SENDER,
    "to": RECIPIENT,
    "value": "100000000000000",
    "gasEstimate": "21000",
    "simulatedReturnValue": None,
    "wouldRevert": False,
}


def execution_request() -> ExecutionRequest:
    return ExecutionRequest(
        kind="transfer",
        chain_id=11155111,
        token="ETH",
        amount=Decimal("0.0001"),
        recipient=RECIPIENT,
        idempotency_key="decision-1",
    )


def configured_settings(
    *, recipient: str | None = RECIPIENT, api_key: str = "kh_test"
) -> Settings:
    return Settings(
        _env_file=None,
        keeperhub_api_key=api_key,
        demo_recipient_address=recipient,
    )


@pytest.mark.asyncio
async def test_simulate_posts_the_strict_dry_run_payload_and_normalizes_receipt():
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json=SUCCESS)

    client = KeeperHubSimulationClient(
        configured_settings(), transport=httpx.MockTransport(handler)
    )

    receipt = await client.simulate(execution_request())
    request = captured[0]

    assert request.method == "POST"
    assert request.url == httpx.URL("https://app.keeperhub.com/api/execute/transfer")
    assert request.headers["Authorization"] == "Bearer kh_test"
    assert json.loads(request.content) == {
        "chainId": "11155111",
        "recipientAddress": RECIPIENT,
        "amount": "0.0001",
        "simulate": True,
    }
    assert type(json.loads(request.content)["simulate"]) is bool
    assert receipt.status == "simulated"
    assert receipt.gas_estimate == "21000"
    assert receipt.sender_address == SENDER
    assert receipt.transaction_hash is None
    assert receipt.execution_id is None
    assert "kh_test" not in json.dumps(receipt.raw)
    assert "Authorization" not in json.dumps(receipt.raw)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("payload", "invalid_field"),
    [
        ({"success": False, "status": "simulated", "wouldRevert": True}, "revert"),
        ({"success": "true", "status": "simulated", "wouldRevert": False}, "success"),
        ({"success": True, "status": "completed", "wouldRevert": False}, "status"),
        ({"success": True, "status": "simulated", "wouldRevert": "false"}, "wouldRevert"),
        (SUCCESS | {"executionId": "direct_1"}, "execution"),
        (SUCCESS | {"transactionHash": "0xabc"}, "transaction"),
        (SUCCESS | {"to": OTHER_RECIPIENT}, "recipient"),
        (SUCCESS | {"value": "999"}, "value"),
        (SUCCESS | {"gasEstimate": "0"}, "gas"),
        (SUCCESS | {"from": "not-an-address"}, "sender"),
    ],
)
async def test_simulate_rejects_invalid_remote_results_without_retry(
    payload: dict, invalid_field: str
):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=payload)

    receipt = await KeeperHubSimulationClient(
        configured_settings(), transport=httpx.MockTransport(handler)
    ).simulate(execution_request())

    assert receipt.status == "failed"
    assert invalid_field in (receipt.error or "")
    assert receipt.retryable is False
    assert len(requests) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"not-json"),
        httpx.Response(401, json={"error": "unauthorized"}),
        httpx.Response(429, json={"error": "rate limited"}),
    ],
)
async def test_simulate_handles_malformed_and_http_errors_without_follow_up(
    response: httpx.Response,
):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return response

    receipt = await KeeperHubSimulationClient(
        configured_settings(), transport=httpx.MockTransport(handler)
    ).simulate(execution_request())

    assert receipt.status == "failed"
    assert receipt.retryable is (response.status_code == 429)
    assert len(requests) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("exception", [httpx.ConnectError("offline"), httpx.TimeoutException("slow")])
async def test_simulate_marks_connectivity_errors_retryable_without_retry(
    exception: httpx.HTTPError,
):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        raise exception

    receipt = await KeeperHubSimulationClient(
        configured_settings(), transport=httpx.MockTransport(handler)
    ).simulate(execution_request())

    assert receipt.status == "failed"
    assert receipt.retryable is True
    assert len(requests) == 1


def test_wei_amount_rejects_fractional_wei_without_decimal_context_rounding():
    amount = Decimal("123456789012345678901234567890.0000000000000000001")

    assert KeeperHubSimulationClient._wei_amount(amount) is None


@pytest.mark.asyncio
async def test_simulate_does_not_mark_protocol_errors_retryable():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        raise httpx.ProtocolError("invalid protocol")

    receipt = await KeeperHubSimulationClient(
        configured_settings(), transport=httpx.MockTransport(handler)
    ).simulate(execution_request())

    assert receipt.status == "failed"
    assert receipt.retryable is False
    assert len(requests) == 1


@pytest.mark.asyncio
async def test_simulate_accepts_the_growth_candidate_amount():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200, json={**SUCCESS, "value": "200000000000000"}
        )

    request = execution_request().model_copy(update={"amount": Decimal("0.0002")})
    receipt = await KeeperHubSimulationClient(
        configured_settings(), transport=httpx.MockTransport(handler)
    ).simulate(request)

    assert receipt.status == "simulated"
    assert len(requests) == 1


@pytest.mark.asyncio
async def test_simulate_rejects_amount_outside_fixed_candidates():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=SUCCESS)

    request = execution_request().model_copy(update={"amount": Decimal("0.0003")})
    receipt = await KeeperHubSimulationClient(
        configured_settings(), transport=httpx.MockTransport(handler)
    ).simulate(request)

    assert receipt.status == "failed"
    assert "fixed candidate amounts" in (receipt.error or "")
    assert requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize("configured_recipient", [None, "   ", "not-an-address"])
async def test_simulate_rejects_missing_or_invalid_configured_recipient_before_http(
    configured_recipient: str | None,
):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=SUCCESS)

    receipt = await KeeperHubSimulationClient(
        configured_settings(recipient=configured_recipient),
        transport=httpx.MockTransport(handler),
    ).simulate(execution_request())

    assert receipt.status == "failed"
    assert "configured recipient" in (receipt.error or "")
    assert requests == []


@pytest.mark.asyncio
async def test_simulate_rejects_request_recipient_that_differs_from_configuration():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=SUCCESS)

    receipt = await KeeperHubSimulationClient(
        configured_settings(recipient=OTHER_RECIPIENT),
        transport=httpx.MockTransport(handler),
    ).simulate(execution_request())

    assert receipt.status == "failed"
    assert "configured recipient" in (receipt.error or "")
    assert requests == []


@pytest.mark.asyncio
async def test_simulate_matches_configured_recipient_case_insensitively():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=SUCCESS)

    receipt = await KeeperHubSimulationClient(
        configured_settings(recipient=RECIPIENT[:2] + RECIPIENT[2:].upper()),
        transport=httpx.MockTransport(handler),
    ).simulate(execution_request())

    assert receipt.status == "simulated"
    assert len(requests) == 1


@pytest.mark.asyncio
async def test_simulate_allowlists_and_redacts_rest_response_evidence():
    payload = SUCCESS | {
        "token": "kh_test",
        "simulatedReturnValue": "kh_test",
        "revertReason": "upstream returned kh_test",
        "arbitrary": {"nested": "kh_test"},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    receipt = await KeeperHubSimulationClient(
        configured_settings(), transport=httpx.MockTransport(handler)
    ).simulate(execution_request())
    serialized = json.dumps(receipt.raw)

    assert receipt.status == "simulated"
    assert set(receipt.raw["response"]) == {
        "success",
        "status",
        "from",
        "to",
        "value",
        "gasEstimate",
        "wouldRevert",
        "revertReason",
    }
    assert receipt.raw["response"]["revertReason"] == "upstream returned [REDACTED]"
    assert "kh_test" not in serialized
    assert "Authorization" not in serialized
    assert "token" not in serialized
    assert "simulatedReturnValue" not in serialized
    assert "arbitrary" not in serialized


@pytest.mark.asyncio
async def test_simulate_redacts_normalized_api_key_from_retained_evidence():
    captured: list[httpx.Request] = []
    payload = SUCCESS | {"revertReason": "kh_test"}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json=payload)

    receipt = await KeeperHubSimulationClient(
        configured_settings(api_key=" kh_test "), transport=httpx.MockTransport(handler)
    ).simulate(execution_request())
    serialized = json.dumps(receipt.raw)

    assert receipt.status == "simulated"
    assert captured[0].headers["Authorization"] == "Bearer kh_test"
    assert "kh_test" not in serialized
    assert "Authorization" not in serialized
