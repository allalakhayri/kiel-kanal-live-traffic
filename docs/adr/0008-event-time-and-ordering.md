# ADR-0008: Event time from reception, per-vessel order guard, stream-time punctuation

- **Status:** Proposed (for review)
- **Date:** 2026-12-10
- **Related:** NFR-2, FR-PRC-2, FR-PRC-8, [03-streaming-design §5](../architecture/03-streaming-design.md)

## Context

- AIS position reports contain only a UTC second (0–59) [Verified]. There is no full timestamp.
- aisstream's `MetaData` timestamp field is not documented [Verified absence]. Other providers differ.
- Kafka Streams offers stream time and grace periods, not watermarks.
- Silence detection ("vessel lost") needs timers. Wall-clock timers break replay determinism, and
  they produce mass false "lost" events when **our** feed is down.

## Decision

1. `receivedAt` (ingestion UTC clock, NTP) becomes the raw record timestamp.
2. The processor derives `eventTime`: a documented provider timestamp if it is within ±5 min of
   `receivedAt`, otherwise `receivedAt`, optionally refined by the AIS UTC second. Outputs carry
   `timestamp = eventTime`.
3. A **per-vessel order guard** drops positions older than the last applied one (counted, not applied).
4. Timeouts use **stream-time punctuation** (60 s). A stream-time jump larger than 5 min is a
   **feed gap**: emit `FEED_GAP_DETECTED`, grant a grace period, and downgrade affected wait sessions.
5. Domain code receives time as a parameter. It never reads the clock.

## Alternatives considered

| Alternative | Why not chosen |
|-------------|----------------|
| Wall-clock punctuation | Non-deterministic in replay. False LOST events during our own outages. |
| Reorder buffer per vessel (hold N seconds and sort) | Adds latency for a rare problem. A guard that drops is simpler and measurable. |
| Windowed aggregations with grace periods for states | States are not window-shaped. Statistics are computed from sessions in SQL. |

## Consequences

- Positive: deterministic replay; correct behaviour during feed outages; simple reasoning.
- Negative: durations have ± seconds of error (reception jitter); at most one report of a
  reordered pair is lost; idle partitions don't advance stream time (fine at our volume, and
  documented).

## Revisit when

- A provider offers trustworthy receiver timestamps (switch the event-time source; versioned config).
- Partition idleness causes visible staleness delays (consider per-partition heartbeats from ingestion).
