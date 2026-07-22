import hashlib
import json
from datetime import datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.models import AgentDecisionRecord, AuditEvent, KeeperHubExecution, RiskEvaluationRecord
from app.schemas import AgentDecision, ExecutionReceipt, RiskEvaluation


_SENSITIVE_KEY_MARKERS = (
    "authorization",
    "authheader",
    "apikey",
    "credential",
    "password",
    "secret",
    "privatekey",
    "seedphrase",
)


def _is_sensitive_key(key: object) -> bool:
    if not isinstance(key, str):
        return False
    normalized = "".join(character for character in key.lower() if character.isalnum())
    if normalized == "token":
        return False
    if normalized.endswith("token"):
        return True
    return any(marker in normalized for marker in _SENSITIVE_KEY_MARKERS)


def _safe_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _safe_value(item)
            for key, item in value.items()
            if not _is_sensitive_key(key)
        }
    if isinstance(value, list):
        return [_safe_value(item) for item in value]
    return value


def _json(value: Any) -> str:
    return json.dumps(_safe_value(value), sort_keys=True, separators=(",", ":"))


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
        tool_name: str,
        tool_schema: dict[str, Any],
        arguments: dict[str, Any],
        created_at: datetime | None = None,
    ) -> KeeperHubExecution:
        schema_json = _json(tool_schema)
        row = KeeperHubExecution(
            decision_id=decision_id,
            transport="mcp",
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
            **({"created_at": created_at} if created_at is not None else {}),
        )
        self._session.add(row)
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
