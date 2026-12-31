# ADR-0007: Exactly-once inside Kafka, idempotent projections outside

- **Status:** Proposed (for review)
- **Date:** 2026-12-10
- **Related:** NFR-4, [03-streaming-design §6, §10](../architecture/03-streaming-design.md)

## Context

"Exactly-once" is often claimed end to end when it only holds inside Kafka. Our pipeline
has four boundaries: provider → ingestion (no replay), ingestion → Kafka, Kafka → Kafka
(Streams), and Kafka → Postgres.

## Decision

| Boundary | Semantics we implement and claim |
|----------|----------------------------------|
| Provider → ingestion | At most once (provider limitation; gaps are recorded) |
| ingestion → `ais.raw.v1` | Idempotent producer (`enable.idempotence=true`, `acks=all`). No local spool, so a crash can lose buffered records. |
| Streams | `processing.guarantee=exactly_once_v2`. Downstream consumers use `read_committed`. |
| Kafka → Postgres | At-least-once delivery + idempotent writes: deterministic `event_id` with `ON CONFLICT DO NOTHING`, and state upserts guarded by a monotonic `(as_of, seq)`. Offsets are committed after the DB commit. |

No side effects (DB writes, HTTP calls) happen inside the Streams topology.

## Alternatives considered

| Alternative | Why not chosen |
|-------------|----------------|
| Chained Kafka + DB transactions (ChainedTransactionManager) | Best-effort only. It hides the failure window instead of handling it. Deprecated in Spring. |
| Transactional outbox in Postgres | Solves DB → Kafka, not Kafka → DB. Not our direction. |
| Store offsets in Postgres in the same transaction | Valid and exact. More code (manual seek on assignment). The idempotent design already gives the same effect. Kept as an alternative. |
| Local disk spool in ingestion | Adds a durability layer for seconds of data. Disproportionate here. |

## Consequences

- Positive: correct under redelivery, crash and replay; the guarantees are explainable in an interview.
- Negative: idempotency must be designed for every new projection (a review checklist item).
  EOS adds latency (`commit.interval.ms=100`).

## Revisit when

- A projection is not naturally idempotent (consider offsets in DB).
- Loss of buffered ingestion data becomes unacceptable (consider a spool or a second ingestion path).
