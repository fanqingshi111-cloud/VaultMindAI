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
    CandidateAnalysis,
    ExecuteAgentRequest,
    ExecuteAgentResponse,
    ExecutionReceipt,
    ExecutionRequest,
    RiskCheck,
    RiskEvaluation,
)


Clock = Callable[[], float]
Sleep = Callable[[float], Awaitable[None]]

_CANDIDATE_PRESENTATION = {
    "conservative-candidate": (
        "conservative",
        "Conservative transfer",
        "Preserves more available treasury balance with the smallest approved transfer.",
    ),
    "growth-candidate": (
        "growth",
        "Growth transfer",
        "Uses the larger approved allocation when the objective prioritizes impact.",
    ),
}


class ConfirmedDecisionUnavailable(RuntimeError):
    """Raised when a live request does not reference an audited decision."""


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
        simulator: Any,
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
        self._simulator = simulator
        self._keeperhub = keeperhub
        self._settings = settings
        self._sleep = sleep
        self._clock = clock or time.monotonic
        self._live_locks: dict[str, asyncio.Lock] = {}

    async def analyze(self, request: AnalyzeRequest) -> AnalyzeResponse:
        portfolio = self._portfolio.get_state(request.risk_profile)
        market = self._market.get_snapshot()
        self._record_event(
            "MARKET_SNAPSHOT_RECORDED",
            "Market snapshot was recorded for this analysis.",
            decision_id=None,
        )
        decision = await self._agent.decide(portfolio, market, request.objective)
        candidate_factory = getattr(self._agent, "candidate_decisions", None)
        candidate_decisions = (
            list(candidate_factory(decision)) if callable(candidate_factory) else []
        )
        candidates: list[CandidateAnalysis] = []
        candidate_risks: dict[str, RiskEvaluation] = {}
        for candidate in candidate_decisions:
            presentation = _CANDIDATE_PRESENTATION.get(candidate.target)
            if presentation is None:
                continue
            risk = self._enforce_action_allowlist(
                candidate, self._risk.evaluate(candidate, portfolio)
            )
            candidate_risks[candidate.id] = risk
            self._record_decision(candidate)
            self._record_risk(risk)
            self._record_event(
                "CANDIDATE_DECISION_CREATED",
                "A fixed Sepolia transaction candidate was created.",
                decision_id=candidate.id,
            )
            self._record_event(
                "RISK_CHECK_PASSED" if risk.allowed else "RISK_CHECK_BLOCKED",
                "Risk evaluation passed."
                if risk.allowed
                else "Risk evaluation blocked execution.",
                decision_id=candidate.id,
            )
            candidate_id, label, thesis = presentation
            candidates.append(
                CandidateAnalysis(
                    candidate_id=candidate_id,
                    label=label,
                    thesis=thesis,
                    recommended=candidate.id == decision.id,
                    decision=candidate,
                    risk_preview=risk,
                )
            )

        risk_preview = candidate_risks.get(decision.id)
        if risk_preview is None:
            risk_preview = self._enforce_action_allowlist(
                decision, self._risk.evaluate(decision, portfolio)
            )
            self._record_decision(decision)
            self._record_risk(risk_preview)
            self._record_event(
                "RISK_CHECK_PASSED"
                if risk_preview.allowed
                else "RISK_CHECK_BLOCKED",
                "Risk evaluation passed."
                if risk_preview.allowed
                else "Risk evaluation blocked execution.",
                decision_id=decision.id,
            )

        self._record_event(
            "AGENT_DECISION_CREATED", "Agent decision was created.", decision_id=decision.id
        )
        if candidates:
            self._record_event(
                "TRANSACTION_CANDIDATES_CREATED",
                "Two fixed Sepolia ETH candidates were prepared for human selection.",
                decision_id=decision.id,
            )
        provider_name = getattr(self._agent, "provider_name", "injected")
        provider_model = getattr(self._agent, "model", None)
        is_llm = provider_name not in {"deterministic", "injected"}
        self._record_event(
            (
                "LLM_DECISION_CREATED"
                if is_llm
                else "DETERMINISTIC_DECISION_CREATED"
                if provider_name == "deterministic"
                else "INJECTED_DECISION_CREATED"
            ),
            (
                (
                    f"{provider_name} model {provider_model or 'unknown'} "
                    "created the decision."
                )
                if is_llm
                else "The deterministic safety fallback created the decision."
                if provider_name == "deterministic"
                else "An injected decision provider created the decision."
            ),
            decision_id=decision.id,
        )
        return AnalyzeResponse(
            decision=decision,
            risk_preview=risk_preview,
            candidates=candidates,
        )

    async def execute(self, request: ExecuteAgentRequest) -> ExecuteAgentResponse:
        if (
            request.mode == "live"
            and request.confirm_live_execution
            and request.confirmed_decision_id is None
        ):
            raise ConfirmedDecisionUnavailable("Confirmed decision is unavailable")
        if request.confirmed_decision_id is not None:
            decision = self._audit.get_decision(request.confirmed_decision_id)
            if decision is None:
                raise ConfirmedDecisionUnavailable("Confirmed decision is unavailable")
            portfolio = self._portfolio.get_state("MEDIUM")
            risk_evaluation = self._enforce_action_allowlist(
                decision, self._risk.evaluate(decision, portfolio)
            )
            self._record_event(
                "CONFIRMED_DECISION_LOADED",
                "The previously audited decision was loaded for execution.",
                decision_id=decision.id,
            )
            if request.mode == "simulate" and decision.target in _CANDIDATE_PRESENTATION:
                self._record_event(
                    "HUMAN_CANDIDATE_SELECTED",
                    "The operator selected a fixed candidate for simulation.",
                    decision_id=decision.id,
                )
            self._record_risk(risk_evaluation)
            self._record_event(
                "RISK_CHECK_PASSED" if risk_evaluation.allowed else "RISK_CHECK_BLOCKED",
                "Risk evaluation passed." if risk_evaluation.allowed else "Risk evaluation blocked execution.",
                decision_id=decision.id,
            )
        else:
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
        simulation_schema = self._simulator.contract_schema
        self._record_event(
            "KEEPERHUB_REST_SIMULATION_STARTED",
            "KeeperHub REST dry-run is starting.",
            decision_id=decision.id,
        )
        simulation = await self._simulator.simulate(execution_request)
        self._record_execution(
            simulation,
            decision,
            expected_transport="keeperhub_rest",
            expected_operation="execute_transfer_simulation",
            tool_schema=simulation_schema,
        )
        if simulation.status != "simulated":
            self._record_event(
                "KEEPERHUB_REST_SIMULATION_FAILED",
                "KeeperHub REST dry-run failed.",
                decision_id=decision.id,
            )
            return self._response("failed", decision, risk_evaluation, simulation)
        if simulation.gas_estimate is None:
            failed = simulation.model_copy(
                update={
                    "status": "failed",
                    "error": "KeeperHub REST simulation is incomplete",
                }
            )
            self._record_event(
                "KEEPERHUB_REST_SIMULATION_FAILED",
                "KeeperHub REST dry-run did not provide a gas estimate.",
                decision_id=decision.id,
            )
            return self._response("failed", decision, risk_evaluation, failed)
        self._record_event(
            "KEEPERHUB_REST_SIMULATION_PASSED",
            "KeeperHub REST dry-run completed before any live submission.",
            decision_id=decision.id,
        )

        if not self._live_gates_are_open(request):
            return self._response("simulated_only", decision, risk_evaluation, simulation)

        try:
            sender = await self._keeperhub.resolve_live_sender()
        except Exception:
            sender = None
        if (
            sender is None
            or not sender.approved
            or simulation.sender_address is None
            or sender.address is None
            or sender.address.lower() != simulation.sender_address.lower()
        ):
            failed = simulation.model_copy(
                update={
                    "status": "failed",
                    "error": "KeeperHub live sender preflight failed",
                }
            )
            self._record_event(
                "KEEPERHUB_SENDER_PREFLIGHT_BLOCKED",
                "KeeperHub sender preflight blocked live execution.",
                decision_id=decision.id,
            )
            return self._response("failed", decision, risk_evaluation, failed)
        self._record_event(
            "KEEPERHUB_SENDER_PREFLIGHT_PASSED",
            "KeeperHub sender preflight approved live execution.",
            decision_id=decision.id,
        )
        try:
            transfer_schema = self._keeperhub.get_tool_schema("execute_transfer")
        except ValueError:
            failed = simulation.model_copy(
                update={
                    "status": "failed",
                    "error": "KeeperHub execution schema is unavailable",
                }
            )
            self._record_event(
                "KEEPERHUB_LIVE_SCHEMA_UNAVAILABLE",
                "KeeperHub live execution schema is unavailable.",
                decision_id=decision.id,
            )
            return self._response("failed", decision, risk_evaluation, failed)
        live_receipt = await self._submit_live_once(
            decision, execution_request, simulation, transfer_schema
        )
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
            self._live_submission_requested(request)
            and request.confirmed_decision_id is not None
        )

    def _live_submission_requested(self, request: ExecuteAgentRequest) -> bool:
        return (
            request.mode == "live"
            and request.confirm_live_execution
            and self._settings.keeperhub_live_enabled
        )

    @staticmethod
    def _enforce_action_allowlist(
        decision: AgentDecision, evaluation: RiskEvaluation
    ) -> RiskEvaluation:
        if not decision.requires_execution or decision.action == "TRANSFER":
            return evaluation
        checks = [
            *evaluation.checks,
            RiskCheck(
                name="action_allowlist",
                passed=False,
                detail="Only Route A TRANSFER decisions may execute.",
            ),
        ]
        failed_names = [check.name for check in checks if not check.passed]
        return RiskEvaluation(
            decision_id=decision.id,
            allowed=False,
            checks=checks,
            blocked_reason=f"Failed risk checks: {', '.join(failed_names)}",
        )

    async def _submit_live_once(
        self,
        decision: AgentDecision,
        request: ExecutionRequest,
        simulation: ExecutionReceipt,
        transfer_schema: dict[str, Any],
    ) -> ExecutionReceipt:
        lock = self._live_locks.setdefault(decision.id, asyncio.Lock())
        async with lock:
            if not self._audit.claim_live_submission(decision.id, request.idempotency_key):
                self._record_event(
                    "KEEPERHUB_LIVE_DUPLICATE_BLOCKED",
                    "A live submission for this decision already exists.",
                    decision_id=decision.id,
                )
                return ExecutionReceipt(
                    status="unknown",
                    error=(
                        "Live submission already claimed for this decision. "
                        "Check Audit and Sepolia before creating a new decision."
                    ),
                    retryable=False,
                )
            receipt = await self._keeperhub.execute(request)
            self._record_execution(
                receipt,
                decision,
                expected_transport="mcp",
                expected_operation="execute_transfer",
                tool_schema=transfer_schema,
            )
            self._record_event(
                (
                    "KEEPERHUB_SUBMISSION_OUTCOME_UNKNOWN"
                    if receipt.status == "unknown"
                    else "KEEPERHUB_EXECUTION_SUBMITTED"
                ),
                (
                    "KeeperHub submission may have been broadcast; the response is unknown."
                    if receipt.status == "unknown"
                    else "KeeperHub live execution was submitted."
                ),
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
        execution_id = receipt.execution_id
        if execution_id is None:
            return self._response(receipt.status, decision, risk_evaluation, receipt)
        try:
            status_schema = self._keeperhub.get_tool_schema("get_direct_execution_status")
        except ValueError:
            return self._stop_monitoring(
                decision,
                risk_evaluation,
                last_receipt,
                event_type="KEEPERHUB_MONITORING_STOPPED",
                error="KeeperHub status monitoring is unavailable",
            )
        while last_receipt.status in {"pending", "running", "unknown"}:
            if self._clock() >= deadline:
                return self._stop_monitoring(
                    decision,
                    risk_evaluation,
                    last_receipt,
                    event_type="KEEPERHUB_POLLING_TIMED_OUT",
                    error="KeeperHub status polling timed out",
                )

            await self._sleep(1.0)
            if self._clock() >= deadline:
                return self._stop_monitoring(
                    decision,
                    risk_evaluation,
                    last_receipt,
                    event_type="KEEPERHUB_POLLING_TIMED_OUT",
                    error="KeeperHub status polling timed out",
                )
            last_receipt = await self._keeperhub.get_status(execution_id)
            if last_receipt.execution_id is None:
                last_receipt = last_receipt.model_copy(update={"execution_id": execution_id})
            self._record_execution(
                last_receipt,
                decision,
                expected_transport="mcp",
                expected_operation="get_direct_execution_status",
                tool_schema=status_schema,
            )
            if last_receipt.status in {"completed", "failed"}:
                return self._terminal_response(decision, risk_evaluation, last_receipt)

        return self._response(last_receipt.status, decision, risk_evaluation, last_receipt)

    def _stop_monitoring(
        self,
        decision: AgentDecision,
        risk_evaluation: RiskEvaluation,
        receipt: ExecutionReceipt,
        *,
        event_type: str,
        error: str,
    ) -> ExecuteAgentResponse:
        stopped = receipt.model_copy(update={"error": error, "retryable": True})
        if stopped.execution_id is None:
            raise LookupError("Cannot update monitoring state without an execution ID")
        self._audit.update_execution_state(stopped.execution_id, stopped)
        self._persist()
        self._record_event(
            event_type,
            "KeeperHub monitoring stopped without a terminal chain result.",
            decision_id=decision.id,
        )
        return self._response(stopped.status, decision, risk_evaluation, stopped)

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
        expected_transport: str,
        expected_operation: str,
        tool_schema: dict[str, Any],
    ) -> None:
        invocation = receipt.raw.get("invocation")
        if (
            not isinstance(invocation, dict)
            or set(invocation) != {"transport", "operation", "arguments"}
            or invocation.get("transport") != expected_transport
            or invocation.get("operation") != expected_operation
            or not isinstance(invocation.get("arguments"), dict)
        ):
            return
        self._audit.record_execution(
            receipt,
            decision_id=decision.id,
            transport=invocation["transport"],
            tool_name=invocation["operation"],
            tool_schema=tool_schema,
            arguments=invocation["arguments"],
        )
        self._persist()

    def _record_event(
        self, event_type: str, message: str, *, decision_id: str | None
    ) -> None:
        self._audit.record_event(event_type, message, decision_id=decision_id)
        self._persist()

    def _persist(self) -> None:
        self._audit.commit()
