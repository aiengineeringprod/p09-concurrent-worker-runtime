import { ArrowRight, BookOpen, CheckCircle2, Code2, Layers, ShieldCheck } from "lucide-react";
import { glossary, tools } from "./knowledge-data";

export const sourceModules = [
  "contracts", "lifecycle", "policy", "fairness", "queue", "lease", "executor", "reaper", "slot",
  "job_base", "flaky", "side_effect", "main",
] as const;

const moduleCaptions: Record<string, string> = {
  contracts: "Versioned Pydantic contracts. Strict models, bounded fields and tenant identity kept out of request bodies.",
  lifecycle: "The task state machine. Every status change is checked against an explicit edge list before it is written.",
  policy: "Deny-by-default authorisation, job allowlist, budget and payload checks, backoff and retry decisions.",
  fairness: "Pure tenant-fair ordering: fewest in-flight leases first, then priority, then age.",
  queue: "Atomic claim with a conditional UPDATE, side-effect ledger writes and fenced finish and requeue.",
  lease: "The heartbeat loop. It renews the lease, relays cancellation and reports a lost lease.",
  executor: "Runs one job under its deadline, budget and watch flags, then maps the outcome to a status.",
  reaper: "Recovers expired leases. The decision order is pure and tested: cancel, unknown outcome, deadline, retry, fail.",
  slot: "One worker slot: reclaim, claim, execute, update the worker registry and pause after a simulated crash.",
  job_base: "The job contract: cooperative steps that check cancellation, lease loss, deadline and budget first.",
  flaky: "A job that fails transiently for a fixed number of attempts, to exercise bounded retries.",
  side_effect: "A job that writes a ledger row before commit, with a drop-ack fault that exercises unknown outcomes.",
  main: "FastAPI routes, the error envelope, authentication wiring and the runtime read models.",
};

export function Architecture() {
  const steps = [
    ["01", "Accept", "Key sets tenant, idempotent insert"],
    ["02", "Queue", "Tenant-fair, priority, age"],
    ["03", "Lease", "Atomic claim, heartbeat"],
    ["04", "Execute", "Deadline, budget, cancel"],
    ["05", "Record", "Fenced finish, audit, trace"],
  ];
  return (
    <div className="architecture" aria-label="Task flows from acceptance through queue, lease, execution and record">
      {steps.map(([number, title, caption], index) => (
        <div className="arch-pair" key={number}>
          <div className={`arch-node node-${index}`}><span>{number}</span><strong>{title}</strong><small>{caption}</small></div>
          {index < steps.length - 1 && <ArrowRight className="flow-arrow" size={18} />}
        </div>
      ))}
    </div>
  );
}

export function LeaseCycle() {
  const stages = ["Claim", "Heartbeat", "Step checks", "Finish or expire"];
  return (
    <figure className="lease-cycle card" aria-label="Lease cycle: claim, heartbeat, step checks, then finish or expire">
      <svg viewBox="0 0 760 180" role="img" aria-labelledby="lease-title">
        <title id="lease-title">A lease is claimed, renewed by heartbeat while steps run, then either finished or expired and reclaimed</title>
        <path className="flow-track" d="M90 90 H670" />
        <circle className="lease-token" r="9" cx="90" cy="90">
          <animate attributeName="cx" values="90;670" dur="5s" repeatCount="indefinite" />
        </circle>
        {stages.map((label, index) => {
          const x = 90 + index * 193;
          return (
            <g key={label}>
              <rect x={x - 66} y={62} width={132} height={48} rx={10} className={index === 3 ? "node-back" : "node-step"} />
              <text x={x} y={91} textAnchor="middle" className="svg-label">{label}</text>
            </g>
          );
        })}
        <path className="flow-return" d="M670 120 C670 170 90 170 90 120" />
        <text x={380} y={170} textAnchor="middle" className="svg-caption">a missed heartbeat ends in reclaim, never in a silent takeover</text>
      </svg>
      <figcaption>The token moves with the lease. Renewal runs every third of the lease window, so one slow renewal does not lose a healthy claim.</figcaption>
    </figure>
  );
}

export function RetryFlow() {
  const steps = ["Attempt", "Transient?", "Attempts left?", "Backoff fits?", "Requeue"];
  return (
    <figure className="retry-flow card" aria-label="Retry decision loop">
      <svg viewBox="0 0 760 170" role="img" aria-labelledby="retry-title">
        <title id="retry-title">Attempt, classify the failure, check attempts and deadline, then requeue with backoff</title>
        <path className="flow-track" d="M70 85 H690" />
        <path className="flow-pulse" d="M70 85 H690" />
        {steps.map((label, index) => {
          const x = 70 + index * 155;
          return (
            <g key={label}>
              <rect x={x - 52} y={62} width={104} height={46} rx={10} className={index === 4 ? "node-back" : "node-step"} />
              <text x={x} y={90} textAnchor="middle" className="svg-label">{label}</text>
            </g>
          );
        })}
        <path className="flow-return" d="M690 118 C690 160 70 160 70 118" />
        <text x={380} y={156} textAnchor="middle" className="svg-caption">a side effect that already started is never retried: unknown outcome</text>
      </svg>
      <figcaption>Only transient dependency failures loop back. Everything else ends with a recorded status and a stable error code.</figcaption>
    </figure>
  );
}

export function FairnessBars() {
  const rows = [
    { tenant: "learning-lab", leases: 3, next: false },
    { tenant: "partner-team", leases: 0, next: true },
    { tenant: "research-pilot", leases: 1, next: false },
  ];
  return (
    <figure className="card fairness" aria-label="Fair claim order by in-flight leases">
      <svg viewBox="0 0 760 160" role="img" aria-labelledby="fair-title">
        <title id="fair-title">Bars show in-flight leases per tenant; the tenant with none is claimed next</title>
        {rows.map((row, index) => (
          <g key={row.tenant} transform={`translate(0 ${index * 48})`}>
            <text x={0} y={30} className="svg-label-left">{row.tenant}</text>
            <rect x={160} y={12} width={row.leases * 120 + 6} height={26} rx={6} className={row.next ? "bar-next" : "bar"} />
            <text x={170 + row.leases * 120} y={30} className="svg-label-left">{row.leases} in flight</text>
          </g>
        ))}
      </svg>
      <figcaption>The claim order follows the shortest bar first. The tenant highlighted in teal is served next.</figcaption>
    </figure>
  );
}

export default function Knowledge({ page, module, setModule, source }: {
  page: string; module: string; setModule: (module: string) => void; source: string;
}) {
  return (
    <section className="fade-in">
      <div className="section-heading">
        <span className="eyebrow">KNOWLEDGE BASE / P09</span>
        <h1>{page}</h1>
        <p>How work is leased, recovered and accounted for when several workers share one queue.</p>
      </div>
      {page === "About this Project" && (
        <>
          <article className="hero knowledge-hero">
            <div>
              <span className="pill">CHAPTER 09 / RUNTIME</span>
              <h2>Many workers.<br />One queue.<br />Every lease accounted for.</h2>
              <p>Submit bounded jobs, watch them move from queue to lease to worker, and see what happens when a worker stalls, is cancelled or dies after a side effect has started.</p>
            </div>
            <ShieldCheck size={100} strokeWidth={1} />
          </article>
          <Architecture />
          <LeaseCycle />
          <RetryFlow />
          <FairnessBars />
          <div className="knowledge-grid">
            <article className="card"><BookOpen className="teal" /><h2>Leases make claims safe</h2>
              <p>A claim is one conditional update. Two workers cannot both win the same task, and a worker that loses its lease cannot write over the new owner.</p></article>
            <article className="card"><Layers className="teal" /><h2>Fairness is explicit</h2>
              <p>Candidates are ordered by the tenant's in-flight leases, then priority, then age, so a burst from one tenant does not starve the others.</p></article>
            <article className="card"><ShieldCheck className="teal" /><h2>Unknown is a valid outcome</h2>
              <p>When a side effect started and the worker vanished, the runtime records unknown_outcome. It does not guess success and it does not retry a possible duplicate.</p></article>
            <article className="card"><CheckCircle2 className="teal" /><h2>Honest measurements</h2>
              <p>Latency percentiles come from recorded task timings in PostgreSQL. The fixture jobs are deterministic, so they measure the runtime, not a model.</p></article>
          </div>
        </>
      )}
      {page === "Term Glossary" && (
        <div className="glossary-grid">
          {glossary.map(([term, definition], index) => (
            <article className="card" key={term}>
              <span className="term-number">{String(index + 1).padStart(2, "0")}</span>
              <h2>{term}</h2>
              <p>{definition}</p>
            </article>
          ))}
        </div>
      )}
      {page === "Tools & Frameworks" && (
        <div className="tools-grid">
          {tools.map(([name, description, tag]) => (
            <article className="card tool-card" key={name}>
              <span className="tag">{tag}</span>
              <Layers size={24} className="teal" />
              <h2>{name}</h2>
              <p>{description}</p>
            </article>
          ))}
        </div>
      )}
      {page === "Code Explained" && (
        <>
          <div className="card code-intro">
            <Code2 className="teal" />
            <div>
              <h2>Read the code that is actually running</h2>
              <p>These are allowlisted modules, read from the API container. Configuration, keys and environment files are never exposed.</p>
            </div>
          </div>
          <div className="tabs" role="tablist" aria-label="Source modules">
            {sourceModules.map((name) => (
              <button key={name} className={module === name ? "selected" : ""} onClick={() => setModule(name)}>{name}.py</button>
            ))}
          </div>
          <div className="code-caption">{moduleCaptions[module]}</div>
          <pre className="source-code"><code>{source || "Connect to the API to load source."}</code></pre>
        </>
      )}
    </section>
  );
}
