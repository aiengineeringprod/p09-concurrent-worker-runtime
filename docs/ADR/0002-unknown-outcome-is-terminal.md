# ADR 0002: Unknown outcome is terminal and never retried automatically

**Status:** accepted. **Date:** 2026-12-03.

## Context
A worker can record a side effect and then die before it reports. The external result is then unknown. A retry could duplicate a charge or a write.

## Decision
The side-effect ledger row and `tasks.effect_started` are written before the commit step. The reaper treats an expired lease with `effect_started = true` as `unknown_outcome`, a terminal state, and never requeues it. The taxonomy marks `unknown_remote_outcome` as not retryable.

## Consequences
- Operators must reconcile the external system before re-submitting. Reconciliation tooling is deferred.
- Some work is reported as unknown when it may in fact have succeeded. This is preferred over a silent duplicate.
- Spend for the crashed attempt is not persisted, so `spent_units` can under-count (documented in the README).
