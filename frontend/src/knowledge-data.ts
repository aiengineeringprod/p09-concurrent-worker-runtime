export interface Question {
  prompt: string;
  options: [string, string, string];
  correct: 0 | 1 | 2;
  explanation: string;
}

export const quizzes: Record<string, Question[]> = {
  "Leases & Recovery": [
    {
      prompt: "A worker stops renewing its lease. What must happen before another worker may run the same task?",
      options: ["The lease must expire and the reaper must reclaim the row", "The original worker must send an acknowledgement", "The API must delete the task first"],
      correct: 0,
      explanation: "A lease is a time-bounded claim. Only after expiry does the reaper move the row, so a live worker's claim is never taken silently.",
    },
    {
      prompt: "Why does the heartbeat renew the lease at one third of its length?",
      options: ["It leaves room for a missed renewal before the lease lapses", "It makes the database write faster", "It replaces the task deadline"],
      correct: 0,
      explanation: "Renewing three times per lease window tolerates one missed or slow renewal without losing a healthy claim.",
    },
    {
      prompt: "A reclaimed worker wakes up and tries to finish its old task. What stops it overwriting the new owner?",
      options: ["Writes are conditioned on lease_owner and status, which is fencing", "The operating system kills the process", "The task table is locked for an hour"],
      correct: 0,
      explanation: "Every finish or requeue matches the current lease owner and an active status. A stale owner matches zero rows and must stop.",
    },
    {
      prompt: "A heartbeat renewal matches no row. What does the job do?",
      options: ["It treats the lease as lost and stops before its next step", "It marks the task succeeded", "It retries the same step immediately"],
      correct: 0,
      explanation: "No matching row means another owner holds the task now. The watch flag tells the job to stop without writing.",
    },
    {
      prompt: "Why is cancel_requested a separate state from cancelled?",
      options: ["A running job stops at its next step, so the worker acknowledges later", "It marks the task as billable", "It only changes a label in the user interface"],
      correct: 0,
      explanation: "Cancellation is cooperative. The task is cancel_requested until the lease owner reaches a step boundary and records cancelled.",
    },
    {
      prompt: "A queued task is cancelled before any worker claims it. What happens?",
      options: ["It moves to cancelled and never runs", "It runs once and is then marked cancelled", "It waits until the tenant confirms the cancellation"],
      correct: 0,
      explanation: "Queued work has no lease, so cancellation is immediate and atomic. The replay scenario cancel-before-claim checks this.",
    },
    {
      prompt: "Which design makes task claiming safe when many workers race for the same row?",
      options: ["A conditional UPDATE decides the single winner", "Every worker reads the whole queue and picks its own task", "Leases live only in each worker's memory"],
      correct: 0,
      explanation: "The claim UPDATE filters on status queued. Concurrent workers cannot both match the same row, and the test suite checks six parallel claims.",
    },
  ],
  "Fairness & Budgets": [
    {
      prompt: "Tenant A holds three leases and tenant B holds none. Which queued task is claimed next, all else equal?",
      options: ["A task from tenant A, because it is older", "A task from tenant B", "Any task at random"],
      correct: 1,
      explanation: "Fairness orders candidates by in-flight leases first. The tenant with fewer running tasks is served first.",
    },
    {
      prompt: "After fairness, what breaks a tie between two tasks from the same tenant?",
      options: ["Higher priority, then the earlier created_at", "The longer payload", "The alphabetically later task id"],
      correct: 0,
      explanation: "Priority is a bounded integer from 0 to 9. Age breaks ties among equal priorities, and task id is the final deterministic tie-breaker.",
    },
    {
      prompt: "A slow job costs two units per step and has a budget of five. Which step is refused?",
      options: ["The first step, because two is even", "The third step, because four plus two would exceed five", "Only after the whole job has finished"],
      correct: 1,
      explanation: "Two steps spend four units. The third would bring the total to six, so it is refused before any cost is charged.",
    },
    {
      prompt: "Why is the budget checked before a step charges its cost?",
      options: ["A refused step must not consume units it never performed", "So the database can compute an average", "So the interface can draw a progress bar"],
      correct: 0,
      explanation: "Charge-after-check keeps spend honest. Spent units reflect only work that actually ran.",
    },
    {
      prompt: "The deadline passes while a job sleeps between steps. What must the runtime do?",
      options: ["Stop at the next check and record deadline_exceeded", "Keep running until the job ends, then charge the tenant", "Retry immediately with a fresh deadline"],
      correct: 0,
      explanation: "Deadlines are enforced at step boundaries and by a timeout backstop. A late result is never reported as success.",
    },
    {
      prompt: "Why is the minimum budget checked at submission time?",
      options: ["A budget that cannot cover one step is rejected before the task is queued", "It sets the task priority", "It encrypts the payload before storage"],
      correct: 0,
      explanation: "Rejecting an impossible budget early is cheaper and clearer than queuing a task that can never start.",
    },
    {
      prompt: "What failure does the fairness policy primarily guard against?",
      options: ["One noisy tenant occupying every worker slot", "Malformed JSON returned by workers", "Expired TLS certificates on the proxy"],
      correct: 0,
      explanation: "Without fairness, a burst from one tenant can starve every other tenant. Leases per tenant keep capacity shared.",
    },
  ],
  "Idempotency & Unknown Outcomes": [
    {
      prompt: "The same Idempotency-Key and body are sent twice. What does the replay return?",
      options: ["The original task with status 200", "A second task with status 201", "An error asking the caller to choose another key"],
      correct: 0,
      explanation: "The key is scoped to the tenant. An identical replay returns the stored task and creates nothing new.",
    },
    {
      prompt: "The same key is reused with a different body. What is the correct response?",
      options: ["201 with the new task", "200 with the old task and no warning", "409 IDEMPOTENCY_CONFLICT"],
      correct: 2,
      explanation: "A key that matches a different request fingerprint is a conflict. Silently returning the old task would hide a caller bug.",
    },
    {
      prompt: "A worker records a side effect, then dies before reporting. Why is the task not simply retried?",
      options: ["The remote outcome is unknown, so a retry could duplicate the effect", "Retries are disabled in PostgreSQL", "The lease never expires"],
      correct: 0,
      explanation: "Once an effect has started, the runtime cannot know whether it applied. Automatic retry would risk a duplicate, so the task is recorded as unknown.",
    },
    {
      prompt: "What state does a task enter when its lease expires after a side effect has started?",
      options: ["queued", "succeeded", "unknown_outcome"],
      correct: 2,
      explanation: "unknown_outcome is terminal in this runtime. It requires a human or a reconciliation step, never an automatic guess.",
    },
    {
      prompt: "Why is the side-effect ledger keyed by an effect key derived from the task id?",
      options: ["A second write of the same effect is refused by the primary key", "To sort tasks by tenant", "To speed up the runtime snapshot"],
      correct: 0,
      explanation: "The ledger insert uses ON CONFLICT DO NOTHING, so only the first writer sees a new row. Later attempts observe that the effect already exists.",
    },
    {
      prompt: "A transient failure happens on attempt 1 of 3 and time remains. What happens next?",
      options: ["The task is requeued after exponential backoff", "The task fails permanently at once", "The task is cancelled by the runtime"],
      correct: 0,
      explanation: "Transient failures retry while attempts and deadline allow. The backoff doubles per attempt and is capped.",
    },
    {
      prompt: "Which failure class is retryable in this runtime?",
      options: ["dependency_timeout, which is transient", "validation, because the payload was bad", "authorization, because the key is a viewer key"],
      correct: 0,
      explanation: "Only transient dependency failures are retried. Validation and authorization errors would fail the same way on every attempt.",
    },
  ],
  "Operations & Security": [
    {
      prompt: "A viewer key calls POST /api/v1/tasks. What is the result?",
      options: ["403 FORBIDDEN_ROLE", "201, because reads and writes share a role", "401, because the key is invalid"],
      correct: 0,
      explanation: "The key is valid, so the answer is 403. Viewers can read tasks, audit events and metrics but cannot submit or cancel.",
    },
    {
      prompt: "A caller places tenant_id in the request body. How is it handled?",
      options: ["Rejected with 422, because tenant scope comes only from the key", "Used when it matches the key", "Silently dropped and logged"],
      correct: 0,
      explanation: "Unknown fields are refused. Tenant identity is never accepted from the body, even when it matches.",
    },
    {
      prompt: "Why does the runtime snapshot mask other tenants' queue rows?",
      options: ["Shared infrastructure can be shown without exposing another tenant's task identities", "Masked rows are processed faster", "The interface cannot draw long identifiers"],
      correct: 0,
      explanation: "Workers are shared, so the board shows that work exists and how it moves, but not whose work it is.",
    },
    {
      prompt: "What does the /metrics endpoint read its queue gauges from?",
      options: ["PostgreSQL at scrape time, so every worker process is counted", "Only the API process's memory", "A third-party monitoring service"],
      correct: 0,
      explanation: "Workers are separate processes. Reading gauges from the shared database makes the numbers true for the whole fleet.",
    },
    {
      prompt: "Why are payloads never written to trace events?",
      options: ["Payloads can hold confidential data, so spans keep identifiers and states only", "Trace stores cannot hold text", "PostgreSQL always encrypts payloads"],
      correct: 0,
      explanation: "Observability should explain what happened without copying user content into logs or traces.",
    },
    {
      prompt: "A knowledge request asks for ../../.env. What happens?",
      options: ["404, because only allowlisted module names are served", "The file is served with its secrets redacted", "500 with a stack trace"],
      correct: 0,
      explanation: "The reader resolves names through a fixed map. Anything outside the map, including path traversal, is refused.",
    },
    {
      prompt: "Which statement about error messages is correct?",
      options: ["Messages are fixed strings and never echo payload content", "Messages include the full exception text for debugging", "Messages include a prefix of the caller's API key"],
      correct: 0,
      explanation: "Fixed messages prevent prompt, payload and credential leakage. The request_id links the caller to the server log entry.",
    },
  ],
};

export const glossary: [string, string][] = [
  ["Lease", "A time-bounded claim on a task. Only the lease owner may finish or requeue it, and it ends when it expires or the owner releases it."],
  ["Heartbeat", "The periodic renewal of a lease. It also relays cancellation and reports a lost lease to the running job."],
  ["Fencing", "Conditioning every write on the current lease owner so a stale worker cannot overwrite newer state."],
  ["Reaper", "The recovery step that reclaims expired leases and decides between cancelled, unknown_outcome, deadline_exceeded, requeue or failed."],
  ["Fair claim", "Choosing the next task by the tenant's in-flight leases first, then priority, then age, so one tenant cannot monopolise workers."],
  ["Budget units", "The spend limit for one task. Each step charges a fixed cost, and a step that would exceed the budget is refused before it runs."],
  ["Deadline", "The absolute time by which a task must finish. It is checked at each step and by a timeout backstop."],
  ["Cancel requested", "A running task that has been asked to stop. It stops cooperatively at its next step boundary."],
  ["Unknown outcome", "A terminal state for work whose remote result cannot be known after a side effect started. It is never retried automatically."],
  ["Side-effect ledger", "A table with one row per external effect key. Its primary key stops the same effect being recorded twice."],
  ["Idempotency key", "A tenant-scoped client key. The same key and body return the original task; the same key with a different body is a conflict."],
  ["Bounded retry", "A retry allowed only for transient failures, with attempts, backoff and deadline all checked before scheduling."],
  ["Worker slot", "One concurrent lane inside a worker process. Several slots in several processes compete safely for the same queue."],
  ["Tenant isolation", "Every read and write is filtered by the tenant on the authenticated key. Other tenants' identifiers are masked or refused."],
];

export const tools: [string, string, string][] = [
  ["Python 3.11 and FastAPI", "Typed HTTP contracts, dependency-based authentication and a generated OpenAPI document.", "Runtime"],
  ["Pydantic v2", "Strict request models that forbid unknown fields, including any attempt to set tenant identity.", "Contracts"],
  ["SQLAlchemy 2 async and asyncpg", "Explicit SQL against PostgreSQL. Atomic claims and fenced updates are written as statements, not hidden in an ORM.", "Persistence"],
  ["PostgreSQL 16", "The durable queue, lease, ledger, event and audit store. Row locks and conditional updates provide the concurrency guarantees.", "Queue"],
  ["asyncio worker slots", "Each process runs several slots as coroutines. Heartbeats run beside each job without blocking the event loop.", "Workers"],
  ["Prometheus client", "Gauges for queue depth, active leases and live workers, read from the database at scrape time.", "Operations"],
  ["OpenTelemetry SDK", "Span instrumentation around job execution. OTLP export is enabled only when an endpoint is configured.", "Observability"],
  ["React 19 and Vite", "A single-page console that polls the runtime snapshot and animates queue, lease and worker state.", "Frontend"],
];
