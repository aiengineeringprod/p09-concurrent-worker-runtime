"""Deny-by-default job allowlist. A job type not listed here cannot be submitted."""

from . import echo, flaky, side_effect, slow
from .base import Job

JOBS: dict[str, Job] = {job.name: job for job in (echo.JOB, slow.JOB, flaky.JOB, side_effect.JOB)}
