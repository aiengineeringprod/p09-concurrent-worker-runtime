import { describe, expect, it } from "vitest";
import {
  buildSubmission, canCancel, defaultForm, isTerminal, leaseFraction, leaseRisk, scoreAnswers, sortLeases,
  statusTone, workerLabel,
} from "./logic";
import type { Lease } from "./types";

describe("lease arithmetic", () => {
  const now = "2026-12-03T10:00:00.000Z";
  it("reports the remaining share of the window and clamps it", () => {
    expect(leaseFraction("2026-12-03T10:00:05.000Z", now, 10)).toBeCloseTo(0.5);
    expect(leaseFraction("2026-12-03T10:00:20.000Z", now, 10)).toBe(1);
    expect(leaseFraction("2026-12-03T09:59:00.000Z", now, 10)).toBe(0);
    expect(leaseFraction("not-a-date", now, 10)).toBe(0);
    expect(leaseFraction(now, now, 0)).toBe(0);
  });

  it("colours risk by remaining share", () => {
    expect(leaseRisk(0.9)).toBe("ok");
    expect(leaseRisk(0.3)).toBe("warn");
    expect(leaseRisk(0.1)).toBe("bad");
  });

  it("orders leases by the soonest expiry first", () => {
    const base = { tenant_id: "t", job_type: "echo", status: "running", lease_owner: "w", attempt: 1,
      spent_units: 0, budget_units: 5, effect_started: false, lease_expires_at: "" };
    const leases: Lease[] = [
      { ...base, task_id: "late", lease_expires_at: "2026-12-03T10:00:09.000Z" },
      { ...base, task_id: "soon", lease_expires_at: "2026-12-03T10:00:02.000Z" },
    ];
    expect(sortLeases(leases).map((l) => l.task_id)).toEqual(["soon", "late"]);
  });
});

describe("status and worker vocabulary", () => {
  it("maps statuses to tones and terminal sets", () => {
    expect(statusTone("succeeded")).toBe("ok");
    expect(statusTone("cancel_requested")).toBe("warn");
    expect(statusTone("unknown_outcome")).toBe("bad");
    expect(isTerminal("unknown_outcome")).toBe(true);
    expect(isTerminal("running")).toBe(false);
  });

  it("allows cancelling only queued or running tasks", () => {
    expect(canCancel({ status: "queued" })).toBe(true);
    expect(canCancel({ status: "running" })).toBe(true);
    expect(canCancel({ status: "succeeded" })).toBe(false);
  });

  it("names every worker state", () => {
    expect(workerLabel("busy")).toBe("Running a task");
    expect(workerLabel("crashed")).toBe("Crashed, recovering");
    expect(workerLabel("stopped")).toBe("Stopped");
    expect(workerLabel("idle")).toBe("Waiting for work");
  });
});

describe("submission builder", () => {
  it("builds the payload for each job type", () => {
    expect(buildSubmission(defaultForm, "p").payload).toEqual({ message: "hello from the console" });
    expect(buildSubmission({ ...defaultForm, job_type: "slow", steps: 2, step_ms: 50 }, "p").payload)
      .toEqual({ steps: 2, step_ms: 50 });
    expect(buildSubmission({ ...defaultForm, job_type: "flaky", fail_times: 1 }, "p").payload).toEqual({ fail_times: 1 });
    expect(buildSubmission({ ...defaultForm, job_type: "side_effect", drop_ack: true }, "p").payload).toEqual({ drop_ack: true });
  });

  it("refuses out-of-range values at the boundary", () => {
    expect(() => buildSubmission({ ...defaultForm, job_type: "slow", steps: 6 }, "p")).toThrow(RangeError);
    expect(() => buildSubmission({ ...defaultForm, deadline_ms: 99 }, "p")).toThrow(RangeError);
    expect(() => buildSubmission({ ...defaultForm, budget_units: 0 }, "p")).toThrow(RangeError);
    expect(() => buildSubmission({ ...defaultForm, priority: 1.5 }, "p")).toThrow(RangeError);
    expect(buildSubmission({ ...defaultForm, deadline_ms: 100, budget_units: 100, max_attempts: 5, priority: 9 }, "p")
      .max_attempts).toBe(5);
  });

  it("truncates an over-long echo message to the contract limit", () => {
    const body = buildSubmission({ ...defaultForm, message: "x".repeat(300) }, "p");
    expect((body.payload as { message: string }).message).toHaveLength(200);
  });
});

describe("quiz scoring", () => {
  it("counts only answers that match the correct option", () => {
    expect(scoreAnswers([0, 2, 1], { 0: 0, 1: 2, 2: 0 })).toBe(2);
  });

  it("gives no credit for unanswered questions", () => {
    expect(scoreAnswers([0, 1, 2], {})).toBe(0);
  });
});
