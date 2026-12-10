# ADR-0006: JSON + JSON Schema in the repository (no Schema Registry, for now)

- **Status:** Proposed (for review)
- **Date:** 2026-12-10
- **Related:** PR 05, [03-streaming-design §9](../architecture/03-streaming-design.md)

## Context

Events cross module boundaries and live on in topics for days. Schema evolution must be
controlled. All producers and consumers are in one repository and owned by one person. Raw
provider payloads are JSON (aisstream) or text (NMEA) and are stored unchanged.

## Decision

- Derived events are JSON (camelCase, ISO-8601 UTC, units in field names) with an explicit
  `schemaVersion`.
- Each event type has a JSON Schema in `libs/events`. Kotlin data classes are the producer-side
  model. Tests validate every produced event against its schema.
- A CI check compares schemas to the PR's base branch (`develop`) and **fails on breaking changes** (removed or renamed fields,
  type changes, newly required fields, enum value removal).
- Consumers are tolerant readers (ignore unknown fields; unknown enum values map to `UNKNOWN`).
- A breaking change means a new `*.v2` topic with a dual-write migration.

## Alternatives considered

| Alternative | Pros | Cons | Why not chosen |
|-------------|------|------|----------------|
| Avro + Confluent/Apicurio Schema Registry | Compact. Runtime compatibility enforcement. Industry-standard. | Another stateful component. Schema-ID coupling. Harder to inspect. Registry availability in the hot path. | Cost outweighs benefit for 5 internal topics with a single owner |
| Protobuf + registry | Strong typing, good evolution rules | Same operational costs, code generation | Same |
| JSON without schemas | Fastest start | Silent drift | Unacceptable |

## Consequences

- Positive: human-readable topics (easier debugging and demos), no extra infrastructure,
  compatibility enforced at build time.
- Negative: larger messages (mitigated by zstd compression); enforcement only at build time, not at
  runtime. That is acceptable because no external producers exist.

## Revisit when

- External or other-team producers/consumers appear (introduce a registry).
- Message size or CPU becomes measurable cost (consider Avro/Protobuf).
