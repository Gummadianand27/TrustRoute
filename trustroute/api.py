"""Local HTTP interface to the published routing strategy."""
import asyncio
import os
from contextvars import ContextVar
from time import perf_counter
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from . import hosted, providers
from .budget import Budget, BudgetExhausted, dollars
from .adapter import build_router
from .policy import POLICIES, PolicyBlocked, authenticate, load_verifiers
from .workload import AdmissionError, Cancellation, InferenceCancelled, Workload, WorkloadSettings
from .telemetry import Metrics, emit
from .resilience import Failure, ResilientProvider, Settings

Query = Annotated[str, StringConstraints(min_length=1, max_length=4096)]
Choice = Annotated[str, StringConstraints(min_length=1, max_length=256)]


class InferenceRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    query: Query
    strictness: int = Field(default=4, ge=0, le=5)
    numeric: bool = False
    choices: list[Choice] | None = Field(default=None, max_length=32)


    @field_validator("query")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("query cannot be blank")
        return value


class InferenceResponse(BaseModel):
    request_id: str
    answer: str
    model: str
    tier: Literal["slm", "llm"]
    escalated: bool
    reason: str
    latency_ms: float = Field(ge=0)


def create_app(call_slm=providers.call_slm, ready=providers.ready, *,
               verifiers=None, max_body_bytes=None, resilience=None, workload_settings=None,
               hosted_settings=None, budgets=None, hosted_transport=None, hosted_resilience=None):
    app = FastAPI()
    app.state.metrics = Metrics()
    verifiers = dict(load_verifiers() if verifiers is None else verifiers)
    if max_body_bytes is None:
        max_body_bytes = int(os.environ.get("TRUSTROUTE_MAX_BODY_BYTES", "65536"))
    if max_body_bytes < 1:
        raise ValueError("Body limit must be positive")
    resilience = resilience if resilience is not None else ResilientProvider(Settings())
    hosted_resilience = hosted_resilience or ResilientProvider(Settings(timeout=20), clock=resilience.clock)
    budget = Budget(budgets or {})
    transport = hosted_transport or hosted.post
    workload = Workload(workload_settings or WorkloadSettings(), POLICIES, resilience.clock)
    app.state.metrics.workload = workload
    active_policy = ContextVar("active_policy", default=None)
    active_event = ContextVar("active_event")

    def observe_decision(escalated, reason):
        active_event.get().event.update(escalated=escalated, escalation_reason=reason or None)

    def authorized_local(query, sample=0):
        def authorize():
            policy = active_policy.get()
            if policy is None or not policy.local:
                raise PolicyBlocked("local_not_authorized")

        state = active_event.get()
        def attempt(timeout):
            state.cancellation.check()
            return call_slm(query, sample=sample, timeout=timeout)

        return resilience.invoke(
            attempt,
            authorize, state.deadline, state.event, state.cancellation,
        )

    def authorized_hosted(query):
        def authorize():
            policy = active_policy.get()
            if policy is None or not policy.hosted:
                raise PolicyBlocked("hosted_not_authorized")
            if hosted_settings is None or (hosted_transport is None and not hosted.available()):
                raise PolicyBlocked("hosted_destination_unverified")

        state = active_event.get()
        event = state.event
        started = resilience.clock()

        def attempt(timeout):
            amount = dollars(hosted_settings.max_attempt_usd)
            state.cancellation.check()
            budget.reserve(event["profile"], amount)
            if state.cancellation.is_set():
                budget.reconcile(event["profile"], amount, dollars("0"))
                state.cancellation.check()
            event["budget_reservations"] = event.get("budget_reservations", 0) + 1
            actual = None
            try:
                data, actual = hosted.complete(query, hosted_settings, timeout, transport)
                if actual > amount:
                    raise Failure("hosted_cost_exceeded")
                return hosted.answer(data, actual)
            finally:
                budget.reconcile(event["profile"], amount, actual)
                app.state.metrics.record_charge(amount, actual)

        try:
            result = hosted_resilience.invoke(attempt, authorize, state.deadline, event, state.cancellation)
            event["hosted_outcome"] = "success"
            return result
        except Failure as exc:
            event["hosted_outcome"] = "failure"
            event["hosted_failure_reason"] = {
                "timeout": "hosted_timeout", "deadline_exceeded": "hosted_timeout",
                "throttled": "hosted_rate_limited",
                "hosted_destination_unverified": "hosted_destination_unverified",
                "hosted_usage_unavailable": "hosted_usage_unavailable",
                "hosted_cost_exceeded": "hosted_cost_exceeded",
            }.get(exc.category, "hosted_provider_unavailable")
            raise
        finally:
            event["escalation_latency_ms"] = (resilience.clock() - started) * 1000

    route = build_router(authorized_local, authorized_hosted, observe_decision)

    @app.middleware("http")
    async def identify(request: Request, call_next):
        request.state.request_id = str(uuid4())
        request.state.started = perf_counter()
        if request.method == "POST" and request.url.path.rstrip("/") == "/v1/infer":
            event = request.state.event = dict(
                request_id=request.state.request_id, profile=None, outcome="http_error",
                tier=None, escalated=None, escalation_reason=None,
                policy_block_reason=None, provider_failure=None, failure_category=None,
            )
            event.update(retry_count=0, timeout_count=0, breaker_transitions=[])
            request.state.deadline = resilience.clock() + resilience.settings.deadline
            keys = request.headers.getlist("x-api-key")
            policy = authenticate(keys[0], verifiers) if len(keys) == 1 else None
            if policy is None:
                response = error(request, 401, "unauthorized")
            else:
                request.state.policy = policy
                event["profile"] = next(name for name, value in POLICIES.items() if value is policy)
                if workload.charge(event["profile"]):
                    response = await bounded_inference(request, call_next)
                else:
                    response = error(request, 429, "rate_limited")
            event.update(active_inference=workload.active, waiting_requests=workload.waiting)
            event["latency_ms"] = (perf_counter() - request.state.started) * 1000
            app.state.metrics.record(event)
            emit(event)
        else:
            response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    async def bounded_inference(request, call_next):
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > max_body_bytes:
                return error(request, 413, "body_too_large")
            body.extend(chunk)
        # Starlette's middleware replays a cached body to the downstream parser.
        request._body = bytes(body)
        return await call_next(request)

    def error(request, status, code, **details):
        event = getattr(request.state, "event", None)
        if event is not None:
            event["outcome"] = code
        return JSONResponse(status_code=status, content={
            "error": code, "request_id": request.state.request_id, **details,
        })

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return error(request, 422, "invalid_request")

    @app.get("/health/live")
    def liveness():
        return {"status": "live"}

    @app.get("/health/ready")
    def readiness(request: Request):
        try:
            if ready():
                return {"status": "ready"}
        except Exception:
            pass
        return error(request, 503, "not_ready")

    @app.post("/v1/infer", response_model=InferenceResponse)
    async def infer(body: InferenceRequest, request: Request):
        cancellation = request.state.cancellation = Cancellation()

        async def disconnect():
            while (await request.receive())["type"] != "http.disconnect":
                pass

        watcher = asyncio.create_task(disconnect())
        admitted = asyncio.create_task(workload.run(
            lambda: run_inference(body, request), request.state.deadline,
            request.state.event, cancellation,
        ))
        try:
            await asyncio.wait((watcher, admitted), return_when=asyncio.FIRST_COMPLETED)
            if watcher.done() and not admitted.done():
                cancellation.set()
                return error(request, 499, "request_cancelled")
            return await admitted
        except AdmissionError as exc:
            return error(request, exc.status, exc.code)
        finally:
            if not admitted.done():
                cancellation.set()
                admitted.cancel()
            watcher.cancel()
            await asyncio.gather(watcher, admitted, return_exceptions=True)

    def run_inference(body, request):
        token = active_policy.set(getattr(request.state, "policy", None))
        event = request.state.event
        event_token = active_event.set(request.state)
        try:
            routed = route(**body.model_dump())
            request.state.cancellation.check()
            selected = routed["llm"] if routed["escalated"] else routed["slm"]
            result = InferenceResponse(
                request_id=request.state.request_id, answer=routed["answer"],
                model=selected["model"], tier=selected["tier"],
                escalated=routed["escalated"], reason=routed["reason"],
                latency_ms=(perf_counter() - request.state.started) * 1000,
            )
            event.update(outcome="success", tier=result.tier)
            return result
        except InferenceCancelled:
            return error(request, 499, "request_cancelled")
        except BudgetExhausted:
            return error(request, 429, "budget_exhausted")
        except PolicyBlocked as exc:
            event["policy_block_reason"] = str(exc)
            return error(request, 403, "policy_blocked", reason=str(exc))
        except Failure as exc:
            event["failure_category"] = exc.category
            status = {"timeout": 504, "deadline_exceeded": 504, "throttled": 503,
                      "circuit_open": 503, "local_model_unavailable": 503}.get(exc.category, 502)
            if "hosted_failure_reason" in event:
                reason = event["hosted_failure_reason"]
                status = {"hosted_provider_unavailable": 503, "hosted_timeout": 504,
                          "hosted_rate_limited": 503}.get(reason, 502)
                return error(request, status, "inference_failed", reason=reason)
            return error(request, status, "inference_failed")
        except Exception:
            return error(request, 502, "inference_failed")
        finally:
            active_event.reset(event_token)
            active_policy.reset(token)

    return app


app = create_app()
