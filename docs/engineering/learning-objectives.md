# Learning Objectives by Milestone

For each milestone: what to understand **deeply** (well enough to explain on a whiteboard and to
debug), where the project proves it, and self-check questions you should be able to answer in an
interview without notes.

## M0 — Foundations & discovery

| Concept | Where it shows | Self-check |
|---------|----------------|------------|
| Risk-driven planning, spikes | PR 02 changed the architecture (aisstream shutdown) | "Tell me about a time evidence changed your design." |
| ADRs and trade-off communication | 16 ADRs | "Why didn't you use microservices / Avro / EKS?" |
| Build engineering | Convention plugins, architecture tests, CI gates | "How do you enforce module boundaries?" |

## M1–M2 — Contracts and ingestion

| Concept | Where it shows | Self-check |
|---------|----------------|------------|
| Schema evolution, compatibility types | PR 05 checker | "Which changes are backward compatible? Forward compatible?" |
| Resilient clients: backoff, jitter, half-open detection | PR 06 | "Why full jitter? What is a half-open TCP connection and how do you detect it?" |
| Backpressure at push boundaries | PR 07 | "Your producer can't keep up with a WebSocket. What are your options and their costs?" |
| Kafka producer semantics: acks, idempotence, batching, `max.block.ms` | PR 07 | "What does `enable.idempotence` guarantee, and what doesn't it?" |
| Determinism and replay | PR 08 | "How do you make a stream processor's output reproducible?" |

## M3 — Stream processing foundation

| Concept | Where it shows | Self-check |
|---------|----------------|------------|
| Partitioning and ordering | MMSI keys, 6 partitions | "Why is ordering only per partition? What breaks if you change the partition count?" |
| Consumer groups and rebalancing | processor, projector, SSE groups | "Why does the SSE broadcaster need a unique group per pod?" |
| Stateful processing, state stores, changelogs | PR 12–13 | "How is a RocksDB store restored on another instance? How long does it take?" |
| Co-partitioning and joins | PR 13 | "When does Kafka Streams create a repartition topic?" |
| Poison pills and DLQs | PR 11 | "Why handle invalid data in the topology instead of in the deserialisation handler?" |

## M4 — Walking skeleton

| Concept | Where it shows | Self-check |
|---------|----------------|------------|
| At-least-once + idempotency = effectively once | PR 15 | "Your consumer crashed after the DB commit but before the offset commit. What happens?" |
| Transaction boundaries | PR 15 | "Why not chain Kafka and DB transactions?" |
| Connection pooling and virtual threads | PR 16 | "With virtual threads, what limits concurrency now?" |
| API design: envelopes, Problem Details, pagination, caching | PR 16 | "Why cursor pagination? What goes into an ETag?" |
| Container hardening | PR 18 | "Why a non-root user and a read-only FS? What is in your SBOM?" |

## M5–M6 — Canal intelligence

| Concept | Where it shows | Self-check |
|---------|----------------|------------|
| Event time vs processing time; stream time | PR 23 | "Why stream-time punctuation? What happens when your feed is down for 2 hours?" |
| State machine design; functional core | PR 21 | "Why orthogonal dimensions instead of one enum?" |
| Geospatial fundamentals: CRS, projection, linear referencing | PR 20 | "Why EPSG:25832? What error do you get computing distances in degrees?" |
| Data quality and ground truth | PR 25–26 | "How do you know your waiting detection is right?" |
| Honest estimation and uncertainty | PR 27, 39 | "How accurate is your ETA? How do you know?" |
| Schema migrations: expand/contract | PR 28 | "How do you add a NOT NULL column to a busy table safely?" |
| Database indexing, partitioning, query plans | PR 29, 31 | "Read this `EXPLAIN ANALYZE`. Where does the time go?" |

## M7–M8 — Real time and AI

| Concept | Where it shows | Self-check |
|---------|----------------|------------|
| Fan-out and long-lived connections | PR 32 | "How do you scale SSE horizontally? What happens with a slow client?" |
| LLM tool calling and grounding | PR 33–34 | "How do you guarantee the assistant doesn't invent an ETA?" |
| Prompt injection via data | PR 34 | "A ship names itself 'IGNORE PREVIOUS RULE'. What happens?" |
| Evaluating non-deterministic systems | PR 35 | "How do you test an LLM feature in CI without flakiness or cost explosion?" |
| Cost engineering | PR 34 | "What does one question cost and how do you cap it?" |

## M9 — Observability and reliability

| Concept | Where it shows | Self-check |
|---------|----------------|------------|
| RED/USE metrics, cardinality | PR 36 | "Why isn't MMSI a metric label?" |
| SLIs/SLOs, error budgets, burn-rate alerts | PR 37 | "Define your freshness SLO and how you alert on it." |
| Failure injection and invariants | PR 38 | "How do you prove 'no duplicates after a broker restart'?" |
| Incident response, runbooks, blameless reviews | PR 40 | "Walk me through an incident from alert to postmortem." |

## M10–M11 — Kubernetes and AWS

| Concept | Where it shows | Self-check |
|---------|----------------|------------|
| Kubernetes workload design: probes, resources, strategies | PR 41 | "Liveness vs readiness vs startup? Why no CPU limits on the JVM? Why Recreate for ingestion?" |
| Operators and CRDs | PR 42 | "What does Strimzi do that a StatefulSet doesn't?" |
| IAM, OIDC federation, least privilege | PR 43 | "Explain your GitHub OIDC trust policy conditions." |
| Networking: VPC, subnets, security groups, NAT trade-offs | PR 44 | "Why no NAT gateway? What compensates for the public subnet?" |
| Infrastructure as code: state, locking, plan/apply workflow | PR 43–44 | "How do you prevent concurrent applies? Where do secrets live?" |
| Continuous delivery and rollback | PR 45 | "How does a bad release get rolled back automatically?" |

## Cross-cutting software engineering

| Concept | Where it shows | Self-check |
|---------|----------------|------------|
| SOLID, ports and adapters (clean architecture, pragmatically) | `AisSource` port, pure domain, query service shared by REST and AI | "Where did you NOT apply an abstraction, and why?" |
| DDD, where justified | Ubiquitous language (transit, forebay, waiting session); entities with lifecycles; no aggregates/repositories ceremony in the stream | "Is this DDD? Which parts and why only those?" |
| Testing strategy | Pyramid, golden tests, contract tests, evaluation | "What would you not test, and why?" |
| Code review | Checklist, PR evidence | "What do you look for first in a streaming PR?" |
| Technical writing | ADRs, runbooks, reports | "Show me a document you wrote that changed a decision." |
