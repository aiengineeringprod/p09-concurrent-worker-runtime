"""Runtime configuration. Secrets arrive via the environment, never from source."""

import json
import os
from dataclasses import dataclass, field

from .contracts import Principal


@dataclass(frozen=True)
class Settings:
    database_url: str
    auth_keys: dict[str, Principal] = field(default_factory=dict)
    lease_seconds: float = 10.0
    poll_interval_seconds: float = 0.2
    backoff_base_seconds: float = 0.2
    backoff_cap_seconds: float = 2.0
    submit_rate_per_minute: int = 120
    worker_name: str = "worker"
    worker_slots: int = 2
    crash_recovery_seconds: float = 3.0

    @classmethod
    def from_env(cls) -> "Settings":
        keys = json.loads(os.environ["AUTH_KEYS"])
        if not isinstance(keys, dict) or not keys:
            raise ValueError("AUTH_KEYS must be a non-empty object")
        if any(len(key) < 32 or key.startswith("replace-") for key in keys):
            raise ValueError("Every API key must be random and at least 32 characters")
        return cls(
            database_url=os.environ["DATABASE_URL"],
            auth_keys={key: Principal.model_validate(value) for key, value in keys.items()},
            lease_seconds=float(os.getenv("LEASE_SECONDS", "10")),
            poll_interval_seconds=float(os.getenv("POLL_INTERVAL_SECONDS", "0.2")),
            submit_rate_per_minute=int(os.getenv("SUBMIT_RATE_PER_MINUTE", "120")),
            worker_name=os.getenv("WORKER_NAME", "worker"),
            worker_slots=int(os.getenv("WORKER_SLOTS", "2")),
            crash_recovery_seconds=float(os.getenv("CRASH_RECOVERY_SECONDS", "3")),
        )
