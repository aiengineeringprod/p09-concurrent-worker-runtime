"""Declared-workload benchmark for the running API and worker processes.

Workload (fixed, repeatable): N tasks submitted by C concurrent clients through the HTTP API.
Job mix by index modulo 10: 0-6 echo, 7-8 flaky with one transient failure, 9 slow with two steps.
Measures client-side submit latency and server-side completion latency (created_at to
finished_at, from /api/v1/runtime/metrics), plus wall-clock throughput until every task is terminal.

Usage: P09_API_KEY=... python eval/load_bench.py --base http://127.0.0.1:8209 --tasks 150 --clients 10
The submit rate limit must allow the declared workload (SUBMIT_RATE_PER_MINUTE).
"""

import argparse
import asyncio
import json
import os
import statistics
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx



def body_for(index: int) -> dict:
    slot = index % 10
    if slot == 9:
        return {"job_type": "slow", "purpose": "Load benchmark slow job", "payload": {"steps": 2, "step_ms": 50}}
    if slot >= 7:
        return {"job_type": "flaky", "purpose": "Load benchmark flaky job", "payload": {"fail_times": 1}}
    return {"job_type": "echo", "purpose": "Load benchmark echo job", "payload": {"message": f"bench-{index}"}}


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    rank = max(0, min(len(ordered) - 1, round(pct / 100 * (len(ordered) - 1))))
    return round(ordered[rank], 1)


async def main(base: str, key: str, tasks: int, clients: int) -> dict:
    headers = {"X-API-Key": key}
    submit_ms: list[float] = []
    ids: list[str] = []
    queue: asyncio.Queue[int] = asyncio.Queue()
    for i in range(tasks):
        queue.put_nowait(i)

    async with httpx.AsyncClient(base_url=base, headers=headers, timeout=30) as http:
        async def client_loop() -> None:
            while True:
                try:
                    index = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return
                started = time.perf_counter()
                response = await http.post("/api/v1/tasks", json=body_for(index),
                                           headers={"Idempotency-Key": f"bench-{index}-{uuid.uuid4().hex[:8]}"})
                submit_ms.append((time.perf_counter() - started) * 1000)
                response.raise_for_status()
                ids.append(response.json()["id"])

        wall_start = time.perf_counter()
        await asyncio.gather(*(client_loop() for _ in range(clients)))
        deadline = time.perf_counter() + 240
        while time.perf_counter() < deadline:
            # Tenant-wide read model: wait until no task of this tenant is queued, running or cancelling.
            counts = (await http.get("/api/v1/runtime/metrics")).json()["counts_by_status"]
            if not any(counts.get(s, 0) for s in ("queued", "running", "cancel_requested")):
                break
            await asyncio.sleep(0.2)
        wall = time.perf_counter() - wall_start
        metrics = (await http.get("/api/v1/runtime/metrics")).json()
        statuses = (await http.get("/api/v1/tasks", params={"limit": 100})).json()

    counts: dict[str, int] = {}
    for row in statuses:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    return {
        "workload": {"tasks": tasks, "concurrent_clients": clients,
                     "mix": "70% echo, 20% flaky (one transient failure), 10% slow (two steps)"},
        "submit_latency_ms": {"p50": percentile(submit_ms, 50), "p95": percentile(submit_ms, 95),
                              "p99": percentile(submit_ms, 99),
                              "mean": round(statistics.fmean(submit_ms), 1) if submit_ms else None},
        "completion_latency_ms_server": metrics["latency_ms"],
        "throughput_tasks_per_second_wall": round(tasks / wall, 2),
        "wall_seconds": round(wall, 2),
        "statuses_of_last_100_tasks": counts,
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "environment": {"runtime": "native uvicorn 1 worker, 2 worker processes x 2 slots, PostgreSQL 17 local",
                        "lease_seconds": 10, "fixture_jobs_only": True, "live_azure": False},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8209")
    parser.add_argument("--tasks", type=int, default=150)
    parser.add_argument("--clients", type=int, default=10)
    parser.add_argument("--out", default=str(Path(__file__).with_name("results.json")))
    args = parser.parse_args()
    key = os.environ["P09_API_KEY"]
    result = asyncio.run(main(args.base, key, args.tasks, args.clients))
    Path(args.out).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
