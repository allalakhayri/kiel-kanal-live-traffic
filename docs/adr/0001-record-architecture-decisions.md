# ADR-0001: Record architecture decisions

- **Status:** Accepted
- **Date:** 2026-12-10
- **Related:** all ADRs

## Context

This is a solo project that should show how decisions are made, not only what was built. Decisions made
without a record get re-argued, forgotten or silently reversed. Reviewers and hiring managers need
to see the reasoning, the alternatives and the accepted costs.

## Decision

We record every significant decision as a Markdown ADR in `docs/adr/`, numbered sequentially,
using [0000-template.md](0000-template.md). An ADR is significant if it is hard to reverse, affects
more than one component, or trades off a quality attribute.

Rules:

- ADRs are immutable once accepted. A change of mind creates a new ADR that supersedes the old
  one, and the old one gets a "Superseded by" link.
- PRs that implement or change a decision link the ADR. Reviewers check that the code matches it.
- Every ADR has a "Revisit when" section with observable triggers.

## Alternatives considered

| Alternative | Why not chosen |
|-------------|----------------|
| Decisions in a wiki | Drifts from the code. Not reviewed in PRs. |
| Decisions only in PR descriptions | Hard to find. No status lifecycle. |
| No formal record | Loses the main portfolio value: visible judgment |

## Consequences

- Positive: traceable reasoning, a better review discussion, interview material.
- Negative: writing overhead (≈ 30 min per ADR). Accepted.

## Revisit when

Never for this project. The format may evolve via a superseding ADR.
