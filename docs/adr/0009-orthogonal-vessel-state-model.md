# ADR-0009: Orthogonal vessel state dimensions plus a transit entity

- **Status:** Proposed (for review)
- **Date:** 2026-12-10
- **Related:** FR-PRC-4..8, [04-maritime-domain §4–6](../architecture/04-maritime-domain.md)

## Context

The brief proposed a single linear state machine:
`UNKNOWN → APPROACHING → ENTERED_CANAL → INSIDE_CANAL → APPROACHING_LOCK → WAITING_AT_LOCK → TRANSITING_LOCK → EXITED`.
Real traffic contains sidings, turn-backs, signal loss, voyages starting mid-canal, side entries
(Gieselau Canal), ferries, and post-exit stops in lock forebays. One enum cannot represent
"in the canal, stationary, stale, on transit #123" without a combinatorial explosion, and it mixes
moments (entered, exited) with durations (inside, waiting).

## Decision

Model the vessel as **independent dimensions** plus **entities with lifecycles**:

- `location` (geofence-derived, with hysteresis)
- `motion` (displacement-window-derived, with hysteresis)
- `freshness` (report-age-derived, class-aware, stream-time based)
- `activity` (a **derived** label: a pure function of the above plus short history and category)
- `transit` (entity: NONE → IN_PROGRESS → COMPLETED / ABANDONED / UNRESOLVED)
- `lockWait` (entity: session with start, merge rules, end reason, quality)

Moments become **events** (`TRANSIT_STARTED`, `LOCK_ENTERED`, …). Each dimension's transition
logic is a pure function with exhaustive table-driven tests.

## Alternatives considered

| Alternative | Why not chosen |
|-------------|----------------|
| Single linear enum (brief) | Cannot represent concurrent facts. Ambiguous durations. Brittle under real data. |
| Hierarchical state machine library (e.g. Spring Statemachine) | Heavy. Hides logic in configuration. Harder to make deterministic and pure. |
| Rules engine | Opaque. Poor testability for temporal rules. |

## Consequences

- Positive: each dimension is simple and testable; the activity label is explainable ("WAITING
  because: in forebay, stationary 12 min, not post-exit, not at berth"); new rules are local changes.
- Negative: more types; consistency between dimensions must be ensured by derivation and not
  by storage (activity is never stored independently of its inputs in the tracker).

## Revisit when

- The derived activity rules need ML-based classification (out of scope).
