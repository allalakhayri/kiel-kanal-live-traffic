# Kiel Canal Live Traffic

**Kurzbeschreibung (Deutsch):** Kiel Canal Live Traffic ist eine ereignisgesteuerte Plattform für den Schiffsverkehr
im Nord-Ostsee-Kanal. Sie verarbeitet AIS-Positionsdaten mit Apache Kafka und Kafka Streams, speichert sie in
PostgreSQL/PostGIS und stellt sie über eine Spring-Boot-API bereit. Ziel ist es, Kanaleinfahrten, Ankunftszeiten und
Wartezeiten an den Schleusen Brunsbüttel und Kiel-Holtenau zu erkennen. Aktueller Stand: Architektur mit 16 ADRs,
AIS-Datenanalyse, Gradle-Build mit CI und eine lokale Kafka- und PostGIS-Umgebung; die Stream-Verarbeitung folgt als Nächstes.

A real-time vessel tracking and intelligence platform for the Kiel Canal (Nord-Ostsee-Kanal), one of the
world's busiest artificial waterways. It turns raw AIS ship positions into canal-specific facts:
which vessels are in the canal, when they entered, when they will reach the next lock or exit, and how long
ships are waiting at the Brunsbüttel and Kiel-Holtenau locks.

> **Status: early implementation.** What exists today:
>
> - architecture baseline, 16 architecture decision records and a 47-PR delivery roadmap ([`docs/`](docs/README.md))
> - an AIS coverage spike that changed the design: a WebSocket recorder and a DuckDB analysis suite
>   ([`tools/`](tools/), findings in [spike 0001](docs/spikes/0001-ais-coverage.md))
> - a Gradle Kotlin multi-module build with convention plugins, architecture tests and CI quality gates
>   (build, ktlint, detekt, Kover, Gitleaks, CodeQL)
> - a local Docker Compose stack: Kafka (KRaft), PostGIS and declarative topic provisioning, with a smoke test
>
> The stream processing, API, map and assistant described below are **planned, not built yet**.

![How Kiel Canal Live Traffic works: AIS positions flow through Kafka and Kafka Streams into PostGIS and the API, producing canal events](docs/assets/how-it-works.gif)

<sub>Schematic animation of the planned data flow. It is not a recording of the running system.</sub>

## What it will do

| Feature | Description |
|---------|-------------|
| **Live AIS ingestion** | Streams AIS messages for the canal area from pluggable sources (WebSocket feeds, NMEA receivers, recorded files) into Apache Kafka. |
| **Stream processing** | Kotlin Kafka Streams decodes, validates, deduplicates and orders positions per vessel, and merges static vessel data (name, type, size). |
| **Canal tracking** | Detects canal entries, exits and complete transits using versioned canal geofences and canal-kilometre positions. |
| **Lock waiting times** | Detects vessels waiting in front of the locks, records waiting sessions with quality flags, and publishes queue and wait statistics. |
| **ETA estimation** | Distance/speed ETA to the next lock or canal exit with an uncertainty band (v1), then a historical, backtested model (v2). |
| **Live map** | React + MapLibre map with canal zones, lock queues, vessel details and live updates over Server-Sent Events. |
| **AI assistant** | A Spring AI assistant that answers questions such as *"Which ships are waiting at Brunsbüttel?"* only from read-only backend tools, with a groundedness check and an evaluation suite. |
| **Production operations** | Metrics, dashboards, alerts and SLOs as code, fault-injection tests, runbooks, Helm, Terraform and continuous delivery to AWS. |

## Engineering focus

The goal is not to use many technologies. It is to show sound backend and distributed-systems judgement:

- **Explicit delivery guarantees.** Exactly-once processing inside Kafka; idempotent, order-guarded
  projections into PostgreSQL outside it.
- **Deterministic replay.** Recorded AIS traffic is a first-class source, so every bug can be reproduced and
  every rule change is checked against golden-file replay tests.
- **Honest uncertainty.** ETAs carry uncertainty bands and are backtested; waiting sessions carry data-quality flags.
- **A grounded AI assistant.** The model can only answer from tool results, and an evaluation suite checks it does not invent ships or numbers.
- **Cost-aware cloud.** A realistic AWS setup for about $38/month with scheduled shutdown, instead of a $300+/month reference stack.

## Architecture

An event-driven system with **three backend deployables** from one Gradle monorepo, plus a web app.
Business rules live in pure Kotlin libraries with no Spring, Kafka or database dependencies; the applications are thin adapters around them.

```mermaid
flowchart LR
  subgraph Sources["AIS sources (pluggable)"]
    S1["WebSocket feed<br/>(aisstream protocol)"]
    S2["NMEA AIVDM<br/>(archives, local receiver)"]
    S3["Recorded JSONL<br/>(replay)"]
  end

  ING["ingestion<br/>Spring Boot, 1 replica"]

  subgraph Kafka["Apache Kafka (KRaft)"]
    RAW[[ais.raw.v1]]
    POS[[ais.position.v1]]
    STATE[[vessel.state.v1]]
    EVT[[vessel.events.v1]]
  end

  PROC["processor<br/>Kotlin Kafka Streams<br/>decode, dedup, enrich,<br/>canal state, waits, ETA"]

  subgraph API["api (Spring Boot)"]
    PROJ[projectors]
    REST[REST + OpenAPI]
    SSE[SSE]
    AI["assistant<br/>(Spring AI tools)"]
  end

  DB[(PostgreSQL + PostGIS)]
  WEB["web<br/>React + MapLibre"]
  LLM[LLM provider]

  S1 & S2 & S3 --> ING --> RAW --> PROC
  PROC --> POS & STATE & EVT
  POS & STATE & EVT --> PROJ --> DB
  REST & AI --> DB
  STATE --> SSE
  WEB -->|REST / SSE / chat| REST & SSE & AI
  AI --> LLM
```

| Deployable | Responsibility | Why it is separate |
|------------|----------------|--------------------|
| `ingestion` | Connects to AIS sources, publishes raw envelopes to Kafka, records traffic for replay | Must be a singleton (provider connection limits); API deploys must not drop the feed |
| `processor` | Kafka Streams topology: validation, deduplication, ordering, enrichment, canal state machine, lock waits, ETA | Stateful (RocksDB); rebalances must not be triggered by API deploys |
| `api` | Projects events into PostgreSQL, serves REST and SSE, hosts the AI assistant module | Stateless, scales horizontally |
| `web` | Live map and canal views | Static assets |

**Kafka topics** are keyed by MMSI (vessel identifier) with 6 partitions: `ais.raw.v1`, `ais.position.v1`,
`ais.static.v1`, `vessel.static.v1` (compacted), `vessel.state.v1` (compacted), `vessel.events.v1` and `ais.dlq.v1`.
Event contracts are JSON with JSON Schema, checked for compatibility in CI.

**Vessel state** is modelled as independent dimensions (location, motion, data freshness, activity) plus a transit entity,
rather than one linear state machine. Canal geometry is a versioned GeoJSON dataset; distances are computed in UTM 32N (EPSG:25832).

Full details: [System architecture](docs/architecture/02-system-architecture.md) ·
[Streaming design](docs/architecture/03-streaming-design.md) ·
[Maritime domain](docs/architecture/04-maritime-domain.md) ·
[Data model and API](docs/architecture/05-data-and-api.md) ·
[AI assistant](docs/architecture/06-ai-assistant.md) ·
[Testing, observability, security](docs/architecture/07-quality-observability-security.md) ·
[Deployment and cost](docs/architecture/08-deployment-and-cost.md)

### Key decisions

| Decision | Choice | ADR |
|----------|--------|-----|
| Deployables | Three services from one monorepo, not microservices | [0002](docs/adr/0002-deployable-units.md) |
| AIS sources | Pluggable source port; replay as a first-class source | [0003](docs/adr/0003-ais-source-strategy.md) |
| Event backbone | Kafka for replay and decoupling (not for volume), Kafka Streams for stateful processing | [0004](docs/adr/0004-kafka-and-kafka-streams.md) |
| Delivery semantics | Exactly-once inside Kafka, idempotent projections outside | [0007](docs/adr/0007-delivery-semantics.md) |
| State model | Orthogonal vessel state dimensions plus a transit entity | [0009](docs/adr/0009-orthogonal-vessel-state-model.md) |
| Persistence | PostgreSQL/PostGIS with `JdbcClient` and Flyway, no JPA; partitioned history | [0011](docs/adr/0011-persistence-postgis-jdbc.md) |
| ETA | Transparent v1 (distance/speed), backtested v2 (historical segments) | [0012](docs/adr/0012-eta-strategy.md) |
| AI assistant | Module inside `api` with read-only tools over the query service | [0013](docs/adr/0013-ai-assistant-architecture.md) |
| Cloud | Terraform-provisioned single-node k3s on EC2 + RDS, no NAT, scheduled shutdown | [0015](docs/adr/0015-cloud-deployment-target.md) |
| Data licensing | Licence-clean public demo, minimised personal data | [0016](docs/adr/0016-data-licensing-and-privacy.md) |

All 16 records: [`docs/adr/`](docs/adr/).

## Tech stack

| Area | Technologies |
|------|--------------|
| Language | Kotlin 2.x on Java 21 LTS |
| Backend | Spring Boot, Spring AI |
| Streaming | Apache Kafka 4.x (KRaft), Kafka Streams |
| Data | PostgreSQL 16+ with PostGIS 3, Flyway, JTS + proj4j |
| Frontend | React, TypeScript, Vite, MapLibre GL JS |
| Testing | JUnit 5, Testcontainers, TopologyTestDriver, golden-file replay tests, Toxiproxy |
| Observability | Micrometer, Prometheus, Grafana, structured JSON logs, OpenTelemetry |
| Delivery | Docker, Helm, Strimzi, Terraform, k3s on AWS EC2, Amazon RDS, GitHub Actions with OIDC |

Exact versions are pinned in PR 03.

## Data sources

aisstream.io, the original live source, shuts down on 31 December 2026. The design therefore does not
depend on one provider: a source port accepts the aisstream WebSocket protocol (also offered by
Open Waters AIS), NMEA AIVDM from archives such as the BSH Kiel AIS data or a local receiver, and recorded traffic.
The public demo runs on licence-clean replayed data. See [ADR-0003](docs/adr/0003-ais-source-strategy.md).

## Roadmap

47 pull requests in 13 milestones, each with objective, scope, tests, acceptance criteria and a Definition of Done.
Estimated at about 108 ideal engineer-days.

| Milestone | PRs | Outcome | Checkpoint |
|-----------|-----|---------|------------|
| M0 Foundations & discovery | 01–03 | Architecture baseline, AIS coverage evidence, build and CI | |
| M1 Local platform & contracts | 04–05 | Kafka and PostGIS in Docker Compose; versioned event contracts | |
| M2 AIS ingestion | 06–09 | Live, replay and NMEA sources publishing to Kafka | |
| M3 Stream processing foundation | 10–13 | Clean, ordered, deduplicated, enriched positions | |
| M4 Walking skeleton | 14–19 | Database projection, live API, map, hardened images, end-to-end test | **A: walking skeleton** |
| M5 Canal model & vessel tracking | 20–24 | Geofences, state model, transits, golden-file tests | |
| M6 Lock waits, ETA & canal views | 25–30 | Waiting detection, ETA v1, canal API and UI | **B: core product** |
| M7 History & real time | 31–32 | Track history, Server-Sent Events | |
| M8 AI assistant | 33–35 | Grounded tool-calling assistant with evaluation | **C: assistant** |
| M9 Observability & reliability | 36–40 | Metrics, dashboards, alerts, fault injection, ETA v2, game day | **D: production-ready locally** |
| M10 Kubernetes | 41–42 | Helm chart validated on kind, Strimzi | |
| M11 AWS & continuous delivery | 43–45 | Terraform, k3s + RDS, release pipeline with rollback | **E: running in AWS** |
| M12 Hardening & presentation | 46–47 | Security review, final documentation, demo | **F: portfolio-ready** |

Full roadmap with dependencies and every PR specification: [`docs/roadmap/`](docs/roadmap/README.md).

## Repository layout (target)

```text
.
├── apps/
│   ├── ingestion/      # Spring Boot: AIS sources, Kafka publisher, recorder
│   ├── processor/      # Spring Boot + Kafka Streams topology
│   ├── api/            # Spring Boot: projectors, REST, SSE, assistant module
│   └── web/            # React + TypeScript + Vite + MapLibre
├── libs/
│   ├── domain/         # pure Kotlin: AIS model, state model, waiting detection, ETA
│   ├── geo/            # canal geometry, spatial index, canal-km referencing
│   ├── events/         # event contracts, JSON Schemas, serdes
│   └── ais-decoder/    # aisstream JSON and NMEA AIVDM decoders
├── build-logic/        # Gradle convention plugins
├── data/               # canal geofences (GeoJSON) and licence-clean replay fixtures
├── deploy/             # Docker Compose, Helm chart, dashboards and alert rules
├── infra/terraform/    # AWS infrastructure
└── docs/               # architecture, ADRs, roadmap, engineering guides
```

## Getting started

Requirements: JDK 21 and Docker.

```bash
./gradlew build                                   # compile, lint, test, coverage
docker compose -f deploy/compose/docker-compose.yml up -d   # Kafka (KRaft), PostGIS, topic provisioning
python3 deploy/compose/verify-stack.py            # smoke test: topics, listeners, produce/consume, PostGIS
```

The first end-to-end run (replayed ships on a live map) arrives at Checkpoint A.

## Documentation

| Document | Contents |
|----------|----------|
| [Documentation index](docs/README.md) | Overview of all documents and how claims are labelled |
| [Executive summary](docs/planning/00-executive-summary.md) | Goals, critical findings, stack, timeline |
| [Requirements and risks](docs/planning/01-requirements-and-risks.md) | Functional and non-functional requirements, scope, risk register |
| [Architecture](docs/architecture/) | System, streaming, domain, data/API, assistant, quality, deployment |
| [Decision records](docs/adr/) | 16 ADRs |
| [Roadmap](docs/roadmap/README.md) | Milestones, PR index, dependencies, effort, cut lines |
| [Engineering workflow](docs/engineering/workflow.md) | PR workflow, template, Definition of Done |
