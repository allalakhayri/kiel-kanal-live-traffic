# ADR-0012: Transparent, backtested ETA: v1 distance/speed, v2 historical segments

- **Status:** Proposed (for review)
- **Date:** 2026-12-10
- **Related:** FR-PRC-7, R4, NFR-12, PR 27, PR 39, [04-maritime-domain §7](../architecture/04-maritime-domain.md)

## Context

Canal transit time is dominated by factors absent from AIS: lock cycles, siding waits for
oncoming large vessels (size-based traffic groups), pilotage and convoying. A naive
distance/speed ETA can be off by hours. Presenting it as authoritative would be misleading. Users,
and the AI assistant, must see the method and the uncertainty.

## Decision

- **v1 (PR 27):** distance along the centreline / EWMA speed clamped to plausible canal speeds,
  with a ±20 % speed band. Target: the next lock or exit in the direction of travel. Explicit
  `excludes: [LOCK_WAITING, SIDING_STOPS]`. Computed in the stream.
- **v2 (PR 39):** sum of historical median segment times (10 km segments × direction × size class)
  with a p25–p75 band. Used only when every remaining segment has n ≥ 20. Computed at query time from
  an hourly materialised view.
- **Backtesting is mandatory before v2 becomes the default:** MAE and P90 error per distance
  bucket, and band coverage, published in `docs/reports/eta-backtest.md`.
- No ML model in scope. Every ETA carries `method`, band and `computedAt`. The wording is always
  "estimated", never "scheduled".

## Alternatives considered

| Alternative | Why not chosen |
|-------------|----------------|
| ML (gradient boosting) from the start | No baseline to compare against, opaque, needs much more data |
| Use the AIS-reported ETA field | Manually entered, often stale, refers to the voyage destination, not the lock |
| No ETA | The feature is in the brief and is a good vehicle for showing honest uncertainty |

## Consequences

- Positive: explainable, testable, measurable; the backtest report is a strong portfolio artefact.
- Negative: v1 is visibly imprecise. That is mitigated by bands and wording, and is a deliberate choice.

## Revisit when

- Backtests show v2's error is dominated by factors an ML model could learn (e.g. opposing traffic).
