"""Error taxonomy and the domain error type.

Messages are fixed strings. Payload content, tenant identifiers of other tenants and
provider or driver text are never echoed back to the caller.
"""

from typing import Final

# category -> (retryable, http status, meaning)
ERROR_TAXONOMY: Final[dict[str, tuple[bool, int, str]]] = {
    "validation": (False, 422, "The request or payload failed a schema or policy check."),
    "authentication": (False, 401, "The X-API-Key is missing or unknown."),
    "authorization": (False, 403, "The credential's role does not allow this action."),
    "not_found": (False, 404, "The task does not exist for this tenant."),
    "conflict": (False, 409, "The state or idempotency key conflicts with the request."),
    "rate_limit": (True, 429, "The tenant exceeded its submission rate limit."),
    "dependency_timeout": (True, 504, "A dependency did not answer before the deadline."),
    "unknown_remote_outcome": (False, 409, "A side effect may have happened; it is not retried."),
    "internal": (False, 500, "An unexpected local failure. See logs by request_id."),
}

TASK_ERROR_CODES: Final[dict[str, str]] = {
    "TRANSIENT_FAILURE": "dependency_timeout",
    "JOB_FAILED": "internal",
    "LEASE_EXPIRED": "dependency_timeout",
    "DEADLINE_EXCEEDED": "dependency_timeout",
    "BUDGET_EXHAUSTED": "validation",
    "CANCELLED": "conflict",
    "UNKNOWN_OUTCOME": "unknown_remote_outcome",
}


class DomainError(Exception):
    """An error with a stable code and a fixed, caller-safe message."""

    def __init__(self, status: int, code: str, message: str):
        self.status = status
        self.code = code
        self.message = message
        super().__init__(code)
