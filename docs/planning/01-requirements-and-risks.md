# 01 — Requirements, Boundaries, Risks and Trade-offs

## 1. Functional requirements

IDs are referenced from PRs and tests. Priority: **M** = must (MVP), **S** = should, **C** = could.

### Ingestion

| ID | Requirement | Prio |
|----|-------------|------|
| FR-ING-1 | Consume live AIS for a configurable set of bounding boxes covering the canal and its approaches. | M |
| FR-ING-2 | Support multiple source adapters behind one port: aisstream-protocol WebSocket (aisstream.io, Open Waters `/v0`), file replay, and NMEA (BSH archives, own receiver). | M (WS, replay), S (NMEA) |
| FR-ING-3 | Preserve the raw provider payload with provenance (provider, upstream source, receive time) for reprocessing. | M |
| FR-ING-4 | Reconnect automatically after disconnects, with backoff and jitter. Detect silent (half-open) connections. | M |
| FR-ING-5 | Record any source to compressed JSONL, and replay recordings deterministically (as fast as possible, or at ×N speed with time shifting). | M |

### Processing

| ID | Requirement | Prio |
|----|-------------|------|
| FR-PRC-1 | Validate and normalise AIS position and static messages. Route invalid messages to a dead-letter topic with a reason. | M |
| FR-PRC-2 | Discard duplicate reports and positions older than the vessel's last applied position. Reject physically impossible jumps. | M |
| FR-PRC-3 | Maintain per-vessel static data (name, type, dimensions, destination) and enrich positions with it. | S |
| FR-PRC-4 | Classify each vessel's location relative to the canal geofences: outside, approach (west/east), lock area, lock chamber, canal. | M |
| FR-PRC-5 | Detect transits (entered/exited the canal, direction, duration) and emit domain events. | M |
| FR-PRC-6 | Detect waiting at the Brunsbüttel and Kiel-Holtenau locks and measure waiting sessions with a quality flag. | M |
| FR-PRC-7 | Compute an ETA to the next lock or canal exit, with method, uncertainty band and timestamp. | M |
| FR-PRC-8 | Mark vessels as stale or lost when reports stop. Distinguish this from "our feed is down". | M |

### Persistence & API

| ID | Requirement | Prio |
|----|-------------|------|
| FR-API-1 | List the current vessels with filters (area, lock, activity). Every response carries `dataAsOf` and the feed status. | M |
| FR-API-2 | Vessel details by MMSI: state, static data, ETA, current transit. | M |
| FR-API-3 | Canal summary: vessels in the canal by direction, waiting per lock, vessels approaching. | M |
| FR-API-4 | Lock queue (waiting vessels and time waited so far) and upcoming arrivals per lock. | M |
| FR-API-5 | History: vessel track over a time range, transits, lock-wait statistics (median, p90). | S |
| FR-API-6 | Push live updates to clients (SSE). | S |

### Map & assistant

| ID | Requirement | Prio |
|----|-------------|------|
| FR-WEB-1 | Live map of vessels with canal zones overlaid, vessel detail panel and lock queues. | M |
| FR-WEB-2 | Track history for the selected vessel. | S |
| FR-AI-1 | Answer natural-language questions about current traffic using only backend tools. | M |
| FR-AI-2 | Say explicitly when data is unavailable, stale or uncertain. Never invent positions, ETAs or vessels. | M |
| FR-AI-3 | Show which tools were used and the data timestamp in every answer. | S |

## 2. Non-functional requirements

Targets are sized for a portfolio system on a small budget. They are **measured**, not just stated.

| ID | Quality | Target | How measured |
|----|---------|--------|--------------|
| NFR-1 | Freshness | p95 time from source receipt to API visibility ≤ 10 s, p99 ≤ 30 s (live mode) | Histogram `kct_pipeline_latency_seconds` (receive time → projection commit) |
| NFR-2 | Determinism | The same recorded input gives byte-identical domain events (golden files) | CI golden tests |
| NFR-3 | Throughput headroom | Sustain 10× measured peak input (est. ≥ 500 msg/s) on one processor instance | Replay load test at maximum speed |
| NFR-4 | Recovery | Processor restart resumes with no lost or duplicated domain effects in Postgres. State restoration ≤ 60 s. | Reliability tests (PR 38) |
| NFR-5 | Availability (API) | 99% monthly in cloud demo hours (scheduled shutdown windows excluded) | Uptime probe |
| NFR-6 | API latency | p95 ≤ 200 ms for live endpoints, ≤ 800 ms for history queries over 24 h | Micrometer timers + load test |
| NFR-7 | Data retention | Raw topic 7 days. Position history 30 days (downsampled). Transits and lock waits 1 year. | Config + scheduled retention job |
| NFR-8 | Cost | Cloud ≤ €50/month with scheduled shutdown. LLM ≤ €25/month with a hard spend limit. | AWS Budgets, provider spend limit |
| NFR-9 | Security | No secrets in git or images. Least-privilege IAM. Non-root containers. Images scanned. | CI gates (gitleaks, Trivy, checkov) |
| NFR-10 | Operability | Every alert has a runbook. Every component has liveness and readiness. Structured logs with correlation IDs. | Review checklist |
| NFR-11 | Portability | The whole stack runs locally with one command (`docker compose up`) and on any Kubernetes via Helm. | CI (compose E2E, kind install) |
| NFR-12 | Honesty | Every derived figure (ETA, wait time) carries its method, quality and timestamp. | Contract tests on API schemas |

## 3. System boundaries

**In scope:** ingestion of AIS for the canal area; canal-specific derivations; current state and
history; read-only API; map; assistant; local, Kubernetes and AWS deployment; observability.

**Out of scope (explicitly):**

- Official lock schedules, pilot ordering or WSV traffic-control data. We do not have them and
  must never imply that we do.
- Collision avoidance, navigation advice or any safety-of-life use. The UI and assistant state
  this disclaimer.
- Satellite AIS, global coverage, user accounts beyond a demo login, write APIs, mobile apps.
- Predictive ML models for ETA. A transparent statistical v2 is the ceiling. ML is discussed as
  future work only.

```mermaid
flowchart TB
  subgraph External
    P1[AIS providers]
    P2[BSH open data archive]
    P3[LLM provider API]
    P4[Map tile provider]
    U[Users / reviewers]
  end
  subgraph System["Kiel Canal Live Traffic (our responsibility)"]
    S1[ingestion] --> S2[Kafka] --> S3[processor] --> S2 --> S4[api] --> S5[(PostGIS)]
    S6[web]
  end
  P1 --> S1
  P2 -. files .-> S1
  S4 --> P3
  U --> S6 --> S4
  S6 --> P4
```

## 4. External dependencies

| Dependency | Type | Criticality | Failure impact | Mitigation |
|------------|------|-------------|----------------|------------|
| Live AIS provider (aisstream until 31-Dec, then Open Waters or other) | Data | High (live mode) | No new positions. Vessels go stale. | Feed-status indicator, stream-time-based expiry (no mass "lost"), replay mode as fallback demo |
| BSH AIS archive | Data (files) | Medium | No licence-clean fixtures | Download once, keep checksums, pin dataset version |
| LLM provider | API | Low (assistant only) | Assistant unavailable | Graceful degradation. The API and map still work. Circuit breaker. |
| Map tiles (e.g. OpenFreeMap / MapTiler free tier) | CDN | Medium (UI) | Map background missing, vessels still drawn | Configurable tile URL, attribution |
| Maven Central / npm / container registries | Build | Medium | Builds fail | Dependency caching, pinned versions, Dependabot |
| AWS | Infra | Medium | Cloud demo down | Local compose demo always available |
| Geodata for the canal (OSM / WSV) | Data | High (correctness) | Wrong geofences give wrong states | Versioned GeoJSON with provenance, visual review, tests with known points |

## 5. Main architectural challenges

1. **Source volatility.** Our primary source disappears in three weeks, and the alternative's
   coverage is unknown. The architecture must not depend on one provider.
2. **Event time without real event timestamps.** AIS gives only second-of-minute. Ordering and
   deduplication must be designed around reception time and per-vessel guards.
3. **Domain semantics beat geometry.** "Waiting at the lock" versus "moored at a berth near the
   lock", "stopped in a siding" versus "waiting", ferries crossing the canal, local traffic
   starting mid-canal.
4. **Per-key stateful stream processing** with timeouts (silence detection) that stays
   deterministic under replay.
5. **Bridging Kafka and Postgres** without dual writes or claims of exactly-once.
6. **Honest uncertainty** in ETAs and waits, carried end-to-end from processor to API to the LLM answer.
7. **LLM grounding** with an adversarial data source: AIS name and destination fields are free
   text that anyone can set.
8. **Budget.** Production practices on roughly €50/month.

## 6. Technical risk register

Likelihood (L) and Impact (I) on a scale of 1–3.

| ID | Risk | L | I | Mitigation | Owner PR |
|----|------|---|---|-----------|----------|
| R1 | No live source with adequate canal coverage after 31-Dec-2026 | 3 | 3 | Source abstraction, multi-source recording now, BSH archive, replay as demo mode, own receiver as stretch | 02, 06, 08, 09 |
| R2 | Open Waters' coverage of the canal comes only from aisstream upstream and vanishes on Jan 1 | 2 | 3 | Compare the two recordings by `source` field during December | 02 |
| R3 | Geofences inaccurate (lock waiting areas, berths) → false waits | 3 | 2 | Provenance-documented GeoJSON, visual review against OSM and charts, quality flags, test scenarios | 20, 25 |
| R4 | ETA error large and misleading | 3 | 2 | Bands, method labels, backtesting with MAE published | 27, 39 |
| R5 | Kafka Streams state or partitioning mistakes found late (changing partition count breaks key placement) | 2 | 3 | Decide partitions up front (6), ADR, restoration test | 04, 22 |
| R6 | Licensing or GDPR problem with public display of AIS | 2 | 3 | Licence-clean public demo, restricted live view, minimise Class B | 02, 46 |
| R7 | Scope creep: infrastructure before a working product | 3 | 2 | Walking skeleton by Checkpoint A, cloud work last | roadmap |
| R8 | Spring AI / provider incompatibilities with newer model API features (e.g. a model that rejects forced tool choice or disabled thinking) | 2 | 2 | Spike inside PR 33, provider abstraction, contract tests with a mocked ChatModel | 33 |
| R9 | Cloud cost overrun | 2 | 2 | AWS Budgets alerts, scheduled shutdown, no NAT, no EKS by default | 43, 44 |
| R10 | Solo-maintainer burnout and timeline slip | 2 | 3 | Checkpoints that are CV-ready, P0/P1/P2 cut lines | roadmap |
| R11 | MMSI collisions or spoofing (two transmitters sharing one MMSI) corrupt tracks | 2 | 2 | Implied-speed jump filter, collision detection metric, conditional fix PR | 12, C1 |
| R12 | AIS fields used for prompt injection | 2 | 2 | Tools return structured data, length limits, read-only tools, groundedness guard | 33, 34 |

## 7. Data consistency challenges

| Challenge | Where | Approach |
|-----------|-------|----------|
| Duplicate AIS reports (multiple receivers, provider retries, our producer retries) | processor | Content-hash deduplication per MMSI within a time window. Idempotent producer. |
| Out-of-order reports per vessel | processor | Per-vessel last-applied event time. Older positions are dropped (counted), not applied. |
| Kafka → Postgres projection duplicated after a consumer restart | api projector | Upserts guarded by a monotonic `state_version`. Events inserted with deterministic `event_id` and `ON CONFLICT DO NOTHING`. |
| State in Kafka Streams versus the Postgres read model diverge after a bug | both | Kafka is the source of truth for derived state. A rebuild procedure resets the processor and replays from raw (documented runbook). |
| Static data arrives after positions | processor | Positions are enriched with "unknown type". The state is re-enriched when static data arrives. No blocking join. |
| SSE clients miss updates during reconnect | api / web | Snapshot on (re)connect plus incremental updates. Clients tolerate gaps. |
| Multiple API replicas each serving SSE | api | Each replica consumes the state topic with a unique group (broadcast), or reads from Postgres. Never shared in-memory state. |

## 8. Scalability considerations

- **Expected volume [Assumption → measured in PR 02]:** 100–400 vessels in the area, 10–60 msg/s at
  peak. This is tiny for Kafka. Everything runs on one node.
- **Horizontal axes, even though we will not need them:**
  - ingestion: **one active instance by design** (provider connection limits; duplicate
    subscriptions would double the data). HA would mean active/passive with a lease. Not built,
    only documented.
  - processor: scales to `#partitions` (6) instances. State moves with partitions.
  - api: stateless for REST. SSE uses a broadcast consumer per replica. Projector partitions are shared through the consumer group.
- **Partition count is the decision that is hard to change.** It is fixed at 6 for every
  MMSI-keyed topic so that co-partitioning holds. See [ADR-0005](../adr/0005-topic-design-and-partitioning.md).
- **Database growth** is controlled by downsampling (one history point per vessel per 30 s, or on
  a significant change) and monthly partitions dropped after the retention period.

## 9. Failure scenarios (summary; details in 03 and runbooks)

| Scenario | Detection | Expected behaviour | Recovery |
|----------|-----------|--------------------|----------|
| Provider disconnects / half-open socket | idle watchdog, `ais_ws_connected=0` | Reconnect with backoff. Data during the gap is lost (no provider replay). | Automatic. Gap recorded as a feed-outage event. |
| Provider silently drops messages (slow consumer) | ingest rate drop, per-provider gap metrics | Never block the read loop. Send to Kafka asynchronously. | Investigate consumer speed |
| Kafka unavailable | producer errors, readiness down | Ingestion buffers in bounded memory, then drops and counts. The processor waits. | Automatic on broker return. Gap visible on dashboards. |
| Processor crash | streams state metric, lag | Another instance or a restart restores state from changelogs | Automatic (EOS v2) |
| Poison message | deserialisation handler | Routed to DLQ with headers. Processing continues. | Inspect DLQ, fix parser, reprocess |
| Postgres down | projector errors, readiness | The projector pauses. Kafka retains data. The API serves 503 for DB-backed endpoints. | Resumes from committed offsets. Idempotent upserts. |
| Bad deployment | smoke test, error-rate alert | Helm rollback | Automatic rollback in the pipeline (PR 45) |
| LLM provider down or slow | timeouts, circuit breaker | Assistant returns a clear error. The rest of the system is unaffected. | Automatic |

## 10. Security considerations (summary; details in 07)

- Secrets: provider tokens and the LLM key are kept server-side only (aisstream forbids browser
  use [Verified]). They live in Kubernetes Secrets sourced from AWS SSM Parameter Store and never
  appear in git, images or logs.
- Public surface: read-only API, rate limited. The assistant endpoint is protected by a demo
  token and a per-IP quota because each call costs money.
- Untrusted input: AIS free-text fields (ship name, destination) are attacker-controllable,
  so they are escaped in the UI and treated as data in LLM prompts.
- Supply chain: pinned dependencies, Dependabot, Trivy image scan, SBOM, GitHub OIDC to AWS (no static keys).
- Privacy: retention limits. Class B (mostly leisure) vessels are minimised in public views.

## 11. Operational requirements

- One-command local start. Health endpoints (`/actuator/health/liveness|readiness`) on all apps.
- Dashboards: feed health, pipeline lag and latency, vessels by state, API and assistant.
- Alerts with runbooks. Documented procedures for reprocessing from raw, resetting a Streams app,
  restoring the database, and rotating secrets.
- Backups: RDS automated backups (7 days) plus a documented restore test. Kafka data is
  treated as reproducible within its retention.
- Scheduled shutdown of cloud resources outside demo windows.

## 12. Important trade-offs (decided)

| Trade-off | Chosen side | Price we pay |
|-----------|-------------|--------------|
| Microservices vs modular deployables | 3 deployables | Less "microservice" talking material. More honest. |
| Avro + Schema Registry vs JSON + JSON Schema | JSON + JSON Schema in repo | Weaker runtime enforcement. Mitigated by contract tests. |
| Precise event time vs available time | Reception time + monotonic guard | Small inaccuracies (seconds) in derived durations |
| Kafka Streams vs plain consumers | Kafka Streams | Learning curve, RocksDB state ops |
| Assistant as a separate service vs a module | Module in api, behind a port | One deployable fewer. Must keep the boundary disciplined. |
| EKS vs k3s on EC2 | k3s on EC2 | Not "managed Kubernetes". Mitigated by optional ephemeral EKS proof. |
| Persist everything vs downsample | Downsample history; raw stays in Kafka for 7 days | Full-resolution history older than 7 days is lost |
| Live public demo vs licence-clean replay | Replay public, live restricted | The public demo is not "live". Clearly labelled. |
