"""Versioned request, response and status contracts for the concurrent worker runtime.

Contract version p09.v1. Tenant identity is never accepted from the request body: it comes
only from the authenticated principal. Every body model forbids unknown fields.
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

CONTRACT_VERSION = "p09.v1"
TENANT_PATTERN = r"^[a-z0-9][a-z0-9-]{2,39}$"
IDENT_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$"
MAX_PAYLOAD_BYTES = 2048

Role = Literal["operator", "viewer"]
TaskStatus = Literal[
    "queued",
    "running",
    "cancel_requested",
    "succeeded",
    "failed",
    "cancelled",
    "deadline_exceeded",
    "budget_exhausted",
    "unknown_outcome",
]
TERMINAL_STATUSES: frozenset[str] = frozenset(
    {"succeeded", "failed", "cancelled", "deadline_exceeded", "budget_exhausted", "unknown_outcome"}
)
ACTIVE_STATUSES: frozenset[str] = frozenset({"running", "cancel_requested"})


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Principal(StrictModel):
    """Identity derived from an X-API-Key credential. The only source of tenant scope."""

    tenant_id: str = Field(pattern=TENANT_PATTERN)
    caller_id: str = Field(pattern=IDENT_PATTERN)
    role: Role


class TaskCreate(StrictModel):
    """Submission body. Tenant and caller are deliberately absent: they come from the key."""

    job_type: str = Field(min_length=1, max_length=40, pattern=r"^[a-z_]+$", examples=["echo"])
    purpose: str = Field(min_length=3, max_length=200, examples=["Smoke-test the queue"])
    payload: dict[str, Any] = Field(default_factory=dict, examples=[{"message": "hello"}])
    deadline_ms: int = Field(default=5000, ge=100, le=60000, examples=[5000])
    budget_units: int = Field(default=10, ge=1, le=100, examples=[10])
    max_attempts: int = Field(default=3, ge=1, le=5, examples=[3])
    priority: int = Field(default=0, ge=0, le=9, examples=[0])
    correlation_id: str = Field(
        default="req-local-0001", pattern=IDENT_PATTERN, examples=["req-local-0001"]
    )

    @field_validator("payload")
    @classmethod
    def payload_is_small(cls, value: dict[str, Any]) -> dict[str, Any]:
        import json

        if len(json.dumps(value, separators=(",", ":"), default=str).encode()) > MAX_PAYLOAD_BYTES:
            raise ValueError("payload exceeds the maximum size")
        return value


class TaskView(StrictModel):
    id: str
    tenant_id: str
    caller_id: str
    job_type: str
    purpose: str
    status: TaskStatus
    priority: int
    attempt: int
    max_attempts: int
    budget_units: int
    spent_units: int
    deadline_at: datetime
    available_at: datetime
    lease_owner: str | None
    lease_expires_at: datetime | None
    effect_started: bool
    error_code: str | None
    error_category: str | None
    result: dict[str, Any] | None
    correlation_id: str
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None


class TaskEventView(StrictModel):
    id: int
    span: str
    worker_id: str | None
    attempt: int
    outcome: str
    duration_ms: int
    correlation_id: str
    attributes: dict[str, Any]
    at: datetime


class AuditView(StrictModel):
    id: int
    actor: str
    action: str
    resource: str
    policy_version: str
    outcome: str
    request_id: str
    at: datetime


class QueueItem(StrictModel):
    id: str
    tenant_id: str
    job_type: str
    priority: int
    attempt: int
    available_at: datetime
    created_at: datetime


class LeaseView(StrictModel):
    task_id: str
    tenant_id: str
    job_type: str
    status: str
    lease_owner: str
    lease_expires_at: datetime
    attempt: int
    spent_units: int
    budget_units: int
    effect_started: bool


class WorkerView(StrictModel):
    id: str
    host: str
    state: Literal["idle", "busy", "crashed", "stopped"]
    current_task_id: str | None
    current_task_visible: bool
    heartbeat_at: datetime
    completed_count: int
    abandoned_count: int


class RuntimeSnapshot(StrictModel):
    contract: str = CONTRACT_VERSION
    server_time: datetime
    lease_seconds: float
    queue_depth: int
    active_leases: int
    counts_by_status: dict[str, int]
    queued: list[QueueItem]
    leases: list[LeaseView]
    workers: list[WorkerView]


class RuntimeMetrics(StrictModel):
    contract: str = CONTRACT_VERSION
    tenant_id: str
    tasks_total: int
    counts_by_status: dict[str, int]
    completed_last_minute: int
    latency_ms: dict[str, float | None]
    spent_units_total: int
    average_attempts: float | None


class JobTypeView(StrictModel):
    job_type: str
    description: str
    step_cost: int
    min_budget_units: int
    payload_fields: dict[str, str]


class SourceView(StrictModel):
    module: str
    path: str
    source: str


class ErrorBody(StrictModel):
    code: str
    message: str


class ErrorResponse(StrictModel):
    error: ErrorBody
    request_id: str


class TaxonomyEntry(StrictModel):
    category: str
    retryable: bool
    http_status: int
    meaning: str
