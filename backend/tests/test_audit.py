from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.database import init_database, make_engine
from app.models import SchemaVersion
from app.schemas import AgentDecision, ExecutionReceipt, RiskCheck, RiskEvaluation
from app.services.audit import AuditService


def dt(offset: int) -> datetime:
    return datetime(2026, 7, 23, tzinfo=timezone.utc) + timedelta(seconds=offset)


@pytest.fixture
def session():
    engine = make_engine("sqlite://")
    init_database(engine)
    with Session(engine) as db_session:
        yield db_session


def decision() -> AgentDecision:
    return AgentDecision(
        id="decision-1",
        action="TRANSFER",
        amount="0.0001",
        token="ETH",
        target="demo-recipient",
        target_address="0x1111111111111111111111111111111111111111",
        chain_id=11155111,
        reason="Safe demo transfer.",
        confidence=0.75,
        requires_execution=True,
    )


def test_schema_version_is_initialized_idempotently():
    engine = make_engine("sqlite://")
    init_database(engine)
    init_database(engine)

    with Session(engine) as session:
        assert session.scalar(select(SchemaVersion.version)) == 1
        assert session.scalars(select(SchemaVersion)).all().__len__() == 1
    assert set(inspect(engine).get_table_names()) == {
        "agent_decisions",
        "audit_events",
        "keeperhub_executions",
        "risk_evaluations",
        "schema_versions",
    }


def test_audit_events_are_listed_newest_first(session):
    service = AuditService(session)
    service.record_event("AGENT_DECISION_CREATED", "first", created_at=dt(1))
    service.record_event("RISK_CHECK_PASSED", "second", created_at=dt(2))
    session.commit()

    events = service.list_events()
    assert [event.message for event in events] == ["second", "first"]
    assert events[0].created_at.tzinfo is not None


def test_typed_decision_and_risk_are_serialized_for_audit(session):
    service = AuditService(session)
    service.record_decision(decision(), created_at=dt(1))
    service.record_risk(
        RiskEvaluation(
            decision_id="decision-1",
            allowed=True,
            checks=[RiskCheck(name="positive_amount", passed=True, detail="positive")],
        ),
        created_at=dt(2),
    )
    session.commit()

    events = service.list_events()
    assert events == []
    assert session.execute(select(SchemaVersion)).scalar_one().version == 1


def test_mcp_evidence_is_persisted_without_authorization_header(session):
    service = AuditService(session)
    service.record_execution(
        ExecutionReceipt(execution_id="exec-1", status="completed", raw={}),
        decision_id="decision-1",
        tool_name="execute_transfer",
        tool_schema={"type": "object"},
        arguments={"Authorization": "Bearer never-store", "amount": "0.0001"},
        created_at=dt(1),
    )
    session.commit()

    row = service.list_executions()[0]
    assert row.transport == "mcp"
    assert row.tool_schema_hash
    assert "Authorization" not in row.sanitized_arguments_json
    assert "never-store" not in row.sanitized_arguments_json


def test_execution_evidence_omits_nested_sensitive_key_variants_but_keeps_asset_token(
    session,
):
    sensitive_values = {
        "x-api-key": "api-key-value",
        "keeperhub_api_key": "keeperhub-key-value",
        "authorization_header": "authorization-value",
        "access_token": "access-value",
        "refresh-token": "refresh-value",
        "client_secret": "client-secret-value",
        "private_key": "private-key-value",
        "seed_phrase": "seed-phrase-value",
        "BeArEr-ToKeN": "bearer-value",
        "auth_token": "auth-token-value",
        "api_token": "api-token-value",
        "session-token": "session-token-value",
        "idToken": "id-token-value",
        "bearer_token": "bearer-token-value",
        "client_credentials": "client-credentials-value",
        "credential": "credential-value",
        "authHeader": "auth-header-value",
    }
    service = AuditService(session)
    service.record_execution(
        ExecutionReceipt(
            status="completed",
            raw={"nested": [sensitive_values, {"token": "ETH"}]},
        ),
        decision_id="decision-1",
        tool_name="execute_transfer",
        tool_schema={"type": "object"},
        arguments={
            "request": sensitive_values,
            "asset": {"token": "ETH", "tokenAddress": "0xasset"},
        },
    )
    session.commit()

    row = service.list_executions()[0]
    for key, value in sensitive_values.items():
        assert key not in row.sanitized_arguments_json
        assert key not in row.raw_result_json
        assert value not in row.sanitized_arguments_json
        assert value not in row.raw_result_json
    assert '"token":"ETH"' in row.sanitized_arguments_json
    assert '"token":"ETH"' in row.raw_result_json
    assert '"tokenAddress":"0xasset"' in row.sanitized_arguments_json
