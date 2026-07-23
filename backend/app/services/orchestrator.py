"""Risk-gated Route A analysis and MCP execution orchestration."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

from app.config import Settings
from app.schemas import (
    AgentDecision,
    AnalyzeRequest,
    AnalyzeResponse,
    ExecuteAgentRequest,
    ExecuteAgentResponse,
    ExecutionReceipt,
    ExecutionRequest,
    RiskEvaluation,
)


Clock = Callable[[], float]
Sleep = Callable[[float], Awaitable[None]]


class TreasuryOrchestrator:
    """Coordinates a decision, risk evaluation, and the MCP-only Route A flow."""

    def __init__(
        self,
        *,
        portfolio: Any,
        market: Any,
        agent: Any,
        risk: Any,
        audit: Any,
        keeperhub: Any,
        settings: Settings,
        sleep: Sleep = asyncio.sleep,
        clock: Clock | None = None,
    ) -> None:
        self._portfolio = portfolio
        self._market = market
        self._agent = agent
        self._risk = risk
        self._audit = audit
        self._keeperhub = keeperhub
        self._settings = settings
        self._sleep = sleep
        self._clock = clock or time.monotonic
        self._live_locks: dict[str, asyncio.Lock] = {}
        self._submitted_decision_ids: set[str] = set()

    async def analyze(self, request: AnalyzeRequest) -> AnalyzeResponse:
        portfolio = self._portfolio.get_state(request.risk_profile)
        market = self._market.get_snapshot()
        decision = await self._agent.decide(portfolio, market, request.objective)
        risk_preview = self._risk.evaluate(decision, portfolio)

        self._record_decision(decision)
        self._record_event(
            "AGENT_DECISION_CREATED", "Agent decision was created.", decision_id=decision.id
        )
        self._record_risk(risk_preview)
        self._record_event(
            "RISK_CHECK_PASSED" if risk_preview.allowed else "RISK_CHECK_BLOCKED",
            "Risk evaluation passed." if risk_preview.allowed else "Risk evaluation blocked execution.",
            decision_id=decision.id,
        )
        return AnalyzeResponse(decision=decision, risk_preview=risk_preview)

    async def execute(self, request: ExecuteAgentRequest) -> ExecuteAgentResponse:
        analysis = await self.analyze(
            AnalyzeRequest(
                risk_profile="MEDIUM",
                objective="Safely evaluate the approved Sepolia demo treasury route.",
            )
        )
        decision, risk_evaluation = analysis.decision, analysis.risk_preview

        if decision.action == "HOLD" or not decision.requires_execution:
            self._record_event("DECISION_HELD", "Decision requires no execution.", decision_id=decision.id)
            return self._response("held", decision, risk_evaluation)
        if not risk_evaluation.allowed:
            return self._response("blocked", decision, risk_evaluation)

        execution_request = self._execution_request(decision)
        simulation = await self._keeperhub.simulate(execution_request)
        self._record_execution(
            simulation,
            decision,
            tool_name="execute_transfer",
            arguments=execution_request.model_dump(mode="json"),
        )
        if simulation.status == "failed":
            self._record_event(
                "KEEPERHUB_SIMULATION_FAILED",
                "KeeperHub simulation failed.",
                decision_id=decision.id,
            )
            return self._response("failed", decision, risk_evaluation, simulation)
        self._record_event(
            "KEEPERHUB_SIMULATION_PASSED",
            "KeeperHub simulation completed before any live submission.",
            decision_id=decision.id,
        )

        if not self._live_gates_are_open(request):
            return self._response("simulated_only", decision, risk_evaluation, simulation)

        live_receipt = await self._submit_live_once(decision, execution_request, simulation)
        if live_receipt is simulation:
            return self._response("simulated_only", decision, risk_evaluation, simulation)
        if live_receipt.status in {"completed", "failed"}:
            return self._terminal_response(decision, risk_evaluation, live_receipt)
        if live_receipt.execution_id is None:
            return self._response(live_receipt.status, decision, risk_evaluation, live_receipt)
        return await self._poll_until_terminal(decision, risk_evaluation, live_receipt)

    def _execution_request(self, decision: AgentDecision) -> ExecutionRequest:
        return ExecutionRequest(
            kind="transfer",
            chain_id=decision.chain_id,
            token=decision.token,
            amount=decision.amount,
            recipient=decision.target_address,
            idempotency_key=decision.id,
        )

    def _live_gates_are_open(self, request: ExecuteAgentRequest) -> bool:
        return (
            request.mode == "live"
            and request.confirm_live_execution
            and self._settings.keeperhub_live_enabled
        )

    async def _submit_live_once(
        self,
        decision: AgentDecision,
        request: ExecutionRequest,
        simulation: ExecutionReceipt,
    ) -> ExecutionReceipt:
        lock = self._live_locks.setdefault(decision.id, asyncio.Lock())
        async with lock:
            if decision.id in self._submitted_decision_ids:
                self._record_event(
                    "KEEPERHUB_LIVE_DUPLICATE_BLOCKED",
                    "A live submission for this decision already exists.",
                    decision_id=decision.id,
                )
                return simulation
            # Mark before the MCP write: an uncertain write must never be retried automatically.
            self._submitted_decision_ids.add(decision.id)
            receipt = await self._keeperhub.execute(request)
            self._record_execution(
                receipt,
                decision,
                tool_name="execute_transfer",
                arguments=request.model_dump(mode="json"),
            )
            self._record_event(
                "KEEPERHUB_LIVE_SUBMITTED",
                "KeeperHub live execution was submitted.",
                decision_id=decision.id,
            )
            return receipt

    async def _poll_until_terminal(
        self,
        decision: AgentDecision,
        risk_evaluation: RiskEvaluation,
        receipt: ExecutionReceipt,
    ) -> ExecuteAgentResponse:
        deadline = self._clock() + self._settings.keeperhub_poll_timeout_seconds
        last_receipt = receipt
        while last_receipt.status in {"pending", "running"}:
            if self._clock() >= deadline:
                timed_out = last_receipt.model_copy(
                    update={
                        "error": "KeeperHub status polling timed out",
                        "retryable": True,
                    }
                )
                self._record_execution(
                    timed_out,
                    decision,
                    tool_name="get_direct_execution_status",
                    arguments={"execution_id": last_receipt.execution_id},
                )
                self._record_event(
                    "KEEPERHUB_POLLING_TIMED_OUT",
                    "KeeperHub execution remains pending after the polling deadline.",
                    decision_id=decision.id,
                )
                return self._response(timed_out.status, decision, risk_evaluation, timed_out)

            await self._sleep(1.0)
            last_receipt = await self._keeperhub.get_status(last_receipt.execution_id)
            self._record_execution(
                last_receipt,
                decision,
                tool_name="get_direct_execution_status",
                arguments={"execution_id": last_receipt.execution_id},
            )
            if last_receipt.status in {"completed", "failed"}:
                return self._terminal_response(decision, risk_evaluation, last_receipt)

        return self._response(last_receipt.status, decision, risk_evaluation, last_receipt)

    def _terminal_response(
        self,
        decision: AgentDecision,
        risk_evaluation: RiskEvaluation,
        receipt: ExecutionReceipt,
    ) -> ExecuteAgentResponse:
        self._record_event(
            "KEEPERHUB_EXECUTION_CONFIRMED"
            if receipt.status == "completed"
            else "KEEPERHUB_EXECUTION_FAILED",
            "KeeperHub execution completed."
            if receipt.status == "completed"
            else "KeeperHub execution failed.",
            decision_id=decision.id,
        )
        return self._response(receipt.status, decision, risk_evaluation, receipt)

    @staticmethod
    def _response(
        outcome: str,
        decision: AgentDecision,
        risk_evaluation: RiskEvaluation,
        receipt: ExecutionReceipt | None = None,
    ) -> ExecuteAgentResponse:
        return ExecuteAgentResponse(
            outcome=outcome,
            decision=decision,
            risk_evaluation=risk_evaluation,
            execution_receipt=receipt,
        )

    def _record_decision(self, decision: AgentDecision) -> None:
        self._audit.record_decision(decision)
        self._persist()

    def _record_risk(self, evaluation: RiskEvaluation) -> None:
        self._audit.record_risk(evaluation)
        self._persist()

    def _record_execution(
        self,
        receipt: ExecutionReceipt,
        decision: AgentDecision,
        *,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> None:
        self._audit.record_execution(
            receipt,
            decision_id=decision.id,
            tool_name=tool_name,
            tool_schema={},
            arguments=arguments,
        )
        self._persist()

    def _record_event(self, event_type: str, message: str, *, decision_id: str) -> None:
        self._audit.record_event(event_type, message, decision_id=decision_id)
        self._persist()

    def _persist(self) -> None:
        session = getattr(self._audit, "_session", None)
        if session is not None:
            session.commit()
