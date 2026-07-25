import hashlib
import json
from datetime import datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.models import (
    AgentDecisionRecord,
    AuditEvent,
    KeeperHubExecution,
    LiveSubmissionClaim,
    RiskEvaluationRecord,
)
from app.sanitization import sanitize_payload
from app.schemas import AgentDecision, ExecutionReceipt, RiskEvaluation


def _json(value: Any) -> str:
    return json.dumps(sanitize_payload(value), sort_keys=True, separators=(",", ":"))


class AuditService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def record_decision(
        self, decision: AgentDecision, *, created_at: datetime | None = None
    ) -> AgentDecisionRecord:
        payload = decision.model_dump(mode="json")
        row = AgentDecisionRecord(
            id=decision.id,
            action=decision.action,
            amount=str(decision.amount),
            token=decision.token,
            target=decision.target,
            target_address=decision.target_address,
            chain_id=decision.chain_id,
            reason=decision.reason,
            confidence=decision.confidence,
            requires_execution=decision.requires_execution,
            payload_json=_json(payload),
            **({"created_at": created_at} if created_at is not None else {}),
        )
        self._session.add(row)
        return row

    def get_decision(self, decision_id: str) -> AgentDecision | None:
        row = self._session.get(AgentDecisionRecord, decision_id)
        if row is None:
            return None
        return AgentDecision.model_validate_json(row.payload_json)

    def record_risk(
        self, evaluation: RiskEvaluation, *, created_at: datetime | None = None
    ) -> RiskEvaluationRecord:
        payload = evaluation.model_dump(mode="json")
        row = RiskEvaluationRecord(
            decision_id=evaluation.decision_id,
            allowed=evaluation.allowed,
            checks_json=_json(payload["checks"]),
            blocked_reason=evaluation.blocked_reason,
            payload_json=_json(payload),
            **({"created_at": created_at} if created_at is not None else {}),
        )
        self._session.add(row)
        return row

    def record_execution(
        self,
        receipt: ExecutionReceipt,
        *,
        decision_id: str,
        transport: str,
        tool_name: str,
        tool_schema: dict[str, Any],
        arguments: dict[str, Any],
        created_at: datetime | None = None,
    ) -> KeeperHubExecution:
        if transport not in {"keeperhub_rest", "mcp"}:
            raise ValueError(f"Unsupported KeeperHub transport: {transport}")
        schema_json = _json(tool_schema)
        row = KeeperHubExecution(
            decision_id=decision_id,
            transport=transport,
            tool_name=tool_name,
            tool_schema_hash=hashlib.sha256(schema_json.encode("utf-8")).hexdigest(),
            sanitized_arguments_json=_json(arguments),
            raw_result_json=_json(receipt.raw),
            execution_id=receipt.execution_id,
            transaction_hash=receipt.transaction_hash,
            transaction_link=receipt.transaction_link,
            gas_used_wei=receipt.gas_used_wei,
            status=receipt.status,
            error=receipt.error,
            retryable=receipt.retryable,
            **({"created_at": created_at} if created_at is not None else {}),
        )
        self._session.add(row)
        return row

    def claim_live_submission(self, decision_id: str, idempotency_key: str) -> bool:
        """Atomically and durably prevent a live decision from being submitted twice."""
        result = self._session.execute(
            insert(LiveSubmissionClaim)
            .values(decision_id=decision_id, idempotency_key=idempotency_key)
            .on_conflict_do_nothing()
        )
        self._session.commit()
        return result.rowcount == 1

    def update_execution_state(
        self, execution_id: str, receipt: ExecutionReceipt
    ) -> KeeperHubExecution:
        """Update the newest persisted execution state without recording a new MCP call."""
        row = self._session.scalar(
            select(KeeperHubExecution)
            .where(KeeperHubExecution.execution_id == execution_id)
            .order_by(
                desc(KeeperHubExecution.created_at), desc(KeeperHubExecution.id)
            )
            .limit(1)
        )
        if row is None:
            raise LookupError(f"No KeeperHub execution found for {execution_id}")
        row.status = receipt.status
        row.error = receipt.error
        row.retryable = receipt.retryable
        row.transaction_hash = receipt.transaction_hash
        row.transaction_link = receipt.transaction_link
        row.gas_used_wei = receipt.gas_used_wei
        row.raw_result_json = _json(receipt.raw)
        return row

    def record_event(
        self,
        event_type: str,
        message: str,
        *,
        decision_id: str | None = None,
        payload: dict[str, Any] | None = None,
        created_at: datetime | None = None,
    ) -> AuditEvent:
        row = AuditEvent(
            event_type=event_type,
            message=message,
            decision_id=decision_id,
            payload_json=_json(payload) if payload is not None else None,
            **({"created_at": created_at} if created_at is not None else {}),
        )
        self._session.add(row)
        return row

    def commit(self) -> None:
        """Durably persist the audit transition recorded by the caller."""
        self._session.commit()

    def list_executions(self) -> list[KeeperHubExecution]:
        return list(
            self._session.scalars(
                select(KeeperHubExecution).order_by(
                    desc(KeeperHubExecution.created_at), desc(KeeperHubExecution.id)
                )
            )
        )

    def list_events(self) -> list[AuditEvent]:
        return list(
            self._session.scalars(
                select(AuditEvent).order_by(desc(AuditEvent.created_at), desc(AuditEvent.id))
            )
        )
