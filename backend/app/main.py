"""FastAPI application: routes, authentication, error envelope, operations endpoints.

All routes live under /api/v1 except health, metrics and the OpenAPI pages. Every operation
needs X-API-Key except health and metrics.
"""

import logging
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import uuid4

from fastapi import FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Gauge, generate_latest
from sqlalchemy.exc import SQLAlchemyError

from . import service
from .auth import Identity
from .config import Settings
from .contracts import (
    CONTRACT_VERSION,
    AuditView,
    ErrorResponse,
    JobTypeView,
    LeaseView,
    Principal,
    QueueItem,
    RuntimeMetrics,
    RuntimeSnapshot,
    SourceView,
    TaskCreate,
    TaskEventView,
    TaskView,
    TaxonomyEntry,
    WorkerView,
)
from .db import create_engine
from .errors import ERROR_TAXONOMY, DomainError
from .jobs.registry import JOBS
from .knowledge import read_source
from .policy import authorize
from .scenarios import load_scenarios
from .store import Store
from .telemetry import configure_tracing

logger = logging.getLogger("p09")
IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=1,
        max_length=128,
        pattern=r"^[\w.-]+$",
        description="Required for POST. Replays with the same body return the original task.",
    ),
]
QUEUE_DEPTH = Gauge("p09_queue_depth", "Queued tasks across tenants")
LEASES_ACTIVE = Gauge("p09_leases_active", "Running or cancel-requested tasks holding a lease")
WORKERS_ALIVE = Gauge("p09_workers_alive", "Worker slots that heartbeated in the last 15 seconds")


def _mask_rows(tenant: str, rows: list[dict], id_key: str) -> list[dict]:
    """Keep the row shape; blank identifying and cost fields that the row actually carries."""
    hidden = {
        id_key: "masked",
        "tenant_id": "other-tenant",
        "job_type": "masked",
        "attempt": 0,
        "spent_units": 0,
        "budget_units": 0,
        "effect_started": False,
    }
    return [
        row
        if row.get("tenant_id") == tenant
        else {**row, **{k: v for k, v in hidden.items() if k in row}}
        for row in rows
    ]


def build_snapshot(raw: dict, tenant: str) -> RuntimeSnapshot:
    queued = _mask_rows(tenant, raw["queued"], "id")
    leases = _mask_rows(tenant, raw["leases"], "task_id")
    workers = []
    for worker in raw["workers"]:
        own = worker.get("current_tenant") == tenant
        view = {k: v for k, v in worker.items() if k != "current_tenant"}
        workers.append(
            {
                **view,
                "current_task_id": view["current_task_id"] if own else None,
                "current_task_visible": own,
            }
        )
    return RuntimeSnapshot(
        server_time=raw["server_time"],
        lease_seconds=raw["lease_seconds"],
        queue_depth=raw["queue_depth"],
        active_leases=len(leases),
        counts_by_status=raw["counts_by_status"],
        queued=[QueueItem.model_validate(r) for r in queued],
        leases=[LeaseView.model_validate(r) for r in leases],
        workers=[WorkerView.model_validate(w) for w in workers],
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configured = settings or Settings.from_env()
        app.state.settings = configured
        app.state.engine = create_engine(configured.database_url)
        app.state.store = Store(app.state.engine)
        tracing = configure_tracing()
        try:
            yield
        finally:
            await app.state.engine.dispose()
            if tracing:
                tracing.shutdown()

    app = FastAPI(
        title="P09 | Concurrent Worker Runtime",
        version="1.0.0",
        description=(
            "Submit bounded jobs to a tenant-fair queue. Worker processes claim tasks under leases, "
            "enforce deadlines, budgets and cancellation, retry only transient failures and record "
            "unknown remote outcomes instead of guessing. All operations except health and metrics "
            "require X-API-Key. POST /api/v1/tasks requires Idempotency-Key."
        ),
        lifespan=lifespan,
        responses={code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 429, 500)},
        swagger_ui_parameters={"persistAuthorization": False},
        openapi_tags=[
            {"name": "Tasks", "description": "Submit, read, list and cancel tasks."},
            {"name": "Runtime", "description": "Queue, lease, worker and metric read models."},
            {"name": "Contracts", "description": "Job allowlist, error taxonomy and scenarios."},
            {"name": "Governance", "description": "Audit trail for the caller's tenant."},
            {"name": "Knowledge", "description": "Allowlisted learning source."},
            {"name": "Session", "description": "Authenticated identity."},
            {"name": "Operations", "description": "Health, readiness and Prometheus metrics."},
        ],
    )

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def error_response(request: Request, status: int, code: str, message: str) -> JSONResponse:
        return JSONResponse(
            status_code=status,
            content={
                "error": {"code": code, "message": message},
                "request_id": getattr(request.state, "request_id", str(uuid4())),
            },
        )

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError):
        logger.warning("request_rejected code=%s request_id=%s", exc.code, request.state.request_id)
        return error_response(request, exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Field names only: payload content is user data and is never echoed.
        fields = ", ".join(".".join(map(str, error["loc"])) for error in exc.errors())
        return error_response(request, 422, "VALIDATION_FAILED", f"Invalid fields: {fields}")

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, exc: SQLAlchemyError):
        logger.error(
            "database_error type=%s request_id=%s", type(exc).__name__, request.state.request_id
        )
        return error_response(request, 500, "INTERNAL_FAILURE", "See server logs using request_id")

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        logger.error(
            "request_failed type=%s request_id=%s", type(exc).__name__, request.state.request_id
        )
        return error_response(request, 500, "INTERNAL_FAILURE", "See server logs using request_id")

    @app.get("/health/live", tags=["Operations"], summary="Process liveness")
    async def live() -> dict[str, str]:
        return {"status": "alive", "contract": CONTRACT_VERSION}

    @app.get("/health/ready", tags=["Operations"], summary="Database readiness")
    async def ready(request: Request) -> dict[str, str]:
        try:
            await request.app.state.store.ping()
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            logger.error("readiness_failed type=%s", type(exc).__name__)
            raise DomainError(503, "DATABASE_UNAVAILABLE", "Database is not ready") from exc
        return {"status": "ready"}

    @app.get(
        "/metrics",
        tags=["Operations"],
        summary="Prometheus metrics (gauges read from PostgreSQL)",
        description="Queue depth, active leases and live workers are read from the database at scrape time, "
        "so they describe every worker process, not only this one.",
    )
    async def metrics(request: Request) -> Response:
        gauges = await request.app.state.store.gauges()
        QUEUE_DEPTH.set(gauges["queue_depth"])
        LEASES_ACTIVE.set(gauges["leases"])
        WORKERS_ALIVE.set(gauges["workers"])
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.get(
        "/api/v1/session",
        tags=["Session"],
        summary="Authenticated identity",
        response_model=Principal,
    )
    async def session(principal: Identity) -> Principal:
        return principal

    @app.get(
        "/api/v1/job-types",
        response_model=list[JobTypeView],
        tags=["Contracts"],
        summary="Job allowlist with step costs and accepted payload fields",
        description="Deny by default: a job type that is not listed here cannot be submitted.",
    )
    async def job_types(principal: Identity) -> list[JobTypeView]:
        return [
            JobTypeView(
                job_type=job.name,
                description=job.description,
                step_cost=job.step_cost,
                min_budget_units=job.step_cost,
                payload_fields=job.fields,
            )
            for job in JOBS.values()
        ]

    @app.get(
        "/api/v1/taxonomy",
        response_model=list[TaxonomyEntry],
        tags=["Contracts"],
        summary="Normalised error taxonomy",
    )
    async def taxonomy(principal: Identity) -> list[TaxonomyEntry]:
        return [
            TaxonomyEntry(category=c, retryable=r, http_status=s, meaning=m)
            for c, (r, s, m) in ERROR_TAXONOMY.items()
        ]

    @app.get("/api/v1/scenarios", tags=["Contracts"], summary="Replayable scenario fixtures")
    async def scenarios(principal: Identity) -> list[dict]:
        return [
            {"name": s["name"], "description": s["description"], "operations": len(s["ops"])}
            for s in load_scenarios()["scenarios"]
        ]

    @app.post(
        "/api/v1/tasks",
        response_model=TaskView,
        status_code=201,
        tags=["Tasks"],
        summary="Submit a bounded task",
        description=(
            "Queues a job for the caller's tenant. Tenant and caller come from the API key; the body "
            "cannot set them. Returns 201 for a new task and 200 with the original task when the same "
            "Idempotency-Key and body are replayed. A different body under the same key returns 409."
        ),
        responses={200: {"model": TaskView}},
    )
    async def submit(
        body: TaskCreate,
        principal: Identity,
        idempotency_key: IdempotencyKey,
        request: Request,
        response: Response,
    ) -> TaskView:
        row, created = await service.submit_task(
            request.app.state.store,
            request.app.state.settings,
            principal,
            body,
            idempotency_key,
            request.state.request_id,
        )
        response.status_code = 201 if created else 200
        return TaskView.model_validate(row)

    @app.get(
        "/api/v1/tasks",
        response_model=list[TaskView],
        tags=["Tasks"],
        summary="List the tenant's tasks",
    )
    async def list_tasks(
        principal: Identity,
        request: Request,
        status: Annotated[str | None, Query(max_length=40)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> list[TaskView]:
        authorize(principal, "read")
        rows = await request.app.state.store.list_tasks(principal.tenant_id, status, limit)
        return [TaskView.model_validate(r) for r in rows]

    @app.get(
        "/api/v1/tasks/{task_id}",
        response_model=TaskView,
        tags=["Tasks"],
        summary="Read one task",
        responses={404: {"model": ErrorResponse}},
    )
    async def get_task(task_id: str, principal: Identity, request: Request) -> TaskView:
        authorize(principal, "read")
        row = await request.app.state.store.get_task(principal.tenant_id, task_id)
        if row is None:
            raise DomainError(404, "TASK_NOT_FOUND", "The task does not exist for this tenant")
        return TaskView.model_validate(row)

    @app.post(
        "/api/v1/tasks/{task_id}/cancel",
        response_model=TaskView,
        tags=["Tasks"],
        summary="Cancel a queued or running task",
        description="A queued task is cancelled at once. A running task receives cancel_requested and "
        "stops at its next step.",
    )
    async def cancel(task_id: str, principal: Identity, request: Request) -> TaskView:
        row = await service.cancel_task(
            request.app.state.store, principal, task_id, request.state.request_id
        )
        return TaskView.model_validate(row)

    @app.get(
        "/api/v1/tasks/{task_id}/events",
        response_model=list[TaskEventView],
        tags=["Tasks"],
        summary="Trace events for one task",
        description="Ordered span records with identifiers and states only.",
    )
    async def events(task_id: str, principal: Identity, request: Request) -> list[TaskEventView]:
        authorize(principal, "read")
        rows = await request.app.state.store.list_events(principal.tenant_id, task_id)
        if rows is None:
            raise DomainError(404, "TASK_NOT_FOUND", "The task does not exist for this tenant")
        return [TaskEventView.model_validate(r) for r in rows]

    @app.get(
        "/api/v1/runtime/snapshot",
        response_model=RuntimeSnapshot,
        tags=["Runtime"],
        summary="Queue, leases and worker states",
        description="Live view for the Runtime Board. Other tenants' rows are masked.",
    )
    async def snapshot(principal: Identity, request: Request) -> RuntimeSnapshot:
        authorize(principal, "read")
        raw = await request.app.state.store.snapshot(request.app.state.settings.lease_seconds)
        return build_snapshot(raw, principal.tenant_id)

    @app.get(
        "/api/v1/runtime/metrics",
        response_model=RuntimeMetrics,
        tags=["Runtime"],
        summary="Tenant latency percentiles, throughput and spend",
    )
    async def runtime_metrics(principal: Identity, request: Request) -> RuntimeMetrics:
        authorize(principal, "read")
        return RuntimeMetrics.model_validate(
            await request.app.state.store.metrics(principal.tenant_id)
        )

    @app.get(
        "/api/v1/audit",
        response_model=list[AuditView],
        tags=["Governance"],
        summary="Audit events for the caller's tenant",
    )
    async def audit(
        principal: Identity, request: Request, limit: Annotated[int, Query(ge=1, le=200)] = 50
    ) -> list[AuditView]:
        authorize(principal, "read")
        rows = await request.app.state.store.list_audit(principal.tenant_id, limit)
        return [AuditView.model_validate(r) for r in rows]

    @app.get(
        "/api/v1/knowledge/source/{module}",
        response_model=SourceView,
        tags=["Knowledge"],
        summary="Read one allowlisted source module",
    )
    async def source(module: str, principal: Identity) -> SourceView:
        path, text = read_source(module)
        return SourceView(module=module, path=path, source=text)

    return app


app = create_app()
