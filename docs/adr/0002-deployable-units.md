# ADR-0002: Three backend deployables from one monorepo, not microservices

- **Status:** Proposed (for review)
- **Date:** 2026-12-10
- **Related:** NFR-11, R7, [02-system-architecture](../architecture/02-system-architecture.md)

## Context

The brief asks whether multiple microservices are needed. The system has one developer, one
domain (vessel traffic in one canal) and small data volumes. Microservices pay off with
independent teams, independent release cadences and very different scaling needs. Here only the
last of these partly applies, so the split must be justified by **runtime characteristics**, not
by domain fashion.

The runtime characteristics differ:

- AIS ingestion must be a **singleton**: provider connection limits (aisstream: 3 subscribed
  connections per account [Verified]), and duplicate subscriptions would duplicate data. A
  redeploy of the API must not drop the feed.
- Stream processing is **stateful** (RocksDB + changelogs). Restarts trigger rebalances and
  restoration. It should not restart with every API change.
- The API is **stateless** and scales horizontally. The AI assistant is a feature of the API.

## Decision

Build one Gradle monorepo producing **three backend deployables plus one static web app**:

1. `ingestion` (singleton, Recreate strategy)
2. `processor` (Kafka Streams, 1..6 instances)
3. `api` (projections + REST + SSE + assistant module)
4. `web` (static nginx)

Shared logic lives in libraries (`libs/domain`, `libs/geo`, `libs/events`, `libs/ais-decoder`),
not in services. Module boundaries are enforced by Gradle dependencies and architecture tests.

## Alternatives considered

| Alternative | Pros | Cons | Why not chosen |
|-------------|------|------|----------------|
| Single Spring Boot app (ingestion + Streams + API) | Simplest deployment | Singleton ingestion blocks API scaling. Every deploy restarts Streams and the feed. Mixed failure domains. | Runtime characteristics conflict |
| 6+ microservices (ingestion, normaliser, tracker, ETA, projector, API, assistant) | "Microservice" talking points | Many network hops, many deployments, distributed debugging, no team boundaries to justify them | Accidental complexity for a solo developer |
| Assistant as a 4th service | Secret isolation, independent scaling | One more deployable and an HTTP hop | Not needed yet ([ADR-0013](0013-ai-assistant-architecture.md)) |
| Projector as a separate service | Isolates write load from read serving | One more deployable. The load is tiny. | Not needed. Extractable later. |

## Consequences

- Positive: small operational surface; each deployable has a clear reason to exist; one CI
  pipeline; atomic cross-module refactoring.
- Negative: the api has two roles (projection writer + query server). Mitigated by package
  boundaries and separate consumer groups. It can be split if write load ever affects latency.
- Follow-up: architecture tests in PR 03 (module rules) and PR 33 (assistant → query only).

## Revisit when

- Projection write load measurably affects API p95 latency (split out the projector).
- The assistant needs separate scaling, secrets or release cadence (extract a service).
- A second team owns part of the system.
