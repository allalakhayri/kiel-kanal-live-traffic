# 02 — System Architecture

## 1. Architectural style

**Event-driven modular system with three backend deployables**, built from one Gradle monorepo.

- **Kafka is the system of record for facts in motion** (raw AIS, normalised positions, derived
  vessel state and domain events), within its retention window.
- **PostgreSQL/PostGIS is the system of record for queryable read models and long-term
  history** (current state, transits, lock waits, downsampled tracks).
- **Business logic lives in pure Kotlin modules** (`domain`, `geo`) with no Spring, Kafka or
  database dependencies. The apps are thin adapters around it (ports and adapters). This is
  the main lever for testability and deterministic replay.

Why not microservices? See [ADR-0002](../adr/0002-deployable-units.md). In short, each deployable
exists because it has a **different runtime characteristic**, not because of a domain-boundary
fashion:

| Deployable | Why separate | Scaling model |
|------------|-------------|---------------|
| `ingestion` | Must be a **singleton** (provider connection limits, and duplicate subscriptions would double the data). Redeploying the API must not drop the feed. | Exactly 1 replica (`Recreate` strategy) |
| `processor` | Stateful (RocksDB plus changelogs). Rebalances and state restoration must not be triggered by API deploys. | 1..6 replicas (partition-bound) |
| `api` | Stateless request serving, projections, SSE, assistant | 1..N replicas |
| `web` | Static assets (nginx) | 1..N |

The AI assistant is a **module inside `api`**, behind a narrow query port, and can be extracted
later ([ADR-0013](../adr/0013-ai-assistant-architecture.md)).

## 2. High-level architecture

```mermaid
flowchart LR
  subgraph Sources["AIS sources (pluggable)"]
    A1["aisstream-protocol WebSocket<br/>aisstream.io (until 31-Dec-2026)<br/>Open Waters /v0"]
    A2["NMEA AIVDM<br/>BSH archive files · AIS-catcher TCP"]
    A3["Recorded JSONL<br/>(replay)"]
  end

  subgraph Ingestion["ingestion (Spring Boot, 1 replica)"]
    I1[AisSource port] --> I2[RawEnvelope publisher]
  end

  subgraph Kafka["Apache Kafka (KRaft)"]
    T1[[ais.raw.v1]]
    T2[[ais.position.v1]]
    T3[[ais.static.v1]]
    T4[[vessel.static.v1 · compacted]]
    T5[[vessel.state.v1 · compacted]]
    T6[[vessel.events.v1]]
    T7[[ais.dlq.v1]]
  end

  subgraph Processor["processor (Kafka Streams)"]
    P1[decode + validate] --> P2[dedup + order guard] --> P3[enrich static] --> P4["canal tracker<br/>(state model, waits, ETA)"]
  end

  subgraph API["api (Spring Boot)"]
    C1[projector consumers] --> DB[(PostgreSQL + PostGIS)]
    Q1[query services] --> DB
    R1[REST + OpenAPI] --> Q1
    S1[SSE broadcaster]
    AI["assistant module<br/>(Spring AI tool calling)"] --> Q1
  end

  WEB["web (React + MapLibre)"]
  LLM["LLM provider"]

  A1 & A2 & A3 --> I1
  I2 --> T1
  T1 --> P1
  P1 -->|invalid| T7
  P2 --> T2
  P1 --> T3 --> T4
  P4 --> T5 & T6
  T2 & T4 & T5 & T6 --> C1
  T5 --> S1
  WEB -->|REST / SSE| R1 & S1
  WEB -->|chat| AI
  AI --> LLM
```

## 3. Component-level architecture (Gradle modules)

```mermaid
flowchart TB
  subgraph libs
    domain["libs/domain<br/>pure Kotlin: AIS model, validation, state model,<br/>waiting detection, ETA, scenario DSL (testFixtures)"]
    geo["libs/geo<br/>canal GeoJSON, JTS index, UTM projection,<br/>canal-km linear referencing"]
    events["libs/events<br/>event contracts (Kotlin + JSON Schema),<br/>serdes, topic catalog"]
    decoder["libs/ais-decoder<br/>aisstream JSON + NMEA AIVDM decoders"]
  end
  subgraph apps
    ing["apps/ingestion"]
    proc["apps/processor"]
    api["apps/api"]
    web["apps/web"]
  end
  ing --> events
  ing --> decoder
  proc --> domain & geo & events & decoder
  api --> events & geo
  domain --> geo
```

Rules enforced by the build (Gradle dependency constraints plus an ArchUnit/Konsist test):

- `libs/domain` and `libs/geo` must not depend on Spring, Kafka or JDBC.
- `apps/*` must not depend on each other.
- Only `apps/api` may depend on Spring AI.

### Repository layout (target)

```text
.
├── apps/
│   ├── ingestion/          # Spring Boot: sources, publisher, recorder
│   ├── processor/          # Spring Boot + Kafka Streams topology
│   ├── api/                # Spring Boot: projector, REST, SSE, assistant module
│   └── web/                # React + TypeScript + Vite + MapLibre
├── libs/
│   ├── domain/             # pure Kotlin domain logic + testFixtures (scenario DSL)
│   ├── geo/                # canal geometry + linear referencing
│   ├── events/             # contracts, JSON Schemas, serdes, topic catalog
│   └── ais-decoder/        # provider payload decoders
├── build-logic/            # Gradle convention plugins
├── data/
│   ├── geo/                # kiel-canal.geojson (+ PROVENANCE.md)
│   └── fixtures/           # licence-clean replay fixtures (BSH-derived, anonymised)
├── deploy/
│   ├── compose/            # docker-compose.yml, observability, topic catalog init
│   ├── helm/kiel-canal/    # Helm chart
│   └── observability/      # dashboards, alert rules (as code)
├── infra/terraform/        # modules/ + envs/dev
├── tools/recorder/         # PR 02 spike recorder (throwaway, isolated)
└── docs/                   # this documentation
```

## 4. Data flow

### 4.1 Live position → API visibility

```mermaid
sequenceDiagram
  autonumber
  participant P as AIS provider
  participant I as ingestion
  participant K as Kafka
  participant S as processor (Streams)
  participant A as api projector
  participant D as PostGIS
  participant W as web (SSE)

  P->>I: WebSocket frame (JSON, aisstream schema)
  I->>I: extract MMSI, stamp receivedAt, provider
  I->>K: produce ais.raw.v1 (key=MMSI, idempotent, async)
  K->>S: consume (EOS v2 transaction)
  S->>S: decode → validate → dedup/order guard → enrich
  S->>S: apply state model (geofence, motion, waits, ETA)
  S->>K: ais.position.v1, vessel.state.v1, vessel.events.v1 (same transaction, committed with offsets)
  K->>A: consume (read_committed)
  A->>D: UPSERT vessel_current_state WHERE version > stored
  A->>D: INSERT vessel_event ON CONFLICT DO NOTHING
  K->>W: SSE broadcaster (per-replica consumer) pushes the state delta
```

### 4.2 Assistant question

```mermaid
sequenceDiagram
  autonumber
  participant U as User
  participant C as AssistantController
  participant L as LLM (via Spring AI ChatClient)
  participant T as TrafficTools (read-only)
  participant Q as TrafficQueryService
  participant G as GroundednessGuard

  U->>C: POST /api/v1/assistant/messages {conversationId, text}
  C->>L: system prompt + memory + tool schemas
  L-->>C: tool call getLockQueue(lock=BRUNSBUETTEL)
  C->>T: invoke tool
  T->>Q: same query service as REST
  Q-->>T: LockQueueView (dataAsOf, feedStatus, vessels[])
  T-->>L: structured JSON result
  L-->>C: final answer text
  C->>G: verify vessels/MMSIs/times appear in this turn's tool results
  G-->>C: pass / fail (on fail: one regeneration, then safe fallback)
  C-->>U: answer + toolCalls[] + dataAsOf
```

## 5. Component responsibilities

### 5.1 `ingestion`

| Aspect | Description |
|--------|-------------|
| Responsibility | Connect to exactly one configured AIS source, keep it connected, and publish every received payload unchanged to `ais.raw.v1` with provenance headers. Optionally record to JSONL. |
| Why it exists | Isolates provider protocols, credentials and connection limits from processing. Keeps raw data replayable. |
| Inputs | Provider WebSocket frames, NMEA lines (TCP/files), JSONL recordings |
| Outputs | `ais.raw.v1` records: key = MMSI (string), value = provider payload bytes, headers `provider`, `content-type`, `received-at`, `ingest-instance`, `source-seq` |
| Dependencies | Provider endpoint, Kafka, a secret (provider token) |
| Failure scenarios | Provider disconnect or half-open connection (watchdog plus reconnect); auth error (fail fast, alert, no tight loop); Kafka down (bounded buffer, drop and count); malformed frame (still published raw, since parsing is the processor's job; if the MMSI cannot be extracted, use a null key) |
| How it is tested | Unit: backoff policy, watchdog, MMSI extraction. Integration: a local WebSocket server stub (OkHttp MockWebServer or a Ktor test server) speaking the aisstream protocol, plus Testcontainers Kafka. Failure tests: Toxiproxy-cut connection, Kafka stopped. |

### 5.2 `processor`

| Aspect | Description |
|--------|-------------|
| Responsibility | Turn raw payloads into clean, ordered per-vessel facts and canal-level derived state and events. |
| Why it exists | Per-vessel stateful logic (dedup windows, last-seen, transit lifecycle, wait sessions, timeouts) is the core of the product and benefits from Kafka Streams' partitioned state, changelogs and EOS. |
| Inputs | `ais.raw.v1` |
| Outputs | `ais.position.v1`, `ais.static.v1`, `vessel.static.v1`, `vessel.state.v1`, `vessel.events.v1`, `ais.dlq.v1` |
| Dependencies | Kafka. Canal geometry (loaded from a classpath resource; no DB call in the hot path). |
| Failure scenarios | Poison pill (DLQ via handler); state store corruption (restore from changelog); rebalance storms (static membership, standby replicas = 0 by default); clock skew (only event time from data, stream-time punctuation) |
| How it is tested | Domain unit tests (pure). TopologyTestDriver for each sub-topology. Golden-file replay of fixtures. Testcontainers Kafka for the EOS and restore test. |

### 5.3 `api`

| Aspect | Description |
|--------|-------------|
| Responsibility | (a) Project Kafka topics into Postgres read models. (b) Serve REST and SSE. (c) Host the assistant module. |
| Why it exists | One place for queryable state and external contracts. |
| Inputs | Kafka topics (projector, SSE broadcaster), HTTP |
| Outputs | Postgres rows, JSON responses, SSE events, LLM calls |
| Dependencies | Postgres, Kafka, LLM provider (optional, feature-flagged) |
| Failure scenarios | DB down (projector pauses with backoff, readiness fails, REST returns 503 Problem Details); slow queries (timeouts, indexes); LLM down (circuit breaker, assistant 503, everything else fine); SSE connection floods (max connections, ingress limits) |
| How it is tested | Testcontainers PostGIS plus Kafka integration tests for the projectors (idempotency, ordering, replay). MockMvc/WebTestClient API tests. OpenAPI contract snapshot. Assistant tests with a mocked `ChatModel`, plus an evaluation suite against a real model (scheduled). |

### 5.4 `web`

| Aspect | Description |
|--------|-------------|
| Responsibility | Visualise vessels, zones, lock queues and tracks. Provide the chat UI. |
| Why it exists | Demo value and API dogfooding. Deliberately minimal. |
| Inputs / outputs | REST, SSE, chat endpoint |
| Dependencies | api, tile provider |
| Failure scenarios | SSE disconnect (auto-reconnect plus snapshot); tile provider down (vessels still drawn) |
| How it is tested | Vitest for the data mapping. One Playwright smoke test (map loads, a vessel appears from the replay fixture) in the E2E job. |

### 5.5 Kafka

| Aspect | Description |
|--------|-------------|
| Responsibility | Durable, partitioned, replayable log between stages |
| Configuration | KRaft. Single broker locally and on k3s (RF = 1, a stated limitation); RF = 3 documented for production. |
| Failure scenarios | Broker down (producers buffer, consumers wait); disk full (retention sized and alerted) |
| Tested by | Testcontainers in integration tests. Broker restart test with Toxiproxy/compose. |

### 5.6 PostgreSQL + PostGIS

| Aspect | Description |
|--------|-------------|
| Responsibility | Read models, history, geospatial queries (zones, bbox, tracks) |
| Failure scenarios | Unavailable (projector pause); bloat from upserts (autovacuum tuning, fillfactor on hot tables); partition maintenance missed (job plus alert) |
| Tested by | Flyway migration tests on Testcontainers `postgis/postgis`. Query plans checked with `EXPLAIN` in PR evidence. |

## 6. Deployment architecture (target cloud setup)

```mermaid
flowchart TB
  Internet((Internet)) -->|HTTPS 443| EIP[Elastic IP]
  subgraph AWS["AWS eu-central-1 (Frankfurt)"]
    subgraph VPC["VPC 10.20.0.0/16"]
      subgraph Pub["public subnet"]
        EC2["EC2 t4g.large (ARM)<br/>k3s single node<br/>Traefik ingress · cert-manager<br/>Strimzi Kafka (KRaft, 1 broker)<br/>ingestion · processor · api · web"]
      end
      subgraph Priv["private subnets (2 AZ)"]
        RDS[("RDS PostgreSQL + PostGIS<br/>db.t4g.micro")]
      end
    end
    ECR[(ECR)]
    SSM[SSM Parameter Store<br/>+ Session Manager]
    S3[(S3: Terraform state,<br/>recordings, backups)]
    BUD[AWS Budgets]
  end
  EIP --> EC2
  EC2 -->|5432, SG-to-SG| RDS
  EC2 -->|pull| ECR
  EC2 -->|secrets via External Secrets| SSM
  GH[GitHub Actions] -->|OIDC role| ECR
  GH -->|SSM SendCommand: helm upgrade| EC2
```

Details and alternatives are in [08-deployment-and-cost.md](08-deployment-and-cost.md).

## 7. Cross-cutting decisions (index)

| Topic | ADR |
|-------|-----|
| Recording decisions | [0001](../adr/0001-record-architecture-decisions.md) |
| Deployable units | [0002](../adr/0002-deployable-units.md) |
| AIS source strategy | [0003](../adr/0003-ais-source-strategy.md) |
| Kafka + Kafka Streams | [0004](../adr/0004-kafka-and-kafka-streams.md) |
| Topics and partitioning | [0005](../adr/0005-topic-design-and-partitioning.md) |
| Serialisation and schema evolution | [0006](../adr/0006-event-serialization-json-schema.md) |
| Delivery semantics | [0007](../adr/0007-delivery-semantics.md) |
| Event time and ordering | [0008](../adr/0008-event-time-and-ordering.md) |
| Vessel state model | [0009](../adr/0009-orthogonal-vessel-state-model.md) |
| Canal geometry | [0010](../adr/0010-canal-geometry-and-crs.md) |
| Persistence | [0011](../adr/0011-persistence-postgis-jdbc.md) |
| ETA strategy | [0012](../adr/0012-eta-strategy.md) |
| AI assistant | [0013](../adr/0013-ai-assistant-architecture.md) |
| Frontend | [0014](../adr/0014-frontend-maplibre-sse.md) |
| Cloud target | [0015](../adr/0015-cloud-deployment-target.md) |
| Data licensing and privacy | [0016](../adr/0016-data-licensing-and-privacy.md) |
