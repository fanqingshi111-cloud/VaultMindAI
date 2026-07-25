"""FastAPI boundary for the VaultMind MCP-only treasury workflow."""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
import json
import re
from typing import Any, Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import init_database, make_engine
from app.models import AuditEvent, KeeperHubExecution
from app.schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    ExecuteAgentRequest,
    ExecuteAgentResponse,
    MarketSnapshot,
    PortfolioState,
)
from app.services.agent import (
    AgentService,
    CompatibleChatDecisionProvider,
    DecisionGenerationError,
    OpenAIResponsesDecisionProvider,
)
from app.services.audit import AuditService
from app.services.keeperhub import REQUIRED_TOOLS, KeeperHubAdapter
from app.services.market import MarketService
from app.services.mcp_client import McpSessionFactory
from app.services.orchestrator import ConfirmedDecisionUnavailable, TreasuryOrchestrator
from app.services.portfolio import PortfolioService
from app.services.risk import RiskEngine
from app.services.simulation import (
    REST_SIMULATION_PUBLIC_ENDPOINT,
    KeeperHubSimulationClient,
    RestSimulationEndpoint,
)


class McpReadinessResponse(BaseModel):
    required_tools: list[str]
    ready: bool
    missing_tools: list[str] = []
    error: str | None = None


class SimulationReadinessResponse(BaseModel):
    transport: Literal["keeperhub_rest"] = "keeperhub_rest"
    configured: bool
    endpoint: RestSimulationEndpoint = REST_SIMULATION_PUBLIC_ENDPOINT


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    simulation: SimulationReadinessResponse
    mcp: McpReadinessResponse
    live_enabled: bool
    decision_provider: str
    decision_model: str | None = None


class ExecutionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    decision_id: str
    transport: str
    tool_name: str
    tool_schema_hash: str
    execution_id: str | None
    transaction_hash: str | None
    transaction_link: str | None
    gas_used_wei: str | None
    gas_estimate: str | None = None
    sender_address: str | None = None
    status: str
    error: str | None
    retryable: bool
    created_at: datetime


class AuditEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_type: str
    message: str
    decision_id: str | None
    correlation_id: str | None
    created_at: datetime


class ErrorResponse(BaseModel):
    detail: str
    correlation_id: str | None = None


@dataclass
class ApiDependencies:
    """Optional test seams; production construction always uses the MCP adapter."""

    engine: Engine | None = None
    portfolio: Any | None = None
    market: Any | None = None
    agent: Any | None = None
    risk: Any | None = None
    simulator: Any | None = None
    keeperhub: Any | None = None


@dataclass
class _Runtime:
    session: Session
    portfolio: Any
    market: Any
    agent: Any
    audit: AuditService
    simulator: Any
    keeperhub: Any
    orchestrator: TreasuryOrchestrator


def _mcp_readiness(keeperhub: Any) -> McpReadinessResponse:
    capabilities = getattr(keeperhub, "capabilities", None)
    ready = bool(getattr(keeperhub, "is_ready", False))
    missing_tools = list(getattr(capabilities, "missing_tools", ()) or ())
    error = getattr(capabilities, "error", None)
    return McpReadinessResponse(
        required_tools=list(REQUIRED_TOOLS),
        ready=ready,
        missing_tools=missing_tools,
        error=error if isinstance(error, str) else None,
    )


def _simulation_readiness(simulator: Any) -> SimulationReadinessResponse:
    return SimulationReadinessResponse(
        configured=bool(getattr(simulator, "is_configured", False))
    )


def _simulation_evidence(execution: KeeperHubExecution) -> tuple[str | None, str | None]:
    """Expose only normalized REST simulation values from sanitized evidence."""
    if execution.transport != "keeperhub_rest":
        return None, None
    try:
        raw = json.loads(execution.raw_result_json)
    except (TypeError, json.JSONDecodeError):
        return None, None
    if not isinstance(raw, dict) or not isinstance(raw.get("response"), dict):
        return None, None
    response = raw["response"]
    gas_estimate = response.get("gasEstimate")
    sender_address = response.get("from")
    normalized_gas = (
        gas_estimate
        if isinstance(gas_estimate, str) and gas_estimate.isdigit() and int(gas_estimate) > 0
        else None
    )
    normalized_sender = (
        sender_address
        if isinstance(sender_address, str)
        and re.fullmatch(r"0x[0-9a-fA-F]{40}", sender_address)
        else None
    )
    return normalized_gas, normalized_sender


def _execution_response(execution: KeeperHubExecution) -> ExecutionResponse:
    gas_estimate, sender_address = _simulation_evidence(execution)
    return ExecutionResponse.model_validate(execution).model_copy(
        update={"gas_estimate": gas_estimate, "sender_address": sender_address}
    )


def _correlation_id(payload_json: str | None) -> str | None:
    """Read only the correlation ID from already-sanitized audit evidence."""
    if not payload_json:
        return None
    try:
        payload = json.loads(payload_json)
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    correlation_id = payload.get("correlation_id")
    return correlation_id if isinstance(correlation_id, str) else None


def _audit_event_response(event: AuditEvent) -> AuditEventResponse:
    return AuditEventResponse(
        id=event.id,
        event_type=event.event_type,
        message=event.message,
        decision_id=event.decision_id,
        correlation_id=_correlation_id(event.payload_json),
        created_at=event.created_at,
    )


def _configure_cors(app: FastAPI, settings: Settings) -> None:
    if settings.environment != "development" or settings.frontend_origin is None:
        return
    origin = str(settings.frontend_origin).rstrip("/")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin],
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )


def create_app(settings: Settings, dependencies: ApiDependencies | None = None) -> FastAPI:
    """Create a process-local API with SQLite initialized in its lifespan."""

    dependencies = dependencies or ApiDependencies()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = dependencies.engine or make_engine(settings.database_url)
        init_database(engine)
        session = Session(engine)
        audit = AuditService(session)
        portfolio = dependencies.portfolio or PortfolioService()
        market = dependencies.market or MarketService()
        llm_client: AsyncOpenAI | None = None
        if dependencies.agent is not None:
            agent = dependencies.agent
        else:
            secret = settings.llm_api_key
            api_key = secret.get_secret_value().strip() if secret is not None else ""
            provider = None
            if api_key:
                llm_client = AsyncOpenAI(
                    api_key=api_key,
                    base_url=str(settings.llm_base_url).rstrip("/"),
                )
                provider = (
                    OpenAIResponsesDecisionProvider(
                        llm_client,
                        recipient_address=settings.demo_recipient_address,
                        model=settings.llm_model,
                        provider_name=settings.llm_provider,
                        reasoning_effort=settings.llm_reasoning_effort,
                    )
                    if settings.llm_api_style == "responses"
                    else CompatibleChatDecisionProvider(
                        llm_client,
                        recipient_address=settings.demo_recipient_address,
                        model=settings.llm_model,
                        provider_name=settings.llm_provider,
                    )
                )
            agent = AgentService(
                provider=provider,
                recipient_address=settings.demo_recipient_address,
            )
        risk = dependencies.risk or RiskEngine(settings)
        simulator = dependencies.simulator or KeeperHubSimulationClient(settings)
        keeperhub = dependencies.keeperhub or KeeperHubAdapter(McpSessionFactory(settings))
        discover = getattr(keeperhub, "discover", None)
        if callable(discover):
            await discover()
        orchestrator = TreasuryOrchestrator(
            portfolio=portfolio,
            market=market,
            agent=agent,
            risk=risk,
            audit=audit,
            simulator=simulator,
            keeperhub=keeperhub,
            settings=settings,
        )
        app.state.runtime = _Runtime(
            session=session,
            portfolio=portfolio,
            market=market,
            agent=agent,
            audit=audit,
            simulator=simulator,
            keeperhub=keeperhub,
            orchestrator=orchestrator,
        )
        try:
            yield
        finally:
            session.close()
            if llm_client is not None:
                await llm_client.close()
            if dependencies.engine is None:
                engine.dispose()

    app = FastAPI(title="VaultMind API", version="0.1.0", lifespan=lifespan)
    _configure_cors(app, settings)

    @app.exception_handler(Exception)
    async def internal_error_handler(request: Request, exc: Exception) -> JSONResponse:
        correlation_id = str(uuid4())
        runtime = getattr(request.app.state, "runtime", None)
        if runtime is not None:
            try:
                runtime.audit.record_event(
                    "HTTP_INTERNAL_ERROR",
                    "An internal API error occurred.",
                    payload={"correlation_id": correlation_id},
                )
                runtime.audit.commit()
            except Exception:
                pass
        return JSONResponse(
            status_code=500,
            content=ErrorResponse(
                detail="Internal server error", correlation_id=correlation_id
            ).model_dump(),
        )

    def runtime(request: Request) -> _Runtime:
        return request.app.state.runtime

    @app.get("/health", response_model=HealthResponse)
    async def health(request: Request) -> HealthResponse:
        current = runtime(request)
        return HealthResponse(
            simulation=_simulation_readiness(current.simulator),
            mcp=_mcp_readiness(current.keeperhub),
            live_enabled=settings.keeperhub_live_enabled,
            decision_provider=getattr(current.agent, "provider_name", "injected"),
            decision_model=getattr(current.agent, "model", None),
        )

    @app.get("/portfolio", response_model=PortfolioState)
    async def portfolio(request: Request) -> PortfolioState:
        return runtime(request).portfolio.get_state("MEDIUM")

    @app.get("/market", response_model=MarketSnapshot)
    async def market(request: Request) -> MarketSnapshot:
        return runtime(request).market.get_snapshot()

    @app.post("/agent/analyze", response_model=AnalyzeResponse)
    async def analyze(body: AnalyzeRequest, request: Request) -> AnalyzeResponse:
        try:
            return await runtime(request).orchestrator.analyze(body)
        except DecisionGenerationError as exc:
            raise HTTPException(
                status_code=503,
                detail="LLM decision provider is unavailable",
            ) from exc

    @app.post(
        "/agent/execute",
        response_model=ExecuteAgentResponse,
        responses={503: {"model": ErrorResponse}, 500: {"model": ErrorResponse}},
    )
    async def execute(
        body: ExecuteAgentRequest, request: Request
    ) -> ExecuteAgentResponse:
        current = runtime(request)
        if not current.simulator.is_configured:
            raise HTTPException(
                status_code=503,
                detail="KeeperHub REST simulation is not configured",
            )
        if body.mode == "live" and not _mcp_readiness(current.keeperhub).ready:
            raise HTTPException(
                status_code=503,
                detail="KeeperHub MCP live execution is not ready",
            )
        try:
            return await current.orchestrator.execute(body)
        except ConfirmedDecisionUnavailable as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/executions", response_model=list[ExecutionResponse])
    async def executions(request: Request) -> list[ExecutionResponse]:
        return [
            _execution_response(execution)
            for execution in runtime(request).audit.list_executions()
        ]

    @app.get("/audit", response_model=list[AuditEventResponse])
    async def audit_events(request: Request) -> list[AuditEventResponse]:
        return [
            _audit_event_response(event)
            for event in runtime(request).audit.list_events()
        ]

    return app


app = create_app(Settings())
