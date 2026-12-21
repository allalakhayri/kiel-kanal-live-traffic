# ADR-0004: Kafka as the event backbone, Kafka Streams for stateful processing

- **Status:** Proposed (for review)
- **Date:** 2026-12-10
- **Related:** NFR-2, NFR-3, NFR-4, [03-streaming-design](../architecture/03-streaming-design.md)

## Context

Expected input is tens of messages per second [Assumption, measured in PR 02]. **That volume
does not justify Kafka.** PostgreSQL could ingest it directly. The design must stand on other
grounds, and it does:

1. **Replay and reprocessing:** derived state (waits, transits, ETA) will be wrong at first and
   will be improved. A retained raw log lets us recompute everything with a new algorithm.
2. **Decoupling and buffering:** the provider pushes and does not wait. Kafka absorbs downstream
   outages (DB maintenance, processor deploys) without losing data.
3. **Per-key stateful processing:** the core logic is a per-vessel state machine with ordering,
   dedup windows and timeouts. Kafka Streams provides partitioned state, changelog-backed
   recovery, stream-time punctuation and EOS transactions.

## Decision

- Apache Kafka 4.x in KRaft mode is the backbone between ingestion, processing and projection.
- The processor uses **Kafka Streams** (DSL + Processor API for the stateful tracker) in a
  separate deployable.
- We explicitly do **not** claim Kafka is needed for throughput. The README and interviews say so.

## Alternatives considered

| Alternative | Pros | Cons | Why not chosen |
|-------------|------|------|----------------|
| Direct to Postgres (no broker) | Simplest | No replay, no buffering, state machine in SQL or in an app with ad-hoc recovery | Loses reprocessing and the learning goal |
| Plain Kafka consumers + own state in Postgres | Familiar | Re-implements partitioned state, restoration and EOS by hand. Dual-write issues. | Kafka Streams solves exactly this |
| Apache Flink | True watermarks, rich event-time support | Heavy operations (JobManager/TaskManager), a different ecosystem, less common in Spring shops | Overkill. Our time model is per-key guards, not windows. |
| Redpanda | Kafka API, single binary, lighter | Not Apache Kafka (licence and ecosystem considerations) | Kafka itself is a target CV skill. Redpanda remains a valid local substitute. |
| RabbitMQ / SQS | Simple queues | No log retention or replay, no per-key ordering at scale | Doesn't fit |

## Consequences

- Positive: reprocessing, recovery, a strong distributed-systems learning surface.
- Negative: operational weight (a broker, topics, EOS settings, RocksDB). Single-broker setups
  need special transaction-log settings. A learning curve on stream time and punctuation.
- Follow-up: topic design (ADR-0005), semantics (ADR-0007), time (ADR-0008).

## Revisit when

- The project would be simplified for a non-learning context. Direct Postgres ingestion would then be the honest answer.
- Windowed event-time analytics with heavy late data become a requirement (consider Flink).
