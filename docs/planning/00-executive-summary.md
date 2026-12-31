# 00 — Executive Summary

## 1. What we are building

**Kiel Canal Live Traffic** is a real-time maritime traffic platform for the Kiel Canal
(Nord-Ostsee-Kanal, NOK). It ingests live AIS (Automatic Identification System) messages,
processes them as an event stream with Kafka Streams (Kotlin), derives canal-specific facts
(transits, waiting at the Brunsbüttel and Kiel-Holtenau locks, ETAs), persists current state and
history in PostgreSQL/PostGIS, and exposes the results through a REST/SSE API, a live map, and a
Spring AI assistant that may only answer from backend tools.

The project exists to demonstrate **production-grade backend and distributed-systems judgment**:
explicit guarantees, deterministic testing, honest uncertainty, operational readiness, and
cost-aware cloud delivery. It is not meant to look impressive through technology count.

## 2. Critical findings that change the original brief

These were verified on 2026-12-10 and must be read before anything else.

### 2.1 aisstream.io shuts down on 31 December 2026 — [Verified]

The aisstream.io documentation states that the service "will be deprecated and shut down on
December 31, 2026 (UTC)", that API key creation is "currently disabled", that there is "no SLA",
and that "events are not durably replayed". Direct browser connections are not permitted.

**Consequence:** a design that is hard-wired to aisstream.io would stop working three weeks
from today. The brief's assumption "the system consumes real AIS messages from aisstream.io" is
therefore replaced by:

> The system consumes real AIS from **pluggable sources** behind one ingestion port. The first
> adapter speaks the aisstream wire protocol, which also works with Open Waters' compatible
> endpoint. Recorded data replay is a **first-class source**, not just a test utility.

See [ADR-0003](../adr/0003-ais-source-strategy.md).

### 2.2 Viable sources after 1 January 2027

| Source | Live? | Kiel coverage | Licence / reuse | Role in this project |
|--------|-------|---------------|-----------------|----------------------|
| aisstream.io | until 31-Dec-2026 | unknown → measure now | no published reuse terms | Record data now (private use only) |
| Open Waters AIS (`wss://ais.openwaters.io/v0/stream`, aisstream-compatible) | yes, free personal tier | **not stated** for Germany; reads aisstream upstream until shutdown | per-source; showing records publicly = redistribution | Primary live adapter after Jan 1 **if** coverage is adequate |
| BSH Kiel AIS archive (`.log` files, 2018–2025) | no (historical) | Kiel measurement site; exact range **to verify** | Datenlizenz Deutschland – Namensnennung 2.0 (per 2025 record) | Licence-clean replay fixtures and ETA backtesting |
| Own receiver (RTL-SDR + AIS-catcher) | yes | ~20–40 km around the antenna [Assumption] | your own data | Optional stretch goal if you live near the canal |
| AISHub | yes (snapshot API) | network-dependent | requires contributing a receiver; restrictive redistribution terms | Not planned |

### 2.3 Urgent action (this week, before the roadmap is approved)

1. **Start recording raw AIS for the canal bounding box today**, from aisstream (if you
   have an existing key) **and** from Open Waters in parallel, until 31 Dec. This is the only
   chance to compare both sources over the same period and to capture a multi-week dataset for
   replay. This is PR 02, and it can run from its branch before it is merged.
2. Download one month of BSH Kiel AIS logs and check which area they cover.

## 3. Challenges to the original brief (summary)

| Brief assumption | Challenge | Decision |
|------------------|-----------|----------|
| Several services, possibly microservices | A solo project gains nothing from independent deployability of 6+ services. Coupling problems would only be simulated. | **3 deployables + 1 static web app** (ingestion, stream processor, API incl. assistant module) in one Gradle monorepo. [ADR-0002](../adr/0002-deployable-units.md) |
| Kafka is needed for scale | AIS volume for this area is small (tens of messages/s [Assumption, measured in PR 02]). Postgres alone could cope. | Kafka is justified by **buffering, replay and reprocessing**, and by per-vessel stateful processing, **not by throughput**. Say so in interviews. [ADR-0004](../adr/0004-kafka-and-kafka-streams.md) |
| Linear state machine `UNKNOWN → APPROACHING → … → EXITED` | It mixes location, motion, signal freshness and transit lifecycle into one enum. Real vessels stop at sidings, turn back, go silent and start voyages mid-canal. | **Orthogonal state dimensions** plus a separate transit entity. [ADR-0009](../adr/0009-orthogonal-vessel-state-model.md) |
| Exactly-once processing | EOS v2 covers Kafka read→process→write only. Postgres writes and LLM calls are outside it. | EOS inside Kafka, **idempotent projections** outside. [ADR-0007](../adr/0007-delivery-semantics.md) |
| AIS gives event timestamps | AIS position reports carry only a **UTC second (0–59)** [Verified: "AIS UTC-second timestamp"]. aisstream's `MetaData` time field is **not documented**. | Event time = provider/receiver time where present, otherwise ingestion receive time. Per-vessel monotonic guard. [ADR-0008](../adr/0008-event-time-and-ordering.md) |
| ETA as a feature | Lock waiting, sidings and traffic rules dominate transit time. A speed-based ETA can be off by hours. | Transparent ETA v1 (distance/speed with a band), v2 historical, **backtested**. Never presented as official. [ADR-0012](../adr/0012-eta-strategy.md) |
| JPA | Geometry types, upserts with `ON CONFLICT` and read-model queries fit SQL better than an ORM. | `JdbcClient` + Flyway + hand-written SQL. [ADR-0011](../adr/0011-persistence-postgis-jdbc.md) |
| EKS + MSK on AWS | EKS + MSK + RDS + NAT + ALB cost ≈ $300+/month. | Terraform-provisioned **single-node k3s on EC2 + RDS**, scheduled shutdown, ≈ $25–45/month. EKS is an optional ephemeral demo. [ADR-0015](../adr/0015-cloud-deployment-target.md) |
| Public live map | Displaying third-party AIS publicly can count as redistribution. Leisure-craft MMSIs can be personal data under GDPR. | Public demo runs on **licence-clean data** (BSH replay). The live view is restricted, and Class-B leisure vessels are minimised. [ADR-0016](../adr/0016-data-licensing-and-privacy.md) |

## 4. Architecture at a glance

```mermaid
flowchart LR
  SRC["AIS sources<br/>aisstream-protocol WS · Open Waters · BSH NMEA files · replay"] --> ING["ingestion<br/>(Spring Boot, singleton)"]
  ING -->|ais.raw.v1| K[(Kafka)]
  K --> PROC["processor<br/>(Kafka Streams)"]
  PROC -->|ais.position.v1<br/>vessel.state.v1<br/>vessel.events.v1| K
  K --> API["api<br/>(Spring Boot: projections, REST, SSE, AI assistant)"]
  API --> PG[(PostgreSQL + PostGIS)]
  WEB["web<br/>(React + MapLibre)"] --> API
  API --> LLM["LLM provider<br/>(via Spring AI)"]
```

## 5. Delivery plan in one paragraph

47 planned PRs in 13 milestones (M0–M12), plus one conditional bug-fix PR and one optional PR.
The sequence front-loads risk: a **data-source spike** first, then a **vertical walking skeleton**
(ingest → Kafka → Postgres → API → map) by Checkpoint A. Canal intelligence (geofencing, state
model, lock waits, ETA) follows, then history, the AI assistant, observability and reliability
work, and finally Kubernetes and AWS. Effort is about **108 ideal engineer-days**. With
part-time work (~20–25 h/week) that is **≈ 9–10 months**; full-time it is **≈ 5–6 months**
(both including a 15–20 % buffer).
Checkpoints give CV-ready states much earlier. See [roadmap/README.md](../roadmap/README.md).

## 6. Recommended stack (validated)

| Concern | Choice | Notes |
|---------|--------|-------|
| Language / runtime | Kotlin 2.x on Java 21 LTS (or 25 LTS) | Pin versions in PR 03 |
| Framework | Spring Boot (current GA line; page shows 4.2.0 [Verified, GA status not stated]) | Must be compatible with the chosen Spring AI line; confirm in PR 03 |
| AI | Spring AI (page shows 2.1.0 [Verified, compatibility matrix not read]) | Confirm Boot compatibility in PR 03 |
| Streaming | Apache Kafka 4.x (KRaft), Kafka Streams | No ZooKeeper |
| Database | PostgreSQL 16+/17 with PostGIS 3.x | RDS supports PostGIS [Assumption, verify in PR 43] |
| Geo library | JTS + proj4j (LocationTech) | Metric work in ETRS89 / UTM 32N (EPSG:25832) |
| DB access | Spring `JdbcClient`, Flyway | No JPA |
| Frontend | React + TypeScript + Vite + MapLibre GL JS | Kept deliberately small |
| Tests | JUnit 5, Mockito (+ mockito-kotlin), Testcontainers, TopologyTestDriver, Toxiproxy | Golden-file replay tests |
| Delivery | GitHub Actions, Docker, Helm, Terraform, k3s on EC2, RDS | OIDC to AWS, no static keys |
| Observability | Micrometer, Prometheus, Grafana, structured JSON logs, OpenTelemetry tracing for HTTP/LLM | Grafana Cloud free tier is an option for the cloud setup |

## 7. Open questions for the owner (blocking only where noted)

1. Do you still have a working **aisstream.io API key**? (It blocks the aisstream half of PR 02 only.)
2. Do you expect to live near the canal or the Elbe in 2027? (It decides whether the own-receiver path, PR 09 extension, is realistic.)
3. Weekly time budget. (It calibrates the timeline.)
4. LLM provider account. The design defaults to Anthropic Claude Opus 5.5 behind Spring AI's
   abstraction. The model choice is a configuration decision you own.
