from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.database import init_database, make_engine
from app.models import KeeperHubExecution, SchemaVersion
from app.schemas import AgentDecision, ExecutionReceipt, RiskCheck, RiskEvaluation
from app.services.audit import AuditService
from app.services.simulation import REST_SIMULATION_CONTRACT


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
        assert session.scalar(select(SchemaVersion.version)) == 3
        assert session.scalars(select(SchemaVersion)).all().__len__() == 1
    assert set(inspect(engine).get_table_names()) == {
        "agent_decisions",
        "audit_events",
        "keeperhub_executions",
        "live_submission_claims",
        "risk_evaluations",
        "schema_versions",
    }


def test_v1_sqlite_database_migrates_retryable_column_and_preserves_execution():
    engine = make_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE schema_versions (version INTEGER NOT NULL PRIMARY KEY, created_at DATETIME)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE keeperhub_executions ("
            "id INTEGER NOT NULL PRIMARY KEY, decision_id VARCHAR(128) NOT NULL, "
            "transport VARCHAR(32) NOT NULL, tool_name VARCHAR(128) NOT NULL, "
            "tool_schema_hash VARCHAR(128) NOT NULL, sanitized_arguments_json TEXT NOT NULL, "
            "raw_result_json TEXT NOT NULL, execution_id VARCHAR(256), "
            "transaction_hash VARCHAR(256), transaction_link TEXT, gas_used_wei VARCHAR(128), "
            "status VARCHAR(32) NOT NULL, error TEXT, created_at DATETIME)"
        )
        connection.exec_driver_sql("INSERT INTO schema_versions (version) VALUES (1)")
        connection.exec_driver_sql(
            "INSERT INTO keeperhub_executions "
            "(id, decision_id, transport, tool_name, tool_schema_hash, sanitized_arguments_json, "
            "raw_result_json, execution_id, status) VALUES "
            "(1, 'decision-1', 'mcp', 'execute_transfer', 'hash', '{}', '{}', 'exec-1', 'pending')"
        )

    init_database(engine)
    init_database(engine)

    retryable_column = next(
        column
        for column in inspect(engine).get_columns("keeperhub_executions")
        if column["name"] == "retryable"
    )
    assert retryable_column["nullable"] is False
    assert str(retryable_column["default"]).strip("()") in {"0", "false", "False"}
    with Session(engine) as session:
        assert session.scalar(select(SchemaVersion.version)) == 3
        assert session.scalars(select(SchemaVersion)).all().__len__() == 1
        row = session.get(KeeperHubExecution, 1)
        assert row is not None
        assert row.execution_id == "exec-1"
        assert row.status == "pending"
        assert row.retryable is False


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
    approved = decision()
    service.record_decision(approved, created_at=dt(1))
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
    assert service.get_decision(approved.id) == approved
    assert service.get_decision("missing") is None
    assert session.execute(select(SchemaVersion)).scalar_one().version == 3


def test_live_submission_claim_is_atomic_and_persistent(session):
    service = AuditService(session)
    approved = decision()
    service.record_decision(approved)
    service.commit()

    assert service.claim_live_submission(approved.id, approved.id) is True
    assert service.claim_live_submission(approved.id, approved.id) is False

    restarted = AuditService(session)
    assert restarted.claim_live_submission(approved.id, approved.id) is False


def test_existing_mcp_submission_is_backfilled_as_a_live_claim():
    engine = make_engine("sqlite://")
    init_database(engine)
    with Session(engine) as session:
        service = AuditService(session)
        approved = decision()
        service.record_decision(approved)
        service.record_execution(
            ExecutionReceipt(status="unknown"),
            decision_id=approved.id,
            transport="mcp",
            tool_name="execute_transfer",
            tool_schema={"type": "object"},
            arguments={"idempotency_key": approved.id},
        )
        service.commit()

    init_database(engine)

    with Session(engine) as session:
        service = AuditService(session)
        assert service.claim_live_submission("decision-1", "decision-1") is False


def test_mcp_evidence_is_persisted_without_authorization_header(session):
    service = AuditService(session)
    service.record_execution(
        ExecutionReceipt(execution_id="exec-1", status="completed", raw={}),
        decision_id="decision-1",
        transport="mcp",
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


def test_rest_simulation_evidence_is_persisted_without_credentials(session):
    service = AuditService(session)
    row = service.record_execution(
        ExecutionReceipt(
            status="simulated",
            raw={"Authorization": "Bearer kh_secret"},
        ),
        decision_id="dec-1",
        transport="keeperhub_rest",
        tool_name="execute_transfer_simulation",
        tool_schema=REST_SIMULATION_CONTRACT,
        arguments={
            "chainId": "11155111",
            "recipientAddress": "0x1111111111111111111111111111111111111111",
            "amount": "0.0001",
            "simulate": True,
        },
    )
    session.commit()

    assert row.transport == "keeperhub_rest"
    assert row.tool_name == "execute_transfer_simulation"
    assert "Authorization" not in row.sanitized_arguments_json
    assert "kh_" not in row.raw_result_json


def test_update_execution_state_updates_latest_matching_execution_and_persists_retryable(session):
    service = AuditService(session)
    service.record_execution(
        ExecutionReceipt(execution_id="exec-1", status="pending", raw={"first": True}),
        decision_id="decision-1",
        transport="mcp",
        tool_name="execute_transfer",
        tool_schema={"type": "object"},
        arguments={"simulate": False},
        created_at=dt(1),
    )
    service.record_execution(
        ExecutionReceipt(execution_id="exec-1", status="running", raw={"second": True}),
        decision_id="decision-1",
        transport="mcp",
        tool_name="get_direct_execution_status",
        tool_schema={"type": "object"},
        arguments={"executionId": "exec-1"},
        created_at=dt(2),
    )
    service.commit()

    updated = service.update_execution_state(
        "exec-1",
        ExecutionReceipt(
            execution_id="exec-1",
            status="running",
            error="KeeperHub status polling timed out",
            retryable=True,
            raw={"second": True},
        ),
    )
    service.commit()

    rows = service.list_executions()
    assert updated.id == rows[0].id
    assert rows[0].status == "running"
    assert rows[0].error == "KeeperHub status polling timed out"
    assert rows[0].retryable is True
    assert rows[0].raw_result_json == '{"second":true}'
    assert rows[1].status == "pending"


def test_update_execution_state_rejects_missing_execution(session):
    with pytest.raises(LookupError, match="No KeeperHub execution found"):
        AuditService(session).update_execution_state(
            "missing", ExecutionReceipt(execution_id="missing", status="pending")
        )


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
        transport="mcp",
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
