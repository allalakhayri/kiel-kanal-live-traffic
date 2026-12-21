# 07 — Testing Strategy, Observability and Security

## Part A — Testing strategy

### A.1 Pyramid

```mermaid
flowchart TB
  E2E["E2E: Compose stack + replay fixture → API assertions + 1 Playwright smoke<br/>(few, slow, on develop/release/nightly)"]
  INT["Integration: Testcontainers Kafka / PostGIS / Toxiproxy<br/>projectors, migrations, queries, ingestion against stub WS server"]
  TOPO["Topology: Kafka Streams TopologyTestDriver + golden-file replay"]
  UNIT["Unit: pure Kotlin domain + geo (JUnit 5, property-based tests)<br/>the bulk of the tests"]
  E2E --> INT --> TOPO --> UNIT
```

| Tool / technique | Role in this project | Rules of use |
|------------------|----------------------|--------------|
| **JUnit 5** | Test runner everywhere. `@ParameterizedTest` for rule tables (validation, activity derivation). | One behaviour per test; names state the behaviour |
| **Kotlin unit tests** on `libs/domain`, `libs/geo` | The bulk of the logic: validation, dedup hashing, motion windows, state transitions, wait sessions, ETA | No Spring context, no I/O, no `Instant.now()`. Must run in < 10 s total. |
| **Property-based tests** (jqwik, runs on the JUnit platform) | Invariants: canal km is monotonic along the centreline; the dedup hash is stable; the motion classification is invariant to point order within jitter; ETA lower ≤ eta ≤ upper | For geometry and numeric code only |
| **Mockito (mockito-kotlin)** | Only at adapter seams where a fake is impractical (e.g. verifying the producer callback path) | **Prefer fakes and Testcontainers over mocks.** Never mock Kafka clients, `JdbcClient` or types you don't own. |
| **TopologyTestDriver** | Each sub-topology (decode→DLQ, dedup, enrichment, tracker, punctuation) with exact control of record timestamps and stream time | Fast (ms). Asserts outputs **and** store contents. |
| **Golden-file replay** | Fixture JSONL in → expected `vessel.events.v1` + final `vessel.state.v1` snapshots out. A diff is shown on failure. Regenerated with `./gradlew goldenUpdate` and reviewed like code. | Runs twice in CI to prove determinism (identical output) |
| **Scenario DSL** (`libs/domain` testFixtures) | Synthetic tracks for edge cases that real data rarely contains | See A.3 |
| **Testcontainers** | `postgis/postgis` (migrations, repositories, queries), Kafka KRaft (EOS, restore, projector idempotency), Toxiproxy (fault injection) | Singleton containers per JVM for speed. Pinned image tags. Tests tagged `@Tag("integration")`. |
| **API tests** | `@WebMvcTest` slices for controllers and validation. `@SpringBootTest` + Testcontainers for end-to-end request → SQL. | OpenAPI spec snapshot compared to the committed file |
| **Contract tests** | JSON Schema validation of every produced event in topology tests; consumer tolerance tests (unknown fields, unknown enum values); schema compatibility check against the base branch (`develop`) | Same-repo producers and consumers, so no Pact broker needed |
| **E2E** | `docker compose --profile e2e up` → ingestion in replay mode → wait until the API reports the expected lock queue and transit count | Fixed fixture, fixed expectations, timeout 5 min |
| **Reliability** | Toxiproxy cuts the WebSocket, Kafka and Postgres; broker restart; processor kill -9 | Asserts recovery invariants, not timing details |
| **Assistant evaluation** | Real model on a seeded fixture world ([06 §8](06-ai-assistant.md)) | Nightly / manual only |
| **Performance** | Replay at max speed (throughput, NFR-3); optional k6 for API latency (NFR-6) | Nightly / release |

### A.2 Deterministic AIS replay mechanism

```mermaid
flowchart LR
  REC["Recorder sink<br/>(ingestion, any source)"] -->|"raw-*.jsonl.gz<br/>{receivedAt, provider, contentType, payload}"| FILES[(fixture / archive files)]
  FILES --> RS["ReplaySource (AisSource impl)<br/>speed: max / xN / realtime<br/>timeShift: none / toNow"]
  RS --> PUB[RawPublisher → ais.raw.v1<br/>record timestamp = recorded receivedAt]
  FILES --> TTD["Golden test harness<br/>(TopologyTestDriver)"]
```

Guarantee: **the same input file into an empty processor state gives the same output events,
byte for byte.** This holds because:

1. Record timestamps come from the file, not from the wall clock.
2. All derived IDs are UUIDv5 and all time comes from the data.
3. Thresholds and the geofence version are fixed by configuration and stamped into outputs.
4. Iteration order is deterministic.

The golden test runs the same fixture twice and compares the outputs. It also compares against
the committed expectation.

**Fixture sources and licensing:**

| Fixture set | Origin | Committed to git? | Use |
|-------------|--------|-------------------|-----|
| `data/fixtures/bsh/*` | BSH Kiel AIS archive excerpts (dl-de/by-2.0, attribution in `data/fixtures/ATTRIBUTION.md`) with MMSIs pseudonymised by HMAC (consistent mapping) and Class B names replaced | Yes | Golden tests, E2E, public demo |
| `data/fixtures/synthetic/*` | Scenario DSL output | Yes | Edge cases |
| Private recordings (aisstream, Open Waters) | PR 02 recorder | **No** (no published reuse terms; local or private S3 only) | Calibration, backtesting |

### A.3 Scenario catalogue (minimum)

| Scenario | Expected outcome |
|----------|------------------|
| Normal eastbound transit Brunsbüttel → Holtenau | `TRANSIT_STARTED`, `LOCK_ENTERED/EXITED` ×2, `TRANSIT_COMPLETED` with correct duration |
| Wait at Brunsbüttel seaward forebay 70 min, then enter the lock | `LOCK_WAIT_STARTED` back-dated, `LOCK_WAIT_ENDED(ENTERED_LOCK, HIGH)` with duration 70 min ± 1 report interval |
| Stop in a siding for 40 min mid-canal | `STOPPED_IN_CANAL`, **no** lock wait, transit continues |
| Post-exit stop in the forebay (pilot change) | **No** lock wait |
| Vessel moored at a berth near the lock for 2 days | `MOORED`, no wait session counted |
| Duplicate reports (same content ×3) | One applied position |
| Out-of-order pair | Older one dropped and counted |
| 25 min AIS gap during a wait | Wait ends with quality MEDIUM, or LOW if > 30 min |
| Feed gap of 2 h (all vessels silent) | `FEED_GAP_DETECTED`. **No** mass `VESSEL_LOST`. |
| Invalid coordinates (91/181), SOG 102.3 | DLQ or nulls with flags, as specified |
| Teleport (5 km jump in 10 s) | Rejected by the jump filter, counted |
| Turn back after entering the canal | `TRANSIT_ABANDONED` |
| Ferry crossing the canal 10 times | No transits. The ferry category is applied. |
| Entry via Gieselau Canal | Transit with `entry=GIESELAU` |
| Vessel first seen mid-canal | Partial transit, `entry=UNKNOWN`, excluded from statistics |

### A.4 What runs when

| Pipeline | Trigger | Contents | Time budget |
|----------|---------|----------|-------------|
| **PR checks** (required) | every push to a PR | lint (ktlint, detekt, markdownlint, eslint), unit, topology + golden (×2), Testcontainers integration, contract and schema-compatibility checks, OpenAPI snapshot, Helm lint + kubeconform, Terraform fmt/validate/tflint/checkov, gitleaks, dependency review, Docker build (no push) | ≤ 12 min |
| **Integration** | merge to `develop`, release PR into `main` | PR checks + E2E compose replay + Playwright smoke + image build → push to GHCR/ECR (`sha` tag) + Trivy image scan (fail on HIGH/CRITICAL with a fix available) + SBOM | ≤ 20 min |
| **Nightly** | cron | Reliability (Toxiproxy) suite, assistant evaluation (budget-capped), max-speed replay throughput, CodeQL, full dependency audit | ≤ 60 min |
| **Release** | tag `v*` on `main` | Integration pipeline artefacts promoted by digest → deploy to AWS via SSM + Helm → smoke test → automatic rollback on failure | ≤ 20 min |

### A.5 Coverage strategy

Coverage is a smell detector, not a goal. Kover reports per module:

- `libs/domain`, `libs/geo`: **≥ 85 % branch coverage**. These hold the correctness-critical logic.
- `apps/*`: ≥ 70 % line coverage, with every adapter covered by at least one integration test.
- Optional (P2): PIT mutation testing on `libs/domain` nightly. A surviving mutant in the
  wait-session logic is more informative than a coverage percentage.

## Part B — Observability

### B.1 Signals

| Signal | Implementation |
|--------|----------------|
| Metrics | Micrometer → Prometheus scrape (`/actuator/prometheus` on the management port). Kafka client, Streams, Hikari, JVM and HTTP metrics are built in. Domain metrics are custom (B.2). |
| Logs | JSON structured logging (Spring Boot structured logging, ECS format) with `traceId`, `spanId`, `mmsi` (when relevant), `conversationId`. Loki locally (optional); Grafana Cloud or CloudWatch in AWS. |
| Traces | OpenTelemetry via Micrometer Tracing for HTTP, JDBC, Spring Kafka listeners and Spring AI (ChatClient + tools). OTLP export to Jaeger/Tempo locally and Grafana Cloud Tempo in the cloud (optional). |
| Pipeline lineage | Kafka Streams is not auto-instrumented end to end. Instead each derived record carries **lineage headers** (`src-topic`, `src-partition`, `src-offset`, `received-at`). Any state change can be traced back to the raw record, and pipeline latency is measured exactly. |
| Health | `/actuator/health/liveness` (process alive, no external checks) and `/actuator/health/readiness` (ingestion: connected or within the reconnect grace period, and the producer healthy; processor: Streams RUNNING/REBALANCING; api: DB reachable) |

**Liveness never checks dependencies.** If it did, a Postgres outage would cause Kubernetes to
restart every api pod in a loop.

### B.2 Domain metrics catalogue

| Metric | Type | Labels | Meaning |
|--------|------|--------|---------|
| `kct_ingest_messages_total` | counter | `provider`, `type` | Frames received |
| `kct_ingest_ws_connected` | gauge | `provider` | 1 if subscribed |
| `kct_ingest_reconnects_total` | counter | `provider`, `reason` | Reconnect attempts |
| `kct_ingest_dropped_total` | counter | `reason` | Frames dropped (buffer full, …) |
| `kct_ingest_last_message_age_seconds` | gauge | `provider` | Feed silence |
| `kct_processor_records_total` | counter | `stage`, `outcome` | Records through each stage |
| `kct_processor_dlq_total` | counter | `reason` | Invalid or poison records |
| `kct_positions_dropped_total` | counter | `reason` (duplicate, out_of_order, jump) | Data quality |
| `kct_vessels_active` | gauge | `activity`, `freshness` | Vessels by state |
| `kct_lock_waiting_vessels` | gauge | `lock` | Current queue size |
| `kct_eta_unavailable_total` | counter | `reason` | ETA could not be computed |
| `kct_feed_gaps_total` | counter | — | Stream-time jumps detected |
| `kct_pipeline_latency_seconds` | histogram | `stage` | `received-at` → projection commit |
| `kct_projection_writes_total` | counter | `table`, `outcome` (applied, stale_skipped, duplicate) | Idempotency at work |
| `kct_assistant_*` | various | | See [06 §9](06-ai-assistant.md) |

### B.3 Dashboards (as code, `deploy/observability/dashboards/*.json`)

1. **Feed & ingestion:** connection state, message rate by type and provider, reconnects, last-message age, drops.
2. **Pipeline:** Streams state, records per stage, DLQ rate, dropped positions by reason, offset and time lag, pipeline latency p50/p95/p99.
3. **Canal domain:** vessels by activity, queues per lock, transits per hour, waits closed by quality, ETA availability.
4. **API & database:** RED metrics per endpoint, Hikari pool, slow queries (from `pg_stat_statements`), projector throughput.
5. **Assistant:** requests by outcome, latency, tokens per day versus budget, tool calls, guard failures.

### B.4 Alerts (examples, Prometheus rules with `promtool test rules` unit tests)

```yaml
groups:
- name: kct-ingestion
  rules:
  - alert: AisFeedSilent
    expr: max(kct_ingest_last_message_age_seconds{mode="live"}) > 300
    for: 2m
    labels: { severity: critical }
    annotations: { runbook: "docs/runbooks/ais-feed-silent.md" }
  - alert: AisReconnectStorm
    expr: increase(kct_ingest_reconnects_total[15m]) > 10
    labels: { severity: warning }
- name: kct-pipeline
  rules:
  - alert: PipelineLatencyHigh
    expr: histogram_quantile(0.95, sum by (le) (rate(kct_pipeline_latency_seconds_bucket[10m]))) > 30
    for: 10m
    labels: { severity: critical }
  - alert: StreamsNotRunning
    expr: max(kct_streams_running) == 0
    for: 5m
    labels: { severity: critical }
  - alert: InvalidMessageRatioHigh
    expr: sum(rate(kct_processor_dlq_total[15m])) / sum(rate(kct_processor_records_total{stage="decode"}[15m])) > 0.005
    for: 15m
    labels: { severity: warning }
  - alert: ProjectorLagHigh
    expr: max(kafka_consumer_fetch_manager_records_lag_max{client_id=~"kct-api-projector.*"}) > 10000
    for: 10m
    labels: { severity: warning }
- name: kct-api
  rules:
  - alert: ApiErrorRateHigh
    expr: sum(rate(http_server_requests_seconds_count{status=~"5.."}[5m])) / sum(rate(http_server_requests_seconds_count[5m])) > 0.02
    for: 10m
    labels: { severity: critical }
  - alert: DbPoolSaturated
    expr: max(hikaricp_connections_pending) > 0
    for: 5m
    labels: { severity: warning }
  - alert: AssistantGuardFailures
    expr: increase(kct_assistant_guard_failures_total[1h]) > 3
    labels: { severity: warning }
```

Every alert links a runbook (`docs/runbooks/*.md`) with sections **Symptoms → Diagnosis → Mitigation → Recovery → Follow-up**.

### B.5 SLOs (portfolio scale, demo hours)

| SLO | SLI | Objective (28 days) |
|-----|-----|---------------------|
| Freshness | Share of state updates projected within 10 s of `received-at` | 95 % |
| API availability | Non-5xx share of `/api/v1/*` requests (excluding the assistant) | 99 % |
| Assistant correctness | Evaluation suite no-fabrication pass rate | 100 % (release gate) |

### B.6 Incident simulations (game day, PR 40)

| Incident | Inject | Diagnose with | Mitigate / recover |
|----------|--------|---------------|--------------------|
| AIS provider disconnects | Toxiproxy `reset_peer` on the WS upstream; or a wrong token | `AisFeedSilent`, reconnect metrics, ingestion logs | Automatic reconnect. If auth fails: rotate the secret. Communicate the feed status (the API shows DEGRADED). |
| Kafka consumer falls behind | Throttle the processor (CPU limit) + replay at ×50 | `PipelineLatencyHigh`, lag panels | Scale the processor (≤ 6), raise threads, check for a hot key |
| Database unavailable | Stop Postgres for 10 min | Readiness DOWN, `DbPoolSaturated`, projector error logs | Wait or restore. Verify that catch-up and idempotency produce no duplicates (SQL check). |
| Malformed event breaks processing | Inject a crafted payload into `ais.raw.v1` | DLQ rate, `InvalidMessageRatioHigh` | Confirm isolation (the pipeline continues). Fix the parser, re-inject from the DLQ. |
| Deployment regression | Deploy a build with a deliberately wrong geofence version (fails the smoke test) | Smoke test failure, error rate | Automatic `helm rollback`. Post-incident review document. |

## Part C — Security

### C.1 Threat model (STRIDE-lite)

| Asset | Threat | Control |
|-------|--------|---------|
| Provider tokens, LLM API key | Leakage via git, images, logs or the browser | SSM Parameter Store (SecureString) → External Secrets → K8s Secret. gitleaks in CI. Never in the frontend (aisstream forbids browser connections [Verified]). Log redaction. |
| AWS account | Credential theft, over-privileged CI | GitHub OIDC with short-lived role sessions, no static keys. Per-workflow roles. Least-privilege policies (ECR push to named repos; `ssm:SendCommand` on one instance tag). MFA on root. AWS Budgets alerts. |
| LLM spend | Abuse of the assistant (cost DoS) | Demo token, per-IP rate limits, global daily token budget, provider spend limit |
| Assistant behaviour | Prompt injection via AIS free text or user input | Read-only tools, structured outputs, length limits, "tool text is data" rule, groundedness guard, injection evaluation cases |
| Public API | Scraping and DoS (SSE connection exhaustion) | Ingress rate limits, max SSE connections per pod, timeouts, response size caps |
| Web UI | XSS through vessel names or destinations | React escaping by default. **No `dangerouslySetInnerHTML`.** Strict CSP header from nginx. |
| Containers | Exploitable dependencies, root escalation | Minimal base images (distroless/JRE), non-root UID, read-only root FS, dropped capabilities, `seccompProfile: RuntimeDefault`, Trivy gate, SBOM, Dependabot |
| Cluster | Lateral movement | NetworkPolicies (default deny; only the needed flows), Pod Security Standards `restricted`, no ServiceAccount token automount except where needed |
| Instance | SSH brute force | **No SSH.** Session Manager only. The security group allows 443/80 in, nothing else. IMDSv2 required. |
| Database | Exposure | Private subnets, SG-to-SG access only, TLS required (`rds.force_ssl`), separate DB users for migration (DDL) and runtime (DML only) |
| Data subjects | GDPR: leisure-craft MMSIs and tracks can be personal data | Retention limits (30 d positions), Class B minimisation in public views, pseudonymised fixtures, privacy note ([ADR-0016](../adr/0016-data-licensing-and-privacy.md)) |
| Supply chain | Compromised actions or images | Pin GitHub Actions to commit SHAs. Pin image digests in Helm values. Dependency review on PRs. |

### C.2 Secure SDLC hooks in the roadmap

PR 03 (gitleaks, Dependabot, dependency review, CodeQL) → PR 18 (image hardening, Trivy, SBOM)
→ PR 34 (assistant abuse controls) → PR 41 (NetworkPolicies, PSS) → PR 43 (IAM least
privilege, OIDC) → PR 46 (threat model review, External Secrets, secret rotation runbook).
